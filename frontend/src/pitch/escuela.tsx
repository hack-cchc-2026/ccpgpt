/**
 * Grabado de la Escuela Los Aromos (obra ficticia del caso), con el mismo lenguaje de líneas que el
 * acueducto de la portada. Dos estados: a medio construir (fierros a la vista, andamios, sin muros)
 * y terminada (muros tramados, ventanas, techo). Generado por código, sin imágenes.
 */
import { useMemo } from 'react'

const W = 1440
const H = 900
const SUELO = 760
const X0 = 300
const X1 = 1140
const PISOS = [SUELO, 610, 460] // losas: suelo, segundo piso, techo
const EJES = 8 // pilares
const f = (n: number) => n.toFixed(1)

function azar(semilla: number) {
  let s = semilla
  return () => ((s = (s * 16807) % 2147483647) / 2147483647)
}

const paso = (X1 - X0) / (EJES - 1)
const ejes = Array.from({ length: EJES }, (_, i) => X0 + i * paso)

function estructura(terminada: boolean) {
  let pilares = ''
  let losas = ''
  for (const x of ejes) pilares += `M${f(x - 9)} ${SUELO}V${PISOS[2]}M${f(x + 9)} ${SUELO}V${PISOS[2]}`
  for (const y of PISOS.slice(1)) losas += `M${X0 - 40} ${y}H${X1 + 40}M${X0 - 40} ${y + 14}H${X1 + 40}`
  // en obra, el último tramo del techo falta y los pilares de la derecha quedan sin losa
  if (!terminada) {
    losas = `M${X0 - 40} ${PISOS[1]}H${X1 + 40}M${X0 - 40} ${PISOS[1] + 14}H${X1 + 40}`
    losas += `M${X0 - 40} ${PISOS[2]}H${f(ejes[4])}M${X0 - 40} ${PISOS[2] + 14}H${f(ejes[4])}`
  }
  return { pilares, losas }
}

/** Fierros: barras que asoman sobre los pilares sin losa, con estribos. */
function fierros() {
  const r = azar(11)
  let d = ''
  for (const x of ejes.slice(4)) {
    for (const dx of [-6, -2, 2, 6]) {
      const alto = 70 + r() * 50
      const curva = (r() - 0.5) * 18
      d += `M${f(x + dx)} ${PISOS[2]}Q${f(x + dx)} ${f(PISOS[2] - alto * 0.6)} ${f(x + dx + curva)} ${f(PISOS[2] - alto)}`
    }
    for (let y = PISOS[2] - 10; y > PISOS[2] - 60; y -= 12) d += `M${f(x - 8)} ${y}H${f(x + 8)}`
  }
  // también sobre el techo existente, en los bordes del tramo construido
  return d
}

function andamio() {
  let d = ''
  const xa = ejes[5] - 30
  const xb = X1 + 70
  for (let x = xa; x <= xb; x += 50) d += `M${f(x)} ${SUELO}V${PISOS[2] - 90}`
  for (let y = SUELO - 50; y > PISOS[2] - 90; y -= 75) d += `M${f(xa)} ${f(y)}H${f(xb)}`
  for (let x = xa; x < xb; x += 50) for (let y = SUELO; y > PISOS[2] - 40; y -= 75) d += `M${f(x)} ${f(y)}L${f(x + 50)} ${f(y - 75)}`
  return d
}

/** Muros tramados y ventanas (terminada) o solo el tramado del primer piso (obra). */
function muros(terminada: boolean) {
  let trama = ''
  let ventanas = ''
  const tramos = terminada ? [0, 1] : [0]
  for (const t of tramos) {
    const y0 = PISOS[t + 1] + 14
    const y1 = PISOS[t]
    for (let i = 0; i < EJES - 1; i++) {
      if (!terminada && i > 3) continue
      const a = ejes[i] + 9
      const b = ejes[i + 1] - 9
      for (let y = y0 + 3; y < y1; y += 3.4) trama += `M${f(a)} ${f(y)}H${f(b)}`
      // ventana: un hueco con marco y cruz
      const wx = (a + b) / 2
      const ww = (b - a) * 0.52
      const wy = y0 + (y1 - y0) * 0.22
      const wh = (y1 - y0) * 0.5
      ventanas += `M${f(wx - ww / 2)} ${f(wy)}h${f(ww)}v${f(wh)}h${f(-ww)}Z M${f(wx)} ${f(wy)}v${f(wh)} M${f(wx - ww / 2)} ${f(wy + wh / 2)}h${f(ww)}`
    }
  }
  return { trama, ventanas }
}

function techo() {
  // techo a dos aguas, apenas inclinado, con tejas en líneas
  const cx = (X0 + X1) / 2
  const cima = PISOS[2] - 70
  let d = `M${X0 - 60} ${PISOS[2]}L${f(cx)} ${cima}L${X1 + 60} ${PISOS[2]}`
  for (let k = 1; k < 7; k++) {
    const t = k / 7
    d += `M${f(X0 - 60 + (cx - X0 + 60) * t)} ${f(PISOS[2] - 70 * t)}L${f(X1 + 60 - (X1 + 60 - cx) * t)} ${f(PISOS[2] - 70 * t)}`
  }
  return d
}

function suelo() {
  const r = azar(5)
  let d = ''
  for (let y = SUELO + 6; y < H; y += 5 + (y - SUELO) * 0.04) d += `M-40 ${f(y)}H${W + 40}`
  let piedras = ''
  for (let i = 0; i < 90; i++) {
    const x = r() * W
    const y = SUELO + 12 + r() * (H - SUELO - 20)
    piedras += `M${f(x)} ${f(y)}h${f(4 + r() * 10)}`
  }
  return d + piedras
}

/** Containers al costado: donde siguen los niños mientras la obra está parada. */
function containers() {
  let d = ''
  for (const [x, y] of [[90, SUELO - 70], [90, SUELO - 140], [1210, SUELO - 70]] as const) {
    d += `M${x} ${y}h150v70h-150Z`
    for (let k = x + 8; k < x + 150; k += 8) d += `M${k} ${y + 4}V${y + 66}`
  }
  return d
}

function arboles() {
  const r = azar(23)
  let d = ''
  for (const cx of [140, 220, 1240, 1320]) {
    d += `M${cx} ${SUELO}V${SUELO - 90}`
    for (let i = 0; i < 70; i++) {
      const a = r() * Math.PI * 2
      const rr = 18 + r() * 42
      const x = cx + Math.cos(a) * rr
      const y = SUELO - 130 + Math.sin(a) * rr * 0.8
      d += `M${f(x)} ${f(y)}l${f(4 + r() * 6)} ${f(-2 + r() * 4)}`
    }
  }
  return d
}

export function Escuela({ terminada = false }: { terminada?: boolean }) {
  const capas = useMemo(() => ({
    ...estructura(terminada), ...muros(terminada), suelo: suelo(),
    fierros: terminada ? '' : fierros(), andamio: terminada ? '' : andamio(),
    techo: terminada ? techo() : '', containers: terminada ? '' : containers(), arboles: terminada ? arboles() : '',
  }), [terminada])
  return (
    <svg className={`escuela ${terminada ? 'escuela--terminada' : 'escuela--obra'}`} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMax slice" aria-hidden>
      <defs>
        <radialGradient id={`escuela-luz-${terminada}`} cx="720" cy={terminada ? 380 : 520} r="760" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor={terminada ? '#e6d9b8' : '#9aa9c6'} stopOpacity={terminada ? '.2' : '.12'} />
          <stop offset="1" stopColor="#7d93bf" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx="720" cy={terminada ? 380 : 520} r="760" fill={`url(#escuela-luz-${terminada})`} />
      <path className="escuela__suelo" d={capas.suelo} />
      <path className="escuela__trama" d={capas.trama} />
      <path className="escuela__linea" d={capas.pilares} />
      <path className="escuela__fuerte" d={capas.losas} />
      <path className="escuela__linea" d={capas.ventanas} />
      {capas.techo && <path className="escuela__fuerte" d={capas.techo} />}
      {capas.arboles && <path className="escuela__fina" d={capas.arboles} />}
      {capas.andamio && <path className="escuela__fina" d={capas.andamio} />}
      {capas.fierros && <path className="escuela__fierro" d={capas.fierros} />}
      {capas.containers && <path className="escuela__fina" d={capas.containers} />}
    </svg>
  )
}
