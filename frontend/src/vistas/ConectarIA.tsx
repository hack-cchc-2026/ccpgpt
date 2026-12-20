import { useEffect, useRef, useState } from 'react'
import { api, type ClienteIA, type CliIA, type CuentaIA } from '../api.ts'
import { LoginIA } from './Consulta.tsx'

/** Pedidos de ejemplo: lo que la persona escribe en el chat de su IA una vez conectada. */
const PEDIDOS = [
  'Busca obras abiertas de pavimentación en la Región de Los Lagos',
  'Revisa la licitación 3768-26-LP26 como ofertante',
  '¿Mi empresa cumple los requisitos de admisibilidad?',
  'Muéstrame los hallazgos pendientes de revisar',
]

const GARANTIAS = [
  ['Tus documentos no salen de tu equipo', 'Se leen aquí. La IA de tu empresa solo ve el texto que pide, dentro de su contrato de confidencialidad.'],
  ['Cada cita se comprueba', 'Si la cita no está en esa página, o cambia una cifra, el hallazgo se rechaza. Pasa con cualquier IA.'],
  ['Tú apruebas', 'Lo que registre tu IA queda pendiente en el expediente de cada licitación hasta que lo revises.'],
] as const

/** Apps que el copiloto de Blueprint lanza como agente (tienen modo terminal); las demás usan Blueprint desde su chat. */
const DEL_COPILOTO = new Set(['claude_code', 'codex', 'gemini_cli'])
const CLAVE_REINICIO = 'ccpgpt:ia-por-reiniciar'
/** Id del cliente MCP → id de su programa de terminal con sesión (para revisar la cuenta). */
const CLI_DE: Record<string, string> = { claude_code: 'claude-code', codex: 'codex', gemini_cli: 'gemini' }

type EstadoPaso = 'esperando' | 'corriendo' | 'decidir' | 'ok' | 'error' | 'aviso'
type Paso = { titulo: string; estado: EstadoPaso; detalle?: string }
type Eleccion = 'usar' | 'otra' | 'listo' | 'cancelar'
/** Lo que espera la decisión de la persona en el paso de la cuenta. */
type Pregunta =
  | { tipo: 'cuenta'; cuenta: CuentaIA }
  | { tipo: 'login'; cli: CliIA }
  | { tipo: 'app'; nombre: string }
type Flujo = { id: string; nombre: string; pasos: Paso[]; pregunta?: Pregunta; terminado: boolean }

function describirCuenta(c: CuentaIA): string {
  const plan = c.plan ? `plan ${c.plan}` : null
  return [c.organizacion && c.organizacion !== `${c.email}'s Organization` ? c.organizacion : null, plan].filter(Boolean).join(' · ')
}

function FlujoConexion({ flujo, onElegir, onReintentar, onCerrar }: {
  flujo: Flujo; onElegir: (e: Eleccion) => void; onReintentar: () => void; onCerrar: () => void
}) {
  const fallo = flujo.pasos.some((p) => p.estado === 'error')
  const q = flujo.pregunta
  return (
    <div className="ia-flujo" role="status" aria-live="polite">
      <div className="ia-flujo__cab">
        <b>{flujo.terminado ? (fallo ? `No se conectó ${flujo.nombre}` : `${flujo.nombre} quedó conectada`) : `Conectar ${flujo.nombre}`}</b>
        {flujo.terminado && (
          <span className="ia-flujo__acciones">
            {fallo && <button type="button" className="btn btn--secondary btn--sm" onClick={onReintentar}>Reintentar</button>}
            <button type="button" className="btn btn--secondary btn--sm" onClick={onCerrar}>Cerrar</button>
          </span>
        )}
      </div>
      <ol className="ia-flujo__pasos">
        {flujo.pasos.map((p) => (
          <li key={p.titulo} className={`ia-flujo__paso ia-flujo__paso--${p.estado}`}>
            <span className="ia-flujo__marca" aria-hidden>{p.estado === 'ok' ? '✓' : p.estado === 'error' ? '✕' : p.estado === 'aviso' || p.estado === 'decidir' ? '!' : ''}</span>
            <span><b>{p.titulo}</b>{p.detalle && <span className="tenue"> · {p.detalle}</span>}</span>
          </li>
        ))}
      </ol>
      {q?.tipo === 'cuenta' && (
        <div className="ia-cuenta">
          <p className="ia-cuenta__t">¿Con qué cuenta quieres conectar {flujo.nombre}?</p>
          <div className="ia-cuenta__fila">
            <span className="ia-cuenta__avatar" aria-hidden>{(q.cuenta.email ?? '?').charAt(0).toUpperCase()}</span>
            <span>
              <b>{q.cuenta.nombre ? `${q.cuenta.nombre} · ` : ''}{q.cuenta.email ?? 'Cuenta sin correo'}</b>
              {describirCuenta(q.cuenta) && <span className="tenue"> · {describirCuenta(q.cuenta)}</span>}
            </span>
          </div>
          <div className="ia-cuenta__acciones">
            <button type="button" className="btn btn--primary btn--sm" onClick={() => onElegir('usar')}>Continuar con esta cuenta</button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => onElegir('otra')}>Iniciar sesión con otra cuenta</button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => onElegir('cancelar')}>Cancelar</button>
          </div>
          <p className="nota">«Otra cuenta» cierra la sesión actual de {flujo.nombre} en este equipo y abre su página de inicio de sesión.</p>
        </div>
      )}
      {q?.tipo === 'login' && (
        <div className="ia-cuenta">
          <p className="ia-cuenta__t">Inicia sesión con la cuenta de la empresa que quieres usar en {flujo.nombre}.</p>
          <LoginIA cli={q.cli} onListo={() => onElegir('listo')} />
          <div className="ia-cuenta__acciones">
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => onElegir('cancelar')}>Cancelar</button>
          </div>
        </div>
      )}
      {q?.tipo === 'app' && (
        <div className="ia-cuenta">
          <p className="ia-cuenta__t">{q.nombre} usa la cuenta con la que inicies sesión dentro de la app. Ábrela y entra con la cuenta de la empresa antes de seguir.</p>
          <div className="ia-cuenta__acciones">
            <button type="button" className="btn btn--primary btn--sm" onClick={() => onElegir('usar')}>Ya inicié sesión, continuar</button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => onElegir('cancelar')}>Cancelar</button>
          </div>
        </div>
      )}
    </div>
  )
}

/** Conectar la app de IA que la persona ya usa (servidor MCP local, sin clave de API). */
export function ConectarIA() {
  const [clientes, setClientes] = useState<ClienteIA[] | null>(null)
  const [ocupado, setOcupado] = useState<string | null>(null)
  const [aviso, setAviso] = useState<{ tipo: 'ok' | 'error'; texto: string } | null>(null)
  const [copiado, setCopiado] = useState<string | null>(null)
  // apps de ventana recién conectadas: leen la configuración solo al abrirse, hasta reiniciarlas no tienen Blueprint
  const [porReiniciar, setPorReiniciar] = useState<string[]>(() => {
    try {
      const ids: unknown = JSON.parse(sessionStorage.getItem(CLAVE_REINICIO) ?? '[]')
      return Array.isArray(ids) ? ids : []
    } catch { return [] }
  })
  const marcarReinicio = (ids: string[], agregar: boolean) => setPorReiniciar((prev) => {
    const sig = agregar ? [...new Set([...prev, ...ids])] : prev.filter((x) => !ids.includes(x))
    sessionStorage.setItem(CLAVE_REINICIO, JSON.stringify(sig))
    return sig
  })

  useEffect(() => {
    api.clientesIA().then(setClientes).catch(() => setClientes([]))
  }, [])

  /**
   * Conectar en pasos visibles: 1) la cuenta de la empresa tiene sesión, 2) se lanza el servidor MCP de Blueprint y se
   * registra en la app, 3) la propia app lanza el servidor. Solo si todo pasa queda «Conectada»; si la app no lo
   * logra, se deshace el registro.
   */
  const [flujo, setFlujo] = useState<Flujo | null>(null)
  const eleccion = useRef<((e: Eleccion) => void) | null>(null)
  const esperarEleccion = () => new Promise<Eleccion>((resolver) => { eleccion.current = resolver })
  const elegir = (e: Eleccion) => { const r = eleccion.current; eleccion.current = null; r?.(e) }

  const conectarConPasos = async (c: ClienteIA): Promise<boolean> => {
    const cli = CLI_DE[c.id]
    const pasos: Paso[] = [
      { titulo: 'Elige la cuenta', estado: 'esperando' },
      { titulo: 'Lanzar el servidor MCP de Blueprint', estado: 'esperando' },
      { titulo: `${c.nombre} carga el servidor`, estado: 'esperando' },
    ]
    let actual: Flujo = { id: c.id, nombre: c.nombre, pasos, terminado: false }
    const poner = (i: number, p: Partial<Paso>, extra: Partial<Flujo> = {}) => {
      actual = { ...actual, ...extra, pasos: actual.pasos.map((x, j) => (j === i ? { ...x, ...p } : x)) }
      setFlujo(actual)
    }
    const terminar = (extra: Partial<Flujo> = {}) => { actual = { ...actual, pregunta: undefined, ...extra, terminado: true }; setFlujo(actual) }
    setFlujo(actual)

    // 1) La persona elige con qué cuenta entra: nunca se conecta sola con la sesión que haya.
    let i = 0
    poner(i, { estado: 'corriendo' })
    if (cli) {
      for (;;) {
        const cuenta = await api.cuentaIA(cli).catch(() => null)
        if (cuenta?.sesion) {
          poner(i, { estado: 'decidir', detalle: 'esperando tu elección' }, { pregunta: { tipo: 'cuenta', cuenta } })
          const e = await esperarEleccion()
          if (e === 'usar') {
            poner(i, { estado: 'ok', detalle: cuenta.email ?? 'cuenta elegida' }, { pregunta: undefined })
            break
          }
          if (e === 'cancelar') { poner(i, { estado: 'error', detalle: 'cancelado' }); terminar(); return false }
          poner(i, { estado: 'corriendo', detalle: 'cerrando la sesión actual' }, { pregunta: undefined })
          await api.cerrarSesionIA(cli).catch(() => null)
          continue
        }
        const info = (await api.clisIA().catch(() => [] as CliIA[])).find((x) => x.id === cli)
        if (!info?.instalado) { poner(i, { estado: 'error', detalle: 'el programa no está instalado' }); terminar(); return false }
        poner(i, { estado: 'decidir', detalle: 'inicia sesión' }, { pregunta: { tipo: 'login', cli: info } })
        const e = await esperarEleccion()
        if (e === 'cancelar') { poner(i, { estado: 'error', detalle: 'cancelado' }); terminar(); return false }
        // al terminar el inicio de sesión se vuelve a mostrar la cuenta para confirmarla
      }
    } else {
      poner(i, { estado: 'decidir', detalle: 'inicia sesión en la app' }, { pregunta: { tipo: 'app', nombre: c.nombre } })
      const e = await esperarEleccion()
      if (e === 'cancelar') { poner(i, { estado: 'error', detalle: 'cancelado' }); terminar(); return false }
      poner(i, { estado: 'ok', detalle: `la sesión de ${c.nombre}` }, { pregunta: undefined })
    }
    i++
    poner(i, { estado: 'corriendo' })
    try {
      const r = await api.conectarIA(c.id)
      setClientes(r.clientes)
      poner(i, { estado: 'ok', detalle: r.prueba ? `respondió con ${r.prueba.herramientas} herramientas y quedó registrado` : 'registrado' })
    } catch (e) {
      poner(i, { estado: 'error', detalle: String((e as Error).message ?? e) })
      terminar()
      return false
    }
    i++
    poner(i, { estado: 'corriendo' })
    const v = await api.verificarIA(c.id).catch((e: Error) => ({ ok: false as const, detalle: e.message }))
    if (v.ok === false) {
      poner(i, { estado: 'error', detalle: `${v.detalle} Se deshizo el registro.` })
      const r = await api.desconectarIA(c.id).catch(() => null)
      if (r) setClientes(r.clientes)
      terminar()
      return false
    }
    poner(i, { estado: v.ok ? 'ok' : 'aviso', detalle: v.detalle })
    if (v.ok === null) marcarReinicio([c.id], true)
    terminar()
    return true
  }

  const accionar = async (id: string, conectar: boolean) => {
    setOcupado(id)
    setAviso(null)
    if (conectar) {
      setFlujo(null)
      try {
        const objetivos = (clientes ?? []).filter((c) => (id === 'todos' ? c.detectado && !c.conectado : c.id === id))
        for (const c of objetivos) await conectarConPasos(c)
      } finally {
        setOcupado(null)
      }
      return
    }
    try {
      const r = conectar ? await api.conectarIA(id) : await api.desconectarIA(id)
      setClientes(r.clientes)
      if (r.resultados.length === 0) return
      const nombres = r.resultados.map((x) => x.nombre).join(' y ')
      if (!conectar) {
        marcarReinicio(r.resultados.map((x) => x.id), false)
        const cortados = r.agentes_detenidos ?? 0
        setAviso({
          tipo: 'ok',
          texto: `Desconectado: Blueprint ya no usa ${nombres}.`
            + (cortados ? ` Se detuvo${cortados === 1 ? '' : 'n'} ${cortados} respuesta${cortados === 1 ? '' : 's'} en curso.` : '')
            + ' El resto de tu configuración quedó igual y hay un respaldo .bak.',
        })
        return
      }
      const reinicios = r.resultados.filter((x) => x.requiere_reinicio && !DEL_COPILOTO.has(x.id))
      marcarReinicio(reinicios.map((x) => x.id), true)
      const delCopiloto = r.resultados.filter((x) => DEL_COPILOTO.has(x.id)).map((x) => x.nombre)
      const probado = r.prueba ? `Lanzamos el servidor de Blueprint y respondió con ${r.prueba.herramientas} herramientas. ` : ''
      setAviso({
        tipo: 'ok',
        texto: `Conectado. ${probado}`
          + (delCopiloto.length ? `El copiloto ya puede usar ${delCopiloto.join(' y ')}. ` : '')
          + (reinicios.length ? `Cierra y vuelve a abrir ${reinicios.map((x) => x.nombre).join(' y ')} para que cargue las herramientas.` : ''),
      })
    } catch (e) {
      setAviso({ tipo: 'error', texto: String((e as Error).message ?? e) })
    } finally {
      setOcupado(null)
    }
  }

  const copiar = async (texto: string) => {
    try { await navigator.clipboard.writeText(texto) } catch { return }   // sin permiso: no decir «Copiado»
    setCopiado(texto)
    setTimeout(() => setCopiado((c) => (c === texto ? null : c)), 1600)
  }

  const lista = clientes ?? []
  const conectados = lista.filter((c) => c.conectado)
  const pendientes = lista.filter((c) => c.detectado && !c.conectado)
  // primero las que ya están en el equipo
  const orden = [...lista].sort((a, b) => Number(b.conectado) - Number(a.conectado) || Number(b.detectado) - Number(a.detectado))

  return (
    <>
      <section className="encabezado">
        <h1>Conecta la IA de tu empresa</h1>
        <p>Funciona sobre la IA que tu empresa ya usa, como ChatGPT o Claude de empresa. Tus datos quedan bajo el contrato de confidencialidad que ya tienen, y no necesitas una clave de API.</p>
      </section>

      <ol className="ia-pasos">
        <li><span className="ia-pasos__n">1</span><b>Elige tu app</b><span>Claude Code, Codex (ChatGPT) o Gemini CLI, si está instalada en este equipo.</span></li>
        <li><span className="ia-pasos__n">2</span><b>Conéctala</b><span>Revisamos tu cuenta, lanzamos el servidor de Blueprint y tu app lo carga. Guardamos un respaldo de su configuración.</span></li>
        <li><span className="ia-pasos__n">3</span><b>Pídele en su chat</b><span>Busca licitaciones y revísalas con tus palabras. Los hallazgos llegan aquí.</span></li>
      </ol>

      <section className="tarjeta vidrio ia-apps" data-tour="clientes-ia">
        <div className="ia-apps__cab">
          <div>
            <h2 className="tarjeta__t">Apps de IA en este equipo</h2>
            <p className="tenue">
              {clientes === null ? 'Buscando…'
                : conectados.length ? `${conectados.length === 1 ? 'Conectada' : 'Conectadas'}: ${conectados.map((c) => c.nombre).join(', ')}.`
                  : pendientes.length ? `Encontramos ${pendientes.length === 1 ? '1 app' : `${pendientes.length} apps`} lista${pendientes.length === 1 ? '' : 's'} para conectar.`
                    : 'No encontramos apps de IA compatibles en este equipo.'}
            </p>
            {clientes !== null && (
              <p className="tenue">
                El copiloto de Blueprint («Pregúntale al agente») corre con Claude Code, Codex (ChatGPT) o Gemini CLI, con la cuenta que elijas al conectar.
              </p>
            )}
          </div>
          {pendientes.length >= 2 && (
            <button className="btn btn--primary btn--sm" disabled={ocupado !== null} onClick={() => accionar('todos', true)}>
              {ocupado === 'todos' ? 'Conectando…' : `Conectar todas (${pendientes.length})`}
            </button>
          )}
        </div>

        {aviso && <p key={aviso.texto} className={`ia-aviso ia-aviso--${aviso.tipo}`} role="status">{aviso.texto}</p>}
        {flujo && (
          <FlujoConexion
            flujo={flujo}
            onElegir={elegir}
            onCerrar={() => setFlujo(null)}
            onReintentar={() => {
              const c = (clientes ?? []).find((x) => x.id === flujo.id)
              if (c) { setOcupado(c.id); conectarConPasos(c).finally(() => setOcupado(null)) }
            }}
          />
        )}

        {clientes === null ? (
          <div className="ia-grilla">{Array.from({ length: 6 }, (_, i) => <div key={i} className="ia-app ia-app--cargando" />)}</div>
        ) : (
          <div className="ia-grilla">
            {orden.map((c) => {
              const estado = c.conectado ? 'conectada' : c.detectado ? 'detectada' : 'ausente'
              return (
                <div key={c.id} className={`ia-app ia-app--${estado}`} data-tour={c.id === 'claude_code' ? 'ia-claude' : undefined}>
                  <span className="ia-app__sigla" aria-hidden>{c.nombre.charAt(0)}</span>
                  <div className="ia-app__texto">
                    <b>{c.nombre}</b>
                    <span>{DEL_COPILOTO.has(c.id) ? `${c.cuenta} · la usa el copiloto de Blueprint` : `${c.cuenta} · desde su propio chat`}</span>
                  </div>
                  <span className={`ia-app__estado ia-app__estado--${estado}`}>
                    {c.conectado ? (porReiniciar.includes(c.id) ? 'Conectada · reiníciala' : 'Conectada') : c.detectado ? 'En este equipo' : 'No instalada'}
                  </span>
                  {c.detectado && (
                    <button
                      className={c.conectado ? 'btn btn--secondary btn--sm' : 'btn btn--primary btn--sm'}
                      disabled={ocupado !== null}
                      onClick={() => accionar(c.id, !c.conectado)}
                    >
                      {ocupado === c.id ? 'Aplicando…' : c.conectado ? 'Desconectar' : 'Conectar'}
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        )}
        <p className="nota">También por terminal: <code>.venv/bin/python -m conector instalar todos</code></p>
      </section>

      <div className="ficha-grid">
        <section className="tarjeta vidrio" data-tour="pedidos-ia">
          <h2 className="tarjeta__t">Qué pedirle</h2>
          <p className="tenue">Escríbelo en el chat de tu IA, con tus palabras. Estos son ejemplos.</p>
          <ul className="ia-pedidos">
            {PEDIDOS.map((p) => (
              <li key={p}>
                <span>«{p}»</span>
                <button className="enlace" onClick={() => copiar(p)} aria-label={`Copiar: ${p}`}>
                  {copiado === p ? 'Copiado' : 'Copiar'}
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Lo que se queda contigo</h2>
          <ul className="ia-garantias">
            {GARANTIAS.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
          </ul>
        </section>
      </div>
    </>
  )
}
