import { useEffect } from 'react'
import { api, type HistoriaBIP } from '../api.ts'
import { capitalizar, fechaCorta, montoCorto } from '../formato.ts'
import { escribirMemoria, leerMemoria, unaVez, useMemoria } from '../ui/memoria.ts'

/**
 * Toda la vida del proyecto (Condición 1): historial en el BIP, sus otros códigos,
 * las licitaciones en Mercado Público y la evaluación ambiental, en una sola línea de tiempo.
 * Usa la tool del BIP del equipo con el corte mensual descargado en este equipo.
 */
const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
/** «202611» → «noviembre de 2026». */
const corteLegible = (c: string) => (/^\d{6}$/.test(c) ? `${MESES[Number(c.slice(4)) - 1]} de ${c.slice(0, 4)}` : c)

export function HistoriaProyecto({ consulta, onCargada }: { consulta: string; onCargada?: (h: HistoriaBIP | null) => void }) {
  // La búsqueda elegida y su resultado quedan en la memoria de la sesión (tarda ~20 s: no se repite al volver).
  const [q, setQ] = useMemoria(`historia:q:${consulta}`, consulta)
  const [res] = useMemoria<HistoriaBIP | null>(`historia:res:${q}`, null)
  const [error] = useMemoria<string | null>(`historia:error:${q}`, null, { volatil: true })

  useEffect(() => {
    let vigente = true
    const ya = leerMemoria<HistoriaBIP>(`historia:res:${q}`)
    if (ya) { onCargada?.(ya); return }
    unaVez(`historia:${q}`, () => api.historiaBIP(q))
      .then((r) => { escribirMemoria(`historia:res:${q}`, r); if (vigente) onCargada?.(r) })
      .catch((e: Error) => { escribirMemoria(`historia:error:${q}`, e.message); if (vigente) onCargada?.(null) })
    return () => { vigente = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q])

  if (error) {
    return (
      <section className="tarjeta vidrio" data-tour="historia">
        <h2 className="tarjeta__t">Vida del proyecto</h2>
        <p className="aviso aviso--caja">{error}</p>
      </section>
    )
  }
  if (!res) {
    return (
      <section className="tarjeta vidrio" data-tour="historia" aria-busy="true">
        <h2 className="tarjeta__t">Vida del proyecto</h2>
        <p className="tenue">Buscando en el BIP, Mercado Público y el SEIA. Suele tardar unos 20 segundos; si el Ministerio publicó un corte nuevo del BIP, primero se baja del CKAN y puede tardar unos minutos…</p>
        <div className="riesgo__esqueleto" />
      </section>
    )
  }

  if (res.estado !== 'ok' || !res.proyecto) {
    return (
      <section className="tarjeta vidrio" data-tour="historia">
        <h2 className="tarjeta__t">Vida del proyecto <span className="tenue">BIP</span></h2>
        <p className="texto">{res.mensaje ?? 'No encontré el proyecto en el BIP.'}</p>
        {res.candidatos.length > 0 && (
          <div className="candidatas">
            {res.candidatos.map((c) => (
              <button key={c.codigo_bip} type="button" className="candidata" onClick={() => setQ(c.codigo_bip)}>
                <span>{capitalizar(c.nombre)}</span>
                <span className="nota">
                  <span className="mono">BIP {c.codigo_bip}</span> · {c.desde}–{c.hasta}
                  {c.comuna && ` · ${c.comuna}`}{c.region && ` · ${c.region}`}
                  {c.codigos && c.codigos.length > 1 && ` · ${c.codigos.length} códigos de la misma obra`}
                </span>
              </button>
            ))}
          </div>
        )}
      </section>
    )
  }

  const p = res.proyecto
  const hechos = res.linea_de_tiempo ?? []
  const lic = res.licitaciones ?? []
  const desiertas = lic.filter((l) => /desiert/i.test(l.estado)).length
  const costo = [...p.historial].reverse().find((h) => h.costo_total && h.moneda === 'CLP')?.costo_total ?? null
  const gastado = p.historial.reduce((s, h) => s + (h.moneda === 'CLP' ? h.gastado ?? 0 : 0), 0)

  return (
    <section className="tarjeta vidrio historia" data-tour="historia">
      <div className="riesgo__cabeza">
        <h2 className="tarjeta__t">Vida del proyecto</h2>
        <span className="tenue nota">
          {res.fuente?.url ? <a href={res.fuente.url} target="_blank" rel="noreferrer">BIP oficial (CKAN)</a> : 'BIP'}
          {res.fuente?.corte && <>, corte {corteLegible(res.fuente.corte)}</>}
          {res.fuente?.actualizado_ahora && ' · recién traído'}
          {res.guardada_en && <> · guardada el {fechaCorta(res.guardada_en)}</>}
        </span>
      </div>
      {(res.fuente?.avisos ?? []).map((a) => <p key={a} className="aviso aviso--caja">{a}</p>)}
      <p className="historia__nombre">{capitalizar(p.nombre)}</p>
      <p className="texto">
        <span className="mono">BIP {p.codigo_bip}</span>
        {p.region && ` · ${p.region}`}{p.etapa_actual && ` · etapa actual: ${p.etapa_actual.toLowerCase()}`}
      </p>

      <div className="riesgo__cifras">
        <Cifra t="Años en el BIP" n={`${res.obra?.desde ?? p.desde}–${res.obra?.hasta ?? p.hasta}`} nota={`${(res.obra?.codigos.length ?? 1)} código${(res.obra?.codigos.length ?? 1) > 1 ? 's' : ''} de la misma obra`} />
        <Cifra t="Costo total declarado" n={montoCorto(costo)} nota="último año con costo en pesos" />
        <Cifra t="Gastado a la fecha" n={montoCorto(gastado || null)} nota="suma de lo gastado por año" />
        <Cifra t="Licitaciones encontradas" n={String(lic.length)} nota={desiertas ? `${desiertas} desierta${desiertas > 1 ? 's' : ''}` : 'en Mercado Público'} />
      </div>

      {p.descripcion && <p className="texto historia__desc">{capitalizar(p.descripcion)}</p>}

      <h3 className="historia__t">Historia completa</h3>
      <ol className="linea">
        {hechos.map((h, i) => (
          <li key={`${h.fecha}-${h.referencia}-${i}`} className={`linea__hecho linea__hecho--${h.fuente === 'BIP' ? 'bip' : h.fuente === 'SEIA' ? 'seia' : 'mp'}`}>
            <span className="linea__fecha mono">{h.fecha.slice(0, 10) || '—'}</span>
            <span className="linea__fuente">{h.fuente}</span>
            <span className="linea__texto">
              {h.hecho}
              <span className="nota"> {h.referencia}{h.confianza !== 'confirmada' && ` · ${h.confianza}`}</span>
            </span>
          </li>
        ))}
      </ol>

      {res.obra && res.obra.unidos.length > 0 && (
        <details className="limites historia__unidos">
          <summary>Otros códigos BIP de la misma obra ({res.obra.unidos.length})</summary>
          <ul>
            {res.obra.unidos.map((u) => (
              <li key={u.codigo_bip}><b className="mono">{u.codigo_bip}</b> · {capitalizar(u.nombre)} — {u.relacion} ({u.confianza}). {u.motivo}</li>
            ))}
          </ul>
        </details>
      )}
      {(res.errores_mercado_publico?.length ?? 0) > 0 && (
        <p className="nota">No se pudo consultar parte de Mercado Público: {res.errores_mercado_publico!.join('; ')}</p>
      )}
    </section>
  )
}

function Cifra({ t, n, nota }: { t: string; n: string; nota: string }) {
  return (
    <div className="riesgo__cifra">
      <span className="riesgo__cifra-t">{t}</span>
      <span className="riesgo__cifra-n">{n}</span>
      <span className="nota">{nota}</span>
    </div>
  )
}
