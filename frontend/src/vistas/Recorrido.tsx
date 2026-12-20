/**
 * Recorrido guiado en vivo: recorre la interfaz real, no una grabación. Un foco ilumina cada
 * elemento (marcado con data-tour) y una tarjeta explica qué es. Cuando un paso vive en otra
 * pantalla, el recorrido navega solo y espera a que el elemento aparezca.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

export const CLAVE_RECORRIDO = 'recorrido-v1'

interface Paso { ruta: string; objetivo?: string; titulo: string; texto: string }

const CASO_EJEMPLO = '/proyecto/9999-31-LP26?paso=bases' // licitación de ejemplo ya revisada por el agente

const PASOS: Paso[] = [
  { ruta: '/', titulo: 'Bienvenido a tu cartera', texto: 'Te muestro en un minuto cómo hacer seguimiento a tus proyectos, cruzar tu vigencia MOP y abrir cada expediente paso a paso.' },
  { ruta: '/', objetivo: '[data-tour="seg-kpis"]', titulo: 'Tu pulso operativo', texto: 'Aquí ves cuántas obras estás siguiendo, tu próximo hito crítico (visita, foro o cierre), tu estado MOP y cuánto avanzaste en el análisis.' },
  { ruta: '/', objetivo: '[data-tour="tablero"]', titulo: 'Seguimiento por etapas', texto: 'Mueve cada obra entre Radar, Estudio, Foro, Oferta y Cerrada. Cada píldora (MOP, BIP, Bases, Precio, Oferta) te lleva directo a esa herramienta.' },
  { ruta: '/', objetivo: '[data-tour="explorar-nav"]', titulo: 'Explora nuevas obras', texto: 'En Explorar obras ves las licitaciones abiertas hoy en Mercado Público y puedes agregar cualquiera a tu seguimiento en un clic.' },
  { ruta: '/explorar', objetivo: '[data-tour="cierres"]', titulo: 'Cuándo cierran', texto: 'Cada punto es una obra abierta y su tamaño es el monto. Arriba, las que cierran esta semana.' },
  { ruta: '/perfil', objetivo: '[data-tour="empresa"]', titulo: 'Tu empresa y vigencia MOP', texto: 'Ingresa tu RUT una sola vez para consultar el certificado vigente del MOP. Toda la plataforma lo usa para verificar elegibilidad DS 75.' },
  { ruta: CASO_EJEMPLO, objetivo: '[data-tour="hallazgos"]', titulo: 'Expediente unificado en 6 pasos', texto: 'Abrimos una obra de ejemplo. En un solo lugar tienes Resumen/MOP, Historia BIP, Bases con citas verificadas, Análisis de cliente y competidores, Simulador de precio y Paquete de oferta.' },
  { ruta: CASO_EJEMPLO, objetivo: '[data-tour="decidir"]', titulo: 'Tú decides', texto: 'Cada hallazgo trae su cita exacta. Envíalo como pregunta al foro, edítalo o descártalo.' },
  { ruta: '/', titulo: 'Eso es todo', texto: 'Ya conoces el flujo completo. Puedes repetir este recorrido desde el menú lateral cuando quieras.' },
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
