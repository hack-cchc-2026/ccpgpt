import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react'
import { api, type AvanceCliente, type PanelCliente } from '../api.ts'
import { fechaCorta, nombrePropio } from '../formato.ts'
import { BarrasApiladas, Ranking } from '../ui/graficos.tsx'
import type { ClienteAnalizado } from '../ui/seguimiento.ts'
import { ChatCliente } from './ChatCliente.tsx'
import { MarkdownChat } from './MarkdownChat.tsx'

const n0 = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 0 })
const n1 = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 1 })
const pct = (v: number | null | undefined) => (v == null ? 'Sin dato' : `${n1.format(v)} %`)
const num = (v: number | null | undefined) => (v == null ? 'Sin dato' : n1.format(v))
const millones = (v: number) => `$${n0.format(v / 1e6)} MM`

/** Lo que conviene mirar va en el tono del modo; el resto es contexto (regla de ui/graficos.tsx). */
const SERIES = [
  { clave: 'desierta', nombre: 'Desiertas', tono: 'modo' as const },
  { clave: 'adjudicada', nombre: 'Adjudicadas', tono: 'gris' as const },
  { clave: 'otras', nombre: 'Revocadas o sin resolver', tono: 'contorno' as const },
]

/** Paso 4 del expediente: cómo se comporta el organismo comprador, con lo que guardó el análisis en Python. */
export function PasoCliente({ codigo, organismo, ficticia, onGuardado }: {
  codigo: string
  organismo: string
  ficticia: boolean
  /** El análisis se creó o se actualizó. */
  onGuardado: (c: ClienteAnalizado) => void
}) {
  const [datos, setDatos] = useState<{ cliente: ClienteAnalizado; panel: PanelCliente } | null>(null)
  const [cargando, setCargando] = useState(!ficticia)
  const [avance, setAvance] = useState<AvanceCliente | null>(null)
  const [error, setError] = useState<string | null>(null)
  const avisarRef = useRef(onGuardado)
  useEffect(() => { avisarRef.current = onGuardado }, [onGuardado])

  const cargar = useCallback(async () => {
    const r = await api.panelCliente(codigo, organismo)
    if (r.cliente && r.panel) {
      setDatos({ cliente: r.cliente, panel: r.panel })
      avisarRef.current(r.cliente)
    }
  }, [codigo, organismo])

  useEffect(() => {
    if (ficticia) return
    let activo = true
    Promise.all([cargar(), api.avanceCliente(codigo)])
      .then(([, a]) => { if (activo) setAvance(a) })
      .catch((e: Error) => { if (activo) setError(e.message) })
      .finally(() => { if (activo) setCargando(false) })
    return () => { activo = false }
  }, [cargar, codigo, ficticia])

  // Mientras corre, se mira el avance; los gráficos se refrescan a medida que llega el historial.
  const corriendo = avance?.estado === 'corriendo'
  useEffect(() => {
    if (!corriendo) return
    const t = setInterval(() => {
      api.avanceCliente(codigo)
        .then((a) => {
          setAvance(a)
          if (a?.con_metricas) return cargar()
        })
        .catch(() => undefined)
    }, 4000)
    return () => clearInterval(t)
  }, [corriendo, codigo, cargar])

  const analizar = (compradorId?: string) => {
    setError(null)
    setAvance({ estado: 'corriendo' })
    api.analizarCliente(codigo, organismo, compradorId).then(setAvance).catch((e: Error) => {
      setAvance(null)
      setError(e.message)
    })
  }

  if (ficticia) {
    return (
      <section className="tarjeta vidrio">
        <h2 className="tarjeta__t">Análisis del cliente</h2>
        <p className="tenue">Esta es una licitación de ejemplo y su mandante no existe. Abre una real para analizar a su organismo comprador.</p>
      </section>
    )
  }
  if (cargando) {
    return (
      <section className="tarjeta vidrio" aria-busy="true">
        <h2 className="tarjeta__t">Análisis del cliente</h2>
        <div className="riesgo__esqueleto" />
      </section>
    )
  }

  const estado = <EstadoAnalisis avance={avance} error={error} hayDatos={!!datos} onAnalizar={analizar} />
  if (!datos) {
    return (
      <section className="tarjeta vidrio cli-invita">
        <h2 className="tarjeta__t">Conoce a {organismo && organismo !== '—' ? nombrePropio(organismo) : 'tu cliente'} antes de ofertar</h2>
        <p className="texto">
          Revisamos sus licitaciones de obras de los últimos 5 años para mostrarte cuántas adjudica y cuántas deja desiertas,
          cuánto se atrasa en resolver, si amplía los plazos de postulación y qué reclamos tiene por pagos.
        </p>
        {!corriendo && avance?.estado !== 'ambiguo' && (
          <button type="button" className="btn btn--primary" onClick={() => analizar()}>Analizar a este cliente</button>
        )}
        {estado}
        {!corriendo && <p className="nota">Suele tardar entre 1 y 10 minutos. Queda guardado para todos tus proyectos con este cliente.</p>}
      </section>
    )
  }

  const { cliente, panel: p } = datos
  const docUrl = api.urlCliente(codigo, organismo, 'documento')
  return (
    <div className="columna cli">
      <section className="tarjeta vidrio">
        <div className="riesgo__cabeza cli-cab">
          <div>
            <h2 className="tarjeta__t">{nombrePropio(cliente.nombre)}</h2>
            <p className="nota">
              {n0.format(cliente.licitaciones ?? 0)} licitaciones de obras en 5 años · {n0.format(cliente.con_historial ?? 0)} con historial ·
              actualizado el {fechaCorta(cliente.fecha)}{cliente.preliminar ? ' · preliminar' : ''}
            </p>
          </div>
          <div className="cli-cab__acc">
            <a className="btn btn--secondary btn--sm" href={docUrl} download>Descargar documento</a>
            <a className="btn btn--secondary btn--sm" href={api.urlCliente(codigo, organismo, 'planilla')} download>Planilla de licitaciones</a>
            {!corriendo && <button type="button" className="btn btn--secondary btn--sm" onClick={() => analizar()}>Actualizar</button>}
          </div>
        </div>
        {estado}
        <Cifras p={p} />
        {p.patrones.length > 0 && (
          <ul className="cliente-analisis__lista">{p.patrones.map((t) => <li key={t}>{t}</li>)}</ul>
        )}
        {p.sintesis && <p className="nota">{p.sintesis}</p>}
      </section>

      <div className="cli-rejilla">
        <section className="tarjeta vidrio cli-ancho">
          <h2 className="tarjeta__t">Adjudicadas y desiertas, por año de publicación</h2>
          <BarrasApiladas
            series={SERIES}
            filas={p.por_anio.map((a) => ({
              etiqueta: a.anio,
              valores: { adjudicada: a.adjudicada, desierta: a.desierta, otras: a.revocada + a.sin_resolver },
              nota: a.adjudicado_clp ? `${millones(a.adjudicado_clp)} adjudicados` : undefined,
            }))}
          />
        </section>

        <Distribucion titulo="Retraso en resolver" destacar={(i) => i >= 2} tramos={p.atraso.tramos}
          nota={`Días entre la adjudicación programada y la real, en ${n0.format(p.atraso.n ?? 0)} licitaciones.${p.atraso.es_minimo ? ' Es un mínimo: parte de los datos solo trae la última fecha reprogramada.' : ''}`} />
        <Distribucion titulo="Ampliación del plazo de postulación" destacar={(i) => i >= 1} tramos={p.prorroga.n ? p.prorroga.tramos : []}
          vacio="Todavía no hay cronogramas revisados en detalle. Presiona «Actualizar» para bajarlos."
          nota={`Días que se corrió el cierre de ofertas, en ${n0.format(p.prorroga.n ?? 0)} licitaciones revisadas una por una.`} />

        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Reclamos por retraso en pagos</h2>
          {p.pago?.reclamos_pago_12m == null ? <p className="tenue">Mercado Público no informó este dato.</p> : (
            <>
              <div className="cifra-grande">
                <span className="cifra-grande__n">{n0.format(p.pago.reclamos_pago_12m)}</span>
                <span className="tenue">reclamos en los últimos 12 meses</span>
              </div>
              {p.pago.compras_12m ? (
                <p className="texto">{num(p.pago.reclamos_por_100_compras)} por cada 100 compras ({n0.format(p.pago.compras_12m)} en el período).</p>
              ) : null}
              <p className="nota">Cuenta todas las compras del organismo, no solo obras. Mercado Público no publica cuántos días se atrasó cada pago.</p>
            </>
          )}
        </section>
        <Distribucion titulo="Cuántas empresas ofertan" unidad="oferentes" destacar={(i) => i <= 1} tramos={p.oferentes.tramos}
          nota={`Oferentes por licitación, en ${n0.format(p.oferentes.n)} ya cerradas.`} />

        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Qué criterios usa para evaluar</h2>
          <div className="ranking--ancha">
            <Ranking items={p.criterios.frecuentes.slice(0, 6).map((c) => ({
              destacado: /precio|econ[oó]mic/i.test(c.etiqueta) && !/capacidad/i.test(c.etiqueta),
              etiqueta: c.etiqueta.charAt(0).toUpperCase() + c.etiqueta.slice(1), valor: c.n, texto: n0.format(c.n) }))} />
          </div>
          <p className="nota">
            Licitaciones que usan cada criterio, de {n0.format(p.criterios.n ?? 0)}.
            {p.criterios.precio_pct?.n ? ` El precio pesa ${n0.format(p.criterios.precio_pct.mediana ?? 0)} % (mediana).` : ''}
          </p>
        </section>
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Obras que ha vuelto a licitar</h2>
          {(p.relicitaciones.mas_repetidos ?? []).length === 0 ? <p className="tenue">No encontramos obras relicitadas.</p> : (
            <ul className="cli-relicita">
              {p.relicitaciones.mas_repetidos!.slice(0, 4).map((g) => (
                <li key={g.secuencia[0].codigo}>
                  <span>{g.nombre}</span>
                  <small className="tenue">
                    {g.veces} llamados · {g.secuencia.map((s) => `${(s.fecha ?? '').slice(0, 4)} ${(s.estado ?? 'sin estado').split(' ')[0].toLowerCase()}`).join(' → ')}
                  </small>
                </li>
              ))}
            </ul>
          )}
          <p className="nota">{n0.format(p.relicitaciones.objetos_relicitados ?? 0)} obras en total. Un nombre genérico puede juntar obras distintas.</p>
        </section>
      </div>

      <section className="tarjeta vidrio">
        <TablaAnios p={p} />
        <Documento url={docUrl} version={cliente.fecha} />
      </section>

      <ChatCliente codigo={codigo} organismo={organismo} cliente={cliente} />
    </div>
  )
}

function EstadoAnalisis({ avance, error, hayDatos, onAnalizar }: {
  avance: AvanceCliente | null; error: string | null; hayDatos: boolean; onAnalizar: (id?: string) => void
}) {
  if (error) return <p className="aviso aviso--caja" role="alert">{error}</p>
  if (!avance || avance.estado === 'listo') return null
  if (avance.estado === 'ambiguo') {
    return (
      <div className="cli-elegir">
        <p className="texto">Hay más de un organismo con ese nombre. ¿Cuál es tu cliente?</p>
        {(avance.candidatos ?? []).map((c) => (
          <button key={c.id} type="button" className="btn-chip" onClick={() => onAnalizar(c.id)}>{nombrePropio(c.nombre)}</button>
        ))}
      </div>
    )
  }
  if (avance.estado !== 'corriendo') {
    return (
      <p className="aviso aviso--caja" role="alert">
        {avance.mensaje ?? 'El análisis se detuvo.'}{' '}
        <button type="button" className="enlace" onClick={() => onAnalizar()}>Reintentar</button>
      </p>
    )
  }
  const { historial: h, detalle: d, universo: u } = avance
  const faltaHistorial = h && h.listas < h.total
  const [hechas, total] = faltaHistorial ? [h.listas, h.total] : d ? [d.listas, d.total] : [0, 0]
  const texto = !u ? 'Identificando al organismo…'
    : !h ? `Reuniendo sus licitaciones: ${n0.format(u.licitaciones)} hasta ahora`
      : faltaHistorial ? `Revisando el historial: ${n0.format(h.listas)} de ${n0.format(h.total)}`
        : d ? `Revisando los cronogramas de postulación: ${d.listas} de ${d.total}` : 'Terminando…'
  return (
    <div className="cli-avance" role="status">
      <span>{texto}</span>
      <span className="cli-avance__pista"><span style={{ width: `${total ? (hechas / total) * 100 : 4}%` } as CSSProperties} /></span>
      <span className="nota">{hayDatos ? 'Los gráficos se actualizan solos. ' : ''}Puedes seguir usando el panel mientras termina.</span>
    </div>
  )
}

function Cifras({ p }: { p: PanelCliente }) {
  const total = p.por_anio.reduce((s, a) => s + a.total, 0)
  const terminadas = p.desenlaces.adjudicada + p.desenlaces.desierta + p.desenlaces.revocada
  const items = [
    { t: 'Adjudicadas', v: pct(terminadas ? (100 * p.desenlaces.adjudicada) / terminadas : null), d: `${n0.format(p.desenlaces.adjudicada)} de ${n0.format(terminadas)} terminadas` },
    { t: 'Desiertas', v: pct(terminadas ? (100 * p.desenlaces.desierta) / terminadas : null), d: `${n0.format(p.desenlaces.desierta)} de ${n0.format(terminadas)} terminadas` },
    { t: 'Resueltas tarde', v: pct(p.atraso.pct), d: p.atraso.n ? `${n0.format(p.atraso.casos ?? 0)} de ${n0.format(p.atraso.n)}` : 'Sin fechas' },
    { t: 'Amplió la postulación', v: pct(p.prorroga.pct), d: p.prorroga.n ? `${n0.format(p.prorroga.casos ?? 0)} de ${n0.format(p.prorroga.n)} revisadas` : 'Sin revisar aún' },
    { t: 'Reclamos por pago', v: num(p.pago?.reclamos_pago_12m), d: 'En 12 meses, todo el organismo' },
    { t: 'Oferentes', v: num(p.oferentes.mediana), d: 'Mediana por licitación' },
  ]
  return (
    <dl className="cli-cifras" aria-label={`Resumen de ${total} licitaciones`}>
      {items.map((i) => <div key={i.t}><dt>{i.t}</dt><dd>{i.v}</dd><small>{i.d}</small></div>)}
    </dl>
  )
}

function Distribucion({ titulo, tramos, nota, unidad, vacio, destacar }: {
  /** Tramos que piden atención: van en el tono del modo. */
  destacar: (i: number) => boolean
  titulo: string; tramos: { etiqueta: string; n: number }[]; nota: string; unidad?: string; vacio?: string
}) {
  const hay = tramos.some((t) => t.n > 0)
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">{titulo}</h2>
      {hay ? (
        <div className="ranking--ancha">
          <Ranking items={tramos.map((t, i) => ({
            destacado: destacar(i),
            etiqueta: unidad ? `${t.etiqueta} ${t.etiqueta === '1' ? 'oferente' : unidad}` : t.etiqueta, valor: t.n, texto: n0.format(t.n) }))} />
        </div>
      ) : <p className="tenue">{vacio ?? 'No hay datos suficientes.'}</p>}
      {hay && <p className="nota">{nota}</p>}
    </section>
  )
}

function TablaAnios({ p }: { p: PanelCliente }) {
  return (
    <details className="cli-plegable">
      <summary>Ver los datos por año en una tabla</summary>
      <div className="chat-md__tabla" tabIndex={0} role="region" aria-label="Datos por año">
        <table>
          <thead><tr>
            <th scope="col">Año</th>
            {['Licitaciones', 'Adjudicadas', 'Desiertas', 'Revocadas', 'Sin resolver', 'Resueltas tarde', 'Adjudicado'].map((t) => <th key={t} scope="col" className="al-der">{t}</th>)}
          </tr></thead>
          <tbody>
            {p.por_anio.map((a) => (
              <tr key={a.anio}>
                <td>{a.anio}</td>
                {[a.total, a.adjudicada, a.desierta, a.revocada, a.sin_resolver].map((v, i) => <td key={i} className="al-der">{n0.format(v)}</td>)}
                <td className="al-der">{a.n_atraso ? `${n0.format(a.tarde)} de ${n0.format(a.n_atraso)}` : '—'}</td>
                <td className="al-der">{a.adjudicado_clp ? millones(a.adjudicado_clp) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

/** El documento que arma Python: es el mismo que recibe la IA para responder. */
function Documento({ url, version }: { url: string; version: string }) {
  const [abierto, setAbierto] = useState(false)
  const [texto, setTexto] = useState<string | null>(null)
  useEffect(() => {
    if (!abierto) return
    let activo = true
    fetch(url)
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error())))
      .then((t) => { if (activo) setTexto(t) })
      .catch(() => { if (activo) setTexto('No pudimos abrir el documento. Vuelve a intentarlo.') })
    return () => { activo = false }
  }, [abierto, url, version])
  return (
    <details className="cli-plegable" onToggle={(e) => setAbierto(e.currentTarget.open)}>
      <summary>Ver el documento completo del análisis</summary>
      <div className="cli-doc">{texto == null ? <p className="tenue">Abriendo…</p> : <MarkdownChat texto={texto} />}</div>
    </details>
  )
}
