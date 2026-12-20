/**
 * Gráficos de lectura: pocos, delgados y dentro del texto que explican.
 * Regla de color: un elemento destacado en el tono del modo (--modo) y el contexto en gris.
 * Gris #6b7388 y los dos tonos de modo validados contra la superficie oscura (contraste ≥ 3:1, ΔE ≥ 23).
 */
import { useLayoutEffect, useRef, useState, type CSSProperties, type FocusEvent, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ICONO_SEV } from '../formato.ts'
import type { Hallazgo } from '../api.ts'

const GRIS = '#6b7388'
const ANILLO = 'var(--chart-surface)'

function useAncho<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [ancho, setAncho] = useState(0)
  useLayoutEffect(() => {
    if (!ref.current) return
    const o = new ResizeObserver(([e]) => setAncho(Math.round(e.contentRect.width)))
    o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, ancho] as const
}

/** Punta (tooltip) única por gráfico. Va al body porque el vidrio crea un contexto para `position: fixed`. */
function usePunta() {
  const [p, setP] = useState<{ x: number; y: number; contenido: ReactNode } | null>(null)
  const mostrar = (e: PointerEvent | FocusEvent, contenido: ReactNode) => {
    const r = (e.currentTarget as Element).getBoundingClientRect()
    setP({ x: Math.min(window.innerWidth - 150, Math.max(150, r.left + r.width / 2)), y: r.top, contenido })
  }
  const ocultar = () => setP(null)
  const enlazar = (contenido: ReactNode, alElegir?: () => void) => ({
    tabIndex: 0,
    onPointerEnter: (e: PointerEvent) => mostrar(e, contenido),
    onPointerLeave: ocultar,
    onFocus: (e: FocusEvent) => mostrar(e, contenido),
    onBlur: ocultar,
    ...(alElegir && {
      onClick: alElegir,
      onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); alElegir() } },
      'data-elegible': true,
    }),
  })
  const nodo = p && createPortal(<div className="punta" role="tooltip" style={{ left: p.x, top: p.y }}>{p.contenido}</div>, document.body)
  return { enlazar, nodo }
}

const Punta = ({ valor, texto }: { valor: ReactNode; texto?: ReactNode }) => (<><b>{valor}</b>{texto && <span>{texto}</span>}</>)

/* ------------------------------------------------------------ calendario de cierres */

export interface Cierre { clave: string; nombre: string; monto: number | null; dias: number; destacado: boolean; detalle: string }

/** Cada obra es un punto en la fecha en que cierra; el tamaño es su monto. Las de esta semana, en el tono del modo. */
export function LineaCierres({ puntos, dias = 31, corte = 7, onElegir }: { puntos: Cierre[]; dias?: number; corte?: number; onElegir?: (clave: string) => void }) {
  const [ref, ancho] = useAncho<HTMLDivElement>()
  const { enlazar, nodo } = usePunta()
  const max = Math.max(1, ...puntos.map((p) => p.monto ?? 0))
  const radio = (m: number | null) => (m ? 4 + Math.sqrt(m / max) * 8 : 4)
  const izq = 14, der = 14
  const x = (d: number) => izq + (Math.min(d, dias) / dias) * Math.max(0, ancho - izq - der)

  // apila los puntos de cada día de abajo hacia arriba; los grandes primero
  const tope = new Map<number, number>()
  const colocados = [...puntos].sort((a, b) => (b.monto ?? 0) - (a.monto ?? 0)).map((p) => {
    const d = Math.round(p.dias)
    const r = radio(p.monto)
    const y0 = tope.get(d) ?? 0
    tope.set(d, y0 + 2 * r + 2)
    return { ...p, d, r, cy: y0 + r }
  })
  const arr = 22
  const plot = arr + Math.max(48, ...[...tope.values()].map((v) => v + 6))
  const alto = plot + 26
  const marcas = [0, 7, 14, 21, 30].filter((d) => d <= dias)

  return (
    <div ref={ref} className="grafico">
      {ancho > 0 && (
        <svg width={ancho} height={alto} role="img" aria-label={`${puntos.length} obras según su fecha de cierre`}>
          <rect x={izq} y={arr} width={x(corte) - izq} height={plot - arr} fill="var(--modo)" opacity={0.07} rx={6} />
          <line x1={izq} x2={ancho - der} y1={plot} y2={plot} className="grafico__eje" />
          {marcas.map((d) => (
            <g key={d}>
              <line x1={x(d)} x2={x(d)} y1={plot} y2={plot + 4} className="grafico__eje" />
              <text x={x(d)} y={plot + 18} textAnchor={d === 0 ? 'start' : d === 30 ? 'end' : 'middle'} className="grafico__t">{d === 0 ? 'hoy' : `${d} días`}</text>
            </g>
          ))}
          <text x={izq} y={12} className="grafico__t grafico__t--modo">esta semana</text>
          {colocados.map((p) => (
            <g key={p.clave} {...enlazar(<Punta valor={p.detalle} texto={p.nombre} />, onElegir && (() => onElegir(p.clave)))} role="link" aria-label={`${p.nombre}, ${p.detalle}`}>
              <circle cx={x(p.d)} cy={plot - p.cy - 1} r={Math.max(12, p.r + 3)} fill="transparent" />
              <circle cx={x(p.d)} cy={plot - p.cy - 1} r={p.r} fill={p.monto ? (p.destacado ? 'var(--modo)' : GRIS) : 'none'}
                stroke={p.monto ? ANILLO : p.destacado ? 'var(--modo)' : GRIS} strokeWidth={p.monto ? 4 : 1.5} paintOrder="stroke" className="grafico__punto" />
            </g>
          ))}
        </svg>
      )}
      {nodo}
    </div>
  )
}

/* ------------------------------------------------------------ ranking */

export interface ItemRanking { clave?: string; etiqueta: string; valor: number; texto: string; /** false = contexto, en gris. Sin indicar, va en el tono del modo. */ destacado?: boolean }

/** Barras horizontales delgadas. Sin selección: todas en el tono del modo; con selección: solo la elegida. */
export function Ranking({ items, activo, onElegir }: { items: ItemRanking[]; activo?: string; onElegir?: (clave: string) => void }) {
  const max = Math.max(1, ...items.map((i) => i.valor))
  return (
    <ul className="ranking">
      {items.map((i) => {
        const on = activo ? activo === i.clave : i.destacado !== false
        const contenido = (
          <>
            <span className="ranking__t" title={i.etiqueta}>{i.etiqueta}</span>
            <span className="ranking__pista"><span style={{ width: `${(i.valor / max) * 100}%`, background: on ? 'var(--modo)' : GRIS }} /></span>
            <span className="ranking__v">{i.texto}</span>
          </>
        )
        return (
          <li key={i.etiqueta}>
            {i.clave && onElegir ? (
              <button className={`ranking__fila ${activo === i.clave ? 'activo' : ''}`} aria-pressed={activo === i.clave} onClick={() => onElegir(i.clave!)}>{contenido}</button>
            ) : <div className="ranking__fila">{contenido}</div>}
          </li>
        )
      })}
    </ul>
  )
}

/* ------------------------------------------------------------ barras apiladas */

export interface FilaApilada { etiqueta: string; valores: Record<string, number>; nota?: string }

/** Una columna por período. La serie destacada va en el tono del modo y sobre la base; el resto, en gris o solo contorno. */
export function BarrasApiladas({ series, filas }: { series: { clave: string; nombre: string; tono: 'modo' | 'gris' | 'contorno' }[]; filas: FilaApilada[] }) {
  const { enlazar, nodo } = usePunta()
  const suma = (f: FilaApilada) => series.reduce((s, x) => s + (f.valores[x.clave] ?? 0), 0)
  const max = Math.max(1, ...filas.map(suma))
  const texto = (f: FilaApilada) => series.map((s) => `${s.nombre}: ${f.valores[s.clave] ?? 0}`)
  return (
    <div className="apiladas">
      <ul className="apiladas__leyenda">
        {series.map((s) => <li key={s.clave}><i className={`apiladas__s--${s.tono}`} />{s.nombre}</li>)}
      </ul>
      <div className="apiladas__plano">
        {filas.map((f, i) => (
          <div key={f.etiqueta} className="apiladas__c" role="img" aria-label={`${f.etiqueta}: ${texto(f).join('; ')}`}
            {...enlazar(<Punta valor={`${f.etiqueta} · ${suma(f)} licitaciones`} texto={<>{texto(f).map((t) => <span key={t}>{t}<br /></span>)}{f.nota}</>} />)}>
            <span className="apiladas__v">{suma(f)}</span>
            <span className="apiladas__barra" style={{ height: `calc((100% - 20px) * ${suma(f) / max})`, '--i': i } as CSSProperties}>
              {[...series].reverse().filter((s) => f.valores[s.clave]).map((s) => (
                <span key={s.clave} className={`apiladas__s--${s.tono}`} style={{ flexGrow: f.valores[s.clave] }} />
              ))}
            </span>
            <span className="apiladas__t">{f.etiqueta}</span>
          </div>
        ))}
      </div>
      {nodo}
    </div>
  )
}

/* ------------------------------------------------------------ tira (escala logarítmica) */

export interface ValorTira { valor: number; nombre: string; etiqueta?: string }

/** Dónde cae un monto entre otros: contexto en gris, destacados en el tono del modo con su etiqueta. */
export function Tira({ contexto, destacados, formato }: { contexto: ValorTira[]; destacados: ValorTira[]; formato: (n: number) => string }) {
  const [ref, ancho] = useAncho<HTMLDivElement>()
  const { enlazar, nodo } = usePunta()
  const todos = [...contexto, ...destacados].map((v) => v.valor).filter((v) => v > 0)
  const lo = Math.log10(Math.min(...todos)) - 0.08
  const hi = Math.log10(Math.max(...todos)) + 0.08
  const izq = 10, der = 10
  const x = (v: number) => izq + ((Math.log10(v) - lo) / (hi - lo)) * Math.max(0, ancho - izq - der)
  const medio = 44
  const decadas = [1e6, 1e7, 1e8, 1e9, 1e10].filter((d) => Math.log10(d) > lo && Math.log10(d) < hi)

  // etiquetas: arriba por defecto; si chocan con la anterior de arriba, abajo
  const marcados = [...destacados].sort((a, b) => a.valor - b.valor).reduce<{ fin: number; lista: (ValorTira & { cx: number; arriba: boolean })[] }>((acc, d) => {
    const cx = x(d.valor)
    const largo = (d.etiqueta ?? formato(d.valor)).length * 6.6 + 12
    const arriba = cx - largo / 2 >= acc.fin
    return { fin: arriba ? cx + largo / 2 : acc.fin, lista: [...acc.lista, { ...d, cx, arriba }] }
  }, { fin: -Infinity, lista: [] }).lista

  return (
    <div ref={ref} className="grafico">
      {ancho > 0 && (
        <svg width={ancho} height={108} role="img" aria-label="Montos en escala logarítmica">
          <line x1={izq} x2={ancho - der} y1={medio} y2={medio} className="grafico__eje" />
          {decadas.map((d) => (
            <g key={d}>
              <line x1={x(d)} x2={x(d)} y1={medio + 44} y2={medio + 48} className="grafico__eje" />
              <text x={x(d)} y={medio + 60} textAnchor="middle" className="grafico__t grafico__t--suave">{formato(d)}</text>
            </g>
          ))}
          {contexto.map((c, i) => (
            <g key={`c${i}`} {...enlazar(<Punta valor={formato(c.valor)} texto={c.nombre} />)} aria-label={`${c.nombre}, ${formato(c.valor)}`}>
              <circle cx={x(c.valor)} cy={medio + ((i * 7) % 15) - 7} r={10} fill="transparent" />
              <circle cx={x(c.valor)} cy={medio + ((i * 7) % 15) - 7} r={4} fill={GRIS} stroke={ANILLO} strokeWidth={4} paintOrder="stroke" className="grafico__punto" />
            </g>
          ))}
          {marcados.map((d) => (
            <g key={d.nombre} {...enlazar(<Punta valor={formato(d.valor)} texto={d.nombre} />)} aria-label={`${d.nombre}, ${formato(d.valor)}`}>
              <line x1={d.cx} x2={d.cx} y1={d.arriba ? 18 : medio + 8} y2={d.arriba ? medio - 8 : medio + 16} stroke="var(--modo)" strokeWidth={1} opacity={0.6} />
              <circle cx={d.cx} cy={medio} r={12} fill="transparent" />
              <circle cx={d.cx} cy={medio} r={6} fill="var(--modo)" stroke={ANILLO} strokeWidth={4} paintOrder="stroke" className="grafico__punto" />
              <text x={d.cx} y={d.arriba ? 12 : medio + 30} textAnchor="middle" className="grafico__t grafico__t--fuerte">{d.etiqueta ?? formato(d.valor)}</text>
            </g>
          ))}
        </svg>
      )}
      {nodo}
    </div>
  )
}

/* ------------------------------------------------------------ columnas */

/** Distribución en columnas delgadas; la destacada lleva su valor. */
export function Columnas({ datos, destacada, unidad }: { datos: { etiqueta: string; n: number }[]; destacada?: number; unidad: (d: { etiqueta: string; n: number }) => string }) {
  const { enlazar, nodo } = usePunta()
  const max = Math.max(1, ...datos.map((d) => d.n))
  return (
    <div className="columnas" role="img" aria-label={datos.map(unidad).join('; ')}>
      {datos.map((d, i) => (
        <div key={d.etiqueta} className="columnas__c" {...enlazar(<Punta valor={`${d.n} obras`} texto={unidad(d)} />)}>
          <span className="columnas__v">{i === destacada ? d.n : ''}</span>
          <span className="columnas__barra" style={{ height: `${(d.n / max) * 100}%`, background: i === destacada ? 'var(--modo)' : GRIS, '--i': i } as CSSProperties} />
          <span className="columnas__t">{d.etiqueta}</span>
        </div>
      ))}
      {nodo}
    </div>
  )
}

/* ------------------------------------------------------------ dispersión */

export interface PuntoDisp { x: number; y: number; nombre: string; detalle: string; destacado: boolean }

/** Diferencia (%) contra el monto (escala logarítmica). La banda marca las obras de tamaño parecido. */
export function Dispersion({ puntos, banda, formatoX }: { puntos: PuntoDisp[]; banda?: [number, number]; formatoX: (n: number) => string }) {
  const [ref, ancho] = useAncho<HTMLDivElement>()
  const { enlazar, nodo } = usePunta()
  const xs = puntos.map((p) => p.x)
  const lo = Math.log10(Math.min(...xs, ...(banda ?? []))) - 0.1
  const hi = Math.log10(Math.max(...xs, ...(banda ?? []))) + 0.1
  const ys = puntos.map((p) => p.y)
  const y0 = Math.floor(Math.min(-40, ...ys) / 20) * 20
  const y1 = Math.ceil(Math.max(20, ...ys) / 20) * 20
  const izq = 44, der = 12, arr = 10, alto = 230, plot = alto - 30
  const x = (v: number) => izq + ((Math.log10(v) - lo) / (hi - lo)) * Math.max(0, ancho - izq - der)
  const y = (v: number) => arr + ((y1 - v) / (y1 - y0)) * (plot - arr)
  const lineasY = Array.from({ length: (y1 - y0) / 20 + 1 }, (_, i) => y0 + i * 20)
  const decadas = [1e6, 1e7, 1e8, 1e9, 1e10].filter((d) => Math.log10(d) > lo && Math.log10(d) < hi)

  return (
    <div ref={ref} className="grafico">
      {ancho > 0 && (
        <svg width={ancho} height={alto} role="img" aria-label="Diferencia entre adjudicado y estimado según el monto de la obra">
          {banda && <rect x={x(banda[0])} y={arr} width={x(banda[1]) - x(banda[0])} height={plot - arr} fill="var(--modo)" opacity={0.07} rx={4} />}
          {lineasY.map((v) => (
            <g key={v}>
              <line x1={izq} x2={ancho - der} y1={y(v)} y2={y(v)} className={v === 0 ? 'grafico__cero' : 'grafico__rejilla'} />
              <text x={izq - 8} y={y(v) + 4} textAnchor="end" className="grafico__t">{v > 0 ? `+${v}` : v === 0 ? '0' : `−${Math.abs(v)}`} %</text>
            </g>
          ))}
          {decadas.map((d) => (
            <text key={d} x={x(d)} y={alto - 8} textAnchor="middle" className="grafico__t">{formatoX(d)}</text>
          ))}
          {[...puntos].sort((a, b) => Number(a.destacado) - Number(b.destacado)).map((p, i) => (
            <g key={i} {...enlazar(<Punta valor={`${p.y > 0 ? '+' : p.y < 0 ? '−' : ''}${Math.abs(Math.round(p.y))} %`} texto={<>{p.nombre}<br />{p.detalle}</>} />)} aria-label={`${p.nombre}: ${Math.round(p.y)} %`}>
              <circle cx={x(p.x)} cy={y(p.y)} r={11} fill="transparent" />
              <circle cx={x(p.x)} cy={y(p.y)} r={p.destacado ? 5 : 4} fill={p.destacado ? 'var(--modo)' : GRIS} stroke={ANILLO} strokeWidth={4} paintOrder="stroke" className="grafico__punto" />
            </g>
          ))}
        </svg>
      )}
      {nodo}
    </div>
  )
}

/* ------------------------------------------------------------ paletas (lollipop) */

/** Una fila por grupo; el palito va del cero al valor. Una sola serie: todo en el tono del modo. */
export function Paletas({ filas, minimo = -30 }: { filas: { etiqueta: string; valor: number; nota: string }[]; minimo?: number }) {
  const pct = (v: number) => ((Math.max(minimo, v) - minimo) / (0 - minimo)) * 100
  return (
    <ul className="paletas">
      {filas.map((f) => (
        <li key={f.etiqueta}>
          <span className="paletas__t">{f.etiqueta}<small>{f.nota}</small></span>
          <span className="paletas__pista">
            <span className="paletas__palo" style={{ left: `${pct(f.valor)}%` }} />
            <span className="paletas__punto" style={{ left: `${pct(f.valor)}%` }} />
          </span>
          <span className="paletas__v">−{Math.abs(Math.round(f.valor))} %</span>
        </li>
      ))}
      <li className="paletas__eje" aria-hidden><span /><span><i>−{Math.abs(minimo)} %</i><i>0</i></span><span /></li>
    </ul>
  )
}

/* ------------------------------------------------------------ mapa de la revisión */

const NOMBRE_DOC: Record<string, string> = { BA: 'Bases administrativas', ET: 'Especificaciones técnicas', IT: 'Itemizado', LA: 'Láminas', PL: 'Planos' }

/** Dónde está cada hallazgo dentro de los documentos. Cada marca es una página citada; al elegirla se abre el hallazgo. */
export function MapaRevision({ hallazgos, actual, titulo, onElegir }: {
  hallazgos: Hallazgo[]; actual?: string; titulo: (h: Hallazgo) => string; onElegir: (h: Hallazgo) => void
}) {
  const { enlazar, nodo } = usePunta()
  const docs = [...new Set(hallazgos.map((h) => h.doc_id))].sort()
  return (
    <div className="mapa">
      {docs.map((doc) => {
        const hs = hallazgos.filter((h) => h.doc_id === doc)
        const paginas = Math.max(10, Math.ceil(Math.max(...hs.map((h) => h.pagina)) / 10) * 10)
        return (
          <div key={doc} className="mapa__doc">
            <div className="mapa__cab"><span className="mono">{doc}</span><span className="tenue">{NOMBRE_DOC[doc.slice(0, 2)] ?? 'Documento'}</span></div>
            <div className="mapa__pista">
              {Array.from({ length: paginas / 10 + 1 }, (_, i) => (
                <span key={i} className="mapa__tick" style={{ left: `${((i * 10) / paginas) * 100}%` }}><i>{i === 0 ? 1 : i * 10}</i></span>
              ))}
              {hs.map((h) => (
                <span key={h.hallazgo_id} role="button" aria-label={`${titulo(h)}, página ${h.pagina}`}
                  className={`mapa__marca sev sev--${h.severidad} ${actual === h.hallazgo_id ? 'activa' : ''}`} style={{ left: `${(h.pagina / paginas) * 100}%` }}
                  {...enlazar(<Punta valor={titulo(h)} texto={`${doc} · pág. ${h.pagina} · severidad ${h.severidad}`} />, () => onElegir(h))}>
                  <i>{ICONO_SEV[h.severidad]}</i>
                </span>
              ))}
            </div>
          </div>
        )
      })}
      {nodo}
    </div>
  )
}
