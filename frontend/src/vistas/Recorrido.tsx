/**
 * Recorrido pitch y guía en vivo:
 * - Barra discreta abajo que nunca tapa el frontend.
 * - Zoom muy suave (1.03×–1.04×) y foco protagonista («reglón») que resalta el área y luego desaparece.
 * - Notas ultra breves en español simple para público no técnico.
 *
 * Atajos: → / ← navegar · Z activar/desactivar zoom · Esc salir.
 */
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

export const CLAVE_RECORRIDO = 'recorrido-v1'
export type ModoRecorrido = 'guiado' | 'demo'

interface Paso {
  ruta: string
  objetivo?: string
  etapa?: string
  titulo: string
  texto: string
  zoom?: number
}

const CASO_DEMO = '9999-31-LP26'
const CASO_CLIENTE_REAL = '1048-93-LR26'

const PASOS_GUIADO: Paso[] = [
  { ruta: '/', titulo: 'Bienvenido', texto: 'Te mostramos en 1 minuto cómo seguir tus obras y revisar bases sin enredos.' },
  { ruta: '/', objetivo: '[data-tour="seg-kpis"]', titulo: 'Tu resumen al día', texto: 'Tus obras activas, próximas fechas límite y qué falta por revisar.', zoom: 1.035 },
  { ruta: '/', objetivo: '[data-tour="tablero"]', titulo: 'Cada obra en su etapa', texto: 'Mueve cada proyecto desde que aparece hasta que envías tu oferta.', zoom: 1.03 },
  { ruta: '/', objetivo: '[data-tour="explorar-nav"]', titulo: 'Busca nuevas obras', texto: 'Mira licitaciones abiertas hoy y agrégalas en un clic.', zoom: 1.035 },
  { ruta: '/explorar', objetivo: '[data-tour="lista"]', titulo: 'Obras abiertas hoy', texto: 'Filtra por región o tipo y agrega las que te interesen en un clic.', zoom: 1.03 },
  { ruta: `/proyecto/${CASO_DEMO}?paso=bases`, objetivo: '[data-tour="hallazgos"]', titulo: 'Todo en 6 pasos simples', texto: 'Desde revisar las bases hasta calcular tu precio y preparar la oferta.', zoom: 1.03 },
  { ruta: `/proyecto/${CASO_DEMO}?paso=bases`, objetivo: '[data-tour="decidir"]', titulo: 'Tú siempre decides', texto: 'Cada alerta trae su página exacta: pregúntala, edítala o descártala.', zoom: 1.04 },
  { ruta: '/', titulo: '¡Listo para empezar!', texto: 'Puedes volver a abrir esta guía cuando quieras desde el menú.' },
]

const PASOS_DEMO: Paso[] = [
  {
    ruta: '/conectar',
    objetivo: '[data-tour="ia-claude"], [data-tour="clientes-ia"]',
    etapa: 'Paso 1 · Conecta tu IA',
    titulo: 'Conectamos Claude en 1 clic',
    texto: 'Usa la cuenta de IA que ya tienes, sin sacar tus datos del computador.',
    zoom: 1.04,
  },
  {
    ruta: '/consulta',
    objetivo: '[data-tour="consulta-input"], [data-tour="consulta"]',
    etapa: 'Paso 2 · Pregúntale al agente',
    titulo: 'Le pedimos investigar una obra',
    texto: 'Escríbele con tus palabras y el agente busca y cruza todo por ti.',
    zoom: 1.03,
  },
  {
    ruta: '/',
    objetivo: '[data-tour="seg-kpis"]',
    etapa: 'Seguimiento',
    titulo: 'Todo tu negocio en una mirada',
    texto: 'Tus obras activas, próximas fechas clave y qué falta revisar.',
    zoom: 1.035,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=resumen`,
    objetivo: '[data-tour="exp-roadmap"]',
    etapa: 'Expediente',
    titulo: 'Un camino claro en 6 pasos',
    texto: 'De la idea inicial hasta tu oferta lista, sin saltarte nada.',
    zoom: 1.035,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=historia`,
    objetivo: '[data-tour="exp-historia"]',
    etapa: '¿Conviene entrar?',
    titulo: 'El pasado de esta obra',
    texto: 'Muestra si ya se cayó antes o lleva años atrasada.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=bases`,
    objetivo: '[data-tour="decidir"]',
    etapa: 'Bases verificadas',
    titulo: 'Cada alerta con prueba exacta',
    texto: 'Te muestra la página exacta; tú decides si preguntar o descartar.',
    zoom: 1.04,
  },
  {
    ruta: `/proyecto/${CASO_CLIENTE_REAL}?paso=cliente`,
    objetivo: '[data-tour="exp-cliente"]',
    etapa: 'El mandante',
    titulo: 'Tu cliente y posibles competidores',
    texto: 'Cómo se porta este organismo y qué empresas suelen competir aquí.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=precio`,
    objetivo: '[data-tour="riesgo"]',
    etapa: 'Tu precio',
    titulo: '¿Alcanza la plata de verdad?',
    texto: 'Actualiza el presupuesto a precios de hoy y estima tu margen.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=precio`,
    objetivo: '[data-tour="riesgo-van"]',
    etapa: 'Tu caja',
    titulo: 'Cuánta plata necesitas para operar',
    texto: 'Muestra mes a mes cuándo sale dinero, cuándo entra y cuánto ganas.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=precio`,
    objetivo: '[data-tour="riesgo-arana"]',
    etapa: 'Sensibilidad',
    titulo: 'Qué material te puede comer el margen',
    texto: 'Avisa cuánto puede subir cada insumo antes de perder plata.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=precio`,
    objetivo: '[data-tour="riesgo-matriz"]',
    etapa: 'Decisión',
    titulo: 'Riesgos clave e informe listo',
    texto: 'Resume los riesgos principales y arma un PDF listo para gerencia.',
    zoom: 1.03,
  },
  {
    ruta: `/proyecto/${CASO_DEMO}?paso=postulacion`,
    objetivo: '[data-tour="exp-postulacion"]',
    etapa: 'Cierre',
    titulo: 'Lista final para no quedar fuera',
    texto: 'Chequea papeles, garantías y preguntas antes de subir tu oferta.',
    zoom: 1.03,
  },
  {
    ruta: '/explorar',
    objetivo: '[data-tour="lista"]',
    etapa: 'Explorar obras',
    titulo: 'También puedes descubrir obras nuevas',
    texto: 'Mira las licitaciones abiertas hoy y guarda las que te interesen.',
    zoom: 1.03,
  },
]

interface Caja { x: number; y: number; w: number; h: number }
interface Camara { s: number; ox: number; oy: number }

const HOLGURA = 8
const DURACION_FOCO_MS = 2600
const CAM_BASE: Camara = { s: 1, ox: 0, oy: 0 }
const reducido = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

function buscarObjetivo(selector: string): HTMLElement | null {
  for (const parte of selector.split(',')) {
    const el = document.querySelector<HTMLElement>(parte.trim())
    if (el) return el
  }
  return null
}

function aplicarCamara(cam: Camara, animar: boolean) {
  const cont = document.querySelector<HTMLElement>('.principal')
  if (!cont) return
  if (cam.s <= 1.001) {
    cont.classList.remove('app--camara')
    cont.style.transition = animar && !reducido() ? 'transform 900ms cubic-bezier(0.22, 1, 0.36, 1)' : ''
    cont.style.transform = ''
    if (!animar) cont.style.transformOrigin = ''
    return
  }
  cont.classList.add('app--camara')
  // Origen en el centro exacto del elemento dentro de .principal: cero saltos, cero desfase por scroll y sin afectar la barra lateral
  cont.style.transformOrigin = `${cam.ox.toFixed(1)}px ${cam.oy.toFixed(1)}px`
  cont.style.transition = animar && !reducido() ? 'transform 950ms cubic-bezier(0.22, 1, 0.36, 1)' : 'none'
  cont.style.transform = `scale(${cam.s.toFixed(4)})`
}

export function Recorrido({ onCerrar, modo = 'guiado' }: { onCerrar: () => void; modo?: ModoRecorrido }) {
  const pasos = modo === 'demo' ? PASOS_DEMO : PASOS_GUIADO
  const [i, setI] = useState(0)
  const [caja, setCaja] = useState<Caja | null>(null)
  const [focoVisible, setFocoVisible] = useState(false)
  const [zoomActivo, setZoomActivo] = useState(true)
  const camRef = useRef<Camara>(CAM_BASE)
  const navegar = useNavigate()
  const { pathname, search } = useLocation()
  const rutaActual = `${pathname}${search}`
  const paso = pasos[Math.min(i, pasos.length - 1)]
  const ultimo = i === pasos.length - 1

  // Restaurar la cámara al cerrar o desmontar
  useEffect(() => {
    return () => {
      camRef.current = CAM_BASE
      aplicarCamara(CAM_BASE, true)
    }
  }, [])

  // Navegar a la pantalla exacta del paso (incluyendo ?paso=...)
  useEffect(() => {
    if (rutaActual !== paso.ruta) {
      camRef.current = CAM_BASE
      aplicarCamara(CAM_BASE, false)
      navegar(paso.ruta)
    }
  }, [paso.ruta, rutaActual, navegar])

  // Si la persona hace foco en un input/textarea (ej. escribir su prompt), despejar el reglón y el zoom
  useEffect(() => {
    const alEscribir = (e: FocusEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') {
        setFocoVisible(false)
        camRef.current = CAM_BASE
        aplicarCamara(CAM_BASE, true)
      }
    }
    document.addEventListener('focusin', alEscribir)
    return () => document.removeEventListener('focusin', alEscribir)
  }, [])

  // Encontrar el elemento objetivo, encuadrarlo con precisión, aplicar un poco de zoom y desvanecer el reglón
  useEffect(() => {
    if (!paso.objetivo) {
      setCaja(null)
      setFocoVisible(false)
      camRef.current = CAM_BASE
      aplicarCamara(CAM_BASE, true)
      return
    }
    let cancelado = false
    let raf = 0
    let intento = 0
    let timerApagar = 0
    let timerReajuste = 0

    const medirYEnfocar = (hacerScroll: boolean) => {
      if (cancelado) return
      const el = buscarObjetivo(paso.objetivo!)
      const cargandoIA = paso.objetivo!.includes('ia-claude') && document.querySelector('.ia-app--cargando')
      const ocupado = el?.getAttribute('aria-busy') === 'true' || Boolean(cargandoIA)
      if (!el || (ocupado && intento < 55)) {
        intento++
        raf = requestAnimationFrame(() => medirYEnfocar(hacerScroll))
        return
      }

      // Medir siempre con cámara en 1x
      camRef.current = CAM_BASE
      aplicarCamara(CAM_BASE, false)

      if (hacerScroll) {
        const vh0 = window.innerHeight
        const r0 = el.getBoundingClientRect()
        const yaVisible = r0.top >= 20 && r0.bottom <= vh0 - 96
        if (!yaVisible) {
          if (r0.height > vh0 * 0.62) {
            window.scrollTo({ top: Math.max(0, window.scrollY + r0.top - 72), behavior: 'instant' as ScrollBehavior })
          } else {
            el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' as ScrollBehavior })
          }
        }
      }

      raf = requestAnimationFrame(() => {
        if (cancelado) return
        const r = el.getBoundingClientRect()
        if (r.width < 10 || r.height < 10) {
          if (intento < 55) {
            intento++
            raf = requestAnimationFrame(() => medirYEnfocar(hacerScroll))
          }
          return
        }

        const vw = window.innerWidth
        const vh = window.innerHeight
        const cont = document.querySelector<HTMLElement>('.principal')
        const dentroPrincipal = Boolean(cont && cont.contains(el))
        const quiereZoom = dentroPrincipal && zoomActivo && !reducido() && (paso.zoom ?? 1) > 1.005
        let s = 1
        let ox = 0
        let oy = 0

        const cx = r.left + r.width / 2
        const cy = r.top + r.height / 2

        if (quiereZoom && cont) {
          const pr = cont.getBoundingClientRect()
          const maxPorAncho = (vw * 0.9) / r.width
          const maxPorAlto = (vh * 0.78) / r.height
          s = Math.max(1, Math.min(paso.zoom ?? 1.035, 1.045, maxPorAncho, maxPorAlto))
          if (s > 1.005) {
            ox = cx - pr.left
            oy = cy - pr.top
          } else {
            s = 1
          }
        }

        const nuevaCam: Camara = { s, ox, oy }
        camRef.current = nuevaCam
        aplicarCamara(nuevaCam, true)

        // Al escalar alrededor del centro (cx, cy), el centro queda quieto y las dimensiones exactas son r.width*s y r.height*s
        const wEsc = r.width * s
        const hEsc = r.height * s
        const rawX = cx - wEsc / 2
        const rawY = cy - hEsc / 2
        const x = Math.max(14, rawX)
        const y = Math.max(14, rawY)
        const right = Math.min(vw - 14, rawX + wEsc)
        const bottom = Math.min(vh - 90, rawY + hEsc)

        setCaja({
          x,
          y,
          w: Math.max(40, right - x),
          h: Math.max(32, bottom - y),
        })
        setFocoVisible(true)

        window.clearTimeout(timerApagar)
        timerApagar = window.setTimeout(() => {
          if (!cancelado) {
            setFocoVisible(false)
            camRef.current = CAM_BASE
            aplicarCamara(CAM_BASE, true)
          }
        }, DURACION_FOCO_MS)
      })
    }

    const ajustarSinReset = () => {
      if (cancelado) return
      const el = buscarObjetivo(paso.objetivo!)
      if (!el) return
      const cur = el.getBoundingClientRect()
      if (cur.width < 10 || cur.height < 10) return
      const vw = window.innerWidth
      const vh = window.innerHeight
      const x = Math.max(14, cur.left)
      const y = Math.max(14, cur.top)
      const right = Math.min(vw - 14, cur.right)
      const bottom = Math.min(vh - 90, cur.bottom)
      setCaja({
        x,
        y,
        w: Math.max(40, right - x),
        h: Math.max(32, bottom - y),
      })
    }

    raf = requestAnimationFrame(() => medirYEnfocar(true))
    // Reajuste sin parpadeo por si el bloque terminó de renderizar datos asíncronos
    timerReajuste = window.setTimeout(ajustarSinReset, 500)

    const alRedimensionar = () => {
      cancelAnimationFrame(raf)
      intento = 0
      raf = requestAnimationFrame(() => medirYEnfocar(true))
    }
    window.addEventListener('resize', alRedimensionar)
    return () => {
      cancelado = true
      cancelAnimationFrame(raf)
      window.clearTimeout(timerApagar)
      window.clearTimeout(timerReajuste)
      window.removeEventListener('resize', alRedimensionar)
    }
  }, [i, paso.objetivo, paso.zoom, rutaActual, zoomActivo])

  const ir = (n: number) => {
    const dest = Math.max(0, Math.min(pasos.length - 1, n))
    if (dest !== i) {
      setFocoVisible(false)
      setCaja(null)
    }
    setI(dest)
  }
  const siguiente = () => (ultimo ? onCerrar() : ir(i + 1))

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.key === 'Escape') onCerrar()
      else if (e.key === 'ArrowRight' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); siguiente() }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); ir(i - 1) }
      else if (e.key.toLowerCase() === 'z') setZoomActivo((z) => !z)
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  })

  const conFoco = Boolean(paso.objetivo && caja)
  const foco = conFoco && caja
    ? {
        transform: `translate(${caja.x - HOLGURA}px, ${caja.y - HOLGURA}px)`,
        width: caja.w + HOLGURA * 2,
        height: caja.h + HOLGURA * 2,
      }
    : {
        transform: `translate(${window.innerWidth / 2}px, ${window.innerHeight / 2}px)`,
        width: 0,
        height: 0,
      }

  const progreso = ((i + 1) / pasos.length) * 100

  return (
    <div className={`rec${modo === 'demo' ? ' rec--demo' : ''}`} role="region" aria-label="Recorrido pitch">
      <div
        className={`rec__foco${conFoco && focoVisible ? ' rec__foco--activo' : ' rec__foco--apagado'}`}
        style={foco}
        aria-hidden
      />
      <aside className="rec__barra" aria-labelledby="rec-titulo">
        <div key={i} className="rec__info">
          <span className="rec__paso mono">
            {i + 1}/{pasos.length}
            {paso.etapa ? ` · ${paso.etapa}` : ''}
          </span>
          <div className="rec__texto-linea">
            <h2 id="rec-titulo">{paso.titulo}</h2>
            <p className="rec__nota">{paso.texto}</p>
          </div>
        </div>
        <div className="rec__controles">
          <button
            type="button"
            className={`rec__mini${zoomActivo ? ' es-activo' : ''}`}
            onClick={() => setZoomActivo((z) => !z)}
            title="Activar o desactivar zoom suave (tecla Z)"
          >
            Zoom {zoomActivo ? 'ON' : 'OFF'}
          </button>
          {i > 0 && (
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => ir(i - 1)} aria-label="Paso anterior">
              ←
            </button>
          )}
          <button type="button" className="btn btn--primary btn--sm" onClick={siguiente}>
            {ultimo ? 'Finalizar' : 'Siguiente →'}
          </button>
          <button type="button" className="rec__cerrar" onClick={onCerrar} aria-label="Cerrar recorrido" title="Salir (Esc)">
            ✕
          </button>
        </div>
        <div className="rec__progreso" aria-hidden>
          <span style={{ width: `${progreso}%` }} />
        </div>
      </aside>
    </div>
  )
}
