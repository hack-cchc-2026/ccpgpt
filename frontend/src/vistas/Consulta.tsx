import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api, EVENTO_IA, type CliIA, type ConversacionGuardada, type HerramientaChat, type OpcionRecomendada, type PreparacionRevision, type TrabajoRevision } from '../api.ts'
import { fechaCorta } from '../formato.ts'
import { escribirMemoria, unaVez, useMemoria } from '../ui/memoria.ts'
import { alAbrirChat, avisarChatActual, avisarChats, useChatsRecientes } from '../ui/chats.ts'
import { extraerTextoYOpciones, MarkdownChat } from './MarkdownChat.tsx'
import { derivarEstadoPanel, PanelHallazgos } from './PanelHallazgos.tsx'
import { TrazoPensando } from '../ui/trazo.tsx'
import { detalleHerramienta, etiquetaHerramienta, resultadoHerramienta } from '../ui/herramientas.ts'

interface MensajeUsuario {
  id: string
  rol: 'usuario'
  texto: string
  ts: number
}

interface MensajeAsistente {
  id: string
  rol: 'asistente'
  textoCrudo: string
  herramientas: HerramientaChat[]
  estado: 'pensando' | 'respondiendo' | 'listo' | 'error'
  error?: string | null
  duracionMs?: number
  modelo?: string | null
  ts: number
}

type MensajeChat = MensajeUsuario | MensajeAsistente

/** Conversación abierta en esta pestaña: al volver al menú, o tras recargar, se retoma desde la memoria del agente. */
const CHAT_ACTUAL = 'ccpgpt:chat-actual'

function desdeMemoria(c: ConversacionGuardada): MensajeChat[] {
  return (c.mensajes ?? []).map((m) => m.rol === 'usuario'
    ? { id: `u-${m.orden}`, rol: 'usuario', texto: m.texto, ts: Date.parse(m.creado_en) || 0 }
    : {
        id: `a-${m.orden}`, rol: 'asistente', textoCrudo: m.texto, herramientas: m.herramientas ?? [],
        estado: m.estado === 'error' ? 'error' : 'listo', error: m.error, duracionMs: m.duracion_ms ?? undefined,
        ts: Date.parse(m.creado_en) || 0,
      })
}

const CODIGO_MP = /\b\d{1,7}-\d{1,4}-[A-Z]{1,2}\d{2}\b/gi

const EJEMPLOS = [
  {
    etiqueta: 'Buscar por obra y comuna',
    texto: 'Busca el proyecto Yungay Chillán y dime el valor de la licitación y cuánto pagan',
  },
  {
    etiqueta: 'Explorar abiertas hoy',
    texto: 'Busca licitaciones abiertas de pavimentación en la región del Biobío',
  },
  {
    etiqueta: 'Evaluar código puntual',
    texto: 'Revisa los casos locales descargados y dime cuál conviene evaluar primero',
  },
  {
    etiqueta: 'Historia + riesgo',
    texto: 'Quiero la historia completa en el BIP y Mercado Público de la pavimentación en El Tabo',
  },
]

/** El motivo del error cuando se entiende (IA desconectada, límite de uso); si es técnico, un aviso general. */
function errorLegible(error: string): string {
  if (/no longer supported for Gemini Code Assist/i.test(error)) {
    return 'Google ya no permite usar Gemini CLI con cuentas personales. Hace falta una cuenta de Google Cloud o Workspace de la empresa con un proyecto de Google Cloud. Empieza una charla nueva con otra IA.'
  }
  if (/hit your .*limit|usage limit|rate limit|l[ií]mite de uso/i.test(error)) {
    return 'Se acabó el límite de uso de esta IA por ahora. Prueba más tarde, o conecta otra en «Conecta tu IA» y empieza una charla nueva.'
  }
  if (/c[oó]digo|code \d|traceback|sigterm|\bnull\b|error:/i.test(error) || error.length > 240) {
    return 'Blueprint se detuvo antes de terminar. Puedes volver a intentarlo.'
  }
  return error
}

export function Consulta() {
  const [clis, setClis] = useState<CliIA[] | null>(null)
  const [errorClis, setErrorClis] = useState<string | null>(null)
  const recargarClis = useCallback(() => {
    api
      .clisIA()
      .then((c) => {
        setClis(c)
        setErrorClis(null)
      })
      .catch((e) => setErrorClis(String((e as Error).message ?? e)))
  }, [])
  useEffect(() => {
    recargarClis()
    window.addEventListener(EVENTO_IA, recargarClis)
    return () => window.removeEventListener(EVENTO_IA, recargarClis)
  }, [recargarClis])

  const sinSesion = (clis ?? []).filter((c) => c.instalado && !c.sesion)
  const listas = (clis ?? []).filter((c) => c.sesion && c.conectada)
  // con sesión iniciada pero desconectadas a propósito en «Conecta tu IA»
  const desconectadas = (clis ?? []).filter((c) => c.sesion && !c.conectada)
  const ia = listas.find((c) => c.id === 'claude-code') ?? listas[0]

  const [sesionId, setSesionId] = useState<string | null>(null)
  const [mensajes, setMensajes] = useState<MensajeChat[]>([])
  const [entrada, setEntrada] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [panelAbierto, setPanelAbierto] = useState(false)

  // Otra vista (Postulación) puede abrir el copiloto con una pregunta lista. El copiloto queda montado
  // entre menús, así que se lee en cada navegación (location.key), no solo al montar.
  const ubicacion = useLocation()
  const promptAtendidoRef = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const sesionRef = useRef<string | null>(null)
  const panelCerradoManualRef = useRef(false)
  const finChatRef = useRef<HTMLDivElement | null>(null)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  useEffect(() => {
    sesionRef.current = sesionId
    if (sesionId) sessionStorage.setItem(CHAT_ACTUAL, sesionId)
    avisarChatActual(sesionId)
  }, [sesionId])

  // Memoria del agente: la conversación no se borra al cambiar de menú. Si un turno seguía corriendo, el
  // servidor lo termina y lo guarda; al volver se lee de la memoria (y se sigue mirando hasta que llegue).
  const [retomando, setRetomando] = useState(false)
  const anteriores = useChatsRecientes(6)
  const cargarConversacion = useCallback(async (id: string) => {
    const c = await api.conversacion(id)
    const ms = desdeMemoria(c)
    sesionRef.current = id
    setSesionId(id)
    setMensajes(ms)
    setPanelAbierto(ms.some((m) => m.rol === 'asistente' && m.herramientas.length > 0))
    return ms
  }, [])
  useEffect(() => {
    const id = sessionStorage.getItem(CHAT_ACTUAL)
    if (id) {
      cargarConversacion(id)
        .then((ms) => { if (ms.at(-1)?.rol === 'usuario') setRetomando(true) })
        .catch(() => sessionStorage.removeItem(CHAT_ACTUAL))
    }
  }, [cargarConversacion])
  useEffect(() => {
    if (!retomando || !sesionId) return
    const t = setInterval(() => {
      api.conversacion(sesionId).then((c) => {
        const ms = desdeMemoria(c)
        if (ms.at(-1)?.rol === 'asistente') { setMensajes(ms); setRetomando(false) }
      }).catch(() => setRetomando(false))
    }, 3000)
    return () => clearInterval(t)
  }, [retomando, sesionId])

  // Todas las herramientas ejecutadas a lo largo de la conversación alimentan el panel derecho.
  const todasHerramientas = useMemo(
    () => mensajes.flatMap((m) => (m.rol === 'asistente' ? m.herramientas : [])),
    [mensajes],
  )

  const estadoPanel = useMemo(() => derivarEstadoPanel(todasHerramientas), [todasHerramientas])

  // Auto-scroll suave al final del hilo cuando llegan nuevos mensajes o tokens.
  useEffect(() => {
    finChatRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [mensajes])

  // Opciones recomendadas del último turno (o generadas desde candidatos si el modelo no emitió bloque).
  const opcionesUltimoTurno = useMemo<OpcionRecomendada[]>(() => {
    const ultimoAsistente = [...mensajes].reverse().find((m): m is MensajeAsistente => m.rol === 'asistente')
    if (!ultimoAsistente || ultimoAsistente.estado === 'pensando' || ultimoAsistente.estado === 'respondiendo') {
      return []
    }
    const { opciones } = extraerTextoYOpciones(ultimoAsistente.textoCrudo)
    if (opciones.length > 0) return opciones
    return estadoPanel.candidatos.slice(0, 3).map((c) => ({
      label: `Seleccionar ${c.codigo}`,
      prompt: c.promptSeleccion,
      tipo: 'seleccionar' as const,
    }))
  }, [mensajes, estadoPanel.candidatos])

  const asegurarSesion = useCallback(async (): Promise<string> => {
    if (sesionRef.current) return sesionRef.current
    const s = await api.crearSesionChat(ia?.id ?? 'claude-code')
    sesionRef.current = s.id
    setSesionId(s.id)
    return s.id
  }, [ia?.id])

  const enviarPrompt = useCallback(
    async (textoOriginal: string) => {
      const texto = textoOriginal.trim()
      if (!texto || ocupado || retomando || !ia) return

      const idUser = `u-${Date.now()}`
      const idAsst = `a-${Date.now() + 1}`

      setEntrada('')
      setOcupado(true)
      setMensajes((prev) => [
        ...prev,
        { id: idUser, rol: 'usuario', texto, ts: Date.now() },
        { id: idAsst, rol: 'asistente', textoCrudo: '', herramientas: [], estado: 'pensando', ts: Date.now() },
      ])

      const actualizarAsistente = (fn: (m: MensajeAsistente) => MensajeAsistente) => {
        setMensajes((prev) => prev.map((m) => (m.id === idAsst && m.rol === 'asistente' ? fn(m) : m)))
      }

      const ac = new AbortController()
      abortRef.current = ac

      try {
        const sid = await asegurarSesion()
        await api.enviarMensajeChat(
          sid,
          texto,
          (ev) => {
            if (ev.tipo === 'inicio') {
              actualizarAsistente((m) => ({ ...m, modelo: ev.datos.model ?? m.modelo }))
              avisarChats() // la charla nueva ya está en la memoria: aparece en la barra lateral
            } else if (ev.tipo === 'herramienta_inicio') {
              if (!panelCerradoManualRef.current) setPanelAbierto(true)
              actualizarAsistente((m) => {
                if (m.herramientas.some((h) => h.id === ev.datos.id)) return m
                return {
                  ...m,
                  herramientas: [
                    ...m.herramientas,
                    {
                      id: ev.datos.id,
                      nombre: ev.datos.nombre,
                      etiqueta: ev.datos.etiqueta,
                      input: ev.datos.input,
                      estado: 'corriendo',
                    },
                  ],
                }
              })
            } else if (ev.tipo === 'herramienta_args') {
              if (!panelCerradoManualRef.current) setPanelAbierto(true)
              actualizarAsistente((m) => {
                const existe = m.herramientas.some((h) => h.id === ev.datos.id)
                if (!existe) {
                  return {
                    ...m,
                    herramientas: [
                      ...m.herramientas,
                      {
                        id: ev.datos.id,
                        nombre: ev.datos.nombre,
                        etiqueta: ev.datos.etiqueta,
                        input: ev.datos.input,
                        estado: 'corriendo',
                      },
                    ],
                  }
                }
                return {
                  ...m,
                  herramientas: m.herramientas.map((h) =>
                    h.id === ev.datos.id ? { ...h, input: ev.datos.input } : h,
                  ),
                }
              })
            } else if (ev.tipo === 'herramienta_fin') {
              actualizarAsistente((m) => {
                const existe = m.herramientas.some((h) => h.id === ev.datos.id)
                const nuevo: HerramientaChat = {
                  id: ev.datos.id,
                  nombre: ev.datos.nombre,
                  etiqueta: ev.datos.etiqueta,
                  input: ev.datos.input,
                  estado: ev.datos.ok ? 'ok' : 'error',
                  duracionMs: ev.datos.duracionMs,
                  resumen: ev.datos.resumen,
                  datos: ev.datos.datos,
                  errorTexto: ev.datos.errorTexto,
                }
                return {
                  ...m,
                  herramientas: existe
                    ? m.herramientas.map((h) => (h.id === ev.datos.id ? nuevo : h))
                    : [...m.herramientas, nuevo],
                }
              })
            } else if (ev.tipo === 'texto') {
              actualizarAsistente((m) => ({
                ...m,
                estado: 'respondiendo',
                textoCrudo: m.textoCrudo + ev.datos.delta,
              }))
            } else if (ev.tipo === 'fin') {
              actualizarAsistente((m) => ({
                ...m,
                estado: ev.datos.ok ? 'listo' : 'error',
                textoCrudo: ev.datos.textoFinal || m.textoCrudo,
                duracionMs: ev.datos.duracionMs,
                error: ev.datos.error,
              }))
            } else if (ev.tipo === 'error') {
              actualizarAsistente((m) => ({
                ...m,
                estado: 'error',
                error: ev.datos.mensaje,
              }))
            }
          },
          ac.signal,
        )
        // Si el stream cerró sin emitir `fin` explícito, cerrar el estado de carga.
        actualizarAsistente((m) =>
          m.estado === 'pensando' || m.estado === 'respondiendo' ? { ...m, estado: 'listo' } : m,
        )
      } catch (err) {
        if ((err as Error).name === 'AbortError') {
          actualizarAsistente((m) => ({
            ...m,
            estado: 'listo',
            textoCrudo: m.textoCrudo || '_Respuesta detenida por el usuario._',
          }))
        } else {
          actualizarAsistente((m) => ({
            ...m,
            estado: 'error',
            error: (err as Error).message || 'No se pudo completar el turno.',
          }))
        }
      } finally {
        abortRef.current = null
        setOcupado(false)
        avisarChats()
        setTimeout(() => textareaRef.current?.focus(), 40)
      }
    },
    [ocupado, retomando, ia, asegurarSesion],
  )


  const detener = useCallback(() => {
    abortRef.current?.abort()
    if (sesionRef.current) {
      api.detenerTurnoChat(sesionRef.current).catch(() => undefined)
    }
  }, [])

  const nuevaConversacion = useCallback(() => {
    abortRef.current?.abort()
    if (sesionRef.current) {
      // Libera el proceso; la conversación queda guardada y se puede retomar desde la portada del chat.
      api.eliminarSesionChat(sesionRef.current).catch(() => undefined)
      sesionRef.current = null
    }
    sessionStorage.removeItem(CHAT_ACTUAL)
    avisarChats()
    setRetomando(false)
    setSesionId(null)
    setMensajes([])
    setEntrada('')
    setOcupado(false)
    setPanelAbierto(false)
    panelCerradoManualRef.current = false
    setTimeout(() => textareaRef.current?.focus(), 40)
  }, [])

  // La barra lateral abre una conversación guardada o empieza una nueva. Si había un turno en curso se
  // detiene: lo que alcanzó a responder queda guardado en su conversación.
  useEffect(() => alAbrirChat((id) => {
    if (id === null) return nuevaConversacion()
    if (id === sesionRef.current) return
    abortRef.current?.abort()
    if (sesionRef.current) api.eliminarSesionChat(sesionRef.current).catch(() => undefined)
    setRetomando(false)
    setEntrada('')
    panelCerradoManualRef.current = false
    cargarConversacion(id)
      .then((ms) => { if (ms.at(-1)?.rol === 'usuario') setRetomando(true) })
      .catch(() => undefined)
  }), [nuevaConversacion, cargarConversacion])

  // Si llegamos desde Postulación u otra vista con un prompt inicial, lo lanzamos en una charla nueva
  // (la que estaba abierta queda guardada en la barra lateral).
  useEffect(() => {
    const p = (ubicacion.state as { promptInicial?: unknown } | null)?.promptInicial
    if (ubicacion.pathname !== '/consulta' || typeof p !== 'string' || !p.trim()) return
    if (promptAtendidoRef.current === ubicacion.key || !ia || ocupado || retomando) return
    promptAtendidoRef.current = ubicacion.key
    if (mensajes.length > 0) nuevaConversacion()
    enviarPrompt(p)
  }, [ubicacion, ia, ocupado, retomando, mensajes.length, nuevaConversacion, enviarPrompt])

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    enviarPrompt(entrada)
  }

  // Estados previos a tener IA conectada
  if (!clis && !errorClis) {
    return (
      <section className="tarjeta vidrio">
        <p className="tenue">Buscando tu app de IA…</p>
      </section>
    )
  }

  // Tiene sesión, pero la desconectaron en «Conecta tu IA»: el copiloto respeta esa decisión.
  if (!ia && desconectadas.length) {
    return (
      <section className="tarjeta vidrio sin-ia" data-tour="consulta">
        <h2 className="tarjeta__t">El copiloto no tiene una IA conectada</h2>
        <p className="texto">
          El copiloto corre con Claude Code, Codex (ChatGPT) o Gemini CLI, y ninguno está conectado en «Conecta tu IA». Conecta uno ahí para seguir conversando.
        </p>
        <p className="tenue">
          Al conectar eliges con qué cuenta entra cada una.
        </p>
        <p><Link to="/conectar" className="btn btn--primary btn--sm">Ir a Conecta tu IA</Link></p>
      </section>
    )
  }

  if (!ia) {
    return (
      <section className="tarjeta vidrio sin-ia" data-tour="consulta">
        <h2 className="tarjeta__t">Primero inicia sesión con la IA de tu empresa</h2>
        <p className="texto">
          El copiloto corre con la cuenta de Claude de tu empresa (sin claves de API) conectada en vivo a las herramientas
          deterministas de Mercado Público, BIP, SEIA, INE IPMIC y Monte Carlo.
        </p>
        <div className="ia-logins">
          {sinSesion.map((c) => (
            <LoginIA key={c.id} cli={c} onListo={recargarClis} />
          ))}
        </div>
        {(clis ?? [])
          .filter((c) => !c.instalado)
          .map((c) => (
            <p key={c.id} className="nota">
              {c.nombre} no está instalada en este equipo.
            </p>
          ))}
        {errorClis && <p className="nota">No pude revisar qué apps tienes.</p>}
      </section>
    )
  }

  // Licitación de la que se está hablando: la última que usó una herramienta o que se nombró en el chat.
  const codigoActivo = (() => {
    for (const h of [...todasHerramientas].reverse()) {
      const v = h.input?.codigo ?? h.input?.caso_id ?? h.input?.codigo_mp
      if (typeof v === 'string' && v.match(CODIGO_MP)) return v.toUpperCase()
    }
    for (const m of [...mensajes].reverse()) {
      const c = (m.rol === 'usuario' ? m.texto : '').match(CODIGO_MP)
      if (c) return c[0].toUpperCase()
    }
    return null
  })()

  const vacio = mensajes.length === 0
  const placeholder =
    estadoPanel.candidatos.length > 0
      ? 'Ej.: "selecciona el primero por favor", "abre la licitación 2", "calcula el riesgo con mi costo al 85%"…'
      : 'Pregunta por una obra, código BIP, licitación de Mercado Público o región…'

  return (
    <div className={`workbench${panelAbierto ? ' workbench--dividido' : ''}`} data-tour="consulta">
      {/* COLUMNA IZQUIERDA: CHATBOT AGÉNTICO MULTI-TURNO */}
      <section className="chat-pane vidrio" aria-label="Chat con el copiloto de licitaciones">
        <header className="chat-cab">
          <div className="chat-cab__der">
            {mensajes.length > 0 && (
              <button type="button" className="btn btn--secondary btn--sm" onClick={nuevaConversacion}>
                Nueva charla
              </button>
            )}
            <button
              type="button"
              className={`btn btn--secondary btn--sm chat-toggle-panel${panelAbierto ? ' activo' : ''}`}
              onClick={() => {
                setPanelAbierto((v) => {
                  const next = !v
                  panelCerradoManualRef.current = !next
                  return next
                })
              }}
              aria-pressed={panelAbierto}
            >
              {panelAbierto ? 'Ocultar panel' : 'Hallazgos'}
              {(estadoPanel.encontrado.length > 0 || estadoPanel.noEncontrado.length > 0) && (
                <span className="chat-badge mono">
                  {estadoPanel.encontrado.length + estadoPanel.noEncontrado.length}
                </span>
              )}
            </button>
          </div>
        </header>

        <div className={`chat-hilo${vacio ? ' chat-hilo--vacio' : ''}`}>
          {vacio ? (
            <div className="chat-bienvenida">
              <span className="chat-bienvenida__eyebrow mono">HARNESS MULTI-TURNO · 20 HERRAMIENTAS</span>
              <h2>Investiga obras, selecciona candidatos y evalúa riesgo en una misma conversación</h2>
              <p className="texto">
                El agente busca en vivo en Mercado Público, BIP y SEIA. A medida que encuentra datos o detecta vacíos, se
                abre la ventana de hallazgos a la derecha para que elijas con un clic o le digas «selecciona ese por favor».
              </p>
              {anteriores.length > 0 && (
                <div className="chat-anteriores">
                  <span className="chat-opciones__t">Conversaciones guardadas</span>
                  {anteriores.map((c) => (
                    <button key={c.sesion_id} type="button" className="chat-anterior" onClick={() => cargarConversacion(c.sesion_id).catch(() => undefined)}>
                      <span>{c.titulo ?? 'Conversación'}</span>
                      <span className="nota">{fechaCorta(c.actualizada_en, true)} · {c.n_mensajes} mensajes{c.codigos?.length ? ` · ${c.codigos.slice(0, 2).join(', ')}` : ''}</span>
                    </button>
                  ))}
                </div>
              )}
              <div className="chat-ejemplos">
                {EJEMPLOS.map((ej) => (
                  <button
                    key={ej.texto}
                    type="button"
                    className="ejemplo"
                    onClick={() => enviarPrompt(ej.texto)}
                  >
                    <span className="tenue">{ej.etiqueta}</span>
                    <span>{ej.texto}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="chat-mensajes">
              {mensajes.map((m, idx) => {
                if (m.rol === 'usuario') {
                  return (
                    <div key={m.id} className="msg msg--usuario">
                      <div className="burbuja burbuja--usuario">{m.texto}</div>
                    </div>
                  )
                }

                const esUltimo = idx === mensajes.length - 1
                const { textoVisible } = extraerTextoYOpciones(m.textoCrudo)
                const corriendo = m.estado === 'pensando' || m.estado === 'respondiendo'

                return (
                  <article key={m.id} className="msg msg--asistente">
                    {corriendo ? (
                      <div className="msg__pensando"><TrazoPensando /></div>
                    ) : m.duracionMs != null && (
                      <div className="msg__cab"><span className="mono msg__meta">{(m.duracionMs / 1000).toFixed(1)}s</span></div>
                    )}

                    {m.herramientas.length > 0 && (
                      <BloqueHerramientas
                        herramientas={m.herramientas}
                        corriendo={corriendo}
                        onAbrirPanel={() => {
                          panelCerradoManualRef.current = false
                          setPanelAbierto(true)
                        }}
                      />
                    )}

                    {m.estado === 'pensando' && !textoVisible && m.herramientas.length === 0 && (
                      <div className="chat-pensando">
                        <span>Entendiendo tu pregunta…</span>
                      </div>
                    )}

                    {textoVisible && (
                      <MarkdownChat texto={textoVisible} escribiendo={m.estado === 'respondiendo'} />
                    )}

                    {m.error && <p className="aviso aviso--caja" title={m.error}>{errorLegible(m.error)}</p>}

                    {esUltimo && !corriendo && opcionesUltimoTurno.length > 0 && (
                      <div className="chat-opciones" aria-label="Opciones recomendadas">
                        <span className="chat-opciones__t">Opciones recomendadas</span>
                        <div className="chat-opciones__lista">
                          {opcionesUltimoTurno.map((op, i) => (
                            <button
                              key={`${op.label}-${i}`}
                              type="button"
                              className={`btn-chip btn-chip--${op.tipo ?? 'explorar'}`}
                              disabled={ocupado}
                              onClick={() => enviarPrompt(op.prompt)}
                            >
                              <span>{op.label}</span>
                              <span aria-hidden>→</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </article>
                )
              })}
              {retomando && (
                <div className="chat-pensando">
                  <span className="punto punto--trabajando" />
                  <span>El copiloto sigue respondiendo esta pregunta; aparecerá aquí cuando termine…</span>
                </div>
              )}
              <div ref={finChatRef} />
            </div>
          )}
        </div>

        {codigoActivo && (
          <BasesChat key={codigoActivo} codigo={codigoActivo} ocupado={ocupado || retomando} onRevisar={enviarPrompt} />
        )}
        <form className="chat-composer" onSubmit={onSubmit}>
          <textarea
            ref={textareaRef}
            className="campo chat-composer__input"
            rows={2}
            value={entrada}
            onChange={(e) => setEntrada(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                if (!ocupado && entrada.trim()) enviarPrompt(entrada)
              }
            }}
            placeholder={placeholder}
            aria-label="Escribe un mensaje al copiloto"
            disabled={ocupado || retomando}
            autoFocus
          />
          <div className="chat-composer__pie">
            <span className="nota">
              Enter para enviar · Shift+Enter para salto de línea · La charla queda guardada en la memoria del agente
            </span>
            {ocupado ? (
              <button type="button" className="btn btn--secondary btn--sm" onClick={detener}>
                Detener
              </button>
            ) : (
              <button type="submit" className="btn btn--primary btn--sm" disabled={!entrada.trim()}>
                Enviar
              </button>
            )}
          </div>
        </form>
      </section>

      {/* COLUMNA DERECHA: VENTANA DE HALLAZGOS (QUÉ ENCONTRÓ / QUÉ NO ENCONTRÓ / CANDIDATOS / ANÁLISIS) */}
      {panelAbierto && (
        <PanelHallazgos
          herramientas={todasHerramientas}
          opcionesActivas={opcionesUltimoTurno}
          ocupado={ocupado}
          onEnviarPrompt={enviarPrompt}
          onCerrar={() => {
            setPanelAbierto(false)
            panelCerradoManualRef.current = true
          }}
        />
      )}
    </div>
  )
}

/**
 * Bases de la licitación de la que se habla: Mercado Público pide un CAPTCHA para bajarlas, así que la persona
 * lo resuelve en su navegador y el panel importa los archivos; después el copiloto las revisa en el chat.
 */
function BasesChat({ codigo, ocupado, onRevisar }: { codigo: string; ocupado: boolean; onRevisar: (prompt: string) => void }) {
  const [prep, setPrep] = useMemoria<PreparacionRevision | null>(`revision:${codigo}:prep`, null)
  const [error, setError] = useState<string | null>(null)
  const [anexos, setAnexos] = useMemoria<TrabajoRevision | null>(`revision:${codigo}:anexos`, null)
  const [carpeta, setCarpeta] = useState<string | null>(null)
  useEffect(() => { api.carpeta().then((c) => setCarpeta(c.carpeta)).catch(() => setCarpeta(null)) }, [prep])
  const destino = carpeta ? `${carpeta}/${codigo}` : null
  const preparar = useCallback((otraVez = false) => {
    if (otraVez) escribirMemoria(`revision:${codigo}:prep`, null)
    unaVez(`revision:${codigo}:prep:${otraVez ? Date.now() : 0}`, () => api.prepararRevision(codigo))
      .then((p) => { setPrep(p); setError(null) }).catch((e: Error) => setError(e.message))
  }, [codigo, setPrep])
  useEffect(() => { if (!prep) preparar() }, [prep, preparar])
  // Lo guardado puede estar viejo (bases importadas fuera del panel): se vuelve a mirar al abrir la tarjeta.
  useEffect(() => {
    api.prepararRevision(codigo).then((p) => { setPrep(p); setError(null) }).catch(() => {})
  }, [codigo, setPrep])

  const trayendo = anexos?.estado === 'corriendo'
  useEffect(() => {
    if (!trayendo) return
    const t = setInterval(() => {
      api.estadoAnexos(codigo).then((a) => { setAnexos(a); if (a.estado !== 'corriendo') preparar(true) })
        .catch(() => setAnexos((a) => a && { ...a, estado: 'error', lineas: [...a.lineas, 'Se perdió la descarga (el panel se reinició). Vuelve a pulsar «Traer las bases».'] }))
    }, 2000)
    return () => clearInterval(t)
  }, [trayendo, codigo, preparar, setAnexos])

  const docs = prep?.documentos ?? []
  const traer = () => api.traerAnexos(codigo).then(setAnexos).catch((e: Error) => setError(e.message))
  const revisar = () => onRevisar(
    `Ya están las bases de ${codigo}. Ábrela con caso_abrir y revisa las bases con docs_buscar y docs_leer_pagina: garantías, multas y topes, plazo, ` +
    'experiencia y requisitos exigidos, visita a terreno, causales de inadmisibilidad, forma de pago, reajuste y discrepancias con la ficha. ' +
    'Registra cada riesgo real con hallazgo_registrar, con su cita textual y página.')

  return (
    <div className="chat-bases" aria-live="polite">
      <span className="mono chat-bases__codigo">{codigo}</span>
      {error && !prep ? <span className="nota">No pude revisar las bases: {error}</span>
        : !prep ? <span className="nota">Revisando si ya están las bases…</span>
        : trayendo ? (
          <span className="nota">
            Se abrió el listado de anexos en tu navegador: la extensión marca lo esencial; escribe el código de la imagen y pulsa «Descargar seleccionados».
            El panel toma los archivos de tu carpeta Descargas{destino ? <> y los guarda en <span className="mono">{destino}</span></> : null}.
          </span>
        ) : docs.length > 0 ? (
          <>
            <span className="nota">
              Bases cargadas: {docs.length} documento{docs.length === 1 ? '' : 's'} ({[...new Set(docs.map((d) => d.tipo ?? 'otro'))].join(', ').replaceAll('_', ' ')}).
              {destino ? <> Nuevas descargas: <span className="mono">{destino}</span>.</> : ' Pídele al copiloto que elija una carpeta para guardar los archivos.'}
            </span>
            <span className="chat-bases__acciones">
              <button type="button" className="btn btn--secondary btn--sm" disabled={ocupado} onClick={revisar}>Revisar las bases</button>
              <button type="button" className="enlace" onClick={traer}>Traer más</button>
            </span>
          </>
        ) : (
          <>
            <span className="nota">
              {anexos?.estado === 'error' ? `${anexos.lineas.at(-1) ?? 'No llegó ninguna descarga.'} ` : ''}
              Faltan las bases: Mercado Público pide un CAPTCHA, así que este paso lo haces tú.
            </span>
            <span className="chat-bases__acciones">
              <button type="button" className="btn btn--secondary btn--sm" onClick={traer}>Traer las bases</button>
            </span>
          </>
        )}
    </div>
  )
}

/** Acordeón compacto de llamadas a herramientas estilo Claude Code / Antigravity. */
function BloqueHerramientas({
  herramientas,
  corriendo,
  onAbrirPanel,
}: {
  herramientas: HerramientaChat[]
  corriendo: boolean
  onAbrirPanel: () => void
}) {
  const [abierto, setAbierto] = useState(false)
  const activas = herramientas.filter((h) => h.estado === 'corriendo')
  const errores = herramientas.filter((h) => h.estado === 'error').length
  const mostrarDetalles = abierto || activas.length > 0

  return (
    <div className="tool-trace">
      <div className="tool-trace__bar">
        <button
          type="button"
          className="tool-trace__toggle"
          onClick={() => setAbierto((v) => !v)}
          aria-expanded={mostrarDetalles}
        >
          <span className={`punto${activas.length || corriendo ? ' punto--trabajando' : errores ? ' punto--error' : ''}`} />
          <span>
            {activas.length > 0
              ? `${etiquetaHerramienta(activas[activas.length - 1].nombre)}…`
              : `${herramientas.length} paso${herramientas.length === 1 ? '' : 's'} completado${herramientas.length === 1 ? '' : 's'}`}
          </span>
          <span className="tool-trace__chev">{mostrarDetalles ? '▾' : '▸'}</span>
        </button>
        <button type="button" className="panel-link" onClick={onAbrirPanel}>
          Ver en hallazgos →
        </button>
      </div>

      {mostrarDetalles && (
        <ul className="tool-trace__lista">
          {herramientas.map((h) => (
            <li key={h.id} className={`tool-step tool-step--${h.estado}`}>
              <span className="tool-step__ico" aria-hidden>
                {h.estado === 'corriendo' ? '⟳' : h.estado === 'ok' ? '✓' : '!'}
              </span>
              <div className="tool-step__body">
                <div className="tool-step__top">
                  <b>{etiquetaHerramienta(h.nombre)}</b>
                  {h.duracionMs != null && <span className="mono tool-step__ms">{(h.duracionMs / 1000).toFixed(1)}s</span>}
                </div>
                {detalleHerramienta(h.input) && <span className="tool-step__args">{detalleHerramienta(h.input)}</span>}
                {resultadoHerramienta(h) && <span className="tool-step__res" title={h.estado === 'error' ? (h.errorTexto ?? h.resumen ?? undefined) : undefined}>{resultadoHerramienta(h)}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Inicia sesión en Claude o ChatGPT con la cuenta de la empresa, sin salir del panel. */
export function LoginIA({ cli, onListo, compacto }: { cli: CliIA; onListo: () => void; compacto?: boolean }) {
  const [fase, setFase] = useState<'inicio' | 'abriendo' | 'esperando' | 'error'>('inicio')
  const [url, setUrl] = useState<string | null>(null)
  const [codigo, setCodigo] = useState('')
  const [mensaje, setMensaje] = useState('')
  const pideCodigo = cli.id === 'claude-code'

  useEffect(() => {
    if (fase !== 'esperando') return
    const id = setInterval(() => {
      api
        .estadoLoginIA(cli.id)
        .then((e) => {
          if (e.estado === 'listo') {
            clearInterval(id)
            onListo()
          } else if (e.estado === 'error') {
            clearInterval(id)
            setFase('error')
            setMensaje(e.mensaje ?? 'No se pudo iniciar sesión.')
          }
        })
        .catch(() => {})
    }, 1500)
    return () => clearInterval(id)
  }, [fase, cli.id, onListo])

  async function empezar() {
    setFase('abriendo')
    setMensaje('')
    try {
      const e = await api.loginIA(cli.id)
      if (e.estado === 'listo') return onListo()
      if (e.estado === 'error') {
        setFase('error')
        setMensaje(e.mensaje ?? 'No se pudo iniciar sesión.')
        return
      }
      setUrl(e.url)
      setFase('esperando')
    } catch (err) {
      setFase('error')
      setMensaje((err as Error).message)
    }
  }

  async function enviarCodigo(e: FormEvent) {
    e.preventDefault()
    if (!codigo.trim()) return
    try {
      await api.codigoLoginIA(cli.id, codigo)
      setCodigo('')
      setMensaje('Verificando…')
    } catch (err) {
      setMensaje((err as Error).message)
    }
  }

  if (fase === 'inicio' || fase === 'abriendo') {
    return (
      <button
        type="button"
        className={compacto ? 'btn btn--secondary btn--sm' : 'btn btn--primary'}
        onClick={empezar}
        disabled={fase === 'abriendo'}
      >
        {fase === 'abriendo' ? 'Abriendo…' : `Iniciar sesión con ${cli.nombre}`}
      </button>
    )
  }

  return (
    <div className="login-ia">
      <strong>{cli.nombre}</strong>
      {fase === 'error' ? (
        <>
          <p className="nota">{mensaje}</p>
          <button type="button" className="btn btn--secondary btn--sm" onClick={empezar}>
            Reintentar
          </button>
        </>
      ) : (
        <>
          <p className="texto">
            Se abrió la página de {cli.nombre} en tu navegador. Entra con la cuenta de la empresa y autoriza el acceso.
            {url && (
              <>
                {' '}
                Si no se abrió,{' '}
                <a href={url} target="_blank" rel="noreferrer" className="enlace-texto">
                  ábrela aquí
                </a>
                .
              </>
            )}
          </p>
          {pideCodigo && (
            <form className="login-ia__codigo" onSubmit={enviarCodigo}>
              <input
                className="campo"
                value={codigo}
                onChange={(e) => setCodigo(e.target.value)}
                placeholder="Pega aquí el código que te muestra Claude"
                aria-label="Código de Claude"
              />
              <button className="btn btn--primary btn--sm" type="submit" disabled={!codigo.trim()}>
                Confirmar
              </button>
            </form>
          )}
          {mensaje && <p className="nota">{mensaje}</p>}
        </>
      )}
    </div>
  )
}
