/**
 * Puente local entre el frontend y el harness del agente (ver docs/contrato-puente.md).
 *
 * Es un middleware del servidor de Vite: no hay backend aparte. Lanza el agente como un
 * comando, lee la base SQLite que el agente va escribiendo y se la transmite al navegador
 * por SSE. La clave de Anthropic nunca pasa por aquí: la lee el harness desde su .env.
 */
import { spawn, type ChildProcess } from 'node:child_process'
import fs from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import path from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import type { Connect, Plugin } from 'vite'

export type ModoCliente = 'vivo' | 'repetir' | 'simulado'

interface Opciones {
  raiz: string // raíz del repo (donde están agente/ y evals/)
  python: string
  simulado: boolean // habilita el agente simulado (solo para desarrollar la interfaz)
}

interface Corrida {
  id: string
  caso: string
  modulo: string
  cliente: ModoCliente
  db: string
  resultado: string
  inicio: number
  estado: 'corriendo' | 'terminada' | 'error'
  codigo: number | null
  stderr: string[]
  proceso: ChildProcess
}

const SEGURO = /^[A-Za-z0-9_-]+$/
const MODULOS = ['C']
const INTERVALO_MS = 400

export function crearPuente(opciones: Opciones) {
  const corridas = new Map<string, Corrida>()
  const casosDir = path.join(opciones.raiz, 'evals', 'casos')

  function leerJson(ruta: string) {
    return JSON.parse(fs.readFileSync(ruta, 'utf-8'))
  }

  function licitacion(caso: string) {
    return leerJson(path.join(casosDir, caso, 'foto', 'licitacion.json'))
  }

  function listarCasos() {
    if (!fs.existsSync(casosDir)) return []
    return fs
      .readdirSync(casosDir)
      .filter((c) => SEGURO.test(c) && fs.existsSync(path.join(casosDir, c, 'foto', 'licitacion.json')))
      .map((caso) => {
        const verdad = path.join(opciones.raiz, 'evals', 'verdad', `${caso}.json`)
        // De verdad.json solo se usa el modo: los defectos sembrados nunca se exponen.
        const modo = fs.existsSync(verdad) ? leerJson(verdad).modo : null
        return { caso, modo, licitacion: licitacion(caso) }
      })
  }

  function lanzar(caso: string, modulo: string, cliente: ModoCliente): Corrida {
    const id = `web-${Date.now()}`
    const base = `${caso}-${modulo}-${cliente}-${id}`
    const db = path.join(opciones.raiz, 'evals', 'corridas', `${base}.sqlite`)
    const resultado = path.join(opciones.raiz, 'evals', 'resultados', `${base}.json`)

    const proceso =
      cliente === 'simulado'
        ? spawn(process.execPath, [path.join(import.meta.dirname, 'agente_simulado.mjs'), db, resultado, caso, modulo], {
            cwd: opciones.raiz,
          })
        : spawn(
            opciones.python,
            ['-m', 'evals.correr_caso', '--caso', caso, '--modulo', modulo, '--cliente', cliente, '--etiqueta', id],
            { cwd: opciones.raiz, env: { ...process.env, PYTHONUNBUFFERED: '1' } },
          )

    const corrida: Corrida = {
      id, caso, modulo, cliente, db, resultado, proceso,
      inicio: Date.now(), estado: 'corriendo', codigo: null, stderr: [],
    }
    // Hay que consumir stdout: si su búfer se llena, el proceso se bloquea y nunca cierra.
    proceso.stdout?.resume()
    proceso.stderr?.on('data', (d: Buffer) => {
      corrida.stderr.push(...d.toString().split('\n').filter(Boolean))
      corrida.stderr = corrida.stderr.slice(-30)
    })
    proceso.on('error', (e) => {
      corrida.stderr.push(String(e))
      corrida.estado = 'error'
    })
    proceso.on('close', (codigo) => {
      corrida.codigo = codigo
      corrida.estado = codigo === 0 ? 'terminada' : 'error'
    })
    corridas.set(id, corrida)
    return corrida
  }

  /** Lee lo que el agente lleva escrito. Abre la base en solo lectura y la cierra al tiro. */
  function leerProgreso(corrida: Corrida, desdePaso: number) {
    const vacio = { pasos: [] as Record<string, unknown>[], hallazgos: [], candidatos: [] }
    if (!fs.existsSync(corrida.db)) return vacio
    let db: DatabaseSync | null = null
    try {
      db = new DatabaseSync(corrida.db, { readOnly: true })
      const tablas = new Set(
        (db.prepare("SELECT name FROM sqlite_master WHERE type='table'").all() as { name: string }[]).map((t) => t.name),
      )
      const pasos = tablas.has('pasos')
        ? db
            .prepare(
              `SELECT id, tipo, fase, modulo, iteracion, ts_inicio, latencia_ms, modelo_respondio, stop_reason,
                      input_tokens, output_tokens, cache_read_input_tokens, costo_usd, herramienta, is_error, error_msg
               FROM pasos WHERE id > ? ORDER BY id`,
            )
            .all(desdePaso)
        : []
      const hallazgos = tablas.has('hallazgos')
        ? db
            .prepare(
              `SELECT hallazgo_id, modulo, tipo, severidad, doc_id, pagina, cita_textual, explicacion, candidato_id, estado
               FROM hallazgos ORDER BY hallazgo_id`,
            )
            .all()
        : []
      const candidatos = tablas.has('candidatos')
        ? db.prepare('SELECT candidato_id, modulo, tipo, estado, motivo FROM candidatos ORDER BY candidato_id').all()
        : []
      return { pasos, hallazgos, candidatos } as typeof vacio
    } catch {
      return vacio // la base puede estar a medio crear; se reintenta en el siguiente ciclo
    } finally {
      db?.close()
    }
  }

  function resultadoFinal(corrida: Corrida) {
    if (!fs.existsSync(corrida.resultado)) return null
    const r = leerJson(corrida.resultado)
    return {
      estado_ciclo: r.estado_ciclo, motivo: r.motivo, iteraciones: r.iteraciones,
      costo_usd: r.costo_usd, tasa_acierto_cache: r.tasa_acierto_cache,
      latencia_s: r.latencia_s, tokens: r.tokens,
    }
  }

  function resumen(c: Corrida) {
    return { id: c.id, caso: c.caso, modulo: c.modulo, cliente: c.cliente, inicio: c.inicio, estado: c.estado }
  }

  function eventos(corrida: Corrida, req: IncomingMessage, res: ServerResponse) {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
    })
    const enviar = (evento: string, datos: unknown) => res.write(`event: ${evento}\ndata: ${JSON.stringify(datos)}\n\n`)

    let ultimoPaso = 0
    let ultimosHallazgos = ''
    let ultimosCandidatos = ''
    enviar('corrida', resumen(corrida))

    const ciclo = () => {
      const terminado = corrida.estado !== 'corriendo'
      const { pasos, hallazgos, candidatos } = leerProgreso(corrida, ultimoPaso)
      for (const p of pasos) {
        enviar('paso', p)
        ultimoPaso = Number(p.id)
      }
      const h = JSON.stringify(hallazgos)
      if (h !== ultimosHallazgos) enviar('hallazgos', hallazgos)
      ultimosHallazgos = h
      const c = JSON.stringify(candidatos)
      if (c !== ultimosCandidatos) enviar('candidatos', candidatos)
      ultimosCandidatos = c

      if (terminado) {
        enviar('fin', {
          ...resumen(corrida),
          codigo: corrida.codigo,
          resultado: resultadoFinal(corrida),
          error: corrida.estado === 'error' ? corrida.stderr.slice(-8).join('\n') : null,
        })
        clearInterval(temporizador)
        res.end()
      }
    }
    const temporizador = setInterval(ciclo, INTERVALO_MS)
    ciclo()
    req.on('close', () => clearInterval(temporizador))
  }

  async function leerCuerpo(req: IncomingMessage) {
    let texto = ''
    for await (const parte of req) texto += parte
    return texto ? JSON.parse(texto) : {}
  }

  function json(res: ServerResponse, estado: number, datos: unknown) {
    res.statusCode = estado
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(JSON.stringify(datos))
  }

  const middleware: Connect.NextHandleFunction = async (req, res, next) => {
    const url = new URL(req.url ?? '/', 'http://localhost')
    const partes = url.pathname.split('/').filter(Boolean) // ['api', ...]
    if (partes[0] !== 'api') return next()

    try {
      // GET /api/config
      if (req.method === 'GET' && partes[1] === 'config') {
        const modos: ModoCliente[] = ['vivo', 'repetir', ...(opciones.simulado ? (['simulado'] as const) : [])]
        return json(res, 200, { modos, modulos: MODULOS })
      }

      // GET /api/casos
      if (req.method === 'GET' && partes[1] === 'casos' && partes.length === 2) {
        return json(res, 200, listarCasos())
      }

      // GET /api/casos/:caso/docs/:archivo
      if (req.method === 'GET' && partes[1] === 'casos' && partes[3] === 'docs' && partes.length === 5) {
        const [caso, archivo] = [partes[2], decodeURIComponent(partes[4])]
        if (!SEGURO.test(caso)) return json(res, 400, { error: 'caso inválido' })
        const doc = licitacion(caso).documentos.find((d: { archivo: string }) => d.archivo === archivo)
        if (!doc) return json(res, 404, { error: 'documento no listado en licitacion.json' })
        const ruta = path.join(casosDir, caso, 'foto', doc.archivo)
        res.setHeader('Content-Type', archivo.endsWith('.pdf') ? 'application/pdf' : 'text/csv; charset=utf-8')
        return fs.createReadStream(ruta).pipe(res)
      }

      // POST /api/corridas {caso, modulo, cliente}
      if (req.method === 'POST' && partes[1] === 'corridas' && partes.length === 2) {
        const { caso, modulo = 'C', cliente = 'vivo' } = await leerCuerpo(req)
        const modosValidos: ModoCliente[] = ['vivo', 'repetir', ...(opciones.simulado ? (['simulado'] as const) : [])]
        if (!SEGURO.test(caso ?? '') || !fs.existsSync(path.join(casosDir, caso))) return json(res, 400, { error: 'caso inválido' })
        if (!MODULOS.includes(modulo)) return json(res, 400, { error: `módulo no disponible: ${modulo}` })
        if (!modosValidos.includes(cliente)) return json(res, 400, { error: `modo no disponible: ${cliente}` })
        if ([...corridas.values()].some((c) => c.estado === 'corriendo')) {
          return json(res, 409, { error: 'ya hay una corrida en curso' })
        }
        return json(res, 201, resumen(lanzar(caso, modulo, cliente)))
      }

      // GET /api/corridas/:id/eventos
      if (req.method === 'GET' && partes[1] === 'corridas' && partes[3] === 'eventos') {
        const corrida = corridas.get(partes[2])
        if (!corrida) return json(res, 404, { error: 'corrida no encontrada' })
        return eventos(corrida, req, res)
      }

      // POST /api/corridas/:id/detener
      if (req.method === 'POST' && partes[1] === 'corridas' && partes[3] === 'detener') {
        const corrida = corridas.get(partes[2])
        if (!corrida) return json(res, 404, { error: 'corrida no encontrada' })
        corrida.proceso.kill('SIGTERM')
        return json(res, 200, resumen(corrida))
      }

      return json(res, 404, { error: 'ruta no encontrada' })
    } catch (e) {
      return json(res, 500, { error: String(e) })
    }
  }

  function detenerTodo() {
    for (const c of corridas.values()) if (c.estado === 'corriendo') c.proceso.kill('SIGTERM')
  }

  return { middleware, detenerTodo }
}

/** Plugin de Vite: monta el puente en el servidor de desarrollo y en `vite preview`. */
export function puenteAgente(opciones: Opciones): Plugin {
  const puente = crearPuente(opciones)
  process.on('exit', puente.detenerTodo)
  return {
    name: 'puente-agente',
    configureServer(server) {
      server.middlewares.use(puente.middleware)
      server.httpServer?.on('close', puente.detenerTodo)
    },
    configurePreviewServer(server) {
      server.middlewares.use(puente.middleware)
    },
  }
}
