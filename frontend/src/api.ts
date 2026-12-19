/** Cliente del puente local (frontend/servidor/agente.ts). Tipos según docs/contrato-puente.md. */
import type { ClienteAnalizado } from './ui/seguimiento.ts'
import type { Decision } from './decisiones.ts'
import { useCallback, useEffect, useRef, useState } from 'react'

export type Perfil = 'mandante' | 'ofertante'
export type ModoCliente = 'vivo' | 'repetir' | 'simulado'
export type Severidad = 'alta' | 'media' | 'baja'

export interface Documento {
  doc_id: string
  archivo: string
  tipo: string
}

export interface Licitacion {
  codigo: string
  nombre: string
  mandante: string
  tipo_mandante: string
  tipo_licitacion?: string
  monto_estimado_clp: number | null
  fechas: { publicacion?: string; cierre_foro?: string; cierre_ofertas?: string }
  documentos: Documento[]
}

export interface CasoReal {
  caso: string
  modo: Perfil | null
  origen?: 'evals' | 'conector'
  licitacion: Licitacion
  hallazgos?: Hallazgo[]
  candidatos?: Candidato[]
}

export interface Paso {
  id: number
  tipo: 'api' | 'herramienta'
  fase: string
  modulo: string | null
  iteracion: number
  ts_inicio: number
  latencia_ms: number | null
  modelo_respondio: string | null
  stop_reason: string | null
  input_tokens: number | null
  output_tokens: number | null
  cache_read_input_tokens: number | null
  costo_usd: number | null
  herramienta: string | null
  is_error: number | null
  error_msg: string | null
}

export interface Hallazgo {
  hallazgo_id: string
  modulo: 'A' | 'B' | 'C'
  tipo: string
  severidad: Severidad
  doc_id: string
  pagina: number
  cita_textual: string
  explicacion: string
  candidato_id: string | null
  estado: string
}

export interface Candidato {
  candidato_id: string
  modulo: string
  tipo: string
  estado: string
  motivo: string | null
}

export interface ResultadoFinal {
  estado_ciclo: string
  motivo: string | null
  iteraciones: number
  costo_usd: number
  tasa_acierto_cache: number
  latencia_s: number
  tokens: Record<string, number>
}

export interface Fin {
  estado: 'terminada' | 'error'
  codigo: number | null
  resultado: ResultadoFinal | null
  error: string | null
}

export interface ClienteIA {
  id: string
  nombre: string
  cuenta: string
  ruta_config: string
  detectado: boolean
  conectado: boolean
  requiere_reinicio: boolean
}

export interface RespuestaConector {
  resultados: { id: string; nombre: string; accion: string; ruta_config: string; respaldo: string | null; requiere_reinicio: boolean }[]
  clientes: ClienteIA[]
}

// --- Chat agéntico multi-turno (SSE sobre Claude Code + MCP ccpgpt) ---
export interface SesionChatAPI {
  id: string
  cliente: string
  creadaEn: number
}

// --- Postulación automatizada (Registro MOP + DS 75 + Paquete de postulación) ---
export interface EspecialidadMOP {
  codigo: string
  descripcion: string
  categoria: string
}

export interface InscripcionMOP {
  titulo?: string | null
  registro?: 'Obras Mayores' | 'Obras Menores' | 'Consultores' | null
  registro_texto?: string | null
  estado?: string | null
  estado_web?: string | null
  fecha_inscripcion?: string | null
  certificado_n?: string | null
  emitido?: string | null
  valido_hasta?: string | null
  capacidad_economica?: string | null
  especialidades: EspecialidadMOP[]
  avisos: string[]
}

export interface PerfilMOP {
  rut: string
  nombre: string | null
  estado: 'inscrito' | 'sin_inscripcion' | 'no_habilitada' | 'error'
  desde_cache: boolean
  fuente?: string
  mensaje_error?: string | null
  inscripciones: InscripcionMOP[]
  resumen_texto: string
}

export interface RequisitosDS75 {
  registro: string | null
  especialidades: string[]
  categoria: string | null
}

export type ClasificacionDS75 =
  | 'elegible'
  | 'revisar_bases'
  | 'brecha_categoria'
  | 'brecha_especialidad'
  | 'brecha_registro'
  | 'sin_inscripcion'
  | 'no_habilitada'
  | 'no_verificado'

export interface LicitacionEvaluadaMOP {
  codigo: string
  nombre: string
  organismo?: string | null
  region?: string | null
  estado?: string | null
  monto_estimado_clp?: number | null
  moneda?: string | null
  fecha_cierre?: string | null
  reclamos_pago_12m?: number | null
  origen_ds75?: string
  clasificacion: ClasificacionDS75
  etiqueta: string
  motivo: string
  requisitos_ds75: RequisitosDS75
}

export interface ResultadoEvaluacionPostulacion {
  perfil_mop: PerfilMOP
  filtros: { palabra_clave: string; region: string | null; limite: number }
  resumen: { total: number; elegibles: number; con_brecha: number; revisar_bases: number }
  licitaciones: LicitacionEvaluadaMOP[]
  error_mercado_publico?: string | null
  advertencia_ds75: string
}

export interface PaquetePostulacion {
  calculo_id?: string
  codigo: string
  ficha: Record<string, unknown>
  documentos: Record<string, unknown>[]
  admisibilidad: Record<string, unknown>
  perfil_mop?: PerfilMOP | null
  elegibilidad_ds75?: {
    clasificacion: ClasificacionDS75
    etiqueta: string
    motivo: string
    requisitos_ds75: RequisitosDS75
  } | null
  nota?: string
}

export interface OpcionRecomendada {
  label: string
  prompt: string
  tipo?: 'seleccionar' | 'analizar' | 'explorar'
}

export interface HerramientaChat {
  id: string
  nombre: string
  etiqueta: string
  input: Record<string, unknown> | null
  estado: 'corriendo' | 'ok' | 'error'
  duracionMs?: number
  resumen?: string
  datos?: Record<string, unknown> | null
  errorTexto?: string | null
}

/** Panel de control: cartera de la empresa, lo que hay que hacer y estado del sistema (GET /api/panel). */
export type DecisionSeguimiento = 'en_estudio' | 'postular' | 'no_postular' | 'postulada'
export type EtapaCartera = 'descargada' | 'bases' | 'revisada' | 'riesgo' | 'decidida' | 'postulada'
export interface AccionPanel { etiqueta: string; ruta: string; prompt?: string }
export interface TareaPanel {
  tipo: 'hallazgos' | 'bases' | 'revision' | 'foro' | 'decidir' | 'carpeta' | 'mop'
  prioridad: 1 | 2 | 3; codigo: string | null; dias?: number; texto: string; accion: AccionPanel
}
export interface FilaCartera {
  codigo: string; nombre: string | null; mandante: string | null; region: string | null; monto_clp: number | null
  estado_mp: string | null; cierre: string | null; dias_cierre: number | null; cierre_foro: string | null; dias_foro: number | null
  descargada: boolean; documentos: number; hallazgos: { total: number; alta: number; sin_decidir: number }
  preguntas_foro: number
  revision: { estado: string; con_bases: boolean; fecha: string } | null
  riesgo: { semaforo: string | null; precio_recomendado_clp: number | null; prob_desierta: number | null; fecha: string } | null
  seguimiento: { decision: DecisionSeguimiento; motivo: string | null; fecha: string } | null
  etapa: EtapaCartera; ultima_actividad: string | null
}
export interface PanelControl {
  generado: string
  resumen: { en_cartera: number; abiertas: number; cierran_7_dias: number; hallazgos_sin_decidir: number; por_postular: number }
  por_hacer: TareaPanel[]
  cartera: FilaCartera[]
  actividad: { tipo: 'revision' | 'riesgo' | 'seguimiento' | 'charla'; fecha: string; codigo: string | null; texto: string; sesion_id?: string }[]
  sistema: { carpeta: { ruta: string; elegida: boolean }; mop: { consultada: string; estado: string | null; inscripciones: number } | null }
}

/** Conversación del copiloto guardada en la memoria del agente (estado/memoria.sqlite). */
export interface ConversacionGuardada {
  sesion_id: string; ia_cliente: string; titulo: string | null; creada_en: string; actualizada_en: string
  n_mensajes?: number; codigos?: string[]; archivada_en?: string | null; fragmento?: string | null
  mensajes?: { orden: number; rol: 'usuario' | 'asistente'; texto: string; herramientas: HerramientaChat[]; estado: string | null; error: string | null; duracion_ms: number | null; creado_en: string }[]
}

export type EventoChatSSE =
  | { tipo: 'inicio'; datos: { turnoId: string; sessionId: string; claudeSessionId: string | null; model: string | null } }
  | { tipo: 'pensando'; datos: { activo: boolean; delta?: string } }
  | { tipo: 'herramienta_inicio'; datos: { id: string; nombre: string; etiqueta: string; input: Record<string, unknown> | null } }
  | { tipo: 'herramienta_args'; datos: { id: string; nombre: string; etiqueta: string; input: Record<string, unknown> } }
  | { tipo: 'herramienta_fin'; datos: { id: string; nombre: string; etiqueta: string; input: Record<string, unknown> | null; ok: boolean; duracionMs: number; resumen: string; datos: Record<string, unknown> | null; errorTexto: string | null } }
  | { tipo: 'texto'; datos: { delta: string } }
  | { tipo: 'fin'; datos: { turnoId: string; sessionId: string; ok: boolean; duracionMs: number; costoUsd: number | null; textoFinal: string; error: string | null } }
  | { tipo: 'error'; datos: { mensaje: string } }



// --- Input del usuario: enrutador Condición 1 / Condición 2 ---
export type Condicion = 'condicion_1_vida_proyecto' | 'condicion_2_dato_especifico'
export interface DecisionRuta {
  condicion: Condicion
  necesita_aclaracion: boolean
  pregunta_usuario: string | null
  modo: 'mandante' | 'ofertante' | null
  codigo_mp: string | null
  codigo_bip: string | null
  consulta_proyecto: string | null
  dato_solicitado: string | null
  fuentes: ('MP' | 'BIP' | 'SEIA')[]
  motivo: string
  /** Simulación directa sin licitación: monto en pesos y mes de los precios (AAAA-MM). */
  monto_clp?: number | null
  fecha_base?: string | null
  institucion?: string | null
  /** Búsqueda en Mercado Público antes de elegir la licitación. */
  buscar_licitacion?: boolean
  region?: string | null
  comprador?: string | null
  terminos_busqueda?: string[] | null
  intenciones?: ('vida' | 'revision' | 'riesgo' | 'presupuesto' | 'busqueda' | 'dato' | 'cliente')[]
  /** Análisis de cliente: organismo comprador tal como lo escribió la persona. */
  cliente?: string | null
}
export interface PlanConsulta {
  plan: {
    ruta: DecisionRuta
    accion: 'preguntar_usuario' | 'output_2_fast_path' | 'output_1_vida_proyecto' | 'output_1_simulacion_ofertante' | 'analisis_cliente' | 'sin_entender'
    pasos: { herramienta: string; motivo: string; argumentos?: Record<string, unknown>; si?: string }[]
    nota?: string
  }
  max_aclaraciones: number
  intento: number
  /** App de IA que interpretó el pedido; null si se usaron las reglas. */
  interpretado_por?: string | null
  /** Lo que quiere hacer la persona, según la IA de la empresa (o las reglas si no respondió). */
  intencion?: 'revisar' | 'consultar'
  intencion_por?: 'ia' | 'reglas'
  aviso_ia?: string | null
  /** Id de la consulta en la memoria del agente (estado/memoria.sqlite). */
  consulta_id?: number
}

export interface PreparacionRevision {
  codigo: string; nombre: string | null; mandante: string | null; estado: string | null; cierre: string | null
  adjuntos: string | null; documentos: { tipo: string | null; nombre: string | null }[]; url_ficha: string | null
  monto_clp?: number | null; moneda?: string | null; publicacion?: string | null; cierre_foro?: string | null
  /** Lo que trae la ficha pública: garantías, criterios, requisitos, fechas, reclamos por pago… */
  ficha?: Record<string, unknown>
}
/** Análisis del organismo comprador (frontend/servidor/cliente_panel.py). null = sin dato. */
interface Proporcion { n?: number; casos?: number; pct?: number | null }
interface Tramo { etiqueta: string; n: number }
/** Un gráfico del carrusel (agente/reglas/panel_cliente.py): «destacado» es lo que conviene mirar. */
export interface GraficoCliente {
  id: string
  forma: 'barras' | 'apiladas' | 'llamados'
  titulo: string
  boton: string
  nota: string
  vacio?: string
  filas: {
    etiqueta: string; n: number; texto?: string; destacado?: boolean; tarde?: number
    llamados?: { codigo: string; anio: string; estado: string; desenlace: 'adjudicada' | 'desierta' | 'revocada' | 'sin_resolver' }[]
  }[]
}
export interface PanelCliente {
  graficos: GraficoCliente[]
  desenlaces: { adjudicada: number; desierta: number; revocada: number; sin_resolver: number }
  por_anio: { anio: string; total: number; adjudicada: number; desierta: number; revocada: number; sin_resolver: number; adjudicado_clp: number; n_atraso: number; tarde: number; atraso_mediano_dias: number | null }[]
  atraso: Proporcion & { mediana?: number | null; es_minimo: boolean; tramos: Tramo[] }
  prorroga: Proporcion & { tramos: Tramo[] }
  pago: { reclamos_pago_12m: number | null; compras_12m: number | null; reclamos_por_100_compras: number | null } | null
  oferentes: { n: number; mediana: number | null; tramos: Tramo[] }
  relicitaciones: { objetos_relicitados?: number | null; mas_repetidos?: { nombre: string; veces: number; secuencia: { codigo: string; fecha: string | null; estado: string | null }[] }[] | null }
  criterios: { n?: number | null; precio_pct?: { n: number; mediana: number | null } | null; frecuentes: Tramo[] }
  patrones: string[]
  sintesis: string | null
}
export interface AvanceCliente {
  estado: 'corriendo' | 'listo' | 'ambiguo' | 'no_encontrado' | 'error'
  con_metricas?: boolean
  mensaje?: string
  candidatos?: { id: string; nombre: string; region: number | null }[]
  universo?: { licitaciones: number; completo: boolean }
  historial?: { listas: number; total: number } | null
  detalle?: { listas: number; total: number } | null
}

/** Lo que el agente ya trabajó en una licitación (memoria del agente). */
export interface MemoriaLicitacion {
  codigo_mp: string
  revisiones: { revision_id: string; ia_cliente: string; con_bases: boolean; estado: 'corriendo' | 'listo' | 'error'; resumen: string | null; error: string | null; iniciada_en: string; segundos: number | null; pasos: { herramienta: string; detalle?: string | null }[]; hallazgos: string[] }[]
  ultimo_riesgo: { semaforo: string | null; prob_desierta: number | null; margen_esperado_pct: number | null; prob_perdida_pct: number | null; precio_recomendado_clp: number | null; creado_en: string } | null
  respuestas: { pregunta: string; texto: string; ia_cliente: string; creada_en: string }[]
  decisiones: Record<string, unknown>
  preguntas_foro: Record<string, string>
  cliente: ClienteAnalizado | null
  seguimiento: { decision: DecisionSeguimiento; motivo: string | null; fecha: string } | null
}

export interface TrabajoRevision {
  estado: 'corriendo' | 'listo' | 'error'; lineas: string[]; pasos: { herramienta: string; detalle?: string }[]; resumen: string | null; segundos: number
}

export type EstadoLogin = { estado: 'sin_iniciar' | 'esperando' | 'listo' | 'error'; url: string | null; mensaje?: string }

/** App de IA con línea de comandos: trabaja con la cuenta del usuario, sin clave de API. */
export type CliIA = {
  id: string
  nombre: string
  cuenta: string
  instalado: boolean
  sesion: boolean
  iniciar: string
}


// --- Vida del proyecto: BIP + Mercado Público + SEIA ---
export interface HechoLinea { fecha: string; fuente: 'BIP' | 'Mercado Público' | 'SEIA'; referencia: string; hecho: string; confianza: string; relacion: string | null }
export interface CandidatoBIP { codigo_bip: string; nombre: string; desde: number; hasta: number; region: string | null; comuna?: string | null; codigos?: string[] }
export interface AnioBIP { anio: number; postula_a: string; situacion: string | null; rate: string | null; financia: string | null; moneda: string; solicitado: number | null; costo_total: number | null; asignado: number | null; gastado: number | null }
export interface HistoriaBIP {
  estado: 'ok' | 'ambiguo' | 'no_encontrado' | 'error'
  mensaje?: string
  /** Corte oficial del BIP en el CKAN: la tool lo baja sola si falta o si se publicó uno nuevo. */
  fuente?: { base: string; corte: string; url?: string; corte_publicado?: string | null; actualizado_ahora?: boolean; avisos?: string[] }
  /** Si vino de la memoria del agente: cuándo se consultó (vale mientras el CKAN no publique otro corte). */
  guardada_en?: string
  candidatos: CandidatoBIP[]
  proyecto?: {
    codigo_bip: string; nombre: string; otros_nombres: string[]; tipologia: string | null; region: string | null
    etapa_actual: string | null; desde: number; hasta: number; descripcion: string | null; instituciones: string[]
    contrato_vigente_clp: Record<string, number>; historial: AnioBIP[]; cambios: { anio: number; tipo: string; antes: unknown; despues: unknown }[]
  }
  obra?: { codigos: string[]; desde: number; hasta: number; unidos: { codigo_bip: string; nombre: string; relacion: string; confianza: string; motivo: string }[] }
  licitaciones?: { codigo: string; nombre: string; estado: string; fecha_publicacion: string | null; monto: number | null; confianza: string }[]
  errores_mercado_publico?: string[]
  linea_de_tiempo?: HechoLinea[]
}

// --- Motor de riesgo (M7 + Monte Carlo + valor esperado) ---
export type NivelM7 = 'bajo' | 'medio' | 'alto'
export type SemaforoIntegrado = 'favorable' | 'cautela' | 'alto_riesgo'

export interface SemaforoM7 { codigo: string; probabilidad?: number; veces?: number; nivel?: NivelM7; error?: string }

export interface EntradaRiesgo {
  codigo: string
  monto: number | null
  moneda?: string | null
  organismo?: string | null
  nombre?: string | null
  publicacion?: string | null
  division?: '41' | '42' | '43'
  rezago_meses?: number
  oferta_pct?: number
  costo_pct?: number
  plazo_meses?: number
  tipo_contrato?: 'suma_alzada' | 'precios_unitarios'
  reajuste?: boolean
  competidores?: number
  margen_meta?: number
}

export interface PuntoCurva {
  razon_sobre_presupuesto_actualizado: number
  oferta_clp: number
  prob_ganar_pct: number
  margen_esperado_pct: number
  margen_esperado_clp: number
  margen_p10_pct: number
  prob_perdida_si_gana_pct: number
  valor_esperado_clp: number
}

export interface ResultadoRiesgo {
  monto_publicado_clp: number
  division: string
  rezago_meses: number
  presupuesto_al_presente: {
    monto_actualizado_clp: number; delta_clp: number; delta_pct: number
    fecha_base_usada: string; fecha_destino_usada: string; meses_desfase: number
    serie: { glosa: string }
  } | null
  codigo: string
  semaforo_integrado: SemaforoIntegrado
  parametros_simulacion: {
    presupuesto_actualizado_clp: number; oferta_evaluada_clp: number; razon_oferta_sobre_actualizado: number
    costo_esperado_base_clp: number; costo_ofertar_clp: number; plazo_meses: number; tipo_contrato: string
    n_competidores_esperados: number; origen_competencia: string; n_iteraciones: number
  }
  desierta_m7: { probabilidad: number; veces_tasa_base: number; nivel: NivelM7; unidad_conocida: boolean; institucion_usada: string; contribuciones: Record<string, number> }
  probabilidad_ganar: { prob_ganar: number; estado: string; advertencia: string | null }
  monte_carlo_oferta: {
    margen_planificado_pct: number; margen_esperado_pct: number; margen_esperado_clp: number; margen_mediano_pct: number
    margen_p10_pct: number; margen_p90_pct: number; cvar_10_pct: number; cvar_10_clp: number
    prob_perdida_pct: number; prob_bajo_meta_pct: number; margen_meta_pct: number
    tornado_spearman: { factor: string; descripcion: string; correlacion_spearman: number; impacto_absoluto: number }[]
  }
  valor_esperado_oferta: { valor_esperado_clp: number; conviene_ofertar_por_ve: boolean }
  recomendaciones_precio: { optimo_valor_esperado: PuntoCurva; conservador_max_15pct_perdida: PuntoCurva }
  curva_valor_esperado: PuntoCurva[]
  advertencias: string[]
}

async function pedir<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init)
  const datos = await r.json()
  if (!r.ok) throw new Error(datos.error ?? `Error ${r.status}`)
  return datos as T
}

export const api = {
  config: () => pedir<{ modos: ModoCliente[]; modulos: string[]; tiene_grabaciones?: boolean }>('/api/config'),
  casos: () => pedir<CasoReal[]>('/api/casos'),
  urlDocumento: (caso: string, archivo: string) => `/api/casos/${caso}/docs/${encodeURIComponent(archivo)}`,
  lanzar: (caso: string, modulo: string, cliente: ModoCliente) =>
    pedir<{ id: string }>('/api/corridas', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ caso, modulo, cliente }),
    }),
  detener: (id: string) => pedir(`/api/corridas/${id}/detener`, { method: 'POST' }),
  clientesIA: () => pedir<ClienteIA[]>('/api/conector/clientes'),
  conectarIA: (cliente: string) =>
    pedir<RespuestaConector>('/api/conector/instalar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente }),
    }),
  clisIA: () => pedir<CliIA[]>('/api/ia/clis'),
  prepararRevision: (codigo: string) => pedir<PreparacionRevision>('/api/revision/preparar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ codigo }),
  }),
  traerAnexos: (codigo: string) => pedir<TrabajoRevision>('/api/revision/anexos', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ codigo }),
  }),
  estadoAnexos: (codigo: string) => pedir<TrabajoRevision>(`/api/revision/anexos/${encodeURIComponent(codigo)}`),
  lanzarRevision: (cliente: string, codigo: string, pedido: string, con_bases: boolean, consulta_id?: number) => pedir<{ id: string }>('/api/revision', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente, codigo, pedido, con_bases, consulta_id }),
  }),
  panelCliente: (codigo: string, organismo: string) =>
    pedir<{ cliente: ClienteAnalizado | null; panel?: PanelCliente }>(`/api/clientes/${encodeURIComponent(codigo)}/panel?organismo=${encodeURIComponent(organismo)}`),
  avanceCliente: (codigo: string) => pedir<AvanceCliente | null>(`/api/clientes/${encodeURIComponent(codigo)}/analizar`),
  analizarCliente: (codigo: string, organismo: string, comprador_id?: string) =>
    pedir<AvanceCliente>(`/api/clientes/${encodeURIComponent(codigo)}/analizar`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ organismo, comprador_id }),
    }),
  urlCliente: (codigo: string, organismo: string, que: 'documento' | 'planilla') =>
    `/api/clientes/${encodeURIComponent(codigo)}/${que}?organismo=${encodeURIComponent(organismo)}`,
  clienteDe: (codigo: string, organismo: string) =>
    pedir<{ cliente: ClienteAnalizado | null }>(`/api/memoria/cliente/${encodeURIComponent(codigo)}?organismo=${encodeURIComponent(organismo)}`),
  memoriaLicitacion: (codigo: string) => pedir<MemoriaLicitacion>(`/api/memoria/licitacion/${encodeURIComponent(codigo)}`),
  decisiones: (caso: string) => pedir<Record<string, Decision>>(`/api/memoria/decisiones/${encodeURIComponent(caso)}`),
  decidir: (caso: string, hallazgo_id: string, decision: Decision | null) => pedir<{ ok: boolean }>(`/api/memoria/decisiones/${encodeURIComponent(caso)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ hallazgo_id, decision }),
  }),
  importarDecisiones: (decisiones: Record<string, Decision>) => pedir<{ importadas: number }>('/api/memoria/decisiones/importar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decisiones }),
  }),
  estadoRevision: (id: string) => pedir<TrabajoRevision>(`/api/revision/${encodeURIComponent(id)}`),
  responderIA: (cliente: string, pregunta: string, contexto: string, extra: { codigo_mp?: string | null; consulta_id?: number; forzar?: boolean } = {}) =>
    pedir<{ respuesta: string; cliente: string | null; guardada_en?: string; con_memoria?: boolean }>('/api/ia/responder', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente, pregunta, contexto, ...extra }),
    }),
  preguntasForo: (cliente: string, hallazgos: { id: string; doc: string; pagina: number; cita: string; explicacion: string }[], caso?: string, forzar?: boolean) =>
    pedir<{ preguntas: Record<string, string>; cliente: string | null; guardadas?: boolean }>('/api/ia/foro', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente, hallazgos, caso, forzar }),
    }),
  loginIA: (cliente: string) =>
    pedir<EstadoLogin>('/api/ia/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente }) }),
  codigoLoginIA: (cliente: string, codigo: string) =>
    pedir<{ ok: boolean }>('/api/ia/login/codigo', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente, codigo }) }),
  estadoLoginIA: (cliente: string) => pedir<EstadoLogin>(`/api/ia/login/estado?cliente=${encodeURIComponent(cliente)}`),
  consultar: (prompt: string, aclaraciones: string[], cliente?: string) =>
    pedir<PlanConsulta>('/api/consulta', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, aclaraciones, cliente }),
    }),
  historiaBIP: (consulta: string, forzar = false) =>
    pedir<HistoriaBIP>('/api/bip', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ consulta, forzar }),
    }),
  semaforoRiesgo: (items: { codigo: string; monto: number | null; moneda?: string | null; organismo?: string | null }[]) =>
    pedir<SemaforoM7[]>('/api/riesgo/semaforo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
    }),
  evaluarRiesgo: (entrada: EntradaRiesgo) =>
    pedir<ResultadoRiesgo>('/api/riesgo/evaluar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(entrada),
    }),
  desconectarIA: (cliente: string) =>
    pedir<RespuestaConector>('/api/conector/desinstalar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente }),
    }),
  crearSesionChat: (cliente = 'claude-code') =>
    pedir<SesionChatAPI>('/api/chat/sesiones', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente }),
    }),
  detenerTurnoChat: (sesionId: string) =>
    pedir<{ ok: boolean }>(`/api/chat/sesiones/${encodeURIComponent(sesionId)}/detener`, { method: 'POST' }),
  carpeta: () => pedir<{ carpeta: string | null }>('/api/carpeta'),
  panel: () => pedir<PanelControl>('/api/panel'),
  seguir: (codigo: string, decision: DecisionSeguimiento | null, motivo?: string) =>
    pedir<{ ok: boolean }>(`/api/memoria/seguimiento/${encodeURIComponent(codigo)}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decision, motivo }),
    }),
  conversaciones: (limite = 8, filtro: { buscar?: string; codigo?: string; archivadas?: boolean } = {}) => {
    const q = new URLSearchParams({ limite: String(limite) })
    if (filtro.buscar?.trim()) q.set('buscar', filtro.buscar.trim())
    if (filtro.codigo) q.set('codigo', filtro.codigo)
    if (filtro.archivadas) q.set('archivadas', '1')
    return pedir<ConversacionGuardada[]>(`/api/chat/conversaciones?${q}`)
  },
  cambiarConversacion: (sesionId: string, cambio: { titulo?: string; archivada?: boolean }) =>
    pedir<{ ok: boolean }>(`/api/chat/conversaciones/${encodeURIComponent(sesionId)}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cambio),
    }),
  borrarConversacion: (sesionId: string) =>
    pedir<{ ok: boolean }>(`/api/chat/conversaciones/${encodeURIComponent(sesionId)}`, { method: 'DELETE' }),
  conversacion: (sesionId: string) => pedir<ConversacionGuardada>(`/api/chat/conversaciones/${encodeURIComponent(sesionId)}`),
  eliminarSesionChat: (sesionId: string) =>
    pedir<{ ok: boolean }>(`/api/chat/sesiones/${encodeURIComponent(sesionId)}`, { method: 'DELETE' }),
  verificarVigenciaMOP: (rut: string, forzarRecarga = false) =>
    pedir<PerfilMOP>('/api/postulacion/vigencia', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rut, forzar_recarga: forzarRecarga }),
    }),
  evaluarPostulacionOfertante: (params: {
    rut: string
    palabra_clave?: string
    region?: string
    limite?: number
    forzar_recarga_mop?: boolean
  }) =>
    pedir<ResultadoEvaluacionPostulacion>('/api/postulacion/evaluar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    }),
  prepararPostulacion: (codigo: string, rut?: string) =>
    pedir<PaquetePostulacion>('/api/postulacion/preparar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ codigo, rut: rut || undefined }),
    }),
  /** Envía un mensaje en una sesión y entrega cada evento SSE del agente en vivo. */
  enviarMensajeChat: async (
    sesionId: string,
    mensaje: string,
    onEvento: (ev: EventoChatSSE) => void,
    signal?: AbortSignal,
    /** Chat del paso «Análisis del cliente»: la IA recibe el documento de ese organismo. */
    clienteDe?: { codigo: string; organismo: string },
  ): Promise<void> => {
    const resp = await fetch(`/api/chat/sesiones/${encodeURIComponent(sesionId)}/mensajes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mensaje, cliente_de: clienteDe }),
      signal,
    })
    if (!resp.ok) {
      let errMsg = `Error ${resp.status}`
      try {
        const j = await resp.json()
        if (j?.error) errMsg = String(j.error)
      } catch {
        // cuerpo no JSON
      }
      throw new Error(errMsg)
    }
    const reader = resp.body?.getReader()
    if (!reader) throw new Error('El servidor no devolvió un flujo de eventos.')

    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    const procesarBloque = (bloque: string) => {
      const lineas = bloque.split('\n')
      let tipo = ''
      const datosLineas: string[] = []
      for (const l of lineas) {
        if (l.startsWith('event:')) tipo = l.slice(6).trim()
        else if (l.startsWith('data:')) datosLineas.push(l.slice(5).trimStart())
      }
      if (!tipo || !datosLineas.length) return
      try {
        const datos = JSON.parse(datosLineas.join('\n'))
        onEvento({ tipo, datos } as EventoChatSSE)
      } catch {
        // ignorar evento mal formado
      }
    }

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const bloques = buffer.split('\n\n')
      buffer = bloques.pop() ?? ''
      for (const b of bloques) procesarBloque(b)
    }
    if (buffer.trim()) procesarBloque(buffer)
  },
}

export function usePeticion<T>(f: () => Promise<T>) {
  const [datos, setDatos] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    f().then(setDatos).catch((e) => setError(String(e.message ?? e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return { datos, error }
}

export type EstadoCorrida = 'inactiva' | 'iniciando' | 'corriendo' | 'terminada' | 'error'

/** Lanza una corrida y sigue su progreso por SSE. */
export function useCorrida(caso: string) {
  const [estado, setEstado] = useState<EstadoCorrida>('inactiva')
  const [id, setId] = useState<string | null>(null)
  const [cliente, setCliente] = useState<ModoCliente | null>(null)
  const [pasos, setPasos] = useState<Paso[]>([])
  const [hallazgos, setHallazgos] = useState<Hallazgo[]>([])
  const [candidatos, setCandidatos] = useState<Candidato[]>([])
  const [fin, setFin] = useState<Fin | null>(null)
  const [error, setError] = useState<string | null>(null)
  const fuente = useRef<EventSource | null>(null)

  useEffect(() => () => fuente.current?.close(), [])

  const lanzar = useCallback(
    async (modulo: string, modo: ModoCliente) => {
      fuente.current?.close()
      setEstado('iniciando')
      setPasos([]); setHallazgos([]); setCandidatos([]); setFin(null); setError(null)
      setCliente(modo)
      try {
        const { id } = await api.lanzar(caso, modulo, modo)
        setId(id)
        setEstado('corriendo')
        const es = new EventSource(`/api/corridas/${id}/eventos`)
        fuente.current = es
        es.addEventListener('paso', (e) => setPasos((p) => [...p, JSON.parse((e as MessageEvent).data)]))
        es.addEventListener('hallazgos', (e) => setHallazgos(JSON.parse((e as MessageEvent).data)))
        es.addEventListener('candidatos', (e) => setCandidatos(JSON.parse((e as MessageEvent).data)))
        es.addEventListener('fin', (e) => {
          const f: Fin = JSON.parse((e as MessageEvent).data)
          setFin(f)
          setEstado(f.estado)
          if (f.error) setError(f.error)
          es.close()
        })
        es.onerror = () => {
          if (es.readyState === EventSource.CLOSED) return
          es.close()
          setEstado('error')
          setError('Se perdió la conexión con el servidor local.')
        }
      } catch (e) {
        setEstado('error')
        setError(String((e as Error).message ?? e))
      }
    },
    [caso],
  )

  const detener = useCallback(async () => {
    if (id) await api.detener(id).catch(() => undefined)
  }, [id])

  return { estado, id, cliente, pasos, hallazgos, candidatos, fin, error, lanzar, detener }
}
