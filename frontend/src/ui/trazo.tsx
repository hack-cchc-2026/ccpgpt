import { useEffect, useId, useState } from 'react'

// «Pensando» de Blueprint: puntos y rectas que forman la B, sueltos sobre el fondo (estilos en
// estilo.css, «trazo»). Cada ciclo de 4,8 s toca una de tres secuencias, al azar y sin repetir la anterior:
//  · recta:  se dibuja la B → se encoge a un punto → el punto se estira en una recta → tres puntos dan una vuelta.
//  · salto:  tres puntos saltan en ola → se juntan en un punto → crece el palo de la B → se abren sus curvas.
//  · anillo: cuatro puntos en las esquinas giran → se juntan al centro → un anillo se expande → se dibuja la B.

/** La B redondeada del logo, de un solo trazo (vuelve sobre la barra del medio). Grilla de 24×24. */
const B = 'M8 19V5H12.5A3.5 3.5 0 0 1 12.5 12H8H13.5A3.5 3.5 0 0 1 13.5 19H8'
const CURVAS_B = 'M8 5H12.5A3.5 3.5 0 0 1 12.5 12H8H13.5A3.5 3.5 0 0 1 13.5 19H8'

const SECUENCIAS = ['recta', 'salto', 'anillo'] as const
type Secuencia = (typeof SECUENCIAS)[number]
const CICLO_MS = 4800

function otraSecuencia(anterior?: Secuencia): Secuencia {
  const opciones = SECUENCIAS.filter((s) => s !== anterior)
  return opciones[Math.floor(Math.random() * opciones.length)]
}

export function TrazoPensando() {
  const [estado, setEstado] = useState(() => ({ n: 0, sec: otraSecuencia() }))
  useEffect(() => {
    const id = setInterval(() => setEstado((e) => ({ n: e.n + 1, sec: otraSecuencia(e.sec) })), CICLO_MS)
    return () => clearInterval(id)
  }, [])
  const id = useId().replace(/:/g, '')
  const plata = `url(#plata-${id})`
  const brillo = `url(#brillo-${id})`

  return (
    <span className="trazo-vidrio" aria-hidden>
      <svg key={estado.n} className={`trazo trazo--${estado.sec}`} viewBox="0 0 24 24" style={{ '--plata': plata, '--brillo': brillo } as React.CSSProperties}>
        <defs>
          {/* En coordenadas de la grilla: una recta horizontal no tiene alto y con «objectBoundingBox» perdería el color. */}
          <linearGradient id={`plata-${id}`} gradientUnits="userSpaceOnUse" x1="5" y1="4" x2="19" y2="20">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset=".55" stopColor="#b9c6de" />
            <stop offset="1" stopColor="#8aa8df" />
          </linearGradient>
          <radialGradient id={`brillo-${id}`} cx=".35" cy=".3" r=".8">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="1" stopColor="#9fb0cc" />
          </radialGradient>
        </defs>

        {estado.sec === 'recta' && (
          <>
            <g className="trazo__b">
              <path className="trazo__linea trazo__b-linea" d={B} pathLength={1} />
            </g>
            <path className="trazo__recta" d="M12 12H5" pathLength={1} />
            <path className="trazo__recta" d="M12 12H19" pathLength={1} />
            <g className="trazo__puntos">
              <circle cx="7" cy="12" r="1.5" />
              <circle cx="12" cy="12" r="1.5" />
              <circle cx="17" cy="12" r="1.5" />
            </g>
          </>
        )}

        {estado.sec === 'salto' && (
          <>
            {[7, 12, 17].map((x, i) => (
              <circle key={x} className="trazo__salto" cx={x} cy="12" r="1.5"
                style={{ '--i': i, '--dx': `${8 - x}px` } as React.CSSProperties} />
            ))}
            <path className="trazo__linea trazo__palo" d="M8 12V5" pathLength={1} />
            <path className="trazo__linea trazo__palo" d="M8 12V19" pathLength={1} />
            <path className="trazo__linea trazo__curvas" d={CURVAS_B} pathLength={1} />
          </>
        )}

        {estado.sec === 'anillo' && (
          <>
            <g className="trazo__esquinas">
              <circle cx="5" cy="5" r="1.4" />
              <circle cx="19" cy="5" r="1.4" />
              <circle cx="19" cy="19" r="1.4" />
              <circle cx="5" cy="19" r="1.4" />
            </g>
            <circle className="trazo__anillo" cx="12" cy="12" r="8" />
            <path className="trazo__linea trazo__b-anillo" d={B} pathLength={1} />
          </>
        )}
      </svg>
    </span>
  )
}
