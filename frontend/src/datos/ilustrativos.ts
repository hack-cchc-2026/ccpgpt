/**
 * Datos ILUSTRATIVOS (ficticios): lo que el harness todavía no produce.
 * Todo lo que sale de aquí se muestra con la etiqueta "Ilustrativo" en la interfaz.
 * Sin RUT ni nombres de personas naturales.
 */
import type { Hallazgo, Licitacion, Perfil } from '../api.ts'

export interface CasoIlustrativo {
  caso: string
  modo: Perfil
  licitacion: Licitacion
  hallazgos: Hallazgo[]
}

export interface Presupuesto {
  brecha_esperada_pct: number
  brecha_rango_pct: [number, number]
  p_desierta: number
  p_desierta_rango: [number, number]
  dias_adjudicar: number
  dias_rango: [number, number]
  comparables: number
  alertas: string[]
  distribucion: number[] // brecha (%) de obras comparables
}

export interface ItemAdmisibilidad {
  requisito: string
  exigido: string
  empresa: string
  estado: 'cumple' | 'no_cumple' | 'revisar'
  cita: string
}

const h = (id: string, modulo: 'A' | 'B' | 'C', tipo: string, severidad: Hallazgo['severidad'],
  doc_id: string, pagina: number, cita_textual: string, explicacion: string): Hallazgo => ({
  hallazgo_id: id, modulo, tipo, severidad, doc_id, pagina, cita_textual, explicacion,
  candidato_id: null, estado: 'pendiente',
})

export const casosIlustrativos: CasoIlustrativo[] = [
  {
    caso: 'I01',
    modo: 'mandante',
    licitacion: {
      codigo: '9999-12-LR26',
      nombre: 'Reposición Escuela Básica Los Aromos',
      mandante: 'Dirección de Arquitectura Regional (ejemplo)',
      tipo_mandante: 'MOP',
      tipo_licitacion: 'LR',
      monto_estimado_clp: 2_340_000_000,
      fechas: { publicacion: '2027-01-11', cierre_foro: '2027-01-25', cierre_ofertas: '2027-02-15' },
      documentos: [],
    },
    hallazgos: [
      h('H-001', 'A', 'requisito_excesivo', 'alta', 'BA-01', 9,
        'experiencia mínima de 5 obras de establecimientos educacionales en los últimos 3 años',
        'El requisito de experiencia restringe la competencia: pocas empresas regionales lo cumplen. Considerar 3 obras en 5 años.'),
      h('H-002', 'A', 'requisito_ambiguo', 'media', 'BA-01', 14,
        'deberá acreditar capacidad económica suficiente',
        'No define cómo se mide la capacidad económica (capital, patrimonio, boleta). Genera consultas en el foro y riesgo de reclamo.'),
      h('H-003', 'B', 'presupuesto_riesgo', 'alta', 'BA-01', 3,
        'El presupuesto oficial es de $2.340.000.000, IVA incluido',
        'El monto está 18 % bajo obras comparables. Probabilidad de que la licitación quede desierta: 41 %.'),
      h('H-004', 'C', 'inconsistencia_laminas', 'media', 'ET-01', 22,
        'cubierta de panel tipo sándwich de 50 mm',
        'La lámina AR-05 indica panel de 75 mm; las EETT, 50 mm.'),
    ],
  },
  {
    caso: 'I02',
    modo: 'ofertante',
    licitacion: {
      codigo: '9999-31-LP26',
      nombre: 'Mejoramiento Ruta Costera, tramo 3',
      mandante: 'Dirección de Vialidad Regional (ejemplo)',
      tipo_mandante: 'MOP',
      tipo_licitacion: 'LP',
      monto_estimado_clp: 1_180_000_000,
      fechas: { publicacion: '2027-01-04', cierre_foro: '2027-01-18', cierre_ofertas: '2027-02-01' },
      documentos: [],
    },
    hallazgos: [
      h('H-001', 'A', 'incumple_perfil', 'alta', 'BA-01', 7,
        'inscrito en el Registro de Contratistas del MOP, categoría 1ª en obras viales',
        'La empresa está inscrita en 2ª categoría. No cumple este requisito de admisibilidad.'),
      h('H-002', 'A', 'documento_faltante', 'media', 'BA-01', 11,
        'certificado de experiencia emitido por el mandante',
        'Falta el certificado de una de las tres obras declaradas en el perfil.'),
      h('H-003', 'C', 'inconsistencia_itemizado_eett', 'media', 'ET-01', 18,
        'carpeta asfáltica de 7 cm de espesor',
        'El itemizado valoriza 5 cm. Conviene preguntar en el foro antes de ofertar.'),
    ],
  },
]

export const presupuestoIlustrativo: Record<string, Presupuesto> = {
  C01: {
    brecha_esperada_pct: -9, brecha_rango_pct: [-30, 12], p_desierta: 0.27, p_desierta_rango: [0.18, 0.38],
    dias_adjudicar: 74, dias_rango: [52, 101], comparables: 38,
    alertas: ['Monto redondeado a la centena de millón'],
    distribucion: [-42, -35, -31, -27, -24, -22, -20, -18, -15, -14, -12, -11, -10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 6, 8, 9, 11, 13, 15, 18, 21, 25, 29, 34],
  },
  I01: {
    brecha_esperada_pct: -18, brecha_rango_pct: [-39, 3], p_desierta: 0.41, p_desierta_rango: [0.3, 0.53],
    dias_adjudicar: 96, dias_rango: [70, 128], comparables: 24,
    alertas: ['Posible mezcla de montos con y sin IVA', 'Monto redondeado a la decena de millón'],
    distribucion: [-48, -40, -36, -33, -30, -28, -25, -23, -21, -19, -18, -16, -14, -12, -10, -8, -6, -4, -1, 2, 5, 9, 14, 20],
  },
  I02: {
    brecha_esperada_pct: -4, brecha_rango_pct: [-25, 17], p_desierta: 0.19, p_desierta_rango: [0.12, 0.28],
    dias_adjudicar: 61, dias_rango: [45, 82], comparables: 51,
    alertas: [],
    distribucion: Array.from({ length: 51 }, (_, i) => Math.round(-30 + i * 1.2 + Math.sin(i) * 4)),
  },
}

export const perfilEmpresa = {
  razon_social: 'Constructora Sintética Ltda.',
  capital_uf: 48_000,
  registros: ['Registro de Contratistas MOP, obras viales, 2ª categoría', 'Registro MINVU, edificación, 2ª categoría'],
  experiencia: [
    { tipo_obra: 'Puente de hormigón armado', monto_uf: 62_000, anio: 2024 },
    { tipo_obra: 'Pavimentación de camino rural', monto_uf: 35_000, anio: 2025 },
    { tipo_obra: 'Mejoramiento de accesos viales', monto_uf: 21_000, anio: 2026 },
  ],
}

export const admisibilidadIlustrativa: ItemAdmisibilidad[] = [
  { requisito: 'Registro de contratistas', exigido: 'MOP obras viales, 1ª categoría', empresa: '2ª categoría', estado: 'no_cumple', cita: 'BA-01 p. 7' },
  { requisito: 'Capital mínimo', exigido: '40.000 UF', empresa: '48.000 UF', estado: 'cumple', cita: 'BA-01 p. 8' },
  { requisito: 'Experiencia en obras similares', exigido: '3 obras viales en 5 años', empresa: '2 obras viales + 1 de accesos', estado: 'revisar', cita: 'BA-01 p. 9' },
  { requisito: 'Boleta de seriedad de la oferta', exigido: '1 % del presupuesto', empresa: 'Por emitir', estado: 'revisar', cita: 'BA-01 p. 12' },
]

export const documentosOferta = [
  'Formulario de identificación del oferente',
  'Declaración jurada de no tener inhabilidades',
  'Certificado de inscripción vigente en el registro',
  'Boleta de garantía de seriedad de la oferta',
  'Certificados de experiencia (3 obras)',
  'Oferta económica con itemizado valorizado',
  'Programa de trabajo (carta Gantt)',
]

export const preguntasForo = [
  { pregunta: 'En la partida 4.2.1, el itemizado indica 120 m³ de hormigón G25 y las EETT 150 m³. ¿Cuál cantidad debe considerarse para la oferta?', cita: 'ET-01 p. 6 · IT-01 p. 4' },
  { pregunta: 'La partida 5.3 (Malla ACMA C-139) está especificada en las EETT pero no aparece en el itemizado. ¿Debe incluirse en el precio de otra partida o se agregará al itemizado?', cita: 'ET-01 p. 7' },
]
