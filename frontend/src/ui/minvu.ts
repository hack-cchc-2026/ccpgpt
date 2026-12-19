/**
 * Registro Nacional de Contratistas MINVU (D.S. N° 127 (V. y U.), de 1977).
 *
 * Rubros y registros del art. 6° y cuadro de requisitos económicos del art. 15
 * (capital mínimo y monto máximo por obra, en UF), según el texto actualizado
 * publicado por el MINVU. Aquí la inscripción se declara desde el certificado
 * del contratista (vigencia de 60 días); se puede revisar por RUT en el RENAC
 * (appregistrostecnicos.minvu.cl, ver renac-minvu/).
 */

export type CodigoRegistroMINVU = 'A1' | 'A2' | 'B1' | 'B2' | 'B3' | 'C1' | 'C2' | 'C3'
export type CategoriaMINVU = '1ª' | '2ª' | '3ª' | '4ª'

export interface RegistroMINVU {
  codigo: CodigoRegistroMINVU
  rubro: string
  nombre: string
  grupo: 1 | 2 | 3
}

export const REGISTROS_MINVU: RegistroMINVU[] = [
  { codigo: 'A1', rubro: 'Edificación', nombre: 'Viviendas', grupo: 1 },
  { codigo: 'A2', rubro: 'Edificación', nombre: 'Edificios que no constituyen viviendas', grupo: 1 },
  { codigo: 'B1', rubro: 'Urbanización', nombre: 'Obras viales', grupo: 2 },
  { codigo: 'B2', rubro: 'Urbanización', nombre: 'Obras sanitarias', grupo: 2 },
  { codigo: 'B3', rubro: 'Urbanización', nombre: 'Obras de electrificación', grupo: 3 },
  { codigo: 'C1', rubro: 'Especialidades', nombre: 'Instalaciones sanitarias domiciliarias', grupo: 3 },
  { codigo: 'C2', rubro: 'Especialidades', nombre: 'Instalaciones eléctricas domiciliarias', grupo: 3 },
  { codigo: 'C3', rubro: 'Especialidades', nombre: 'Otras especialidades', grupo: 3 },
]

/** Especialidades del registro C3 (art. 6°, letra C). */
export const ESPECIALIDADES_C3: { letra: string; nombre: string }[] = [
  { letra: 'a', nombre: 'Transportación mecánica' },
  { letra: 'b', nombre: 'Climas artificiales' },
  { letra: 'c', nombre: 'Incineración' },
  { letra: 'd', nombre: 'Estructuras metálicas' },
  { letra: 'e', nombre: 'Pinturas y empapelados' },
  { letra: 'f', nombre: 'Carpintería' },
  { letra: 'g', nombre: 'Impermeabilidad y aislación' },
  { letra: 'h', nombre: 'Hojalatería' },
  { letra: 'i', nombre: 'Tabiquerías' },
  { letra: 'j', nombre: 'Colocación de vidrios' },
  { letra: 'k', nombre: 'Revestimientos y estucos' },
  { letra: 'l', nombre: 'Pavimentos domiciliarios y pisos' },
  { letra: 'm', nombre: 'Paisajismo' },
  { letra: 'n', nombre: 'Decoración de interiores' },
  { letra: 'ñ', nombre: 'Movimiento de tierras' },
  { letra: 'o', nombre: 'Equipamiento comunitario' },
  { letra: 'p', nombre: 'Obras menores de pavimentación' },
  { letra: 'q', nombre: 'Demolición' },
  { letra: 'r', nombre: 'Remodelación y reparación de edificios' },
]

export const CATEGORIAS_MINVU: CategoriaMINVU[] = ['1ª', '2ª', '3ª', '4ª']

/** Art. 15: capital mínimo y monto máximo por obra en UF (null = sin límite). */
const CUADRO_ART15: Record<1 | 2 | 3, Record<CategoriaMINVU, { capital_uf: number; monto_max_uf: number | null }>> = {
  1: {
    '1ª': { capital_uf: 28_000, monto_max_uf: null },
    '2ª': { capital_uf: 14_000, monto_max_uf: 56_000 },
    '3ª': { capital_uf: 7_000, monto_max_uf: 28_000 },
    '4ª': { capital_uf: 350, monto_max_uf: 7_000 },
  },
  2: {
    '1ª': { capital_uf: 16_000, monto_max_uf: null },
    '2ª': { capital_uf: 8_000, monto_max_uf: 32_000 },
    '3ª': { capital_uf: 4_000, monto_max_uf: 16_000 },
    '4ª': { capital_uf: 200, monto_max_uf: 4_000 },
  },
  3: {
    '1ª': { capital_uf: 10_000, monto_max_uf: null },
    '2ª': { capital_uf: 5_000, monto_max_uf: 20_000 },
    '3ª': { capital_uf: 2_500, monto_max_uf: 10_000 },
    '4ª': { capital_uf: 125, monto_max_uf: 2_500 },
  },
}

export interface InscripcionMINVU {
  registro: CodigoRegistroMINVU
  categoria: CategoriaMINVU
  /** Solo para C3: letras de especialidad (a, b, ñ…). */
  especialidades: string[]
}

export interface DeclaracionMINVU {
  razon_social: string
  inscripciones: InscripcionMINVU[]
  certificado_n: string
  /** Fecha de emisión del certificado, o de la consulta al RENAC (YYYY-MM-DD); vale 60 días. */
  emitido: string
  declaradoEn: string
  /** 'renac' si se leyó en vivo de appregistrostecnicos.minvu.cl; si no, la declaró la empresa. */
  fuente?: 'renac' | 'declarada'
  rol?: string | null
  region?: string | null
}

/** Respuesta de la consulta en vivo al RENAC (Registro Nacional de Contratistas MINVU). */
export interface PerfilRENAC {
  rut: string
  nombre: string | null
  estado: 'vigente' | 'no_vigente' | 'sin_inscripcion' | 'error'
  rol?: string | null
  region?: string | null
  registros: { rol: string; region: string; registro: string; estado: string }[]
  inscripciones: {
    texto: string
    registro: CodigoRegistroMINVU | null
    categoria: CategoriaMINVU | null
    resolucion: string | null
    fecha: string | null
    estado: string | null
    vigente: boolean
  }[]
  declaracion: Omit<DeclaracionMINVU, 'declaradoEn'> | null
  mensaje: string
  desde_cache?: boolean
  fuente: string
}

export const VIGENCIA_CERTIFICADO_DIAS = 60
export const URL_REGISTRO_MINVU = 'https://appregistrostecnicos.minvu.cl/'

export function registroMINVU(codigo: CodigoRegistroMINVU): RegistroMINVU {
  return REGISTROS_MINVU.find((r) => r.codigo === codigo) ?? REGISTROS_MINVU[0]
}

export function topesCategoria(ins: Pick<InscripcionMINVU, 'registro' | 'categoria'>) {
  return CUADRO_ART15[registroMINVU(ins.registro).grupo][ins.categoria]
}

/** Días que quedan de vigencia del certificado (negativo si venció); null si no hay fecha. */
export function diasVigenciaCertificado(emitido: string, hoy = new Date()): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(emitido)) return null
  const [a, m, d] = emitido.split('-').map(Number)
  const vence = Date.UTC(a, m - 1, d + VIGENCIA_CERTIFICADO_DIAS)
  const hoyUTC = Date.UTC(hoy.getFullYear(), hoy.getMonth(), hoy.getDate())
  return Math.round((vence - hoyUTC) / 86_400_000)
}

export function etiquetaInscripcionMINVU(ins: InscripcionMINVU): string {
  const reg = registroMINVU(ins.registro)
  const esp = ins.registro === 'C3' && ins.especialidades.length ? ` (${ins.especialidades.join(', ')})` : ''
  return `${reg.codigo} ${reg.nombre}${esp}, ${ins.categoria} categoría`
}
