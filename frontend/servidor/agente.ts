/**
 * Puente local entre el frontend y el harness del agente (ver docs/contrato-puente.md).
 *
 * Es un middleware del servidor de Vite: no hay backend aparte. Lanza el agente como un
 * comando, lee la base SQLite que el agente va escribiendo y se la transmite al navegador
 * por SSE. También expone las fotos descargadas por el conector MCP (`fotos/`) junto con
 * sus hallazgos y candidatos en `estado/conector.sqlite`. La clave de Anthropic nunca pasa
 * por aquí: la lee el harness desde su .env.
 */
import { execFile, spawn, type ChildProcess } from 'node:child_process'
import fs from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import path from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { promisify } from 'node:util'
import type { Connect, Plugin } from 'vite'

const execFileAsync = promisify(execFile)

export type ModoCliente = 'vivo' | 'repetir' | 'simulado'
export type OrigenCaso = 'evals' | 'conector'

interface Opciones {
  raiz: string // raíz del repo (donde están agente/, evals/, fotos/ y estado/)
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

// Identificadores de caso o cliente: sin guion inicial, así no pasan como flags a la CLI (A10-12).
const SEGURO = /^[A-Za-z0-9][A-Za-z0-9_-]*$/
const CLIENTES_CONECTOR = ['todos', 'claude_desktop', 'claude_code', 'vscode', 'cursor', 'codex', 'gemini_cli']

/** Error del pedido HTTP (cuerpo o parámetro inválido): responde 400, no 500. */
class ErrorEntrada extends Error {}

const esTexto = (v: unknown): v is string => typeof v === 'string'

/** calculo_ids y citas_adicionales se guardan como JSON en SQLite: la API los entrega como listas. */
export function conListas(filas: Record<string, unknown>[]) {
  return filas.map((h) => {
    const lista = (v: unknown) => {
      if (Array.isArray(v)) return v
      try { const x = JSON.parse(String(v ?? '[]')); return Array.isArray(x) ? x : [] } catch { return [] }
    }
    return { ...h, calculo_ids: lista(h.calculo_ids), citas_adicionales: lista(h.citas_adicionales) }
  })
}

/** Columnas de hallazgos que existen en esta base (las antiguas no tienen citas_adicionales). */
function columnasHallazgos(db: DatabaseSync) {
  const hay = new Set((db.prepare('PRAGMA table_info(hallazgos)').all() as { name: string }[]).map((c) => c.name))
  return ['hallazgo_id', 'modulo', 'tipo', 'severidad', 'doc_id', 'pagina', 'cita_textual', 'explicacion',
    'calculo_ids', 'citas_adicionales', 'candidato_id', 'estado'].filter((c) => hay.has(c)).join(', ')
}
const MODULOS = ['C']
const INTERVALO_MS = 400

const MIME: Record<string, string> = {
  '.pdf': 'application/pdf',
  '.csv': 'text/csv; charset=utf-8',
  '.tsv': 'text/tab-separated-values; charset=utf-8',
  '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}

export function crearPuente(opciones: Opciones) {
  const corridas = new Map<string, Corrida>()
  const casosDir = path.join(opciones.raiz, 'evals', 'casos')
  const fotosDir = path.join(opciones.raiz, 'fotos')
  const grabacionesDir = path.join(opciones.raiz, 'evals', 'grabaciones')
  const conectorDbRuta = () => process.env.CCPGPT_DB || path.join(opciones.raiz, 'estado', 'conector.sqlite')

  function leerJson(ruta: string) {
    return JSON.parse(fs.readFileSync(ruta, 'utf-8'))
  }

  function hayGrabaciones(): boolean {
    if (!fs.existsSync(grabacionesDir)) return false
    return fs.readdirSync(grabacionesDir).some((f) => f.endsWith('.json'))
  }

  function modosDisponibles(): ModoCliente[] {
    return [
      'vivo',
      ...(hayGrabaciones() ? (['repetir'] as const) : []),
      ...(opciones.simulado ? (['simulado'] as const) : []),
    ]
  }

  function dirFotoCaso(caso: string): { dir: string; origen: OrigenCaso } | null {
    if (!SEGURO.test(caso)) return null
    const enEvals = path.join(casosDir, caso, 'foto')
    if (fs.existsSync(path.join(enEvals, 'licitacion.json'))) {
      return { dir: enEvals, origen: 'evals' }
    }
    const enFotos = path.join(fotosDir, caso)
    if (fs.existsSync(path.join(enFotos, 'licitacion.json'))) {
      return { dir: enFotos, origen: 'conector' }
    }
    return null
  }

  function licitacion(caso: string) {
    const u = dirFotoCaso(caso)
    if (!u) throw new Error(`No existe foto para ${caso}`)
    return leerJson(path.join(u.dir, 'licitacion.json'))
  }

  /** Lee hallazgos, candidatos y modo guardados por el conector MCP en estado/conector.sqlite. */
  function leerConector(caso: string) {
    const vacio = { modo: null as string | null, hallazgos: [] as Record<string, unknown>[], candidatos: [] as Record<string, unknown>[] }
    const rutaDb = conectorDbRuta()
    if (!fs.existsSync(rutaDb)) return vacio
    let db: DatabaseSync | null = null
    try {
      db = new DatabaseSync(rutaDb, { readOnly: true })
      const tablas = new Set(
        (db.prepare("SELECT name FROM sqlite_master WHERE type='table'").all() as { name: string }[]).map((t) => t.name),
      )
      const hallazgos = tablas.has('hallazgos')
        ? conListas(db
            .prepare(`SELECT ${columnasHallazgos(db)} FROM hallazgos WHERE caso_id = ? ORDER BY hallazgo_id`)
            .all(caso) as Record<string, unknown>[])
        : []
      const candidatos = tablas.has('candidatos')
        ? (db
            .prepare('SELECT candidato_id, modulo, tipo, estado, motivo FROM candidatos WHERE caso_id = ? ORDER BY candidato_id')
            .all(caso) as Record<string, unknown>[])
        : []
      let modo: string | null = null
      if (tablas.has('conector')) {
        const filaModo = db.prepare('SELECT valor FROM conector WHERE clave = ?').get(`modo:${caso}`) as { valor: string } | undefined
        if (filaModo?.valor) {
          modo = filaModo.valor
        } else {
          const abierto = db.prepare('SELECT valor FROM conector WHERE clave = ?').get('caso') as { valor: string } | undefined
          if (abierto?.valor === caso) {
            const m = db.prepare('SELECT valor FROM conector WHERE clave = ?').get('modo') as { valor: string } | undefined
            modo = m?.valor ?? null
          }
        }
      }
      return { modo, hallazgos, candidatos }
    } catch {
      return vacio
    } finally {
      db?.close()
    }
  }

  function listarCasos() {
    const vistos = new Set<string>()
    const salida: Record<string, unknown>[] = []

    const agregar = (caso: string, dir: string, origen: OrigenCaso) => {
      if (vistos.has(caso)) return
      vistos.add(caso)
      const lic = leerJson(path.join(dir, 'licitacion.json'))
      const conn = leerConector(caso)
      let modo: string | null = conn.modo
      if (origen === 'evals') {
        const verdad = path.join(opciones.raiz, 'evals', 'verdad', `${caso}.json`)
        // De verdad.json solo se usa el modo: los defectos sembrados nunca se exponen.
        if (fs.existsSync(verdad)) modo = leerJson(verdad).modo
      }
      salida.push({
        caso,
        modo,
        origen,
        licitacion: lic,
        hallazgos: conn.hallazgos,
        candidatos: conn.candidatos,
      })
    }

    if (fs.existsSync(casosDir)) {
      for (const caso of fs.readdirSync(casosDir)) {
        const dir = path.join(casosDir, caso, 'foto')
        if (SEGURO.test(caso) && fs.existsSync(path.join(dir, 'licitacion.json'))) {
          agregar(caso, dir, 'evals')
        }
      }
    }
    if (fs.existsSync(fotosDir)) {
      for (const caso of fs.readdirSync(fotosDir)) {
        const dir = path.join(fotosDir, caso)
        if (SEGURO.test(caso) && fs.existsSync(path.join(dir, 'licitacion.json'))) {
          agregar(caso, dir, 'conector')
        }
      }
    }
    return salida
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
        ? conListas(db
            .prepare(`SELECT ${columnasHallazgos(db)} FROM hallazgos ORDER BY hallazgo_id`)
            .all() as Record<string, unknown>[])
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
    if (!texto) return {}
    let cuerpo: unknown
    try {
      cuerpo = JSON.parse(texto)
    } catch {
      throw new ErrorEntrada('el cuerpo del pedido no es JSON válido')
    }
    if (!cuerpo || typeof cuerpo !== 'object' || Array.isArray(cuerpo)) {
      throw new ErrorEntrada('el cuerpo del pedido debe ser un objeto JSON')
    }
    return cuerpo as Record<string, unknown>
  }

  function json(res: ServerResponse, estado: number, datos: unknown) {
    res.statusCode = estado
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(JSON.stringify(datos))
  }

  async function correrConectorCli(args: string[]) {
    const { stdout } = await execFileAsync(opciones.python, ['-m', 'conector', ...args, '--json'], {
      cwd: opciones.raiz,
      env: { ...process.env, PYTHONPATH: opciones.raiz },
      timeout: 15_000,
    })
    return JSON.parse(stdout)
  }

  const middleware: Connect.NextHandleFunction = async (req, res, next) => {
    const url = new URL(req.url ?? '/', 'http://localhost')
    const partes = url.pathname.split('/').filter(Boolean) // ['api', ...]
    if (partes[0] !== 'api') return next()

    try {
      // GET /api/config
      if (req.method === 'GET' && partes[1] === 'config') {
        return json(res, 200, {
          modos: modosDisponibles(),
          modulos: MODULOS,
          tiene_grabaciones: hayGrabaciones(),
        })
      }

      // GET /api/conector/clientes
      if (req.method === 'GET' && partes[1] === 'conector' && partes[2] === 'clientes' && partes.length === 3) {
        return json(res, 200, await correrConectorCli(['detectar']))
      }

      // POST /api/conector/instalar | /api/conector/desinstalar {cliente}
      if (req.method === 'POST' && partes[1] === 'conector' && (partes[2] === 'instalar' || partes[2] === 'desinstalar') && partes.length === 3) {
        const { cliente } = await leerCuerpo(req)
        if (!esTexto(cliente) || !CLIENTES_CONECTOR.includes(cliente)) {
          return json(res, 400, { error: `cliente inválido; usa uno de: ${CLIENTES_CONECTOR.join(', ')}` })
        }
        try {
          return json(res, 200, await correrConectorCli([partes[2], cliente]))
        } catch (err) {
          const stderr = (err as { stderr?: string }).stderr?.trim()
          let msg = String(err)
          if (stderr) {
            try { msg = JSON.parse(stderr).error ?? stderr } catch { msg = stderr }
          }
          return json(res, 400, { error: msg })
        }
      }

      // GET /api/casos
      if (req.method === 'GET' && partes[1] === 'casos' && partes.length === 2) {
        return json(res, 200, listarCasos())
      }

      // GET /api/casos/:caso/docs/:archivo
      if (req.method === 'GET' && partes[1] === 'casos' && partes[3] === 'docs' && partes.length === 5) {
        let archivo: string
        try {
          archivo = decodeURIComponent(partes[4])
        } catch {
          return json(res, 400, { error: 'nombre de archivo mal codificado' })
        }
        const caso = partes[2]
        const ubic = dirFotoCaso(caso)
        if (!ubic) return json(res, 400, { error: 'caso inválido' })
        const doc = (licitacion(caso).documentos ?? []).find((d: { archivo: string }) => d.archivo === archivo)
        if (!doc) return json(res, 404, { error: 'documento no listado en licitacion.json' })
        // licitacion.json es dato: un «archivo» con ../ no puede leer fuera de la foto (A10-11)
        const base = path.resolve(ubic.dir)
        const ruta = path.resolve(base, String(doc.archivo))
        if (!ruta.startsWith(base + path.sep)) return json(res, 400, { error: 'archivo inválido' })
        if (!fs.existsSync(ruta)) return json(res, 404, { error: 'archivo no encontrado en disco' })
        const ext = path.extname(archivo).toLowerCase()
        res.setHeader('Content-Type', MIME[ext] ?? 'application/octet-stream')
        return fs.createReadStream(ruta).pipe(res)
      }

      // POST /api/corridas {caso, modulo, cliente}
      if (req.method === 'POST' && partes[1] === 'corridas' && partes.length === 2) {
        const { caso, modulo = 'C', cliente = 'vivo' } = await leerCuerpo(req)
        if (!esTexto(caso) || !esTexto(modulo) || !esTexto(cliente)) {
          return json(res, 400, { error: 'caso, modulo y cliente deben ser texto' })
        }
        const modosValidos = modosDisponibles()
        // Sin foto/licitacion.json la corrida fallaría al partir: se rechaza aquí (A10-12).
        if (!SEGURO.test(caso) || !fs.existsSync(path.join(casosDir, caso, 'foto', 'licitacion.json'))) {
          const enFotos = caso && SEGURO.test(caso) && fs.existsSync(path.join(fotosDir, caso, 'licitacion.json'))
          return json(res, 400, {
            error: enFotos
              ? 'esta licitación proviene del conector MCP; revísala con tu IA y recarga para ver sus hallazgos'
              : 'caso inválido',
          })
        }
        if (!MODULOS.includes(modulo)) return json(res, 400, { error: `módulo no disponible: ${modulo}` })
        if (!modosValidos.includes(cliente)) {
          return json(res, 400, {
            error: cliente === 'repetir'
              ? 'no hay grabaciones en evals/grabaciones/; graba una corrida primero con --cliente grabar'
              : `modo no disponible: ${cliente}`,
          })
        }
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
      if (e instanceof ErrorEntrada || e instanceof URIError) return json(res, 400, { error: e.message })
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
