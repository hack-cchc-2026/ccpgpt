import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, type CliIA, type DecisionRuta, type HistoriaBIP, type PreparacionRevision, type ResultadoRiesgo, type TrabajoRevision, type EntradaRiesgo, type PlanConsulta, type MemoriaLicitacion } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado } from '../datos/mercado.ts'
import { capitalizar, fechaCorta, montoCorto, nombrePropio } from '../formato.ts'
import { AnalisisRiesgo } from './Riesgo.tsx'
import { HistoriaProyecto } from './HistoriaProyecto.tsx'
import { escribirMemoria, leerMemoria, unaVez, useMemoria } from '../ui/memoria.ts'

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

// Pedido de revisión: «revisa las bases de…», «analiza la licitación…» o «revisa 558836-7-LP26».
const PIDE_REVISION = new RegExp([
  String.raw`\b(revis\w*|analiz\w*|le[eé]\w*|estudi\w*)\b[\s\S]*\b(bases|anexos|eett|especificaciones|documentos|itemizado)\b`,
  String.raw`\b(revis\w*|analiz\w*|audit\w*|chequea\w*)\b[\s\S]{0,40}(\blicitaci[oó]n\b|\b\d{1,7}-\d{1,4}-[a-z]{1,2}\d{2}\b)`,
  String.raw`\bhallazgos?\b`,
].join('|'), 'i')

export function Consulta() {
  // Todo vive en la memoria de la sesión: cambiar de menú o recargar no borra la consulta.
  const [texto, setTexto] = useMemoria('consulta:texto', '')
  const [pedido, setPedido] = useMemoria<string | null>('consulta:pedido', null)
  const [aclaraciones, setAclaraciones] = useMemoria<string[]>('consulta:aclaraciones', [])
  const [respuesta, setRespuesta] = useMemoria('consulta:aclaracion', '')
  const [plan, setPlan] = useMemoria<PlanConsulta | null>('consulta:plan', null)
  const [elegida, setElegida] = useMemoria<string | null>('consulta:elegida', null)
  const [error, setError] = useMemoria<string | null>('consulta:error', null)
  const [pensando, setPensando] = useMemoria('consulta:pensando', false, { volatil: true })
  const [clis, setClis] = useMemoria<CliIA[] | null>('ia:clis', null, { volatil: true })
  const [errorClis, setErrorClis] = useState<string | null>(null)
  const recargarClis = useCallback(() => {
    api.clisIA().then((c) => { setClis(c); setErrorClis(null) }).catch((e) => setErrorClis(String(e.message ?? e)))
  }, [setClis])
  useEffect(() => { recargarClis() }, [recargarClis])
  const sinSesion = (clis ?? []).filter((c) => c.instalado && !c.sesion)
  const listas = (clis ?? []).filter((c) => c.sesion)
  const [preferida, setPreferida] = useMemoria<string | null>('ia:preferida', null)
  const ia = listas.find((c) => c.id === preferida) ?? listas[0]

  async function interpretar(p: string, acl: string[]) {
    setPensando(true)
    setError(null)
    try {
      const r = await unaVez(`consulta:${p}|${acl.join('|')}`, () => api.consultar(p, acl, ia?.id))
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

  // Si se recargó la pestaña a mitad de una interpretación, se retoma.
  useEffect(() => {
    if (pedido && !plan && !pensando && !error && ia) interpretar(pedido, aclaraciones)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ia?.id])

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
  // Cualquier código de Mercado Público: si no está entre las licitaciones cargadas en el panel, se baja la
  // ficha pública en vivo (la misma que usa la revisión de bases, compartida en la memoria de la sesión).
  const codigoMP = simulacion ? null : ruta.codigo_mp ?? null
  const [ficha, setFicha] = useMemoria<PreparacionRevision | null>(`revision:${codigoMP}:prep`, null)
  const [errorFicha, setErrorFicha] = useMemoria<string | null>(`ficha-error:${codigoMP}`, null, { volatil: true })
  useEffect(() => {
    if (!codigoMP || ficha) return
    unaVez(`revision:${codigoMP}:prep`, () => api.prepararRevision(codigoMP)).then(setFicha).catch((e: Error) => setErrorFicha(e.message))
  }, [codigoMP, ficha, setFicha, setErrorFicha])
  const buscandoFicha = !!codigoMP && !ficha && !errorFicha
  const candidatas = useMemo(() => {
    if (simulacion) return []
    const base = buscarObras(ruta)
    if (base.length || !codigoMP || !ficha) return base
    return [{
      codigo: ficha.codigo, nombre: ficha.nombre ?? ficha.codigo, organismo: ficha.mandante, monto: ficha.monto_clp ?? null, moneda: 'CLP',
      estado: ficha.estado ?? '', publicacion: ficha.publicacion ?? null, cierre: ficha.cierre, preguntas: ficha.cierre_foro ?? null,
      visita: null, ruta: `/caso/${ficha.codigo}`, ficticia: false,
    } satisfies Obra]
  }, [ruta, codigoMP, ficha, simulacion])
  const obra = simulacion ? null : (elegida ? OBRAS.find((o) => o.codigo === elegida) : null) ?? (candidatas.length === 1 || ruta.codigo_mp ? candidatas[0] : null) ?? null
  const c1 = ruta.condicion === 'condicion_1_vida_proyecto'
  // ¿Revisar a fondo o responder un dato? Lo decide la IA de la empresa al interpretar el pedido
  // (plan.intencion); las palabras clave solo quedan de respaldo para respuestas guardadas sin ese campo.
  // Y desde cualquier respuesta sobre una licitación se puede pasar a la revisión con un botón.
  const codigoRevision = ruta.codigo_mp ?? obra?.codigo ?? null
  const [aRevision, setARevision] = useMemoria(`revision-pedida:${pregunta}`, false)
  const pideRevision = aRevision || (plan.intencion ? plan.intencion === 'revisar' : PIDE_REVISION.test(pregunta))
  // undefined = aún cargando; null = sin historia
  const [historia, setHistoria] = useState<HistoriaBIP | null | undefined>(undefined)
  // El primer cálculo de riesgo (con los supuestos por defecto); mover los controles no reescribe la respuesta.
  const [riesgo, setRiesgo] = useState<ResultadoRiesgo | null | undefined>(undefined)
  const guardarRiesgo = useCallback((r: ResultadoRiesgo | null) => setRiesgo((previo) => (previo === undefined ? r : previo)), [])
  const esperaHistoria = c1 && !simulacion && (!!obra || candidatas.length === 0)
  const esperaRiesgo = c1 && (!!obra || simulacion)
  const listo = !buscandoFicha && (!!obra || candidatas.length === 0) && (!esperaHistoria || historia !== undefined) && (!esperaRiesgo || riesgo !== undefined)
  const contexto = useMemo(() => JSON.stringify({
    interpretacion: { condicion: ruta.condicion, dato_solicitado: ruta.dato_solicitado, obra_buscada: ruta.consulta_proyecto, codigo_mp: ruta.codigo_mp, codigo_bip: ruta.codigo_bip },
    licitacion_en_panel: obra ?? null,
    ficha_publica_mercado_publico: ficha?.ficha ? JSON.stringify(ficha.ficha).slice(0, 12000) : null,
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
      fuente: { base: 'BIP oficial del Ministerio de Desarrollo Social (CKAN)', corte: historia.fuente?.corte, avisos_que_debes_mencionar: historia.fuente?.avisos ?? [] },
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
  }), [ruta, obra, ficha, historia, riesgo])
  const claveRespuesta = `${ia?.id}|${pregunta}|${obra?.codigo ?? ruta.codigo_bip ?? ruta.consulta_proyecto ?? ''}`

  return (
    <>
      {ia && !pideRevision && (listo || leerMemoria(`respuesta:${claveRespuesta}`) != null) && (
        <Respuesta clave={claveRespuesta} ia={ia} pregunta={pregunta} contexto={contexto} codigoMP={obra && !obra.ficticia ? obra.codigo : null} consultaId={plan.consulta_id} />
      )}
      {ia && !pideRevision && codigoRevision && (
        <div className="revision-oferta">
          <span className="tenue">¿Quieres que {ia.nombre} revise a fondo esta licitación: bases, garantías, multas y requisitos, con la página de cada hallazgo?</span>
          <button className="btn btn--secondary btn--sm" onClick={() => setARevision(true)}>Revisar las bases</button>
        </div>
      )}
      {pideRevision && codigoRevision && ia && <RevisionBases key={codigoRevision} codigo={codigoRevision} ia={ia} pedido={pregunta} consultaId={plan.consulta_id} />}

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
      {!pideRevision && buscandoFicha && (
        <section className="tarjeta vidrio" aria-busy="true">
          <h2 className="tarjeta__t">Buscando <span className="mono">{codigoMP}</span> en Mercado Público…</h2>
          <p className="tenue">Bajando la ficha pública: monto, fechas, garantías y criterios.</p>
        </section>
      )}
      {!simulacion && !pideRevision && !buscandoFicha && !obra && candidatas.length === 0 && (c1
        ? (
          <>
            <HistoriaProyecto consulta={ruta.codigo_bip ?? limpiarConsulta(ruta.consulta_proyecto ?? '')} onCargada={setHistoria} />
            <p className="nota nota--fuente">El análisis de presupuesto y riesgo se activa cuando el proyecto tiene una licitación abierta con monto publicado.</p>
          </>
        )
        : <PideleATuIA ruta={ruta} motivo={errorFicha ? `Mercado Público no devolvió la licitación ${codigoMP}: ${errorFicha}` : 'No encontré la obra en las licitaciones guardadas en este equipo.'} />)}

      {!pideRevision && obra && (c1 ? <Output1 obra={obra} ruta={ruta} onHistoria={setHistoria} onRiesgo={guardarRiesgo} /> : <Output2 obra={obra} dato={ruta.dato_solicitado} ruta={ruta} />)}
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
function Respuesta({ clave, ia, pregunta, contexto, codigoMP, consultaId }: { clave: string; ia: CliIA; pregunta: string; contexto: string; codigoMP: string | null; consultaId?: number }) {
  // La respuesta queda en la memoria de la sesión (cambiar de menú no la borra) y en la memoria del agente
  // (estado/memoria.sqlite): la misma pregunta con los mismos datos no se le vuelve a pedir a la IA.
  const [texto] = useMemoria<string | null>(`respuesta:${clave}`, null)
  const [meta] = useMemoria<{ guardada_en?: string; con_memoria?: boolean } | null>(`respuesta-meta:${clave}`, null)
  const [error] = useMemoria<string | null>(`respuesta-error:${clave}`, null, { volatil: true })
  const pedir = useCallback((forzar: boolean) => {
    if (forzar) { escribirMemoria(`respuesta:${clave}`, null); escribirMemoria(`respuesta-error:${clave}`, null) }
    unaVez(`respuesta:${clave}:${forzar}`, () => api.responderIA(ia.id, pregunta, contexto, { codigo_mp: codigoMP, consulta_id: consultaId, forzar }))
      .then((r) => { escribirMemoria(`respuesta-meta:${clave}`, { guardada_en: r.guardada_en, con_memoria: r.con_memoria }); escribirMemoria(`respuesta:${clave}`, r.respuesta) })
      .catch((e: Error) => escribirMemoria(`respuesta-error:${clave}`, e.message))
  }, [clave, ia.id, pregunta, contexto, codigoMP, consultaId])
  useEffect(() => {
    if (texto == null) pedir(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clave])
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
      {texto && meta?.con_memoria && <p className="nota">Tuvo en cuenta lo que el agente ya había trabajado en esta licitación (revisiones, decisiones y riesgo).</p>}
      {texto && meta?.guardada_en && (
        <p className="nota">
          Respuesta guardada del {fechaCorta(meta.guardada_en, true)}: la misma pregunta con los mismos datos.{' '}
          <button type="button" className="enlace" onClick={() => pedir(true)}>Volver a preguntarle a {ia.nombre}</button>
        </p>
      )}
    </section>
  )
}

const PASO_REVISION: Record<string, string> = {
  casos_listar: 'Revisa qué licitaciones ya tiene', licitacion_descargar: 'Descarga la ficha de Mercado Público',
  caso_abrir: 'Abre la licitación y prepara sus documentos', licitacion_ver: 'Lee la ficha', dato_validar: 'Cruza montos, fechas e IVA',
  docs_buscar: 'Busca en las bases', docs_leer_pagina: 'Lee una página', itemizado_ver: 'Revisa el itemizado',
  hallazgo_registrar: 'Registra un hallazgo con su cita', candidato_descartar: 'Descarta una sospecha', hallazgos_ver: 'Repasa los hallazgos',
}

/** Revisión de bases: ficha → la persona trae las bases (CAPTCHA) → la IA de la empresa revisa con el conector. */
function RevisionBases({ codigo, ia, pedido, consultaId }: { codigo: string; ia: CliIA; pedido: string; consultaId?: number }) {
  const [prep, setPrep] = useMemoria<PreparacionRevision | null>(`revision:${codigo}:prep`, null)
  const [error, setError] = useMemoria<string | null>(`revision:${codigo}:error`, null, { volatil: true })
  const [anexos, setAnexos] = useMemoria<TrabajoRevision | null>(`revision:${codigo}:anexos`, null)
  const [revId, setRevId] = useMemoria<string | null>(`revision:${codigo}:id`, null)
  const [rev, setRev] = useMemoria<TrabajoRevision | null>(`revision:${codigo}:estado`, null)
  // Memoria del agente: si esta licitación ya se revisó antes, se muestra esa revisión en vez de empezar de cero.
  const [anterior, setAnterior] = useState<MemoriaLicitacion['revisiones'][number] | null>(null)
  useEffect(() => {
    if (revId) return
    let vigente = true
    api.memoriaLicitacion(codigo)
      .then((m) => { if (vigente) setAnterior(m.revisiones.find((r) => r.estado === 'listo') ?? null) })
      .catch(() => {})
    return () => { vigente = false }
  }, [codigo, revId])

  const preparar = useCallback(() => {
    unaVez(`revision:${codigo}:prep`, () => api.prepararRevision(codigo)).then((p) => { setPrep(p); setError(null) }).catch((e: Error) => setError(e.message))
  }, [codigo, setPrep, setError])
  useEffect(() => { if (!prep) preparar() }, [prep, preparar])

  // Sigue la descarga de anexos mientras la persona pasa el CAPTCHA.
  const esperandoAnexos = anexos?.estado === 'corriendo'
  useEffect(() => {
    if (!esperandoAnexos) return
    const id = setInterval(() => {
      api.estadoAnexos(codigo).then((a) => { setAnexos(a); if (a.estado !== 'corriendo') preparar() })
        .catch(() => setAnexos((a) => a && { ...a, estado: 'error', lineas: [...a.lineas, 'Se perdió la descarga (el panel se reinició). Vuelve a pulsar «Traer las bases».'] }))
    }, 2000)
    return () => clearInterval(id)
  }, [esperandoAnexos, codigo, preparar, setAnexos])

  // Sigue la revisión del agente.
  const revisando = !!revId && rev?.estado !== 'listo' && rev?.estado !== 'error'
  useEffect(() => {
    if (!revisando || !revId) return
    const id = setInterval(() => {
      api.estadoRevision(revId).then(setRev)
        .catch(() => setRev({ estado: 'error', lineas: ['Se perdió la revisión (el panel se reinició). Vuelve a lanzarla.'], pasos: rev?.pasos ?? [], resumen: null, segundos: rev?.segundos ?? 0 }))
    }, 2500)
    return () => clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [revisando, revId, setRev])

  const docs = prep?.documentos ?? []
  const conBases = docs.length > 0

  async function revisar() {
    setRev(null)
    setAnterior(null)
    try { const r = await api.lanzarRevision(ia.id, codigo, pedido, conBases, consultaId); setRevId(r.id) }
    catch (e) { setError((e as Error).message) }
  }

  if (error && !prep) return <section className="tarjeta vidrio"><h2 className="tarjeta__t">Revisión de bases</h2><p className="aviso--caja">{error}</p></section>
  if (!prep) return <section className="tarjeta vidrio"><h2 className="tarjeta__t">Revisión de bases</h2><p className="tenue">Descargando la ficha de {codigo} desde Mercado Público…</p></section>

  return (
    <section className="tarjeta vidrio revision" aria-live="polite">
      <div className="riesgo__cabeza">
        <h2 className="tarjeta__t">Revisión de bases</h2>
        <span className="nota">{ia.nombre} · {ia.cuenta}</span>
      </div>
      <p className="texto"><b>{capitalizar(prep.nombre ?? codigo)}</b> <span className="tenue">· <span className="mono">{codigo}</span> · {nombrePropio(prep.mandante ?? '')}{prep.cierre && ` · cierra ${fechaCorta(prep.cierre, true)}`}</span></p>

      <ol className="revision__pasos">
        <li className="hecho"><b>Ficha pública</b><span className="nota">Descargada: garantías, requisitos, criterios y fechas.</span></li>
        <li className={conBases ? 'hecho' : 'actual'}>
          <b>Bases y anexos</b>
          {conBases ? (
            <span className="nota">{docs.length} documento{docs.length === 1 ? '' : 's'}: {[...new Set(docs.map((d) => d.tipo ?? 'otro'))].join(', ').replaceAll('_', ' ')}.</span>
          ) : esperandoAnexos ? (
            <>
              <span className="nota">Se abrió el listado de anexos en tu navegador. Marca «Seleccionar todos», escribe el CAPTCHA y pulsa «Descargar seleccionados». El panel toma los archivos de tu carpeta Descargas.</span>
              {anexos.lineas.filter((l) => l.includes('llegó')).map((l) => <span key={l} className="nota mono">{l.trim()}</span>)}
            </>
          ) : (
            <>
              <span className="nota">
                Mercado Público pide un CAPTCHA para bajar las bases, así que este paso lo haces tú: se abre el listado en tu navegador,
                eliges los archivos y escribes el CAPTCHA. El resto lo hace el panel.
              </span>
              {anexos?.estado === 'error' && <span className="nota">{anexos.lineas.at(-1) ?? 'No llegó ninguna descarga.'}</span>}
              <span className="output__acciones">
                <button type="button" className="btn btn--secondary btn--sm" onClick={() => api.traerAnexos(codigo).then(setAnexos).catch((e: Error) => setError(e.message))}>Traer las bases</button>
              </span>
            </>
          )}
        </li>
        <li className={rev?.estado === 'listo' || (!revId && anterior) ? 'hecho' : revId ? 'actual' : ''}>
          <b>Revisión del agente</b>
          {!revId && anterior ? (
            <>
              <span className="nota">
                Ya la revisó {anterior.ia_cliente === 'codex' ? 'ChatGPT' : 'Claude'} el {fechaCorta(anterior.iniciada_en, true)}
                {anterior.con_bases ? ' con las bases' : ' solo con la ficha'}
                {anterior.hallazgos.length > 0 && ` · ${anterior.hallazgos.length} hallazgo${anterior.hallazgos.length === 1 ? '' : 's'}`}.
                {' '}Quedó guardada en la memoria del agente.
              </span>
              <span className="output__acciones">
                <button type="button" className="btn btn--secondary btn--sm" onClick={revisar} disabled={esperandoAnexos}>
                  {conBases && !anterior.con_bases ? `Revisar ahora con las bases` : `Revisar de nuevo con ${ia.nombre}`}
                </button>
              </span>
            </>
          ) : !revId ? (
            <>
              <span className="nota">
                {conBases
                  ? `${ia.nombre} lee las bases, registra cada riesgo con su página y el panel comprueba cada cita.`
                  : `Sin bases, ${ia.nombre} solo puede revisar la ficha: no habrá hallazgos con cita de página.`}
              </span>
              <span className="output__acciones">
                <button type="button" className={conBases ? 'btn btn--primary btn--sm' : 'btn btn--secondary btn--sm'} onClick={revisar} disabled={esperandoAnexos}>
                  {conBases ? `Revisar las bases con ${ia.nombre}` : 'Revisar solo con la ficha'}
                </button>
              </span>
            </>
          ) : (
            <>
              <span className="nota">{rev?.estado === 'listo' ? `Terminó en ${rev.segundos} s.` : `${ia.nombre} está trabajando${rev ? ` · ${rev.segundos} s` : '…'}`}</span>
              <ul className="revision__log">
                {(rev?.pasos ?? []).map((p, i) => (
                  <li key={i}>{PASO_REVISION[p.herramienta] ?? p.herramienta}{p.detalle && <span className="tenue"> · {String(p.detalle).slice(0, 60)}</span>}</li>
                ))}
              </ul>
            </>
          )}
        </li>
      </ol>

      {rev?.estado === 'error' && (
        <div className="aviso--caja">
          <p>La revisión no terminó bien. {rev.lineas.at(-1)}</p>
          <button type="button" className="btn btn--secondary btn--sm" onClick={revisar}>Reintentar</button>
        </div>
      )}
      {!revId && anterior?.resumen && (
        <div className="revision__resumen">
          {anterior.resumen.split(/\n{2,}/).map((p, i) => <p key={i} className="texto respuesta-ia__p">{p}</p>)}
          <div className="output__acciones">
            <Link to={`/caso/${codigo}`} className="btn btn--primary btn--sm">{anterior.hallazgos.length ? 'Ver hallazgos y aprobarlos' : 'Abrir la licitación'}</Link>
          </div>
        </div>
      )}
      {rev?.estado === 'listo' && rev.resumen && (
        <div className="revision__resumen">
          {rev.resumen.split(/\n{2,}/).map((p, i) => <p key={i} className="texto respuesta-ia__p">{p}</p>)}
          <div className="output__acciones">
            <Link to={`/caso/${codigo}`} className="btn btn--primary btn--sm">{conBases ? 'Ver hallazgos y aprobarlos' : 'Abrir la licitación'}</Link>
            {!conBases && <span className="nota">Cuando traigas las bases, vuelve a revisar para obtener hallazgos con cita.</span>}
          </div>
        </div>
      )}
    </section>
  )
}
