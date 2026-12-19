/**
 * Recorrido guiado en vivo: recorre la interfaz real, no una grabación. Un foco ilumina cada
 * elemento (marcado con data-tour) y una tarjeta explica qué es. Cuando un paso vive en otra
 * pantalla, el recorrido navega solo y espera a que el elemento aparezca.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

export const CLAVE_RECORRIDO = 'recorrido-v1'

interface Paso { ruta: string; objetivo?: string; titulo: string; texto: string }

const CASO_EJEMPLO = '/caso/I02' // licitación de ejemplo ya revisada por el agente

const PASOS: Paso[] = [
  { ruta: '/', titulo: 'Bienvenido a tu panel', texto: 'Te muestro en un minuto cómo conectar la IA de tu empresa, encontrar licitaciones y qué revisa el agente por ti. Puedes salir cuando quieras.' },
  { ruta: '/', objetivo: '[data-tour="conectar-ia"]', titulo: 'Primero, conecta la IA de tu empresa', texto: 'El agente funciona sobre la IA que tu empresa ya usa, como ChatGPT o Claude de empresa, y bajo su mismo contrato de confidencialidad. No necesitas una clave de API.' },
  { ruta: '/conectar', objetivo: '[data-tour="clientes-ia"]', titulo: 'Tus apps, en un clic', texto: 'Aquí aparecen las apps de IA instaladas en este equipo. Pulsa Conectar: agregamos ccpgpt y guardamos un respaldo de su configuración.' },
  { ruta: '/conectar', objetivo: '[data-tour="pedidos-ia"]', titulo: 'Pídele con tus palabras', texto: 'Desde el chat de tu IA busca licitaciones y pide revisiones. Lo que encuentre llega a este panel para que lo apruebes.' },
  { ruta: '/', objetivo: '[data-tour="cierres"]', titulo: 'Cuándo cierran', texto: 'Cada punto es una obra abierta y su tamaño es el monto. Arriba, las que cierran esta semana. Toca un punto para ir a su ficha.' },
  { ruta: '/', objetivo: '[data-tour="regiones"]', titulo: 'Dónde están', texto: 'Toca una región y la lista de abajo muestra solo esas obras.' },
  { ruta: '/', objetivo: '[data-tour="lista"] tbody tr:first-child', titulo: 'Tus oportunidades', texto: 'Cada fila es una obra abierta. Esta es un ejemplo: muestra cómo se ven los hallazgos por severidad cuando el agente revisa las bases. Haz clic en una fila para abrirla.' },
  { ruta: '/', objetivo: '[data-tour="empresa"]', titulo: 'Tu empresa', texto: 'El agente compara cada licitación con tu experiencia, registros y capital para decirte si cumples.' },
  { ruta: CASO_EJEMPLO, objetivo: '[data-tour="hallazgos"]', titulo: 'Una licitación revisada', texto: 'Abrimos una de ejemplo. Cada fila es un problema que encontró el agente en las bases, con su severidad.' },
  { ruta: CASO_EJEMPLO, objetivo: '[data-tour="hallazgo"]', titulo: 'La cita exacta', texto: 'Cada hallazgo explica el problema y cita el documento con su página, para que lo compruebes tú mismo.' },
  { ruta: CASO_EJEMPLO, objetivo: '[data-tour="decidir"]', titulo: 'Tú decides', texto: 'Envíalo como pregunta al foro, ajusta la redacción o márcalo como que no te afecta.' },
  { ruta: CASO_EJEMPLO, objetivo: 'a[href$="/oferta"]', titulo: 'Prepara tu oferta', texto: 'Aquí ves si tu empresa cumple los requisitos y las preguntas que dejaste listas para el foro.' },
  { ruta: '/', titulo: 'Eso es todo', texto: 'Ya conoces tu panel. Puedes repetir este recorrido desde el menú lateral cuando quieras.' },
]

interface Caja { x: number; y: number; w: number; h: number }
const HOLGURA = 8
const reducido = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

export function Recorrido({ onCerrar }: { onCerrar: () => void }) {
  const [i, setI] = useState(0)
  const [caja, setCaja] = useState<Caja | null>(null)
  const [alto, setAlto] = useState(180)
  const tarjeta = useRef<HTMLDivElement>(null)
  const navegar = useNavigate()
  const { pathname } = useLocation()
  const paso = PASOS[i]
  const ultimo = i === PASOS.length - 1

  // ir a la pantalla del paso
  useEffect(() => {
    if (pathname !== paso.ruta) navegar(paso.ruta)
  }, [paso.ruta, pathname, navegar])

  // seguir al elemento: aparece tras navegar, y se mueve con el scroll o al cambiar el tamaño
  useEffect(() => {
    if (!paso.objetivo) return
    let cuadro = 0
    let desplazado = false
    const medir = () => {
      const el = document.querySelector(paso.objetivo!)
      if (el) {
        if (!desplazado) {
          desplazado = true
          el.scrollIntoView({ block: 'center', behavior: reducido() ? 'auto' : 'smooth' })
        }
        const r = el.getBoundingClientRect()
        setCaja((c) => (c && c.x === r.left && c.y === r.top && c.w === r.width && c.h === r.height ? c : { x: r.left, y: r.top, w: r.width, h: r.height }))
      }
      cuadro = requestAnimationFrame(medir)
    }
    medir()
    return () => cancelAnimationFrame(cuadro)
  }, [paso.objetivo, pathname])

  useLayoutEffect(() => {
    if (tarjeta.current) setAlto(tarjeta.current.offsetHeight)
  }, [i])

  const ir = (n: number) => setI(Math.max(0, Math.min(PASOS.length - 1, n)))
  const siguiente = () => (ultimo ? onCerrar() : ir(i + 1))

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCerrar()
      else if (e.key === 'ArrowRight' || e.key === 'Enter') { e.preventDefault(); siguiente() }
      else if (e.key === 'ArrowLeft') ir(i - 1)
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  })

  // la tarjeta va bajo el elemento si cabe; si no, encima; si tampoco, a su lado
  const ancho = Math.min(360, window.innerWidth - 32)
  let pos: { x: number; y: number }
  const conFoco = paso.objetivo && caja
  if (conFoco) {
    const abajo = caja.y + caja.h + HOLGURA + 14
    const arriba = caja.y - HOLGURA - 14 - alto
    const x = Math.min(Math.max(16, caja.x + caja.w / 2 - ancho / 2), window.innerWidth - ancho - 16)
    if (abajo + alto < window.innerHeight - 16) pos = { x, y: abajo }
    else if (arriba > 16) pos = { x, y: arriba }
    else pos = { x: Math.min(caja.x + caja.w + HOLGURA + 14, window.innerWidth - ancho - 16), y: Math.max(16, caja.y) }
  } else {
    pos = { x: window.innerWidth / 2 - ancho / 2, y: window.innerHeight / 2 - alto / 2 }
  }

  const foco = conFoco
    ? { transform: `translate(${caja.x - HOLGURA}px, ${caja.y - HOLGURA}px)`, width: caja.w + HOLGURA * 2, height: caja.h + HOLGURA * 2, opacity: 1 }
    : { transform: `translate(${window.innerWidth / 2}px, ${window.innerHeight / 2}px)`, width: 0, height: 0, opacity: 1 }

  return (
    <div className="rec" role="dialog" aria-modal="true" aria-labelledby="rec-titulo">
      <div className="rec__tapa" onClick={(e) => e.stopPropagation()} />
      <div className={`rec__foco${conFoco ? ' rec__foco--activo' : ''}`} style={foco} aria-hidden />
      <div ref={tarjeta} className="rec__tarjeta" style={{ width: ancho, transform: `translate(${pos.x}px, ${pos.y}px)` }}>
        <div key={i} className="rec__contenido">
          <p className="rec__paso mono">{i + 1} de {PASOS.length}</p>
          <h2 id="rec-titulo">{paso.titulo}</h2>
          <p>{paso.texto}</p>
        </div>
        <div className="rec__puntos" aria-hidden>
          {PASOS.map((_, n) => <span key={n} className={n === i ? 'actual' : n < i ? 'hecho' : ''} />)}
        </div>
        <div className="rec__botones">
          {!ultimo && <button className="enlace" onClick={onCerrar}>Saltar</button>}
          {i > 0 && !ultimo && <button className="btn btn--secondary btn--sm" onClick={() => ir(i - 1)}>Atrás</button>}
          <button className="btn btn--primary btn--sm" onClick={siguiente} autoFocus>
            {i === 0 ? 'Empezar el recorrido' : ultimo ? 'Listo' : 'Siguiente'}
          </button>
        </div>
      </div>
    </div>
  )
}
