/**
 * Grabado de la pantalla de inicio: un acueducto (la obra pública clásica) con un sol de rayos detrás,
 * dibujado solo con líneas, como un grabado en metal. Se genera por código (determinista), sin imágenes.
 * Cada capa es un único <path> con muchos segmentos: pocos nodos y trazo nítido a cualquier tamaño.
 */
import { useMemo } from 'react'

const W = 1440
const H = 900

function azar(semilla: number) {
  let s = semilla
  return () => ((s = (s * 16807) % 2147483647) / 2147483647)
}

const f = (n: number) => n.toFixed(1)

interface Piso { y0: number; base: number; vano: number; pila: number; arranque: number }

// dos pisos de arcos: el inferior grande y el superior más fino, con el canal del agua arriba
const PISOS: Piso[] = [
  { y0: 700, base: H, vano: 250, pila: 66, arranque: 806 },
  { y0: 618, base: 700, vano: 125, pila: 33, arranque: 668 },
]
const CANAL = { y0: 592, y1: 618 }
const CENTRO = { x: W / 2, y: 770 } // el sol queda tras el arco central

function arcos(p: Piso) {
  const r = (p.vano - p.pila) / 2
  const lista: { cx: number; r: number }[] = []
  for (let cx = W / 2 - p.vano * 7; cx <= W / 2 + p.vano * 7; cx += p.vano) lista.push({ cx, r })
  return lista
}

/** Silueta del acueducto con los vanos recortados (evenodd). */
function silueta() {
  let d = `M-40 ${CANAL.y0}H${W + 40}V${H}H-40Z`
  for (const p of PISOS) {
    for (const { cx, r } of arcos(p)) {
      d += `M${f(cx - r)} ${p.base}V${p.arranque}A${r} ${r} 0 0 1 ${f(cx + r)} ${p.arranque}V${p.base}Z`
    }
  }
  return d
}

function rayos() {
  const r = azar(7)
  let d = ''
  for (let i = 0; i < 220; i++) {
    const a = Math.PI + (i / 220) * Math.PI + (r() - 0.5) * 0.012
    const r0 = 70 + r() * 60
    const r1 = 420 + r() * r() * 760
    d += `M${f(CENTRO.x + Math.cos(a) * r0)} ${f(CENTRO.y + Math.sin(a) * r0)}L${f(CENTRO.x + Math.cos(a) * r1)} ${f(CENTRO.y + Math.sin(a) * r1)}`
  }
  return d
}

function halo() {
  let d = ''
  for (const rr of [54, 62, 92, 98]) d += `M${CENTRO.x - rr} ${CENTRO.y}A${rr} ${rr} 0 0 1 ${CENTRO.x + rr} ${CENTRO.y}`
  return d
}

/** Tramado horizontal fino (el "gris" del grabado) y las hiladas de piedra con sus juntas. */
function sillares() {
  const r = azar(19)
  let trama = ''
  for (let y = CANAL.y0 + 2; y < H; y += 3.2) trama += `M-40 ${f(y)}H${W + 40}`
  let hiladas = ''
  let juntas = ''
  for (const [y0, y1, alto] of [[CANAL.y0, CANAL.y1, 14], [CANAL.y1, PISOS[1].base, 15.4], [PISOS[0].y0, H, 21]] as const) {
    let fila = 0
    for (let y = y0; y < y1; y += alto, fila++) {
      hiladas += `M-40 ${f(y)}H${W + 40}`
      const largo = alto * (2.4 + r() * 0.6)
      for (let x = -40 + (fila % 2) * largo * 0.5; x < W + 40; x += largo * (0.85 + r() * 0.3)) {
        juntas += `M${f(x)} ${f(y)}V${f(Math.min(y + alto, y1))}`
      }
    }
  }
  return { trama, hiladas, juntas }
}

/** Dovelas alrededor de cada arco y sombra densa en el intradós (la cara interior del vano). */
function dovelas() {
  let lineas = ''
  let sombra = ''
  for (const p of PISOS) {
    const ancho = p.pila * 0.42
    for (const { cx, r } of arcos(p)) {
      const n = Math.round(r / 5.5)
      for (let i = 0; i <= n; i++) {
        const a = Math.PI + (i / n) * Math.PI
        lineas += `M${f(cx + Math.cos(a) * r)} ${f(p.arranque + Math.sin(a) * r)}L${f(cx + Math.cos(a) * (r + ancho))} ${f(p.arranque + Math.sin(a) * (r + ancho))}`
      }
      lineas += `M${f(cx - r - ancho)} ${p.arranque}A${f(r + ancho)} ${f(r + ancho)} 0 0 1 ${f(cx + r + ancho)} ${p.arranque}`
      // la luz viene del sol central: cada pila se sombrea en el lado que le da la espalda
      const lado = cx < CENTRO.x ? -1 : 1
      const borde = cx + lado * r
      for (let k = 0; k < 9; k++) {
        const x = borde + lado * k * 2.1
        sombra += `M${f(x)} ${p.arranque}V${p.base}`
      }
      // impostas: la moldura donde nace el arco
      lineas += `M${f(cx - r - p.pila / 2)} ${p.arranque}H${f(cx - r)}M${f(cx + r)} ${p.arranque}H${f(cx + r + p.pila / 2)}`
      lineas += `M${f(cx - r - p.pila / 2)} ${p.arranque + 4}H${f(cx - r)}M${f(cx + r)} ${p.arranque + 4}H${f(cx + r + p.pila / 2)}`
    }
  }
  return { lineas, sombra }
}

/** Cornisas: líneas dobles y gruesas que separan los pisos. */
function cornisas() {
  let d = ''
  for (const y of [CANAL.y0, CANAL.y0 + 3, CANAL.y1, CANAL.y1 + 4, PISOS[0].y0, PISOS[0].y0 + 4, PISOS[0].y0 + 8]) d += `M-40 ${y}H${W + 40}`
  return d
}

export function Grabado() {
  const capas = useMemo(() => ({ silueta: silueta(), rayos: rayos(), halo: halo(), ...sillares(), ...dovelas(), cornisas: cornisas() }), [])
  return (
    <svg className="grabado" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMax slice" aria-hidden>
      <defs>
        <clipPath id="grabado-obra"><path d={capas.silueta} clipRule="evenodd" /></clipPath>
        <radialGradient id="grabado-luz" cx={CENTRO.x} cy={CENTRO.y} r="760" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#c9d6ee" stopOpacity=".22" />
          <stop offset=".45" stopColor="#7d93bf" stopOpacity=".06" />
          <stop offset="1" stopColor="#7d93bf" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx={CENTRO.x} cy={CENTRO.y} r="760" fill="url(#grabado-luz)" />
      <g className="grabado__sol">
        <path className="grabado__rayos" d={capas.rayos} />
        <path className="grabado__halo" d={capas.halo} />
      </g>
      <g className="grabado__obra">
        <path d={capas.silueta} fillRule="evenodd" className="grabado__masa" />
        <g clipPath="url(#grabado-obra)">
          <path className="grabado__trama" d={capas.trama} />
          <path className="grabado__sombra" d={capas.sombra} />
          <path className="grabado__juntas" d={capas.juntas} />
          <path className="grabado__hiladas" d={capas.hiladas} />
          <path className="grabado__dovelas" d={capas.lineas} />
          <path className="grabado__cornisas" d={capas.cornisas} />
        </g>
      </g>
    </svg>
  )
}
