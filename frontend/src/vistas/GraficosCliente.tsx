import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import type { GraficoCliente } from '../api.ts'
import { BarrasApiladas, Ranking } from '../ui/graficos.tsx'

const TONO = { desierta: 'modo', adjudicada: 'gris', revocada: 'contorno', sin_resolver: 'contorno' } as const

/** Una tarjeta, un gráfico a la vez. La lista la arma Python: un elemento por cada dato del documento. */
export function GraficosCliente({ graficos }: { graficos: GraficoCliente[] }) {
  const [elegido, setElegido] = useState(graficos[0]?.id)
  const cintaRef = useRef<HTMLDivElement | null>(null)
  // al actualizarse el análisis puede cambiar la lista: se mantiene el elegido si sigue existiendo
  const i = Math.max(0, graficos.findIndex((g) => g.id === elegido))
  const g = graficos[i]

  // centra la pestaña elegida moviendo solo la cinta, no la página
  useEffect(() => {
    const cinta = cintaRef.current
    const b = cinta?.children[i] as HTMLElement | undefined
    if (!cinta || !b) return
    const suave = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    cinta.scrollTo({ left: b.offsetLeft - (cinta.clientWidth - b.offsetWidth) / 2, behavior: suave ? 'smooth' : 'auto' })
  }, [i])

  if (!g) return null
  const mover = (d: number) => {
    const n = (i + d + graficos.length) % graficos.length
    setElegido(graficos[n].id)
    return n
  }
  const teclas = (e: KeyboardEvent) => {
    const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!d) return
    e.preventDefault()
    ;(cintaRef.current?.children[mover(d)] as HTMLElement | undefined)?.focus({ preventScroll: true })
  }

  return (
    <section className="tarjeta vidrio cli-graf" aria-label="Más datos del cliente">
      <div className="cli-graf__nav">
        <button type="button" className="cli-graf__flecha" onClick={() => mover(-1)} aria-label="Gráfico anterior">←</button>
        <div className="cli-graf__cinta" role="tablist" aria-label="Elegir gráfico" ref={cintaRef} onKeyDown={teclas}>
          {graficos.map((x) => (
            <button key={x.id} id={`graf-${x.id}`} type="button" role="tab" aria-selected={x.id === g.id} aria-controls="graf-panel"
              tabIndex={x.id === g.id ? 0 : -1} onClick={() => setElegido(x.id)}>{x.boton}</button>
          ))}
        </div>
        <button type="button" className="cli-graf__flecha" onClick={() => mover(1)} aria-label="Gráfico siguiente">→</button>
      </div>
      <div className="cli-graf__panel" id="graf-panel" role="tabpanel" aria-labelledby={`graf-${g.id}`} key={g.id}>
        <h2 className="tarjeta__t">{g.titulo}<span className="tenue">{i + 1} de {graficos.length}</span></h2>
        <Cuerpo g={g} />
        {g.filas.length > 0 && <p className="nota">{g.nota}</p>}
      </div>
    </section>
  )
}

function Cuerpo({ g }: { g: GraficoCliente }) {
  if (g.filas.length === 0) return <p className="tenue">{g.vacio ?? 'No hay datos suficientes.'}</p>
  if (g.forma === 'apiladas') {
    return (
      <BarrasApiladas
        series={[{ clave: 'tarde', nombre: 'Tarde', tono: 'modo' }, { clave: 'fecha', nombre: 'En fecha o antes', tono: 'gris' }]}
        filas={g.filas.map((f) => ({ etiqueta: f.etiqueta, valores: { tarde: f.tarde ?? 0, fecha: f.n - (f.tarde ?? 0) } }))}
      />
    )
  }
  if (g.forma === 'llamados') {
    return (
      <>
        <ul className="apiladas__leyenda">
          <li><i className="apiladas__s--modo" />Desierta</li>
          <li><i className="apiladas__s--gris" />Adjudicada</li>
          <li><i className="apiladas__s--contorno" />Revocada o sin resolver</li>
        </ul>
        <ul className="llamados">
          {g.filas.map((f) => (
            <li key={f.llamados?.[0]?.codigo ?? f.etiqueta}>
              <span className="llamados__t" title={f.etiqueta}>{f.etiqueta}</span>
              <span className="llamados__serie">
                {f.llamados?.map((l) => (
                  <span key={l.codigo} className="llamados__p" title={`${l.codigo} · ${l.estado}`}>
                    <i className={`apiladas__s--${TONO[l.desenlace]}`} role="img" aria-label={l.estado} />{l.anio}
                  </span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      </>
    )
  }
  return (
    <div className="ranking--ancha">
      <Ranking items={g.filas.map((f) => ({ etiqueta: f.etiqueta, valor: f.n, texto: f.texto ?? String(f.n), destacado: f.destacado }))} />
    </div>
  )
}
