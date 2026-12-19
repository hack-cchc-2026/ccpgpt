import { Link } from 'react-router-dom'
import { ETIQUETA_TIPO } from '../formato.ts'
import { Sev } from '../ui/comunes.tsx'
import { useCaso } from '../ui/contexto.ts'

/** Borrador del informe del mandante: solo lo que el revisor aprobó. */
export function Informe() {
  const { caso, licitacion, hallazgos, decisiones: { de } } = useCaso()
  const aprobados = hallazgos.filter((h) => { const t = de(h.hallazgo_id)?.tipo; return t === 'aprobado' || t === 'editado' })
  const descartados = hallazgos.filter((h) => de(h.hallazgo_id)?.tipo === 'descartado')
  const pendientes = hallazgos.length - aprobados.length - descartados.length

  const exportar = () => {
    const md = [
      `# Informe de revisión · ${licitacion.nombre}`,
      `${licitacion.codigo} · ${licitacion.mandante}`,
      '',
      ...aprobados.flatMap((h, i) => [
        `## ${i + 1}. ${ETIQUETA_TIPO[h.tipo] ?? h.tipo} (severidad ${h.severidad})`,
        de(h.hallazgo_id)?.texto_editado ?? h.explicacion,
        '',
        `> «${h.cita_textual}» (${h.doc_id}, pág. ${h.pagina})`,
        '',
      ]),
      `Revisado por: ${de(aprobados[0]?.hallazgo_id ?? '')?.rol ?? 'Revisor técnico'}`,
    ].join('\n')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown' }))
    a.download = `informe-${licitacion.codigo}.md`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  if (hallazgos.length === 0) {
    return <p className="aviso">El informe se arma con los hallazgos que apruebes. Primero <Link to={`/caso/${caso}`} className="enlace-texto">revisa la licitación</Link>.</p>
  }

  return (
    <section className="documento vidrio">
      <header className="documento__cab">
        <div>
          <h2>Informe de revisión</h2>
          <p className="tenue">
            {aprobados.length} {aprobados.length === 1 ? 'hallazgo aprobado' : 'hallazgos aprobados'}
            {pendientes > 0 && <> · <Link to={`/caso/${caso}`} className="enlace-texto">{pendientes} sin decidir</Link></>}
          </p>
        </div>
        <button className="btn btn--primary btn--sm" disabled={aprobados.length === 0} onClick={exportar}>Exportar</button>
      </header>

      {aprobados.length === 0 ? (
        <p className="aviso">Aún no apruebas ningún hallazgo.</p>
      ) : (
        <ol className="documento__lista">
          {aprobados.map((h) => (
            <li key={h.hallazgo_id}>
              <Sev s={h.severidad} texto={h.severidad} />
              <h3>{ETIQUETA_TIPO[h.tipo] ?? h.tipo}</h3>
              <p>{de(h.hallazgo_id)?.texto_editado ?? h.explicacion}</p>
              <blockquote className="cita">
                «{h.cita_textual}»
                <footer>{h.doc_id} · pág. {h.pagina}</footer>
              </blockquote>
            </li>
          ))}
        </ol>
      )}

      {descartados.length > 0 && (
        <details className="documento__descartados">
          <summary>{descartados.length} {descartados.length === 1 ? 'descartado' : 'descartados'} (no van en el informe)</summary>
          <ul>
            {descartados.map((h) => (
              <li key={h.hallazgo_id}>{ETIQUETA_TIPO[h.tipo] ?? h.tipo}<span className="tenue"> · «{de(h.hallazgo_id)?.motivo}»</span></li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
