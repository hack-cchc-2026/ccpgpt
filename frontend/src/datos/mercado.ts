/**
 * Datos REALES de Mercado Público (muestra bajada con scripts/mercado.mjs).
 * Sin datos de personas: el script descarta funcionarios, responsables y proveedores.
 */
import datos from './mercado.json'

export interface FichaMP {
  codigo: string
  nombre: string
  descripcion: string | null
  estado: string | null
  tipo: string | null
  organismo: string | null
  unidad: string | null
  comuna: string | null
  region: string | null
  moneda: string | null
  monto_estimado: number | null
  plazo: { valor: number; unidad: string | null } | null
  financiamiento: string | null
  subcontratacion: boolean
  codigo_bip: string | null
  reclamos_organismo: number | null
  categoria: string | null
  fechas: {
    publicacion: string | null
    preguntas_inicio: string | null
    preguntas_fin: string | null
    respuestas: string | null
    visita_terreno: string | null
    cierre: string | null
    apertura_tecnica: string | null
    adjudicacion_estimada: string | null
  }
}

export interface AdjudicadaMP {
  codigo: string
  nombre: string
  tipo: string | null
  region: string | null
  organismo: string | null
  moneda: string | null
  categoria: string | null
  monto_estimado: number | null
  monto_adjudicado: number | null
  oferentes: number | null
  fecha_adjudicacion: string | null
}

interface Mercado {
  fuente: string
  generado_en: string
  activas_total: number
  obras_abiertas_total: number
  abiertas: FichaMP[]
  historia: { adjudicadas: number; desiertas: number; desde: string | null; hasta: string | null }
  adjudicadas: AdjudicadaMP[]
}

const mayuscula = (s: string | null) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s)
const crudo = datos as unknown as Mercado
export const mercado: Mercado = {
  ...crudo,
  abiertas: crudo.abiertas.map((f) => ({ ...f, region: mayuscula(f.region) })),
  adjudicadas: crudo.adjudicadas.map((a) => ({ ...a, region: mayuscula(a.region) })),
}

export const buscarFicha = (codigo: string) => mercado.abiertas.find((f) => f.codigo === codigo) ?? null

const cuantil = (orden: number[], q: number) => {
  if (!orden.length) return 0
  const i = (orden.length - 1) * q
  const a = Math.floor(i)
  return orden[a] + (orden[Math.min(a + 1, orden.length - 1)] - orden[a]) * (i - a)
}

/** Diferencia (%) entre lo adjudicado y lo estimado en obras reales comparables. */
function calcular() {
  const brechas = mercado.adjudicadas
    .filter((a) => a.moneda === 'CLP' && a.monto_estimado && a.monto_adjudicado)
    .map((a) => ((a.monto_adjudicado! - a.monto_estimado!) / a.monto_estimado!) * 100)
    .filter((b) => b > -70 && b < 70) // fuera de ese rango casi siempre es un error de carga (montos con y sin IVA, por ítem)
    .sort((x, y) => x - y)
  const oferentes = mercado.adjudicadas.map((a) => a.oferentes).filter((n): n is number => n != null).sort((x, y) => x - y)
  const { adjudicadas, desiertas } = mercado.historia
  return {
    brechas,
    n: brechas.length,
    mediana: cuantil(brechas, 0.5),
    p25: cuantil(brechas, 0.25),
    p75: cuantil(brechas, 0.75),
    oferentesMediana: Math.round(cuantil(oferentes, 0.5)),
    unOferente: oferentes.length ? oferentes.filter((n) => n <= 1).length / oferentes.length : 0,
    tasaDesierta: adjudicadas + desiertas ? desiertas / (adjudicadas + desiertas) : 0,
    obrasCerradas: adjudicadas + desiertas,
  }
}

export const estadisticas = calcular()

/** Obras adjudicadas comparables, una por una (mismo filtro que las brechas). */
export const comparables = mercado.adjudicadas
  .filter((a) => a.moneda === 'CLP' && a.monto_estimado && a.monto_adjudicado)
  .map((a) => ({ ...a, brecha: ((a.monto_adjudicado! - a.monto_estimado!) / a.monto_estimado!) * 100 }))
  .filter((a) => a.brecha > -70 && a.brecha < 70)

const mediana = (v: number[]) => cuantil([...v].sort((x, y) => x - y), 0.5)

/** Diferencia mediana según cuántas ofertas recibió la obra. */
export const porCompetencia = [
  { etiqueta: '1 o 2 ofertas', f: (n: number) => n <= 2 },
  { etiqueta: '3 o 4 ofertas', f: (n: number) => n >= 3 && n <= 4 },
  { etiqueta: '5 o más', f: (n: number) => n >= 5 },
].map(({ etiqueta, f }) => {
  const v = comparables.filter((a) => a.oferentes != null && f(a.oferentes)).map((a) => a.brecha)
  return { etiqueta, n: v.length, valor: v.length ? mediana(v) : 0 }
})

/** Cuántas obras recibieron 1, 2, … ofertas (10 o más juntas). */
export const distribucionOferentes = (() => {
  const of = mercado.adjudicadas.map((a) => a.oferentes).filter((n): n is number => n != null && n > 0)
  return [...Array.from({ length: 9 }, (_, i) => ({ etiqueta: String(i + 1), n: of.filter((n) => n === i + 1).length })),
    { etiqueta: '10+', n: of.filter((n) => n >= 10).length }]
})()

/** Mediana de ofertas sobre y bajo un monto. */
export function ofertasSegunMonto(corte: number) {
  const con = mercado.adjudicadas.filter((a) => a.moneda === 'CLP' && a.monto_estimado && a.oferentes)
  const sobre = con.filter((a) => a.monto_estimado! >= corte).map((a) => a.oferentes!)
  const bajo = con.filter((a) => a.monto_estimado! < corte).map((a) => a.oferentes!)
  return { sobre: Math.round(mediana(sobre)), bajo: Math.round(mediana(bajo)), nSobre: sobre.length, nBajo: bajo.length }
}
