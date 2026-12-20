// Cómo se le cuenta a la persona lo que Blueprint está haciendo con cada herramienta.
// Lenguaje simple, sin nombres técnicos ni siglas: quien lo lee no es desarrollador.
// Lo usan el servidor (al emitir los eventos) y el chat (también para charlas guardadas con etiquetas antiguas).
export const ETIQUETAS_HERRAMIENTA: Record<string, string> = {
  pedido_enrutar: 'Entendiendo lo que necesitas',
  casos_listar: 'Revisando tus licitaciones guardadas',
  caso_abrir: 'Abriendo la licitación',
  carpeta_licitaciones: 'Revisando dónde guardar los archivos',
  licitaciones_buscar: 'Buscando licitaciones en Mercado Público',
  licitacion_descargar: 'Trayendo la ficha desde Mercado Público',
  licitacion_ver: 'Leyendo la ficha de la licitación',
  proyecto_historial: 'Buscando la historia de la obra',
  seia_expediente: 'Revisando los permisos ambientales',
  presupuesto_actualizar: 'Llevando el presupuesto a precios de hoy',
  empresa_costos: 'Revisando los costos de tu empresa',
  riesgo_hibrido_evaluar: 'Calculando el riesgo y un precio sugerido',
  mercado_consultar: 'Comparando con obras parecidas',
  riesgo_informe_generar: 'Armando el informe de riesgo',
  oportunidad_guardar: 'Guardando la licitación en tu seguimiento',
  foro_respuestas: 'Leyendo las respuestas del foro',
  oferta_revisar_admisibilidad: 'Revisando si tu empresa cumple los requisitos',
  diagnostico_armar: 'Armando el resumen final',
  hallazgos_ver: 'Repasando lo que ya encontramos',
  hallazgo_registrar: 'Anotando un punto a revisar',
  candidato_descartar: 'Descartando algo que no era un problema',
  dato_validar: 'Comprobando montos y fechas',
  docs_buscar: 'Buscando en las bases',
  docs_leer_pagina: 'Leyendo las bases',
  itemizado_ver: 'Revisando las partidas del presupuesto',
  mop_vigencia_verificar: 'Revisando tu inscripción en el registro del MOP',
  renac_verificar: 'Revisando tu inscripción en el registro del MINVU',
  postulacion_evaluar_ofertante: 'Viendo a qué licitaciones puedes postular',
  postulacion_preparar: 'Preparando los documentos para postular',
  competidores_posibles: 'Viendo qué empresas podrían competir',
  competidores_analizar: 'Revisando cómo ofertan tus competidores',
  cliente_analizar: 'Revisando cómo se comporta el organismo comprador',
  cliente_datos: 'Leyendo lo guardado del organismo comprador',
  cliente_patrones_registrar: 'Comprobando las conclusiones sobre el organismo',
  cliente_patrones_ver: 'Repasando lo que ya sabemos del organismo',
}

export function etiquetaHerramienta(nombre: string): string {
  return ETIQUETAS_HERRAMIENTA[nombre.replace(/^mcp__ccpgpt__/, '')] ?? 'Trabajando en tu consulta'
}

/** Lo que se le muestra a la persona como resultado de un paso: sin mensajes técnicos de error ni textos genéricos. */
export function resultadoHerramienta(h: { estado: string; resumen?: string | null }): string {
  if (h.estado === 'error') return 'No se pudo completar este paso.'
  return h.resumen && h.resumen !== 'Datos recibidos' ? h.resumen : ''
}

/** Los datos con que se llamó la herramienta, como texto corto y sin nombres de campos (ej. «1048-93-LR26 · Ñuble»). */
export function detalleHerramienta(input: Record<string, unknown> | null | undefined): string {
  if (!input) return ''
  return Object.values(input)
    .filter((v): v is string | number => (typeof v === 'string' && v.trim() !== '' && v.length <= 60) || typeof v === 'number')
    .slice(0, 2)
    .map(String)
    .join(' · ')
}
