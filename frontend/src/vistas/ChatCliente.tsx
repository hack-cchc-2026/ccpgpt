import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, EVENTO_IA, type CliIA } from '../api.ts'
import { nombrePropio } from '../formato.ts'
import { avisarChats } from '../ui/chats.ts'
import { errorLegible } from '../ui/errorChat.ts'
import { etiquetaHerramienta } from '../ui/herramientas.ts'
import type { ClienteAnalizado } from '../ui/seguimiento.ts'
import { extraerTextoYOpciones, MarkdownChat } from './MarkdownChat.tsx'

interface Mensaje { id: string; rol: 'usuario' | 'asistente'; texto: string; error?: string | null; paso?: string | null }

const PREGUNTAS = [
  '¿Por qué deja licitaciones desiertas y qué tipo de obras son?',
  '¿Cuáles fueron sus mayores atrasos en resolver?',
  '¿Qué me conviene cuidar si oferto a este cliente?',
]

/** Chat del expediente sobre el organismo comprador. La IA parte con el documento del análisis ya leído. */
export function ChatCliente({ codigo, organismo, cliente }: { codigo: string; organismo: string; cliente: ClienteAnalizado }) {
  const clave = `ccpgpt:chat-cliente:${cliente.ids.join(',')}`
  const [ia, setIa] = useState<CliIA | null | undefined>(undefined)
  const [mensajes, setMensajes] = useState<Mensaje[]>([])
  const [entrada, setEntrada] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const sesionRef = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const hiloRef = useRef<HTMLDivElement | null>(null)

  // La misma regla del copiloto: una IA con sesión y conectada en «Conecta tu IA», de preferencia Claude.
  useEffect(() => {
    let activo = true
    const leer = () => {
      api.clisIA()
        .then((l) => {
          const listas = l.filter((c) => c.sesion && c.conectada)
          if (activo) setIa(listas.find((c) => c.id === 'claude-code') ?? listas[0] ?? null)
        })
        .catch(() => { if (activo) setIa(null) })
    }
    leer()
    window.addEventListener(EVENTO_IA, leer)
    return () => { activo = false; window.removeEventListener(EVENTO_IA, leer) }
  }, [])

  useEffect(() => {
    let activo = true
    // la conversación sobre este cliente se retoma desde cualquiera de sus proyectos
    let id: string | null = null
    try { id = localStorage.getItem(clave) } catch { /* sin almacenamiento */ }
    if (id) {
      const guardada = id
      api.conversacion(guardada).then((c) => {
        if (!activo || sesionRef.current) return
        sesionRef.current = guardada
        setMensajes((c.mensajes ?? []).map((m) => ({ id: `m-${m.orden}`, rol: m.rol, texto: m.texto, error: m.error })))
      }).catch(() => { try { localStorage.removeItem(clave) } catch { /* sin almacenamiento */ } })
    }
    return () => { activo = false }
  }, [clave])

  // baja solo el hilo, sin mover la página
  useEffect(() => {
    const h = hiloRef.current
    if (h) h.scrollTop = h.scrollHeight
  }, [mensajes])

  const enviar = useCallback(async (pregunta: string) => {
    const texto = pregunta.trim()
    if (!texto || ocupado || !ia) return
    const id = `a-${Date.now()}`
    const cambiar = (fn: (m: Mensaje) => Mensaje) => setMensajes((l) => l.map((m) => (m.id === id ? fn(m) : m)))
    setEntrada('')
    setOcupado(true)
    setMensajes((l) => [...l, { id: `u-${id}`, rol: 'usuario', texto }, { id, rol: 'asistente', texto: '', paso: 'Leyendo el análisis…' }])
    const ac = new AbortController()
    abortRef.current = ac
    try {
      if (!sesionRef.current) {
        sesionRef.current = (await api.crearSesionChat(ia.id)).id
        try { localStorage.setItem(clave, sesionRef.current) } catch { /* sin almacenamiento */ }
      }
      await api.enviarMensajeChat(sesionRef.current, texto, (ev) => {
        if (ev.tipo === 'texto') cambiar((m) => ({ ...m, texto: m.texto + ev.datos.delta, paso: null }))
        else if (ev.tipo === 'herramienta_inicio') cambiar((m) => ({ ...m, paso: `${etiquetaHerramienta(ev.datos.nombre)}…` }))
        else if (ev.tipo === 'fin') cambiar((m) => ({ ...m, texto: ev.datos.textoFinal || m.texto, error: ev.datos.ok ? null : ev.datos.error }))
        else if (ev.tipo === 'error') cambiar((m) => ({ ...m, error: ev.datos.mensaje }))
      }, ac.signal, { codigo, organismo })
    } catch (e) {
      if ((e as Error).name !== 'AbortError') cambiar((m) => ({ ...m, error: (e as Error).message }))
      else cambiar((m) => ({ ...m, texto: m.texto || 'Respuesta detenida.' }))
    } finally {
      cambiar((m) => ({ ...m, paso: null }))
      abortRef.current = null
      setOcupado(false)
      avisarChats()
    }
  }, [ocupado, ia, clave, codigo, organismo])

  const detener = () => {
    abortRef.current?.abort()
    if (sesionRef.current) api.detenerTurnoChat(sesionRef.current).catch(() => undefined)
  }
  const nueva = () => {
    sesionRef.current = null
    try { localStorage.removeItem(clave) } catch { /* sin almacenamiento */ }
    setMensajes([])
  }

  const ultimo = mensajes.at(-1)
  const opciones = !ocupado && ultimo?.rol === 'asistente' ? extraerTextoYOpciones(ultimo.texto).opciones.slice(0, 3) : []
  const sugeridas = mensajes.length === 0 ? PREGUNTAS.map((t) => ({ label: t, prompt: t })) : opciones

  return (
    <section className="vidrio cli-chat" aria-label="Chat sobre el cliente">
      <header className="chat-cab">
        <div>
          <h2 className="tarjeta__t">Pregunta sobre {nombrePropio(cliente.nombre)}</h2>
          <p className="nota">La IA responde con este análisis y el detalle guardado de cada licitación.</p>
        </div>
        {mensajes.length > 0 && !ocupado && (
          <button type="button" className="btn btn--secondary btn--sm" onClick={nueva}>Nueva charla</button>
        )}
      </header>
      {mensajes.length > 0 && (
        <div className="cli-chat__hilo" ref={hiloRef}>
          <div className="chat-mensajes">
            {mensajes.map((m) => m.rol === 'usuario' ? (
              <div key={m.id} className="msg msg--usuario"><div className="burbuja burbuja--usuario">{m.texto}</div></div>
            ) : (
              <article key={m.id} className="msg msg--asistente">
                {m.texto && <MarkdownChat texto={extraerTextoYOpciones(m.texto).textoVisible} escribiendo={ocupado && m === ultimo} />}
                {m.paso && <div className="chat-pensando"><span className="punto punto--trabajando" /><span>{m.paso}</span></div>}
                {m.error && <p className="aviso aviso--caja" title={m.error}>{errorLegible(m.error)}</p>}
              </article>
            ))}
          </div>
        </div>
      )}
      {ia && sugeridas.length > 0 && (
        <div className="chat-opciones__lista cli-chat__op">
          {sugeridas.map((o) => (
            <button key={o.label} type="button" className="btn-chip" disabled={ocupado} onClick={() => enviar(o.prompt)}>{o.label}</button>
          ))}
        </div>
      )}
      {ia === null ? (
        <p className="nota cli-chat__op">Para preguntar, primero <Link to="/conectar">conecta la IA de tu empresa</Link>.</p>
      ) : (
        <form className="chat-composer" onSubmit={(e: FormEvent) => { e.preventDefault(); void enviar(entrada) }}>
          <textarea
            className="campo chat-composer__input" rows={2} value={entrada} disabled={ocupado || !ia}
            onChange={(e) => setEntrada(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void enviar(entrada) }
            }}
            placeholder="Ej.: ¿cuántas obras de pavimentación adjudicó en 2025?" aria-label="Pregunta sobre el cliente"
          />
          <div className="chat-composer__pie">
            <span className="nota">Enter para enviar</span>
            {ocupado
              ? <button type="button" className="btn btn--secondary btn--sm" onClick={detener}>Detener</button>
              : <button type="submit" className="btn btn--primary btn--sm" disabled={!entrada.trim() || !ia}>Enviar</button>}
          </div>
        </form>
      )}
    </section>
  )
}
