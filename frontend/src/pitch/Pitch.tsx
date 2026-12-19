/**
 * Diapositivas del pitch (docs/pitch.md, sección 3). Se abren en una pestaña aparte: /pitch.html.
 * Teclado: → / espacio / clic avanzan (primero los pasos de la diapositiva), ← retrocede,
 * F pantalla completa, N notas de quien presenta con cronómetro, Inicio/Fin saltan.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Grabado } from '../ui/grabado.tsx'
import { Escuela } from './escuela.tsx'
import '../estilo.css'
import './pitch.css'

interface Diapositiva {
  id: string
  bloque: string
  pasos?: number // cuántos pasos internos se revelan con → antes de pasar a la siguiente
  nota: string // lo que se dice en vivo (resumen del guion)
  render: (paso: number) => ReactNode
}

/** Cifra que cuenta hacia arriba al entrar (formato chileno: coma decimal, punto de miles). */
function Cuenta({ hasta, decimales = 0, sufijo = '' }: { hasta: number; decimales?: number; sufijo?: string }) {
  const [quieto] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [v, setV] = useState(quieto ? hasta : 0)
  useEffect(() => {
    if (quieto) return
    const t0 = performance.now()
    const dur = 1100
    let raf = 0
    const tic = (t: number) => {
      const p = Math.min(1, (t - t0) / dur)
      setV(hasta * (1 - Math.pow(1 - p, 4)))
      if (p < 1) raf = requestAnimationFrame(tic)
    }
    raf = requestAnimationFrame(tic)
    return () => cancelAnimationFrame(raf)
  }, [hasta, quieto])
  return <>{v.toLocaleString('es-CL', { minimumFractionDigits: decimales, maximumFractionDigits: decimales })}{sufijo}</>
}

const HITOS = [
  { t: 'Postula', d: '$2.340 MM, pegada al presupuesto' },
  { t: 'Desierta', d: 'el presupuesto no alcanzaba' },
  { t: 'Relicitación', d: '+316 días' },
  { t: 'Gana sin margen', d: 'firma y moviliza la faena' },
  { t: 'Hormigón +73,5%', d: 'el reajuste no lo cubre' },
  { t: 'Abandono', d: '+674 días · pierde sus garantías' },
  { t: 'Liquidación', d: '40 trabajadores sin pago' },
]

const GARANTIAS = [
  { n: '01', t: 'Cita verificada', d: 'Si la cita no está en la página, o cambia una cifra, el hallazgo se rechaza. Lo comprueba código, no el modelo.' },
  { n: '02', t: 'Tus datos se quedan contigo', d: 'Los documentos se leen en tu computador, sin datos personales. La IA es la de tu empresa: sin claves de API.' },
  { n: '03', t: 'La IA propone, tú decides', d: 'Nada pasa al foro ni a tu oferta sin tu aprobación. Lo que es de ejemplo aparece marcado.' },
]

function Cifra({ grande, unidad, texto, fuente }: { grande: ReactNode; unidad?: string; texto: ReactNode; fuente: string }) {
  return (
    <div className="cifra">
      <p className="cifra__n">{grande}{unidad && <span className="cifra__u">{unidad}</span>}</p>
      <p className="cifra__t">{texto}</p>
      <p className="cifra__f">{fuente}</p>
    </div>
  )
}

const DIAPOSITIVAS: Diapositiva[] = [
  {
    id: 'titulo', bloque: 'Antes de empezar',
    nota: 'Pausa. Que se vea el grabado antes de hablar.',
    render: () => (
      <div className="d d--titulo">
        <Grabado />
        <div className="d__centro">
          <p className="antetitulo">Hack CChC 2026 · equipo ccpgpt</p>
          <h1 className="titulo-xl">Plomada</h1>
          <p className="bajada">Revisar una licitación cuesta minutos.</p>
        </div>
      </div>
    ),
  },
  {
    id: 'escuela', bloque: 'Gancho',
    nota: '«Constructora del Sur. Cuarenta trabajadores, quince años en obras públicas. En 2027 postula a la reposición de la Escuela Los Aromos: 2.340 millones…»',
    render: () => (
      <div className="d d--foto">
        <Escuela />
        <div className="d__pie">
          <p className="titulo-l">Escuela Los Aromos</p>
          <p className="mono-chico">Caso hipotético. Cifras reales.</p>
        </div>
      </div>
    ),
  },
  {
    id: 'linea', bloque: 'Gancho', pasos: HITOS.length,
    nota: 'Un hito por clic, al decirlo: desierta… relicitación… gana sin margen… el hormigón sube… abandono… liquidación. Cierra: «Y los niños siguen en containers. Esta historia es inventada. Los números no.»',
    render: (paso) => (
      <div className="d d--linea">
        <p className="antetitulo">Constructora del Sur · caso hipotético</p>
        <ol className="linea">
          {HITOS.map((h, i) => (
            <li key={h.t} className={i < paso ? 'linea__hito linea__hito--visto' : 'linea__hito'} data-malo={i === 1 || i >= 4 ? '' : undefined}>
              <span className="linea__punto" />
              <b>{h.t}</b>
              <span>{h.d}</span>
            </li>
          ))}
        </ol>
        <p className={paso >= HITOS.length ? 'linea__cierre linea__cierre--visto' : 'linea__cierre'}>Casi tres años después, la escuela sigue sin terminar.</p>
      </div>
    ),
  },
  {
    id: 'desierta', bloque: 'El dolor',
    nota: '«Cuando el presupuesto no alcanza, la licitación queda desierta 4 a 5 veces más seguido: 27,8% contra 6,1%. Toda esa preparación de ofertas, perdida.»',
    render: () => (
      <Cifra grande={<Cuenta hasta={27.8} decimales={1} />} unidad="%"
        texto={<>de las licitaciones quedan <b>desiertas</b> cuando la oferta más baja supera el presupuesto en más de 20%. Si alcanza: <b>6,1%</b>.</>}
        fuente="5.052 licitaciones de obra MOP, 2019-2024" />
    ),
  },
  {
    id: 'rechazadas', bloque: 'El dolor',
    nota: '«En municipios, en la mitad de las licitaciones desiertas se rechazaron todas las ofertas. No faltaron empresas: algo en las bases las dejó fuera.»',
    render: () => (
      <Cifra grande={<Cuenta hasta={51} />} unidad="%"
        texto={<>de las licitaciones municipales desiertas: <b>se rechazaron todas las ofertas</b>. No faltaron empresas.</>}
        fuente="Licitaciones municipales LR, 2020-2022" />
    ),
  },
  {
    id: 'alzas', bloque: 'El dolor',
    nota: '«882 contratos, por más de un billón de pesos, se ejecutaron con alzas de precios que el reajuste no cubría.»',
    render: () => (
      <Cifra grande={<Cuenta hasta={882} />} unidad=" contratos"
        texto={<>por <b>$1,06 billones</b> quedaron expuestos a alzas de precios que el reajuste no cubría.</>}
        fuente="Contratos O1 adjudicados entre jul-2019 y ago-2021" />
    ),
  },
  {
    id: 'abandonos', bloque: 'El dolor',
    nota: '«Y la prensa contó 163 contratos MOP abandonados en solo dos años y medio. Pierde la constructora, pierde su gente y pierde la comunidad. Nadie gana.»',
    render: () => (
      <Cifra grande={<Cuenta hasta={163} />} unidad=" contratos"
        texto={<>MOP <b>abandonados</b> en dos años y medio. Pierde la constructora, su gente y la comunidad.</>}
        fuente="Según la prensa, 2021 a julio de 2023" />
    ),
  },
  {
    id: 'causa', bloque: 'La causa',
    nota: '«¿Por qué? Porque la constructora decide a ciegas. Cientos de páginas, plazo corto. El hormigón subió 73,5% en tres años. Y casi una de cada cuatro ofertas municipales queda a menos de medio punto del presupuesto: si el número está mal, tu precio también.»',
    render: () => (
      <div className="d d--causa">
        <div className="paginas" aria-hidden>
          {Array.from({ length: 14 }, (_, i) => <span key={i} style={{ '--i': i } as React.CSSProperties} />)}
        </div>
        <div className="causa__texto">
          <h2 className="titulo-l">Se decide a ciegas</h2>
          <p className="causa__linea"><b>Cientos de páginas</b> de bases, especificaciones e itemizado, con un plazo corto.</p>
          <p className="causa__linea"><b>+73,5%</b> subió el hormigón premezclado entre 2020 y 2023 <span className="mono-chico">INE</span></p>
          <p className="causa__linea"><b>1 de cada 4</b> ofertas municipales queda a menos de 0,5% del presupuesto oficial.</p>
        </div>
      </div>
    ),
  },
  {
    id: 'solucion', bloque: 'La solución',
    nota: '«Plomada lee la licitación contigo antes de que postules. Usa la IA de tu empresa y los datos de tu empresa, que no salen de tu computador. En minutos te dice si cumples, si el presupuesto alcanza, qué no cuadra y qué preguntar en el foro. Mírenlo.»',
    render: () => (
      <div className="d d--solucion">
        <div className="piezas">
          <svg className="piezas__lineas" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
            <path d="M15 14L50 46M85 14L50 46M50 86L50 46" pathLength={1} />
          </svg>
          <div className="pieza pieza--a"><b>La IA de tu empresa</b><span>Claude o ChatGPT, con tu cuenta</span></div>
          <div className="pieza pieza--b"><b>Tus datos</b><span>experiencia, registros, capital</span></div>
          <div className="pieza pieza--c"><b>Datos públicos</b><span>Mercado Público, BIP, INE</span></div>
          <div className="nucleo"><span>Plomada</span></div>
        </div>
        <p className="solucion__frase">Lee la licitación contigo <b>antes de que postules</b>.</p>
      </div>
    ),
  },
  {
    id: 'video', bloque: 'Video',
    nota: 'Video sin sonido detrás (1:45). Narrar siguiendo las tomas: portada → conectar la IA → mi empresa → pedir obras → revisar una → hallazgo con cita → oferta y foro.',
    render: () => <Video />,
  },
  {
    id: 'confianza', bloque: 'Por qué confiar', pasos: GARANTIAS.length,
    nota: '«A una IA no se le cree por fe. Por eso:» y una garantía por clic.',
    render: (paso) => (
      <div className="d d--confianza">
        <h2 className="titulo-l">A una IA no se le cree por fe</h2>
        <ol className="garantias">
          {GARANTIAS.map((g, i) => (
            <li key={g.n} className={i < paso ? 'garantia garantia--vista' : 'garantia'}>
              <span className="garantia__n">{g.n}</span>
              <b>{g.t}</b>
              <p>{g.d}</p>
            </li>
          ))}
        </ol>
      </div>
    ),
  },
  {
    id: 'cierre', bloque: 'Cierre',
    nota: '«Constructora del Sur no necesitaba más suerte. Necesitaba leer bien las bases antes de firmar. Revisar una licitación cuesta minutos. Una mala adjudicación puede costar la empresa. Somos ccpgpt, y esto es Plomada.»',
    render: () => (
      <div className="d d--foto d--cierre">
        <Escuela terminada />
        <div className="d__centro d__centro--alto">
          <p className="titulo-l">Revisar una licitación cuesta minutos.<br /><span className="tenue-pitch">Una mala adjudicación puede costar la empresa.</span></p>
          <p className="antetitulo cierre__firma">ccpgpt · Plomada</p>
        </div>
      </div>
    ),
  },
]

/** El video de la app, sin sonido. Mientras no exista public/pitch/video.mp4 muestra el marco de la toma. */
function Video() {
  const ref = useRef<HTMLVideoElement>(null)
  const [falta, setFalta] = useState(false)
  useEffect(() => { ref.current?.play().catch(() => {}) }, [])
  return (
    <div className="d d--video">
      {!falta && <video ref={ref} src="/pitch/video.mp4" muted playsInline onError={() => setFalta(true)} />}
      {falta && (
        <div className="video__pendiente">
          <p className="antetitulo">Video de la aplicación · 1:45 · sin sonido</p>
          <p className="titulo-l">De instalar a decidir</p>
          <ol className="tomas">
            {['Portada', 'Conecta la IA de tu empresa', 'Mi empresa', 'Pide obras con tus palabras', 'Revisión de bases con citas', 'Hallazgo → foro', 'Oferta y foro'].map((t) => <li key={t}>{t}</li>)}
          </ol>
          <p className="mono-chico">Pendiente de grabar: se reproduce solo desde public/pitch/video.mp4</p>
        </div>
      )}
      <span className="sello">Datos de ejemplo</span>
    </div>
  )
}

const DURACION = 5 * 60

export function Pitch() {
  const leer = () => {
    const [d, p] = location.hash.slice(1).split('.').map(Number)
    return { d: Math.min(Math.max(d || 0, 0), DIAPOSITIVAS.length - 1), p: p || 0 }
  }
  const [pos, setPos] = useState(leer)
  const [notas, setNotas] = useState(false)
  const [inicio, setInicio] = useState<number | null>(null)
  const [ahora, setAhora] = useState(0)

  useEffect(() => { history.replaceState(null, '', `#${pos.d}.${pos.p}`) }, [pos])
  useEffect(() => {
    if (!notas) return
    const id = setInterval(() => setAhora(Date.now()), 500)
    return () => clearInterval(id)
  }, [notas])

  const mover = useCallback((dir: 1 | -1) => {
    setInicio((i) => i ?? Date.now())
    setPos(({ d, p }) => {
      const pasos = DIAPOSITIVAS[d].pasos ?? 0
      if (dir === 1) {
        if (p < pasos) return { d, p: p + 1 }
        return d < DIAPOSITIVAS.length - 1 ? { d: d + 1, p: 0 } : { d, p }
      }
      if (p > 0) return { d, p: p - 1 }
      if (d === 0) return { d, p }
      return { d: d - 1, p: DIAPOSITIVAS[d - 1].pasos ?? 0 }
    })
  }, [])

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(e.key)) { e.preventDefault(); mover(1) }
      else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(e.key)) { e.preventDefault(); mover(-1) }
      else if (e.key === 'Home') setPos({ d: 0, p: 0 })
      else if (e.key === 'End') setPos({ d: DIAPOSITIVAS.length - 1, p: 0 })
      else if (e.key.toLowerCase() === 'n') setNotas((n) => !n)
      else if (e.key.toLowerCase() === 'f') {
        if (document.fullscreenElement) document.exitFullscreen()
        else document.documentElement.requestFullscreen().catch(() => {})
      }
    }
    addEventListener('keydown', tecla)
    return () => removeEventListener('keydown', tecla)
  }, [mover])

  const actual = DIAPOSITIVAS[pos.d]
  const transcurrido = inicio && ahora ? Math.max(0, Math.floor((ahora - inicio) / 1000)) : 0
  const reloj = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

  return (
    <main className="pitch" onClick={(e) => { if (!(e.target as HTMLElement).closest('.notas')) mover(e.clientX < innerWidth * 0.25 ? -1 : 1) }}>
      <section key={actual.id} className={`escena escena--${actual.id}`} aria-roledescription="diapositiva" aria-label={`${pos.d + 1} de ${DIAPOSITIVAS.length}`}>
        {actual.render(pos.p)}
      </section>
      <div className="progreso" aria-hidden><span style={{ transform: `scaleX(${(pos.d + 1) / DIAPOSITIVAS.length})` }} /></div>
      {notas && (
        <aside className="notas">
          <div className="notas__cabeza">
            <span>{pos.d + 1}/{DIAPOSITIVAS.length} · {actual.bloque}</span>
            <span className={transcurrido > DURACION ? 'notas__reloj notas__reloj--tarde' : 'notas__reloj'}>{reloj(transcurrido)} / 5:00</span>
          </div>
          <p>{actual.nota}</p>
          {DIAPOSITIVAS[pos.d + 1] && <p className="notas__sig">Sigue: {DIAPOSITIVAS[pos.d + 1].bloque} · {DIAPOSITIVAS[pos.d + 1].id}</p>}
          <p className="notas__ayuda">→ avanza · ← vuelve · F pantalla completa · N oculta las notas</p>
        </aside>
      )}
    </main>
  )
}

