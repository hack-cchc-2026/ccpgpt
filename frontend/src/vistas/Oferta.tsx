import { useState } from 'react'
import { admisibilidadIlustrativa, documentosOferta, preguntasForo } from '../datos/ilustrativos.ts'
import { useCaso } from '../ui/contexto.ts'

const ESTADO = {
  cumple: { texto: 'Cumple', clase: 'decision decision--ok' },
  no_cumple: { texto: 'No cumple', clase: 'decision decision--no' },
  revisar: { texto: 'Revisar', clase: 'urgente' },
} as const

/** Lo que el ofertante necesita para decidir y preparar su oferta. Usa un perfil de empresa de ejemplo. */
export function Oferta() {
  const { caso, esReal, hallazgos, decisiones: { de } } = useCaso()
  const [listos, setListos] = useState<Set<number>>(() => new Set())
  const [copiada, setCopiada] = useState<number | null>(null)

  // las que marcaste «Preguntar en el foro» en Hallazgos; si aún no marcas ninguna, las sugeridas
  const marcadas = hallazgos.filter((h) => { const t = de(h.hallazgo_id)?.tipo; return t === 'aprobado' || t === 'editado' })
  const base = marcadas.length ? marcadas : hallazgos.filter((h) => h.modulo !== 'A' && de(h.hallazgo_id)?.tipo !== 'descartado')
  const preguntas = caso === 'C01' && !marcadas.length
    ? preguntasForo
    : base.map((h) => ({
        pregunta: `${(de(h.hallazgo_id)?.texto_editado ?? h.explicacion).replace(/\.$/, '')}. ¿Cuál debe considerarse para la oferta?`,
        cita: `${h.doc_id} p. ${h.pagina}`,
      }))
  const noCumple = admisibilidadIlustrativa.filter((r) => r.estado === 'no_cumple').length

  const copiar = async (i: number, texto: string) => {
    await navigator.clipboard?.writeText(texto)
    setCopiada(i)
    setTimeout(() => setCopiada(null), 1600)
  }

  return (
    <div className="ficha-grid">
      <div className="columna">
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">¿Puedes postular? {!esReal && <span className="tenue">ejemplo</span>}</h2>
          {esReal ? (
            // Una licitación real no tiene este checklist de ejemplo (MOP vial, BA-01): mostrarlo como
            // veredicto inventaría un incumplimiento (A10-18).
            <p className="aviso">
              La admisibilidad de esta licitación se revisa con tu IA (herramienta oferta_revisar_admisibilidad),
              que cita la ficha y las bases. Aquí no se muestra un veredicto sin esa revisión.
            </p>
          ) : (<>
          <p className={noCumple ? 'veredicto veredicto--no' : 'veredicto'}>
            {noCumple ? `Tu empresa no cumple ${noCumple} ${noCumple === 1 ? 'requisito' : 'requisitos'} de admisibilidad.` : 'Tu empresa cumple los requisitos de admisibilidad.'}
          </p>
          <ul className="requisitos">
            {admisibilidadIlustrativa.map((r) => (
              <li key={r.requisito}>
                <div>
                  <b>{r.requisito}</b>
                  <span className="tenue">Piden {r.exigido} · tienes {r.empresa.charAt(0).toLowerCase() + r.empresa.slice(1)}</span>
                </div>
                <span className={ESTADO[r.estado].clase}>{ESTADO[r.estado].texto}</span>
              </li>
            ))}
          </ul>
          <p className="nota">Ilustrativo: perfil de empresa de ejemplo · citas en BA-01</p>
          </>)}
        </section>

        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Preguntas para el foro <span className="tenue">{marcadas.length ? 'las que marcaste' : 'sugeridas'}</span></h2>
          {preguntas.length === 0 ? (
            <p className="aviso">No hay inconsistencias que preguntar.</p>
          ) : (
            <ol className="preguntas">
              {preguntas.map((p, i) => (
                <li key={i}>
                  <p>{p.pregunta}</p>
                  <div className="preguntas__pie">
                    <span className="mono tenue">{p.cita}</span>
                    <button className="enlace" onClick={() => copiar(i, p.pregunta)}>{copiada === i ? 'Copiada' : 'Copiar'}</button>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <div className="columna">
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Documentos de la oferta <span className="tenue">{listos.size} de {documentosOferta.length}</span></h2>
          <ul className="checklist">
            {documentosOferta.map((d, i) => (
              <li key={d}>
                <label>
                  <input type="checkbox" checked={listos.has(i)} onChange={() => setListos((s) => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n })} />
                  <span>{d}</span>
                </label>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  )
}
