import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, type CliIA, type DecisionRuta, type HistoriaBIP, type ResultadoRiesgo, type EntradaRiesgo, type PlanConsulta } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado } from '../datos/mercado.ts'
import { capitalizar, fechaCorta, montoCorto, nombrePropio } from '../formato.ts'
import { AnalisisRiesgo } from './Riesgo.tsx'
import { HistoriaProyecto } from './HistoriaProyecto.tsx'

/**
 * Input del usuario, según el flujo del agente:
 * 1. Interpretación: el enrutador decide Condición 1 (vida del proyecto) o 2 (dato puntual),
 *    con hasta 3 intentos para entender el pedido.
 * 2. Búsqueda y herramientas: Mercado Público, BIP y SEIA, según la necesidad.
 * 3. Análisis: Output 2 (dato puntual) u Output 1 (presupuesto al presente → modelo predictivo → matriz de riesgo).
 */

const EJEMPLOS = [
  { t: 'Un dato puntual', q: '¿Cuándo cierra la licitación 1048-93-LR26?' },
  { t: 'Toda la vida del proyecto', q: 'Evalúa el proyecto completo de la licitación 9999-31-LP26: historia, presupuesto y riesgo' },
  { t: 'Por nombre de obra', q: 'Quiero el diagnóstico completo de la pavimentación en El Tabo' },
]

const FUENTE = {
  MP: { t: 'Mercado Público', d: 'Licitaciones, fechas, montos y bases' },
  BIP: { t: 'Banco Integrado de Proyectos', d: 'Historia del proyecto antes de licitarse' },
  SEIA: { t: 'SEIA', d: 'Evaluación ambiental, si aplica' },
} as const

const HERRAMIENTA: Record<string, string> = {
  licitacion_descargar: 'Descargar la ficha y los anexos',
  caso_abrir: 'Abrir la licitación para revisarla',
  licitacion_ver: 'Leer el dato pedido',
  dato_validar: 'Validar montos, moneda y fechas',
  proyecto_historial: 'Reconstruir la historia (BIP + Mercado Público + SEIA)',
  licitaciones_buscar: 'Buscar licitaciones relacionadas',
  hallazgos_ver: 'Reunir los hallazgos para tu aprobación',
  seia_expediente: 'Revisar la evaluación ambiental (SEIA)',
  docs_buscar: 'Revisar bases, EETT, itemizado y láminas',
  presupuesto_actualizar: 'Traer el presupuesto al presente (IPMIC)',
  riesgo_hibrido_evaluar: 'Evaluar riesgo, margen y precio de oferta',
  oferta_revisar_admisibilidad: 'Revisar la admisibilidad de tu oferta',
  diagnostico_armar: 'Armar el diagnóstico para decidir si ofertar',
  mercado_consultar: 'Comparar con obras parecidas adjudicadas',
}

const DATO: Record<string, string> = {
  fechas: 'Fechas', monto: 'Monto', estado: 'Estado', garantias: 'Garantías',
  evaluacion: 'Criterios de evaluación', documentos: 'Documentos', licitacion: 'Ficha de la licitación',
  admisibilidad: 'Admisibilidad de la oferta',
}

interface Obra {
  codigo: string
  nombre: string
  organismo: string | null
  monto: number | null
  moneda: string | null
  estado: string | null
  publicacion: string | null
  cierre: string | null
  preguntas: string | null
  visita: string | null
  ruta: string
  ficticia: boolean
}

const OBRAS: Obra[] = [
  ...casosIlustrativos.filter((c) => c.modo === 'ofertante').map((c) => ({
    codigo: c.licitacion.codigo, nombre: c.licitacion.nombre, organismo: c.licitacion.mandante,
    monto: c.licitacion.monto_estimado_clp, moneda: 'CLP', estado: 'Publicada',
    publicacion: c.licitacion.fechas?.publicacion ?? null, cierre: c.licitacion.fechas?.cierre_ofertas ?? null,
    preguntas: c.licitacion.fechas?.cierre_foro ?? null, visita: null, ruta: `/caso/${c.caso}`, ficticia: true,
  })),
  ...mercado.abiertas.map((f) => ({
    codigo: f.codigo, nombre: f.nombre, organismo: f.organismo, monto: f.monto_estimado, moneda: f.moneda,
    estado: f.estado, publicacion: f.fechas.publicacion, cierre: f.fechas.cierre, preguntas: f.fechas.preguntas_fin,
    visita: f.fechas.visita_terreno, ruta: `/licitacion/${f.codigo}`, ficticia: false,
  })),
]

const norm = (s: string) => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
const VACIAS = new Set(['cuentame', 'toda', 'vida', 'proyecto', 'completo', 'completa', 'quiero', 'diagnostico', 'evalua', 'evaluar',
  'historia', 'licitacion', 'cuando', 'cierra', 'analisis', 'integral', 'riesgo', 'presupuesto', 'sobre', 'para', 'obra', 'paso'])

const limpiarConsulta = (s: string) =>
  s.split(/\s+/).filter((w) => w.length >= 3 && !VACIAS.has(norm(w))).join(' ') || s

function buscarObras(ruta: DecisionRuta): Obra[] {
  if (ruta.codigo_mp) {
    const o = OBRAS.find((x) => x.codigo === ruta.codigo_mp)
    return o ? [o] : []
  }
  const palabras = norm(ruta.consulta_proyecto ?? '').split(/\W+/).filter((w) => w.length >= 4 && !VACIAS.has(w))
  if (!palabras.length) return []
  return OBRAS
    .map((o) => ({ o, n: palabras.filter((w) => norm(`${o.nombre} ${o.organismo ?? ''}`).includes(w)).length }))
    .filter((x) => x.n > 0)
    .sort((a, b) => b.n - a.n)
    .slice(0, 4)
    .map((x) => x.o)
}

export function Consulta() {
  const [texto, setTexto] = useState('')
  const [pedido, setPedido] = useState<string | null>(null)
  const [aclaraciones, setAclaraciones] = useState<string[]>([])
  const [respuesta, setRespuesta] = useState('')
  const [plan, setPlan] = useState<PlanConsulta | null>(null)
  const [elegida, setElegida] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pensando, setPensando] = useState(false)
  const [clis, setClis] = useState<CliIA[] | null>(null)
  const [errorClis, setErrorClis] = useState<string | null>(null)
  const recargarClis = useCallback(() => {
    api.clisIA().then((c) => { setClis(c); setErrorClis(null) }).catch((e) => setErrorClis(String(e.message ?? e)))
  }, [])
  useEffect(() => { recargarClis() }, [recargarClis])
  const sinSesion = (clis ?? []).filter((c) => c.instalado && !c.sesion)
  const listas = (clis ?? []).filter((c) => c.sesion)
  const [preferida, setPreferida] = useState<string | null>(null)
  const ia = listas.find((c) => c.id === preferida) ?? listas[0]

  async function interpretar(p: string, acl: string[]) {
    setPensando(true)
    setError(null)
    try {
      const r = await api.consultar(p, acl, ia?.id)
      setPlan(r)
      setElegida(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setPensando(false)
    }
  }

  function enviar(e: FormEvent) {
    e.preventDefault()
    const p = texto.trim()
    if (!p) return
    setPedido(p)
    setAclaraciones([])
    interpretar(p, [])
  }

  function aclarar(e: FormEvent) {
    e.preventDefault()
    const a = respuesta.trim()
    if (!a || !pedido) return
    const acl = [...aclaraciones, a]
    setAclaraciones(acl)
    setRespuesta('')
    interpretar(pedido, acl)
  }

  function reiniciar() {
    setPedido(null); setPlan(null); setAclaraciones([]); setTexto(''); setElegida(null); setError(null)
  }

  const ruta = plan?.plan.ruta
  const preguntando = plan?.plan.accion === 'preguntar_usuario'
  const sinEntender = plan?.plan.accion === 'sin_entender'
  const etapa = !plan || preguntando || sinEntender ? 1 : 3

  return (
    <>
      <section className="encabezado">
        <div>
          <h1>¿Qué necesitas saber?</h1>
          <p>Escribe con tus palabras. El agente entiende si buscas un dato puntual o la historia completa del proyecto, y elige dónde buscar.</p>
        </div>
      </section>

      <ol className="flujo" aria-label="Etapas del agente">
        {['Interpretación del input', 'Búsqueda y herramientas', 'Análisis y resultados'].map((t, i) => (
          <li key={t} className={i + 1 < etapa ? 'hecho' : i + 1 === etapa ? 'actual' : ''}>
            <span className="flujo__n">{i + 1}</span>{t}
          </li>
        ))}
      </ol>

      {!clis && !errorClis ? (
        <section className="tarjeta vidrio"><p className="tenue">Buscando tu app de IA…</p></section>
      ) : !ia ? (
        <section className="tarjeta vidrio sin-ia" data-tour="consulta">
          <h2 className="tarjeta__t">Primero inicia sesión con la IA de tu empresa</h2>
          <p className="texto">
            El agente piensa con la IA que tu empresa ya usa, bajo su contrato de confidencialidad y sin claves de API. Necesita
            una de estas apps de línea de comandos con la sesión de la empresa iniciada:
          </p>
          <div className="ia-logins">
            {sinSesion.map((c) => <LoginIA key={c.id} cli={c} onListo={recargarClis} />)}
          </div>
          {(clis ?? []).filter((c) => !c.instalado).map((c) => (
            <p key={c.id} className="nota">{c.nombre} no está instalada en este equipo.</p>
          ))}
          {errorClis && <p className="nota">No pude revisar qué apps tienes.</p>}
        </section>
      ) : !pedido ? (
        <section className="tarjeta vidrio consulta" data-tour="consulta">
          <form onSubmit={enviar}>
            <textarea
              className="campo consulta__campo"
              rows={3}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
              placeholder="Ej.: ¿Vale la pena ofertar en la reposición del CESFAM de Pan de Azúcar?"
              aria-label="Tu pregunta"
              autoFocus
            />
            <div className="consulta__pie">
              <span className="nota">
                Piensa con{' '}
                {listas.length > 1 ? (
                  <select className="ia-elegir" value={ia.id} onChange={(e) => setPreferida(e.target.value)} aria-label="App de IA">
                    {listas.map((c) => <option key={c.id} value={c.id}>{c.nombre} ({c.cuenta})</option>)}
                  </select>
                ) : <strong>{ia.nombre}</strong>}
                . Puedes dar un código de Mercado Público, un código BIP o el nombre de la obra.
              </span>
              <button className="btn btn--primary" type="submit" disabled={!texto.trim()}>Preguntar</button>
            </div>
          </form>
          {sinSesion.length > 0 && (
            <div className="ia-logins ia-logins--fila">
              {sinSesion.map((c) => <LoginIA key={c.id} cli={c} onListo={recargarClis} compacto />)}
            </div>
          )}
          <div className="consulta__ejemplos">
            {EJEMPLOS.map((x) => (
              <button key={x.q} type="button" className="ejemplo" onClick={() => setTexto(x.q)}>
                <span className="tenue">{x.t}</span>
                <span>{x.q}</span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <div className="consulta-hilo">
          <div className="burbuja burbuja--usuario">{pedido}</div>
          {aclaraciones.map((a, i) => (
            <div key={i} className="burbuja-par">
              <div className="burbuja burbuja--usuario">{a}</div>
            </div>
          ))}

          {plan?.aviso_ia && !pensando && (preguntando || sinEntender) && <p className="nota">{plan.aviso_ia}</p>}
          {pensando && <p className="tenue consulta__pensando">{ia?.nombre ?? 'El agente'} está interpretando tu pedido…</p>}
          {error && <p className="aviso aviso--caja">{error}</p>}

          {plan && preguntando && !pensando && (
            <section className="tarjeta vidrio">
              <h2 className="tarjeta__t">Necesito un dato más <span className="tenue">intento {plan.intento} de {plan.max_aclaraciones + 1}</span></h2>
              <p className="texto">{plan.plan.ruta.pregunta_usuario}</p>
              <form className="consulta__aclarar" onSubmit={aclarar}>
                <input className="campo" value={respuesta} onChange={(e) => setRespuesta(e.target.value)} placeholder="Tu respuesta" aria-label="Tu respuesta" autoFocus />
                <button className="btn btn--primary" type="submit" disabled={!respuesta.trim()}>Responder</button>
              </form>
            </section>
          )}

          {plan && sinEntender && !pensando && (
            <section className="tarjeta vidrio">
              <h2 className="tarjeta__t">No logré entender el pedido</h2>
              <p className="texto">Después de 3 intentos sigo sin saber qué obra o licitación buscas, así que no busqué nada. Empieza de nuevo con un código o el tipo de obra y el lugar, por ejemplo «CESFAM de Pan de Azúcar».</p>
            </section>
          )}

          {plan && ruta && !preguntando && !sinEntender && !pensando && (
            <Resultado plan={plan} ruta={ruta} elegida={elegida} onElegir={setElegida} pregunta={[pedido, ...aclaraciones].filter(Boolean).join('\n')} ia={ia} />
          )}

          <button type="button" className="btn btn--secondary btn--sm consulta__nueva" onClick={reiniciar}>Nueva consulta</button>
        </div>
      )}
    </>
  )
}

function Resultado({ plan, ruta, elegida, onElegir, pregunta, ia }: { plan: PlanConsulta; ruta: DecisionRuta; elegida: string | null; onElegir: (c: string) => void; pregunta: string; ia?: CliIA }) {
  // Simulación directa: la constructora dio un monto sin licitación; no se busca obra.
  const simulacion = plan.plan.accion === 'output_1_simulacion_ofertante' && !!ruta.monto_clp
  const candidatas = useMemo(() => (simulacion ? [] : buscarObras(ruta)), [ruta, simulacion])
  const obra = simulacion ? null : (elegida ? OBRAS.find((o) => o.codigo === elegida) : null) ?? (candidatas.length === 1 || ruta.codigo_mp ? candidatas[0] : null) ?? null
  const c1 = ruta.condicion === 'condicion_1_vida_proyecto'
  // undefined = aún cargando; null = sin historia
  const [historia, setHistoria] = useState<HistoriaBIP | null | undefined>(undefined)
  // El primer cálculo de riesgo (con los supuestos por defecto); mover los controles no reescribe la respuesta.
  const [riesgo, setRiesgo] = useState<ResultadoRiesgo | null | undefined>(undefined)
  const guardarRiesgo = useCallback((r: ResultadoRiesgo | null) => setRiesgo((previo) => (previo === undefined ? r : previo)), [])
  const esperaHistoria = c1 && !simulacion && (!!obra || candidatas.length === 0)
  const esperaRiesgo = c1 && (!!obra || simulacion)
  const listo = (!!obra || candidatas.length === 0) && (!esperaHistoria || historia !== undefined) && (!esperaRiesgo || riesgo !== undefined)
  const contexto = useMemo(() => JSON.stringify({
    interpretacion: { condicion: ruta.condicion, dato_solicitado: ruta.dato_solicitado, obra_buscada: ruta.consulta_proyecto, codigo_mp: ruta.codigo_mp, codigo_bip: ruta.codigo_bip },
    licitacion_en_panel: obra ?? null,
    analisis_de_riesgo: riesgo ? {
      veredicto: riesgo.semaforo_integrado,
      presupuesto_al_presente: riesgo.presupuesto_al_presente && {
        monto_publicado_clp: riesgo.monto_publicado_clp, monto_actualizado_clp: riesgo.presupuesto_al_presente.monto_actualizado_clp,
        variacion_pct: riesgo.presupuesto_al_presente.delta_pct, desde: riesgo.presupuesto_al_presente.fecha_base_usada, hasta: riesgo.presupuesto_al_presente.fecha_destino_usada,
      },
      riesgo_de_quedar_desierta: { probabilidad: riesgo.desierta_m7.probabilidad, nivel: riesgo.desierta_m7.nivel, veces_la_tasa_base: riesgo.desierta_m7.veces_tasa_base, mandante_conocido_por_el_modelo: riesgo.desierta_m7.unidad_conocida },
      supuestos: { oferta_clp: riesgo.parametros_simulacion.oferta_evaluada_clp, costo_esperado_clp: riesgo.parametros_simulacion.costo_esperado_base_clp, plazo_meses: riesgo.parametros_simulacion.plazo_meses, contrato: riesgo.parametros_simulacion.tipo_contrato, competidores_esperados: riesgo.parametros_simulacion.n_competidores_esperados },
      margen_simulado: { esperado_pct: riesgo.monte_carlo_oferta.margen_esperado_pct, p10_pct: riesgo.monte_carlo_oferta.margen_p10_pct, p90_pct: riesgo.monte_carlo_oferta.margen_p90_pct, prob_perdida_pct: riesgo.monte_carlo_oferta.prob_perdida_pct },
      probabilidad_de_ganar: riesgo.probabilidad_ganar,
      valor_esperado: riesgo.valor_esperado_oferta,
      precio_recomendado: riesgo.recomendaciones_precio,
      factores_que_mas_mueven_el_margen: riesgo.monte_carlo_oferta.tornado_spearman.slice(0, 3).map((f) => f.descripcion),
      advertencias_del_modelo: riesgo.advertencias,
    } : null,
    historia_bip: historia && historia.estado === 'ok' ? {
      licitaciones_en_mercado_publico: {
        total: historia.licitaciones?.length ?? 0,
        desiertas: historia.licitaciones?.filter((l) => /desiert/i.test(l.estado)).length ?? 0,
        lista: historia.licitaciones?.slice(0, 25).map((l) => ({ codigo: l.codigo, nombre: l.nombre, estado: l.estado, publicada: l.fecha_publicacion, monto: l.monto, confianza: l.confianza })),
      },
      proyecto: historia.proyecto && {
        codigo_bip: historia.proyecto.codigo_bip, nombre: historia.proyecto.nombre, region: historia.proyecto.region,
        etapa_actual: historia.proyecto.etapa_actual, desde: historia.proyecto.desde, hasta: historia.proyecto.hasta,
        instituciones: historia.proyecto.instituciones, contrato_vigente_clp: historia.proyecto.contrato_vigente_clp,
        descripcion: historia.proyecto.descripcion?.slice(0, 600),
      },
      otros_codigos_de_la_obra: historia.obra?.codigos,
      linea_de_tiempo: historia.linea_de_tiempo?.slice(-30),
    } : historia ? { estado: historia.estado, mensaje: historia.mensaje, candidatos: historia.candidatos.slice(0, 5) } : null,
  }), [ruta, obra, historia, riesgo])

  return (
    <>
      {ia && listo && <Respuesta key={contexto} ia={ia} pregunta={pregunta} contexto={contexto} />}

      <section className="tarjeta vidrio entendi">
        <div className="riesgo__cabeza">
          <h2 className="tarjeta__t">Así entendí tu pedido</h2>
          <span className={`condicion condicion--${c1 ? 'uno' : 'dos'}`}>{c1 ? 'Condición 1 · Toda la vida del proyecto' : 'Condición 2 · Dato específico'}</span>
        </div>
        <p className="texto">{ruta.motivo}</p>
        <p className="nota">
          {plan.interpretado_por ? `Interpretado por ${plan.interpretado_por}, con la cuenta de tu empresa.` : 'Interpretado con reglas.'}
          {plan.aviso_ia && ` ${plan.aviso_ia}`}
        </p>
        <dl className="entendi__datos">
          {ruta.codigo_mp && <div><dt>Licitación</dt><dd className="mono">{ruta.codigo_mp}</dd></div>}
          {ruta.codigo_bip && <div><dt>Código BIP</dt><dd className="mono">{ruta.codigo_bip}</dd></div>}
          {!ruta.codigo_mp && !ruta.codigo_bip && ruta.consulta_proyecto && <div><dt>Obra buscada</dt><dd>{limpiarConsulta(ruta.consulta_proyecto)}</dd></div>}
          {ruta.dato_solicitado && <div><dt>Dato pedido</dt><dd>{DATO[ruta.dato_solicitado] ?? ruta.dato_solicitado}</dd></div>}
          {ruta.modo && <div><dt>Te ves como</dt><dd>{ruta.modo === 'ofertante' ? 'Constructora' : 'Mandante'}</dd></div>}
        </dl>
      </section>

      <section className="tarjeta vidrio">
        <h2 className="tarjeta__t">Dónde busca y qué hace</h2>
        <div className="fuentes">
          {(['MP', 'BIP', 'SEIA'] as const).map((f) => {
            const usa = ruta.fuentes.includes(f)
            return (
              <div key={f} className={`fuente${usa ? ' fuente--usa' : ''}`}>
                <b>{FUENTE[f].t}</b>
                <span className="nota">{usa ? FUENTE[f].d : 'No hace falta para este pedido'}</span>
              </div>
            )
          })}
        </div>
        <ol className="pasos-agente">
          {plan.plan.pasos.map((p, i) => (
            <li key={`${p.herramienta}-${i}`}>
              <span className="pasos-agente__t">{HERRAMIENTA[p.herramienta] ?? p.herramienta}</span>
              <span className="nota">{p.motivo}</span>
            </li>
          ))}
        </ol>
      </section>

      {!obra && candidatas.length > 1 && (
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">¿Cuál de estas obras?</h2>
          <div className="candidatas">
            {candidatas.map((o) => (
              <button key={o.codigo} type="button" className="candidata" onClick={() => onElegir(o.codigo)}>
                <span>{capitalizar(o.nombre)}</span>
                <span className="nota"><span className="mono">{o.codigo}</span> · {nombrePropio(o.organismo ?? '')} · {montoCorto(o.monto)}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {simulacion && <Simulacion ruta={ruta} onRiesgo={guardarRiesgo} />}

      {!simulacion && !obra && candidatas.length === 0 && (c1
        ? (
          <>
            <HistoriaProyecto consulta={ruta.codigo_bip ?? limpiarConsulta(ruta.consulta_proyecto ?? '')} onCargada={setHistoria} />
            <p className="nota nota--fuente">El análisis de presupuesto y riesgo se activa cuando el proyecto tiene una licitación abierta con monto publicado.</p>
          </>
        )
        : <PideleATuIA ruta={ruta} motivo="No encontré la obra en las licitaciones guardadas en este equipo." />)}

      {obra && (c1 ? <Output1 obra={obra} ruta={ruta} onHistoria={setHistoria} onRiesgo={guardarRiesgo} /> : <Output2 obra={obra} dato={ruta.dato_solicitado} ruta={ruta} />)}
    </>
  )
}

/** Meses entre «AAAA-MM» y hoy (mínimo 0). */
function mesesHastaHoy(fecha: string | null | undefined): number | null {
  const m = /^(\d{4})-(\d{2})$/.exec(fecha ?? '')
  if (!m) return null
  const hoy = new Date()
  return Math.max(0, (hoy.getFullYear() - Number(m[1])) * 12 + hoy.getMonth() + 1 - Number(m[2]))
}

/** Output 1 sin licitación: presupuesto al presente y riesgo con el monto que dio la constructora. */
function Simulacion({ ruta, onRiesgo }: { ruta: DecisionRuta; onRiesgo?: (r: ResultadoRiesgo | null) => void }) {
  const base = useMemo<EntradaRiesgo>(() => ({
    codigo: 'SIMULACION', monto: ruta.monto_clp ?? null, moneda: 'CLP', organismo: ruta.institucion ?? null,
    nombre: ruta.consulta_proyecto ?? 'Obra simulada', publicacion: null, rezago_meses: mesesHastaHoy(ruta.fecha_base) ?? undefined,
  }), [ruta])
  return (
    <>
      <section className="tarjeta vidrio output" data-tour="output">
        <span className="output__etiqueta">Output 1 · Simulación para tu oferta</span>
        <h2 className="tarjeta__t">Obra de {montoCorto(ruta.monto_clp ?? null)}</h2>
        <p className="texto">
          {ruta.fecha_base ? `Precios de ${ruta.fecha_base}` : 'Sin fecha de los precios: se supone un rezago de 12 meses'}
          {ruta.institucion && ` · ${ruta.institucion}`} · sin licitación abierta
        </p>
      </section>
      <AnalisisRiesgo base={base} onResultado={onRiesgo} />
    </>
  )
}

/** Output 2: respuesta directa al dato puntual, sin análisis pesado. */
function Output2({ obra, dato, ruta }: { obra: Obra; dato: string | null; ruta: DecisionRuta }) {
  const filas: [string, string][] = (() => {
    switch (dato) {
      case 'fechas': return [
        ['Cierre de ofertas', fechaCorta(obra.cierre, true)], ['Cierre de preguntas', fechaCorta(obra.preguntas, true)],
        ['Visita a terreno', fechaCorta(obra.visita, true)], ['Publicación', fechaCorta(obra.publicacion, true)],
      ]
      case 'monto': return [['Monto estimado', obra.monto ? montoCorto(obra.monto) : 'No publicado'], ['Moneda', obra.moneda ?? '—']]
      case 'estado': return [['Estado', obra.estado ?? '—'], ['Cierre de ofertas', fechaCorta(obra.cierre, true)]]
      default: return [
        ['Mandante', nombrePropio(obra.organismo ?? '—')], ['Monto estimado', obra.monto ? montoCorto(obra.monto) : 'No publicado'],
        ['Cierre de ofertas', fechaCorta(obra.cierre, true)], ['Estado', obra.estado ?? '—'],
      ]
    }
  })()
  const enBases = dato === 'garantias' || dato === 'evaluacion' || dato === 'documentos'

  return (
    <section className="tarjeta vidrio output" data-tour="output">
      <span className="output__etiqueta">Output 2 · Dato específico</span>
      <h2 className="tarjeta__t">{capitalizar(obra.nombre)}</h2>
      {enBases ? (
        <p className="texto">Este dato está dentro de las bases, no en la ficha. La IA de tu empresa lo lee de los anexos y te trae la cita exacta.</p>
      ) : (
        <dl className="datos">{filas.map(([t, v]) => <div key={t}><dt>{t}</dt><dd>{v}</dd></div>)}</dl>
      )}
      <div className="output__acciones">
        <Link to={obra.ruta} className="btn btn--secondary btn--sm">Ver ficha completa</Link>
        {enBases && <CopiarPedido texto={pedidoIA(ruta, obra)} />}
      </div>
      {obra.ficticia && <p className="nota">Datos de ejemplo.</p>}
    </section>
  )
}

/** Output 1: presupuesto al presente → modelo predictivo → matriz de riesgo, más la historia del proyecto. */
function Output1({ obra, ruta, onHistoria, onRiesgo }: { obra: Obra; ruta: DecisionRuta; onHistoria?: (h: HistoriaBIP | null) => void; onRiesgo?: (r: ResultadoRiesgo | null) => void }) {
  const base = useMemo<EntradaRiesgo>(() => ({
    codigo: obra.codigo, monto: obra.monto, moneda: obra.moneda, organismo: obra.organismo, nombre: obra.nombre, publicacion: obra.publicacion,
  }), [obra])
  return (
    <>
      <section className="tarjeta vidrio output" data-tour="output">
        <span className="output__etiqueta">Output 1 · Resultado del análisis</span>
        <h2 className="tarjeta__t">{capitalizar(obra.nombre)}</h2>
        <p className="texto">
          <span className="mono">{obra.codigo}</span> · {nombrePropio(obra.organismo ?? '')} · {obra.monto ? montoCorto(obra.monto) : 'monto no publicado'}
          {obra.ficticia && ' · datos de ejemplo'}
        </p>
        <ol className="cadena">
          <li><b>Datos actuales</b><span className="nota">Índices INE de materiales (IPMIC)</span></li>
          <li><b>Actualizar presupuesto</b><span className="nota">Al último mes publicado</span></li>
          <li><b>Modelo predictivo</b><span className="nota">Regresión logística + Monte Carlo</span></li>
          <li><b>Matriz de riesgo</b><span className="nota">Valor esperado por precio ofertado</span></li>
        </ol>
        <div className="output__acciones">
          <Link to={obra.ruta} className="btn btn--secondary btn--sm">Abrir la licitación</Link>
        </div>
      </section>

      <AnalisisRiesgo base={base} onResultado={onRiesgo} />

      <HistoriaProyecto consulta={ruta.codigo_bip ?? obra.nombre} onCargada={onHistoria} />
    </>
  )
}

function pedidoIA(ruta: DecisionRuta, obra?: Obra) {
  const id = obra?.codigo ?? ruta.codigo_mp ?? (ruta.codigo_bip ? `BIP ${ruta.codigo_bip}` : ruta.consulta_proyecto ?? 'la obra')
  if (ruta.condicion === 'condicion_1_vida_proyecto') return `Reconstruye toda la vida del proyecto ${id}: BIP, licitaciones en Mercado Público y SEIA.`
  return `En la licitación ${id}, ¿qué dicen las bases sobre ${DATO[ruta.dato_solicitado ?? ''] ?? 'esto'}? Cita la página.`
}

function PideleATuIA({ ruta, obra, motivo }: { ruta: DecisionRuta; obra?: Obra; motivo: string }) {
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Pídeselo a la IA de tu empresa</h2>
      <p className="texto">{motivo}</p>
      <div className="ia-pedido">
        <span>«{pedidoIA(ruta, obra)}»</span>
        <CopiarPedido texto={pedidoIA(ruta, obra)} />
      </div>
      <p className="nota"><Link to="/conectar" className="enlace-texto">¿Aún no conectas la IA de tu empresa?</Link></p>
    </section>
  )
}

function CopiarPedido({ texto }: { texto: string }) {
  const [hecho, setHecho] = useState(false)
  return (
    <button
      type="button"
      className="btn btn--secondary btn--sm"
      onClick={() => navigator.clipboard?.writeText(texto).then(() => { setHecho(true); setTimeout(() => setHecho(false), 1600) })}
    >
      {hecho ? 'Copiado' : 'Copiar pedido'}
    </button>
  )
}

/** Inicia sesión en Claude o ChatGPT con la cuenta de la empresa, sin salir del panel. */
function LoginIA({ cli, onListo, compacto }: { cli: CliIA; onListo: () => void; compacto?: boolean }) {
  const [fase, setFase] = useState<'inicio' | 'abriendo' | 'esperando' | 'error'>('inicio')
  const [url, setUrl] = useState<string | null>(null)
  const [codigo, setCodigo] = useState('')
  const [mensaje, setMensaje] = useState('')
  const pideCodigo = cli.id === 'claude-code'

  useEffect(() => {
    if (fase !== 'esperando') return
    const id = setInterval(() => {
      api.estadoLoginIA(cli.id).then((e) => {
        if (e.estado === 'listo') { clearInterval(id); onListo() }
        else if (e.estado === 'error') { clearInterval(id); setFase('error'); setMensaje(e.mensaje ?? 'No se pudo iniciar sesión.') }
      }).catch(() => {})
    }, 1500)
    return () => clearInterval(id)
  }, [fase, cli.id, onListo])

  async function empezar() {
    setFase('abriendo'); setMensaje('')
    try {
      const e = await api.loginIA(cli.id)
      if (e.estado === 'listo') return onListo()
      if (e.estado === 'error') { setFase('error'); setMensaje(e.mensaje ?? 'No se pudo iniciar sesión.'); return }
      setUrl(e.url); setFase('esperando')
    } catch (err) { setFase('error'); setMensaje((err as Error).message) }
  }

  async function enviarCodigo(e: FormEvent) {
    e.preventDefault()
    if (!codigo.trim()) return
    try { await api.codigoLoginIA(cli.id, codigo); setCodigo(''); setMensaje('Verificando…') }
    catch (err) { setMensaje((err as Error).message) }
  }

  if (fase === 'inicio' || fase === 'abriendo') {
    return (
      <button type="button" className={compacto ? 'btn btn--secondary btn--sm' : 'btn btn--primary'} onClick={empezar} disabled={fase === 'abriendo'}>
        {fase === 'abriendo' ? 'Abriendo…' : `Iniciar sesión con ${cli.nombre}`}
      </button>
    )
  }
  return (
    <div className="login-ia">
      <strong>{cli.nombre}</strong>
      {fase === 'error' ? (
        <>
          <p className="nota">{mensaje}</p>
          <button type="button" className="btn btn--secondary btn--sm" onClick={empezar}>Reintentar</button>
        </>
      ) : (
        <>
          <p className="texto">
            Se abrió la página de {cli.nombre} en tu navegador. Entra con la cuenta de la empresa y autoriza el acceso.
            {url && <> Si no se abrió, <a href={url} target="_blank" rel="noreferrer" className="enlace-texto">ábrela aquí</a>.</>}
          </p>
          {pideCodigo && (
            <form className="login-ia__codigo" onSubmit={enviarCodigo}>
              <input className="campo" value={codigo} onChange={(e) => setCodigo(e.target.value)} placeholder="Pega aquí el código que te muestra Claude" aria-label="Código de Claude" />
              <button className="btn btn--primary btn--sm" type="submit" disabled={!codigo.trim()}>Confirmar</button>
            </form>
          )}
          {mensaje && <p className="nota">{mensaje}</p>}
        </>
      )}
    </div>
  )
}

/** La IA de la empresa redacta la respuesta a la pregunta con los datos que encontró el agente. */
function Respuesta({ ia, pregunta, contexto }: { ia: CliIA; pregunta: string; contexto: string }) {
  const [texto, setTexto] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let vigente = true
    api.responderIA(ia.id, pregunta, contexto)
      .then((r) => { if (vigente) setTexto(r.respuesta) })
      .catch((e: Error) => { if (vigente) setError(e.message) })
    return () => { vigente = false }
  }, [ia.id, pregunta, contexto])
  return (
    <section className="tarjeta vidrio respuesta-ia" aria-live="polite">
      <div className="riesgo__cabeza">
        <h2 className="tarjeta__t">Respuesta</h2>
        <span className="nota">{ia.nombre} · {ia.cuenta}</span>
      </div>
      {error ? <p className="nota">{error}</p>
        : texto == null ? <p className="tenue">{ia.nombre} está escribiendo la respuesta con lo que encontró el agente…</p>
        : texto.split(/\n{2,}/).map((p, i) => <p key={i} className="texto respuesta-ia__p">{p}</p>)}
      {texto && <p className="nota">Redactada solo con los datos de abajo, con los supuestos por defecto del análisis de riesgo. La decisión de postular es de tu empresa.</p>}
    </section>
  )
}
