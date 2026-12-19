export const ICONO_SEV = { alta: '▲', media: '■', baja: '●' } as const

const clp = new Intl.NumberFormat('es-CL', { style: 'currency', currency: 'CLP', maximumFractionDigits: 0 })
const entero = new Intl.NumberFormat('es-CL')

/** null, undefined, NaN e ±Infinity se muestran como «—», nunca como «$NaN» (A10-15). */
const sinValor = (n: number | null | undefined): n is null | undefined => n == null || !Number.isFinite(n)

export const formatoCLP = (n: number | null | undefined) => (sinValor(n) ? '—' : clp.format(n))
export const formatoEntero = (n: number | null | undefined) => (sinValor(n) ? '—' : entero.format(n))
export const formatoUSD = (n: number | null | undefined) => (sinValor(n) ? '—' : `US$ ${n.toFixed(n < 1 ? 3 : 2)}`)
export const formatoPct = (n: number | null | undefined, decimales = 0) =>
  sinValor(n) ? '—' : `${(n * 100).toFixed(decimales).replace('.', ',')} %`

/** '2027-01-05' (o '2027-01-05T15:00:00') → '05/01/2027' */
export const formatoFecha = (iso?: string | null) => {
  if (!iso) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso.slice(0, 10))
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '—'
}

/** Una fecha sola ('2026-12-21') se lee en hora local, no UTC: si no, en Chile cae el día anterior. */
const aFecha = (iso: string) => new Date(iso.length === 10 ? `${iso}T12:00` : iso)

export const ETIQUETA_TIPO: Record<string, string> = {
  requisito_excesivo: 'Requisito excesivo',
  requisito_ambiguo: 'Requisito ambiguo',
  incumple_perfil: 'No cumple el perfil',
  presupuesto_riesgo: 'Riesgo de presupuesto',
  inconsistencia_itemizado_eett: 'Itemizado vs. EETT',
  inconsistencia_laminas: 'Láminas vs. EETT',
  documento_faltante: 'Documento faltante',
  contenido_sospechoso: 'Contenido sospechoso',
}

export const ETIQUETA_MODULO: Record<string, string> = { A: 'Admisibilidad', B: 'Presupuesto', C: 'Diseño' }

export const ETIQUETA_DOC: Record<string, string> = {
  bases_administrativas: 'Bases administrativas',
  eett: 'Especificaciones técnicas',
  itemizado: 'Itemizado',
  laminas: 'Láminas',
}

export const ETIQUETA_HERRAMIENTA: Record<string, string> = {
  docs_buscar: 'Busca en los documentos',
  docs_leer_pagina: 'Lee una página',
  itemizado_ver: 'Revisa el itemizado',
  normativa_consultar: 'Consulta la normativa',
  licitacion_ver: 'Revisa la ficha de la licitación',
  dato_validar: 'Valida un dato',
  riesgo_predecir: 'Consulta el modelo de riesgo',
  riesgo_ponderar: 'Pondera el riesgo',
  dato_corregir_proponer: 'Propone una corrección',
  perfil_empresa_ver: 'Revisa el perfil de la empresa',
  correcciones_consultar: 'Consulta correcciones anteriores',
  hallazgo_registrar: 'Registra un hallazgo',
  candidato_descartar: 'Descarta un candidato',
}

const millones = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 0 })
const millonesDec = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 1 })
/** 450000000 → '$450 M'; 1250000 → '$1,3 M' */
export const montoCorto = (n: number | null | undefined) => {
  if (sinValor(n)) return '—'
  const m = n / 1_000_000
  return `$${(m < 10 ? millonesDec : millones).format(m)} M`
}

/**
 * Días de calendario desde hoy hasta una fecha ISO: el 21 visto el 19 es «en 2 días», a cualquier hora.
 * Negativo si ya pasó (también si es hoy y la hora ya pasó). Es el mismo cálculo que el Panel de control.
 */
export const diasHasta = (iso: string) => {
  const fin = new Date(iso.length <= 10 ? `${iso}T23:59:00` : iso)
  if (Number.isNaN(fin.getTime())) return Number.NaN
  const ahora = new Date()
  const dias = Math.round((Date.UTC(fin.getFullYear(), fin.getMonth(), fin.getDate())
    - Date.UTC(ahora.getFullYear(), ahora.getMonth(), ahora.getDate())) / 86_400_000)
  return dias >= 0 && fin.getTime() < ahora.getTime() ? -1 : dias
}

/** 'en 18 días', 'Cierra hoy', 'Cerró'; urgente si faltan 7 días o menos. */
export function cierreRelativo(iso?: string | null) {
  if (!iso) return { texto: '—', urgente: false, pasado: false }
  const dias = diasHasta(iso)
  if (!Number.isFinite(dias)) return { texto: '—', urgente: false, pasado: false }
  if (dias < 0) return { texto: 'Cerró', urgente: false, pasado: true }
  if (dias === 0) return { texto: 'Cierra hoy', urgente: true, pasado: false }
  return { texto: `en ${dias} ${dias === 1 ? 'día' : 'días'}`, urgente: dias <= 7, pasado: false }
}

/** '2026-12-21T15:00' → '21 dic' (con hora si se pide) */
export const fechaCorta = (iso?: string | null, conHora = false) => {
  if (!iso) return '—'
  const d = aFecha(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const texto = d.toLocaleDateString('es-CL', { day: 'numeric', month: 'short' }).replace('.', '')
  return conHora && iso.length > 10 ? `${texto}, ${d.toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit' })}` : texto
}

export const signoPct = (n: number) => !Number.isFinite(n) ? '—' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(Math.round(n))} %`

/** Mercado Público publica muchos nombres en mayúsculas: se pasan a tipo oración para leerlos. */
export function capitalizar(s: string) {
  if (s !== s.toUpperCase()) return s
  const minus = s.toLowerCase()
  return minus.charAt(0).toUpperCase() + minus.slice(1)
}

/** Tramos de licitación pública de ChileCompra según el monto en UTM. */
export const TIPO_LICITACION: Record<string, string> = {
  L1: 'Licitación pública, menos de 100 UTM',
  LE: 'Licitación pública, 100 a 1.000 UTM',
  LP: 'Licitación pública, 1.000 a 2.000 UTM',
  LQ: 'Licitación pública, 2.000 a 5.000 UTM',
  LR: 'Licitación pública, 5.000 UTM o más',
}

const MENORES = new Set(['de', 'del', 'la', 'las', 'los', 'y', 'e', 'en', 'para', 'por', 'a'])
/** Nombres propios en mayúsculas → 'I Municipalidad de El Tabo'. */
export function nombrePropio(s: string | null | undefined) {
  if (!s) return ''
  if (s !== s.toUpperCase()) return s
  return s.toLowerCase().split(' ').map((p, i) => (i > 0 && MENORES.has(p) ? p : p.charAt(0).toUpperCase() + p.slice(1))).join(' ')
}

const REGION_CORTA: Record<string, string> = {
  'Metropolitana de Santiago': 'Metropolitana',
  'Libertador General Bernardo O´Higgins': "O'Higgins",
  'Aysén del General Carlos Ibáñez del Campo': 'Aysén',
  'Magallanes y de la Antártica Chilena': 'Magallanes',
}
export const regionCorta = (r: string) => REGION_CORTA[r] ?? r.charAt(0).toUpperCase() + r.slice(1)

/** Solo un error de hallazgo_registrar es un rechazo del verificador F4; el resto son errores
 *  de la herramienta (parámetros, página inexistente, fallo interno) (A10-19). */
export const esRechazoF4 = (p: { is_error?: number | boolean | null; herramienta?: string | null }) =>
  Boolean(p.is_error) && p.herramienta === 'hallazgo_registrar'

export const textoErrorPaso = (p: { herramienta?: string | null }) =>
  p.herramienta === 'hallazgo_registrar'
    ? 'El verificador rechazó una cita'
    : `Error en «${ETIQUETA_HERRAMIENTA[p.herramienta ?? ''] ?? p.herramienta ?? 'herramienta'}»`
