import { useEffect, useState } from 'react'
import { api, EVENTO_IA, usePeticion, type Hallazgo } from '../api.ts'
import { admisibilidadIlustrativa, documentosOferta, preguntasForo } from '../datos/ilustrativos.ts'
import { useCaso } from '../ui/contexto.ts'
import { escribirMemoria, leerMemoria, unaVez, useMemoria } from '../ui/memoria.ts'

/** Mientras la IA no la redacta: pregunta neutra armada con la cita, sin la explicación interna. */
function preguntaBase(h: Hallazgo, texto: string) {
  const cita = h.cita_textual?.trim()
  return cita
    ? `Respecto de lo indicado en ${h.doc_id}, página ${h.pagina} («${cita.length > 220 ? cita.slice(0, 217) + '…' : cita}»), se solicita aclarar el alcance y la forma de aplicación de esta disposición.`
    : `Respecto de lo indicado en ${h.doc_id}, página ${h.pagina}, se solicita aclarar: ${texto.replace(/\.$/, '')}.`
}

const fechaCorta = (iso: string) => new Date(iso).toLocaleDateString('es-CL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

const ESTADO = {
  cumple: { texto: 'Cumple', clase: 'decision decision--ok' },
  no_cumple: { texto: 'No cumple', clase: 'decision decision--no' },
  revisar: { texto: 'Revisar', clase: 'urgente' },
} as const

/** Lo que el ofertante necesita para decidir y preparar su oferta. Usa un perfil de empresa de ejemplo. */
export function Oferta({ ocultarChecklist = false }: { ocultarChecklist?: boolean } = {}) {
  const { caso, esReal, licitacion, hallazgos, decisiones: { de } } = useCaso()
  const [listos, setListos] = useState<Set<number>>(() => new Set())
  const [copiada, setCopiada] = useState<number | null>(null)

  // las que marcaste «Preguntar en el foro» en Hallazgos; si aún no marcas ninguna, las sugeridas
  const marcadas = hallazgos.filter((h) => { const t = de(h.hallazgo_id)?.tipo; return t === 'aprobado' || t === 'editado' })
  const base = marcadas.length ? marcadas : hallazgos.filter((h) => h.modulo !== 'A' && de(h.hallazgo_id)?.tipo !== 'descartado')
  const ejemplo = caso === 'C01' && !marcadas.length

  // La IA de la empresa redacta cada pregunta como consulta formal al mandante (queda en la memoria de la sesión).
  const { datos: clis } = usePeticion(api.clisIA, EVENTO_IA)
  const [preferida] = useMemoria<string | null>('ia:preferida', null)
  const lista = (clis ?? []).filter((c) => c.sesion && c.conectada)
  const ia = lista.find((c) => c.id === preferida) ?? lista[0]
  const ids = base.map((h) => h.hallazgo_id).join(',')
  const claveForo = `foro:${caso}:${ia?.id}:${ids}`
  const [redactadas] = useMemoria<Record<string, string> | null>(claveForo, null)
  const [errorForo] = useMemoria<string | null>(`${claveForo}:error`, null, { volatil: true })
  const [intento, setIntento] = useState(0)
  const [ahora] = useState(() => Date.now())
  useEffect(() => {
    if (ejemplo || !ia || !base.length || leerMemoria(claveForo)) return
    escribirMemoria(`${claveForo}:error`, null)
    unaVez(claveForo, () => api.preguntasForo(ia.id, base.map((h) => ({
      id: h.hallazgo_id, doc: h.doc_id, pagina: h.pagina, cita: h.cita_textual, explicacion: de(h.hallazgo_id)?.texto_editado ?? h.explicacion,
    })), caso))
      .then((r) => escribirMemoria(claveForo, r.preguntas))
      .catch((e: Error) => escribirMemoria(`${claveForo}:error`, e.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claveForo, intento])
  const redactando = !ejemplo && !!ia && base.length > 0 && !redactadas && !errorForo

  const preguntas = ejemplo
    ? preguntasForo
    : base.map((h) => ({
        pregunta: redactadas?.[h.hallazgo_id] ?? preguntaBase(h, de(h.hallazgo_id)?.texto_editado ?? h.explicacion),
        cita: `${h.doc_id} p. ${h.pagina}`,
      }))

  // El foro tiene plazo: pasado su cierre, las preguntas ya no se pueden enviar.
  const cierreForo = licitacion.fechas?.cierre_foro
  const foroCerrado = !ejemplo && !!cierreForo && new Date(cierreForo).getTime() < ahora
  const noCumple = admisibilidadIlustrativa.filter((r) => r.estado === 'no_cumple').length

  const copiar = async (i: number, texto: string) => {
    try { await navigator.clipboard.writeText(texto) } catch { return }   // sin permiso: no decir «Copiado»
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
          <p className="nota">
            El foro es el plazo en que cualquier empresa puede consultar al mandante sobre las bases, sin identificarse.
            Sus respuestas pasan a ser parte de las bases. Copia cada pregunta y publícala tú en Mercado Público.
            {cierreForo && !ejemplo && <> {foroCerrado ? 'Cerró' : 'Cierra'} el {fechaCorta(cierreForo)}</>}
          </p>
          {foroCerrado && (
            <p className="aviso aviso--caja">
              El foro de esta licitación ya cerró: estas preguntas no se pueden enviar. Úsalas como lista de dudas para revisar
              en las respuestas del foro (si las hubo) y para cubrirlas en el precio de la oferta.
            </p>
          )}
          {redactando && <p className="tenue">{ia?.nombre} está redactando las preguntas como consultas formales al mandante…</p>}
          {errorForo && (
            <p className="aviso aviso--caja">
              La IA no pudo redactar las preguntas ({errorForo}). Se muestran en una versión básica.{' '}
              <button className="enlace" onClick={() => { escribirMemoria(`${claveForo}:error`, null); setIntento((n) => n + 1) }}>Reintentar</button>
            </p>
          )}
          {!ejemplo && !ia && base.length > 0 && (
            <p className="nota">Inicia sesión con la IA de tu empresa en «Pregúntale al agente» para que redacte las preguntas en tono formal.</p>
          )}
          {preguntas.length === 0 ? (
            <p className="aviso">No hay inconsistencias que preguntar.</p>
          ) : (
            <ol className="preguntas">
              {preguntas.map((p, i) => (
                <li key={i}>
                  <p>{p.pregunta}</p>
                  <div className="preguntas__pie">
                    <span className="mono tenue">{p.cita}</span>
                    {!redactando && <button className="enlace" onClick={() => copiar(i, p.pregunta)}>{copiada === i ? 'Copiada' : 'Copiar'}</button>}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      {!ocultarChecklist && (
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
      )}
    </div>
  )
}
