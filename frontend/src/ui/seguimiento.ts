import { useSyncExternalStore } from 'react'
import type { CasoReal, ClasificacionDS75, Severidad } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado, type FichaMP } from '../datos/mercado.ts'
import { diasHasta } from '../formato.ts'

/**
 * Cartera de seguimiento de proyectos y licitaciones.
 * Centraliza el estado del flujo de decisión (etapa, notas, checklist y cobertura
 * de herramientas ya ejecutadas) en localStorage, sincronizado en vivo entre vistas.
 */

export type EtapaProyecto = 'radar' | 'estudio' | 'foro' | 'oferta' | 'cerrada'

export interface InfoEtapa {
  id: EtapaProyecto
  titulo: string
  corto: string
  descripcion: string
}

export const ETAPAS: InfoEtapa[] = [
  { id: 'radar', titulo: 'En radar', corto: 'Radar', descripcion: 'Obras guardadas para evaluar si conviene entrar.' },
  { id: 'estudio', titulo: 'En estudio', corto: 'Estudio', descripcion: 'Revisando bases, historia BIP y presupuesto.' },
  { id: 'foro', titulo: 'Foro abierto', corto: 'Foro', descripcion: 'Preparando o enviando consultas al mandante.' },
  { id: 'oferta', titulo: 'Preparando oferta', corto: 'Oferta', descripcion: 'Armando precio, garantías y anexos.' },
  { id: 'cerrada', titulo: 'Ofertada / Cerrada', corto: 'Cerrada', descripcion: 'Postulación enviada o descartada.' },
]

export type TonoCobertura = 'ok' | 'media' | 'alta'

export interface CoberturaProyecto {
  mop?: {
    estado: TonoCobertura
    clasificacion?: ClasificacionDS75
    etiqueta: string
    motivo?: string
  }
  bip?: {
    estado: TonoCobertura
    codigoBip?: string
    desiertas?: number
    anios?: string
    etiqueta: string
  }
  bases?: {
    estado: TonoCobertura
    total: number
    altas: number
    revisados: number
  }
  riesgo?: {
    estado: TonoCobertura
    semaforo: string
    margenPct?: number
    optimoClp?: number
  }
  paquete?: {
    estado: TonoCobertura
    garantias: number
    anexos: number
    avisos: number
  }
}

export interface FechasProyecto {
  publicacion?: string | null
  visita_terreno?: string | null
  cierre_foro?: string | null
  respuestas?: string | null
  cierre_ofertas?: string | null
  adjudicacion?: string | null
}

export interface ProyectoSeguido {
  codigo: string
  casoId?: string | null
  nombre: string
  organismo: string
  comuna?: string | null
  region?: string | null
  monto: number | null
  moneda?: string | null
  codigoBip?: string | null
  fechas: FechasProyecto
  etapa: EtapaProyecto
  origen: 'mercado' | 'caso' | 'copiloto' | 'postulacion' | 'ejemplo'
  ficticia?: boolean
  notas: string
  checklist: Record<string, boolean>
  checklistExtra?: string[]
  cobertura: CoberturaProyecto
  agregadoEn: string
  actualizadoEn: string
}

export interface HitoProximo {
  tipo: 'visita' | 'foro' | 'respuestas' | 'cierre' | 'adjudicacion'
  etiqueta: string
  fecha: string
  dias: number
  urgente: boolean
}

const CLAVE_SEGUIMIENTO = 'ccpgpt:seguimiento-v1'

export function tonoClasificacionDS75(c: ClasificacionDS75): TonoCobertura {
  if (c === 'elegible') return 'ok'
  if (c === 'revisar_bases' || c === 'no_verificado') return 'media'
  return 'alta'
}

export function proyectoDesdeFicha(f: FichaMP, etapa: EtapaProyecto = 'radar'): Omit<ProyectoSeguido, 'agregadoEn' | 'actualizadoEn'> {
  return {
    codigo: f.codigo,
    casoId: null,
    nombre: f.nombre,
    organismo: f.organismo ?? '—',
    comuna: f.comuna,
    region: f.region,
    monto: f.moneda === 'CLP' ? f.monto_estimado : null,
    moneda: f.moneda,
    codigoBip: f.codigo_bip,
    fechas: {
      publicacion: f.fechas.publicacion,
      visita_terreno: f.fechas.visita_terreno,
      cierre_foro: f.fechas.preguntas_fin,
      respuestas: f.fechas.respuestas,
      cierre_ofertas: f.fechas.cierre,
      adjudicacion: f.fechas.adjudicacion_estimada,
    },
    etapa,
    origen: 'mercado',
    notas: '',
    checklist: {},
    cobertura: {},
  }
}

export function proyectoDesdeCaso(c: CasoReal, etapa: EtapaProyecto = 'estudio'): Omit<ProyectoSeguido, 'agregadoEn' | 'actualizadoEn'> {
  const hs = c.hallazgos ?? []
  const altas = hs.filter((h) => h.severidad === 'alta').length
  const lic = c.licitacion as CasoReal['licitacion'] & { comuna?: string | null; region?: string | null }
  return {
    codigo: c.licitacion.codigo,
    casoId: c.caso,
    nombre: c.licitacion.nombre,
    organismo: c.licitacion.mandante ?? '—',
    comuna: lic.comuna ?? null,
    region: lic.region ?? null,
    monto: c.licitacion.monto_estimado_clp,
    moneda: 'CLP',
    fechas: {
      publicacion: c.licitacion.fechas?.publicacion ?? null,
      cierre_foro: c.licitacion.fechas?.cierre_foro ?? null,
      cierre_ofertas: c.licitacion.fechas?.cierre_ofertas ?? null,
    },
    etapa,
    origen: 'caso',
    notas: '',
    checklist: {},
    cobertura: hs.length
      ? {
          bases: {
            estado: altas > 0 ? 'alta' : 'media',
            total: hs.length,
            altas,
            revisados: 0,
          },
        }
      : {},
  }
}

/** Semilla inicial con obras reales abiertas de la muestra + el caso ilustrativo I02 para que el tablero cobre vida al primer vistazo. */
function crearSemillaInicial(): ProyectoSeguido[] {
  const ahora = new Date().toISOString()
  const abiertasConMonto = mercado.abiertas
    .filter((f) => f.moneda === 'CLP' && (f.monto_estimado ?? 0) > 0 && f.fechas.cierre)
    .sort((a, b) => {
      const da = diasHasta(a.fechas.cierre!)
      const db = diasHasta(b.fechas.cierre!)
      // prioriza las que cierran pronto y aún no vencen
      const va = da >= 0 ? da : 9999 + Math.abs(da)
      const vb = db >= 0 ? db : 9999 + Math.abs(db)
      return va - vb
    })

  const semilla: ProyectoSeguido[] = []
  const etapasIniciales: EtapaProyecto[] = ['foro', 'estudio', 'radar']
  abiertasConMonto.slice(0, 3).forEach((f, idx) => {
    semilla.push({
      ...proyectoDesdeFicha(f, etapasIniciales[idx] ?? 'radar'),
      agregadoEn: ahora,
      actualizadoEn: ahora,
    })
  })

  const ejemplo = casosIlustrativos.find((c) => c.modo === 'ofertante')
  if (ejemplo) {
    const altas = ejemplo.hallazgos.filter((h) => h.severidad === 'alta').length
    semilla.push({
      codigo: ejemplo.licitacion.codigo,
      casoId: ejemplo.caso,
      nombre: ejemplo.licitacion.nombre,
      organismo: ejemplo.licitacion.mandante,
      comuna: null,
      region: null,
      monto: ejemplo.licitacion.monto_estimado_clp,
      moneda: 'CLP',
      fechas: {
        publicacion: ejemplo.licitacion.fechas.publicacion ?? null,
        cierre_foro: ejemplo.licitacion.fechas.cierre_foro ?? null,
        cierre_ofertas: ejemplo.licitacion.fechas.cierre_ofertas ?? null,
      },
      etapa: 'oferta',
      origen: 'ejemplo',
      ficticia: true,
      notas: 'Caso de ejemplo con hallazgos de bases, admisibilidad y preguntas al foro ya cargados.',
      checklist: { 'Boleta de garantía de seriedad de la oferta': true, 'Certificado de inscripción vigente en Registro MOP': true },
      cobertura: {
        bases: {
          estado: altas > 0 ? 'alta' : 'media',
          total: ejemplo.hallazgos.length,
          altas,
          revisados: 0,
        },
      },
      agregadoEn: ahora,
      actualizadoEn: ahora,
    })
  }

  return semilla
}

function cargarInicial(): ProyectoSeguido[] {
  try {
    const crudo = localStorage.getItem(CLAVE_SEGUIMIENTO)
    if (crudo) {
      const parsed = JSON.parse(crudo)
      if (Array.isArray(parsed)) return parsed as ProyectoSeguido[]
    }
  } catch {
    /* reiniciar semilla */
  }
  const semilla = crearSemillaInicial()
  try {
    localStorage.setItem(CLAVE_SEGUIMIENTO, JSON.stringify(semilla))
  } catch {
    /* sin persistencia */
  }
  return semilla
}

let proyectos: ProyectoSeguido[] = cargarInicial()
const oyentes = new Set<() => void>()

function emitir() {
  try {
    localStorage.setItem(CLAVE_SEGUIMIENTO, JSON.stringify(proyectos))
  } catch {
    /* cuota llena */
  }
  oyentes.forEach((fn) => fn())
}

function suscribir(fn: () => void) {
  oyentes.add(fn)
  return () => {
    oyentes.delete(fn)
  }
}

export function useProyectosSeguidos(): ProyectoSeguido[] {
  return useSyncExternalStore(suscribir, () => proyectos)
}

export function obtenerProyectoSeguido(codigo: string): ProyectoSeguido | undefined {
  return proyectos.find((p) => p.codigo === codigo || p.casoId === codigo)
}

export function estaSeguido(codigo: string): boolean {
  return proyectos.some((p) => p.codigo === codigo || p.casoId === codigo)
}

export function seguirProyecto(
  entrada: Partial<Omit<ProyectoSeguido, 'agregadoEn' | 'actualizadoEn'>> & { codigo: string; nombre: string },
): ProyectoSeguido {
  const ahora = new Date().toISOString()
  const existente = proyectos.find((p) => p.codigo === entrada.codigo)
  if (existente) {
    const actualizado: ProyectoSeguido = {
      ...existente,
      ...entrada,
      fechas: { ...existente.fechas, ...(entrada.fechas ?? {}) },
      cobertura: { ...existente.cobertura, ...(entrada.cobertura ?? {}) },
      checklist: { ...existente.checklist, ...(entrada.checklist ?? {}) },
      actualizadoEn: ahora,
    }
    proyectos = proyectos.map((p) => (p.codigo === entrada.codigo ? actualizado : p))
    emitir()
    return actualizado
  }

  const nuevo: ProyectoSeguido = {
    codigo: entrada.codigo,
    casoId: entrada.casoId ?? null,
    nombre: entrada.nombre,
    organismo: entrada.organismo ?? '—',
    comuna: entrada.comuna ?? null,
    region: entrada.region ?? null,
    monto: entrada.monto ?? null,
    moneda: entrada.moneda ?? 'CLP',
    codigoBip: entrada.codigoBip ?? null,
    fechas: entrada.fechas ?? {},
    etapa: entrada.etapa ?? 'radar',
    origen: entrada.origen ?? 'mercado',
    ficticia: entrada.ficticia,
    notas: entrada.notas ?? '',
    checklist: entrada.checklist ?? {},
    checklistExtra: entrada.checklistExtra ?? [],
    cobertura: entrada.cobertura ?? {},
    agregadoEn: ahora,
    actualizadoEn: ahora,
  }
  proyectos = [nuevo, ...proyectos]
  emitir()
  return nuevo
}

export function dejarDeSeguir(codigo: string) {
  const next = proyectos.filter((p) => p.codigo !== codigo && p.casoId !== codigo)
  if (next.length === proyectos.length) return
  proyectos = next
  emitir()
}

export function moverEtapa(codigo: string, etapa: EtapaProyecto) {
  const ahora = new Date().toISOString()
  proyectos = proyectos.map((p) =>
    p.codigo === codigo || p.casoId === codigo ? { ...p, etapa, actualizadoEn: ahora } : p,
  )
  emitir()
}

export function actualizarCobertura(codigo: string, patch: Partial<CoberturaProyecto>) {
  const idx = proyectos.findIndex((p) => p.codigo === codigo || p.casoId === codigo)
  if (idx === -1) return
  const actual = proyectos[idx]
  const siguienteCob: CoberturaProyecto = { ...actual.cobertura, ...patch }
  // Evita re-renders infinitos si los datos relevantes no cambiaron
  if (JSON.stringify(actual.cobertura) === JSON.stringify(siguienteCob)) return
  const copia = [...proyectos]
  copia[idx] = { ...actual, cobertura: siguienteCob, actualizadoEn: new Date().toISOString() }
  proyectos = copia
  emitir()
}

export function guardarNotasProyecto(codigo: string, notas: string) {
  const idx = proyectos.findIndex((p) => p.codigo === codigo || p.casoId === codigo)
  if (idx === -1) return
  const copia = [...proyectos]
  copia[idx] = { ...copia[idx], notas, actualizadoEn: new Date().toISOString() }
  proyectos = copia
  emitir()
}

export function toggleChecklistProyecto(codigo: string, item: string) {
  const idx = proyectos.findIndex((p) => p.codigo === codigo || p.casoId === codigo)
  if (idx === -1) return
  const actual = proyectos[idx]
  const copia = [...proyectos]
  copia[idx] = {
    ...actual,
    checklist: { ...actual.checklist, [item]: !actual.checklist[item] },
    actualizadoEn: new Date().toISOString(),
  }
  proyectos = copia
  emitir()
}

export function agregarItemChecklist(codigo: string, texto: string) {
  const limpio = texto.trim()
  if (!limpio) return
  const idx = proyectos.findIndex((p) => p.codigo === codigo || p.casoId === codigo)
  if (idx === -1) return
  const actual = proyectos[idx]
  const extras = actual.checklistExtra ?? []
  if (extras.includes(limpio)) return
  const copia = [...proyectos]
  copia[idx] = {
    ...actual,
    checklistExtra: [...extras, limpio],
    actualizadoEn: new Date().toISOString(),
  }
  proyectos = copia
  emitir()
}

/** Calcula el próximo hito pendiente más cercano (visita, foro, respuestas o cierre). */
export function proximoHito(fechas: FechasProyecto): HitoProximo | null {
  const lista: Omit<HitoProximo, 'dias' | 'urgente'>[] = []
  if (fechas.visita_terreno) lista.push({ tipo: 'visita', etiqueta: 'Visita a terreno', fecha: fechas.visita_terreno })
  if (fechas.cierre_foro) lista.push({ tipo: 'foro', etiqueta: 'Cierre de foro', fecha: fechas.cierre_foro })
  if (fechas.respuestas) lista.push({ tipo: 'respuestas', etiqueta: 'Respuestas del foro', fecha: fechas.respuestas })
  if (fechas.cierre_ofertas) lista.push({ tipo: 'cierre', etiqueta: 'Cierre de ofertas', fecha: fechas.cierre_ofertas })
  if (fechas.adjudicacion) lista.push({ tipo: 'adjudicacion', etiqueta: 'Adjudicación est.', fecha: fechas.adjudicacion })

  const evaluados = lista
    .map((h) => {
      const dias = diasHasta(h.fecha)
      return { ...h, dias, urgente: dias >= 0 && dias <= 5 }
    })
    .sort((a, b) => a.dias - b.dias)

  const futuro = evaluados.find((h) => h.dias >= 0)
  return futuro ?? evaluados[evaluados.length - 1] ?? null
}

/** Cuenta cuántos de los 5 análisis están completos para un proyecto. */
export function contarCobertura(c: CoberturaProyecto): { hechos: number; total: number } {
  const hechos = [c.mop, c.bip, c.bases, c.riesgo, c.paquete].filter(Boolean).length
  return { hechos, total: 5 }
}

/** Resume severidades de hallazgos en cobertura.bases. */
export function coberturaDesdeHallazgos(
  hallazgos: { severidad: Severidad }[],
  revisados = 0,
): CoberturaProyecto['bases'] | undefined {
  if (!hallazgos.length) return undefined
  const altas = hallazgos.filter((h) => h.severidad === 'alta').length
  return {
    estado: altas > 0 ? 'alta' : 'media',
    total: hallazgos.length,
    altas,
    revisados,
  }
}
