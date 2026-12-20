import { crearCola } from './colaGuardado.ts'
import { completarProyectos } from './proyectoCompleto.ts'
import { useSyncExternalStore } from 'react'
import type { CasoReal, ClasificacionDS75, Severidad } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado, type FichaMP } from '../datos/mercado.ts'
import { diasHasta } from '../formato.ts'

/**
 * Cartera de seguimiento de proyectos y licitaciones.
 * Centraliza el estado del flujo de decisión (etapa, notas, checklist y cobertura
 * de herramientas ya ejecutadas), sincronizado en vivo entre vistas.
 * Se guarda en la memoria del agente (estado/memoria.sqlite, /api/seguimiento): es el mismo seguimiento
 * que leen el Panel de control y el copiloto. localStorage queda solo como copia para abrir rápido.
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

/** Análisis guardado del organismo que está detrás del proyecto (lo pone el servidor; no se edita aquí). */
export interface ClienteAnalizado {
  ids: string[]
  nombre: string
  fecha: string
  licitaciones: number | null
  con_historial: number | null
  preliminar: boolean
  con_metricas: boolean
  senales: { tema: string; nivel: string; texto: string; codigos: string[] }[]
  patrones: string[]
  sintesis: string | null
  patrones_fecha: string | null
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
  /** Solo en etapa «cerrada»: si se presentó la oferta o se descartó (Panel de control: postulada / no postular). */
  resultado?: 'postulada' | 'descartada'
  /** Por qué se decidió, en palabras de la persona (opcional). */
  motivo?: string | null
  origen: 'mercado' | 'caso' | 'copiloto' | 'postulacion' | 'ejemplo'
  ficticia?: boolean
  notas: string
  checklist: Record<string, boolean>
  checklistExtra?: string[]
  cobertura: CoberturaProyecto
  agregadoEn: string
  actualizadoEn: string
  cliente?: ClienteAnalizado
}

export interface HitoProximo {
  tipo: 'visita' | 'foro' | 'respuestas' | 'cierre' | 'adjudicacion'
  etiqueta: string
  fecha: string
  dias: number
  urgente: boolean
}

const CLAVE_SEGUIMIENTO = 'ccpgpt:seguimiento-v1'
const CLAVE_SEMBRADO = 'ccpgpt:seguimiento-sembrado'
const CLAVE_PENDIENTES = 'ccpgpt:seguimiento-pendientes'

/** Opciones del selector de etapa: «cerrada» se abre en ofertada o descartada. */
export const OPCIONES_ETAPA: { valor: string; etapa: EtapaProyecto; resultado?: ProyectoSeguido['resultado']; titulo: string }[] = [
  ...ETAPAS.filter((e) => e.id !== 'cerrada').map((e) => ({ valor: e.id, etapa: e.id, titulo: e.titulo })),
  { valor: 'cerrada:postulada', etapa: 'cerrada', resultado: 'postulada', titulo: 'Oferta presentada' },
  { valor: 'cerrada:descartada', etapa: 'cerrada', resultado: 'descartada', titulo: 'Descartada (no postular)' },
]

export function valorEtapa(p: Pick<ProyectoSeguido, 'etapa' | 'resultado'>): string {
  return p.etapa === 'cerrada' ? `cerrada:${p.resultado === 'descartada' ? 'descartada' : 'postulada'}` : p.etapa
}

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

function leerCopia(): ProyectoSeguido[] | null {
  try {
    const crudo = localStorage.getItem(CLAVE_SEGUIMIENTO)
    if (crudo) {
      const parsed = JSON.parse(crudo)
      if (Array.isArray(parsed)) return completarProyectos<ProyectoSeguido>(parsed)
    }
  } catch {
    /* copia dañada */
  }
  return null
}

function guardarCopia() {
  try {
    localStorage.setItem(CLAVE_SEGUIMIENTO, JSON.stringify(proyectos))
  } catch {
    /* cuota llena */
  }
}

let proyectos: ProyectoSeguido[] = leerCopia() ?? []
/** Lo último que se mandó (o llegó) por código: para mandar solo lo que cambió. */
let enviados = new Map(proyectos.map((p) => [p.codigo, p]))
let servidorDisponible = false
const oyentes = new Set<() => void>()

function avisar() {
  guardarCopia()
  oyentes.forEach((fn) => fn())
}

const cola = crearCola<ProyectoSeguido>(async (codigo, p) => {
  const r = await fetch(`/api/seguimiento/${encodeURIComponent(codigo)}`, p
    ? { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ proyecto: p }) }
    : { method: 'DELETE' })
  if (!r.ok) throw new Error(String(r.status))
}, () => {
  anotarPendientes(cola.pendientes())
  oyentes.forEach((fn) => fn())
})

/** Códigos que el servidor aún no confirma: sobreviven a cerrar la app y se mandan al volver a abrirla. */
function leerPendientes(): string[] {
  try {
    const c: unknown = JSON.parse(localStorage.getItem(CLAVE_PENDIENTES) ?? '[]')
    return Array.isArray(c) ? c.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}
function anotarPendientes(codigos: string[]) {
  try { localStorage.setItem(CLAVE_PENDIENTES, JSON.stringify(codigos)) } catch { /* sin almacenamiento */ }
}

/** Manda al servidor los proyectos que cambiaron y borra los que se dejaron de seguir. */
function emitir() {
  avisar()
  const actuales = new Map(proyectos.map((p) => [p.codigo, p]))
  const cambios = [
    ...proyectos.filter((p) => enviados.get(p.codigo) !== p).map((p) => p.codigo),
    ...[...enviados.keys()].filter((codigo) => !actuales.has(codigo)),
  ]
  enviados = actuales
  if (servidorDisponible) for (const codigo of cambios) cola.guardar(codigo, actuales.get(codigo) ?? null)
  else if (cambios.length) anotarPendientes([...new Set([...leerPendientes(), ...cambios])])
}

/** true cuando hay cambios del seguimiento que el servidor no pudo guardar (se reintentan solos). */
export function useSeguimientoSinGuardar(): boolean {
  return useSyncExternalStore(suscribir, () => cola.conFalla())
}

/**
 * Trae el seguimiento del servidor (lo que guardaron el Panel de control o el copiloto).
 * La primera vez sube lo que había solo en este navegador o, si no hay nada, la semilla de ejemplo.
 */
export async function recargarSeguimiento(): Promise<void> {
  cola.reintentar()
  const desde = cola.marca()
  let lista: ProyectoSeguido[]
  try {
    const r = await fetch('/api/seguimiento')
    if (!r.ok) throw new Error(String(r.status))
    lista = completarProyectos<ProyectoSeguido>(((await r.json()) as { proyectos?: unknown }).proyectos)
  } catch {
    // sin servidor (el pitch o una vista previa estática): queda la copia local, o la semilla
    if (!servidorDisponible && !leerCopia()) {
      proyectos = crearSemillaInicial()
      enviados = new Map(proyectos.map((p) => [p.codigo, p]))
      avisar()
    }
    return
  }
  const primeraVez = !servidorDisponible
  servidorDisponible = true
  if (primeraVez) {
    // cambios hechos sin servidor (o que no alcanzaron a guardarse antes de cerrar)
    for (const codigo of leerPendientes()) cola.guardar(codigo, proyectos.find((p) => p.codigo === codigo) ?? null)
  }
  lista = cola.mezclar(lista, desde)
  let sembrado = false
  try { sembrado = localStorage.getItem(CLAVE_SEMBRADO) === '1' } catch { /* sin almacenamiento */ }
  if (primeraVez && !sembrado) {
    // primera vez en este navegador: se suma lo que había guardado solo aquí (o la semilla de ejemplo
    // si no hay nada en ningún lado) a lo que ya tiene el servidor
    try { localStorage.setItem(CLAVE_SEMBRADO, '1') } catch { /* sin almacenamiento */ }
    const local = leerCopia() ?? (lista.length ? [] : crearSemillaInicial())
    const codigos = new Set(lista.map((p) => p.codigo))
    enviados = new Map(lista.map((p) => [p.codigo, p]))
    proyectos = [...lista, ...local.filter((p) => !codigos.has(p.codigo))]
    emitir()
    return
  }
  // si la lista no cambió, no se re-renderiza
  if (JSON.stringify(lista) === JSON.stringify(proyectos)) return
  proyectos = lista
  enviados = new Map(lista.map((p) => [p.codigo, p]))
  avisar()
}

/**
 * Lo que guardó el copiloto (o lo migrado de la tabla antigua) trae solo el código: se completa con la
 * ficha descargada (nombre, mandante, fechas, monto) y queda guardado.
 */
let completando = false
export async function completarDesdeCasos(): Promise<void> {
  const incompletos = proyectos.filter((p) => !p.ficticia && (p.nombre === p.codigo || p.organismo === '—'))
  if (!incompletos.length || completando) return
  completando = true
  try {
    const r = await fetch('/api/casos')
    if (!r.ok) return
    const casos = (await r.json()) as CasoReal[]
    let cambio = false
    proyectos = proyectos.map((p) => {
      if (!incompletos.includes(p)) return p
      const c = casos.find((x) => x.licitacion?.codigo === p.codigo || x.caso === p.codigo)
      if (!c) return p
      const d = proyectoDesdeCaso(c, p.etapa)
      cambio = true
      return { ...p, casoId: p.casoId ?? d.casoId, nombre: d.nombre, organismo: d.organismo,
        comuna: p.comuna ?? d.comuna, region: p.region ?? d.region, monto: p.monto ?? d.monto,
        fechas: { ...d.fechas, ...p.fechas }, cobertura: { ...d.cobertura, ...p.cobertura },
        actualizadoEn: new Date().toISOString() }
    })
    if (cambio) emitir()
  } catch {
    /* sin casos: queda el código */
  } finally {
    completando = false
  }
}

if (typeof window !== 'undefined') {
  void recargarSeguimiento().then(completarDesdeCasos)
  // lo que guarde el copiloto o el Panel de control aparece al volver a la pestaña o en medio minuto
  window.addEventListener('focus', () => void recargarSeguimiento().then(completarDesdeCasos))
  setInterval(() => { if (document.visibilityState === 'visible') void recargarSeguimiento().then(completarDesdeCasos) }, 30_000)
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

/** Sin los campos vacíos: quien la sigue desde el copiloto no siempre sabe el monto o la comuna, y no debe borrarlos. */
function conDato<T extends object>(entrada: T): Partial<T> {
  return Object.fromEntries(Object.entries(entrada).filter(([, v]) => v != null && v !== '')) as Partial<T>
}

export function seguirProyecto(
  entrada: Partial<Omit<ProyectoSeguido, 'agregadoEn' | 'actualizadoEn'>> & { codigo: string; nombre: string },
): ProyectoSeguido {
  const ahora = new Date().toISOString()
  const existente = proyectos.find((p) => p.codigo === entrada.codigo)
  if (existente) {
    const actualizado: ProyectoSeguido = {
      ...existente,
      ...conDato(entrada),
      etapa: existente.etapa,   // volver a seguirla desde otra pantalla no la devuelve a «En estudio»
      origen: existente.origen,
      fechas: { ...existente.fechas, ...conDato(entrada.fechas ?? {}) },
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

/** Lo último que se quitó del seguimiento, con su etapa, notas y checklist, para poder deshacerlo. */
let ultimoQuitado: { proyecto: ProyectoSeguido; indice: number; momento: number } | null = null
const oyentesQuitado = new Set<() => void>()

export function dejarDeSeguir(codigo: string) {
  const indice = proyectos.findIndex((p) => p.codigo === codigo || p.casoId === codigo)
  if (indice === -1) return
  ultimoQuitado = { proyecto: proyectos[indice], indice, momento: Date.now() }
  proyectos = proyectos.filter((p) => p.codigo !== codigo && p.casoId !== codigo)
  emitir()
  oyentesQuitado.forEach((fn) => fn())
}

/** Vuelve a poner en el seguimiento lo último que se quitó, tal como estaba. */
export function deshacerQuitar() {
  if (!ultimoQuitado) return
  const { proyecto, indice } = ultimoQuitado
  ultimoQuitado = null
  if (!proyectos.some((p) => p.codigo === proyecto.codigo)) {
    proyectos = [...proyectos.slice(0, indice), { ...proyecto, actualizadoEn: new Date().toISOString() }, ...proyectos.slice(indice)]
    emitir()
  }
  oyentesQuitado.forEach((fn) => fn())
}

export function olvidarQuitado() {
  if (!ultimoQuitado) return
  ultimoQuitado = null
  oyentesQuitado.forEach((fn) => fn())
}

export function useUltimoQuitado(): { proyecto: ProyectoSeguido; momento: number } | null {
  return useSyncExternalStore((fn) => {
    oyentesQuitado.add(fn)
    return () => { oyentesQuitado.delete(fn) }
  }, () => ultimoQuitado)
}

export function moverEtapa(codigo: string, etapa: EtapaProyecto, resultado?: ProyectoSeguido['resultado']) {
  const ahora = new Date().toISOString()
  proyectos = proyectos.map((p) => {
    if (p.codigo !== codigo && p.casoId !== codigo) return p
    const { resultado: _anterior, ...resto } = p
    return { ...resto, etapa, ...(etapa === 'cerrada' ? { resultado: resultado ?? 'postulada' } : {}), actualizadoEn: ahora }
  })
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
export function contarCobertura(p: Pick<ProyectoSeguido, 'cobertura' | 'cliente'>): { hechos: number; total: number } {
  const c = p.cobertura
  const hechos = [c.mop, c.bip, c.bases, p.cliente?.con_metricas, c.riesgo, c.paquete].filter(Boolean).length
  return { hechos, total: 6 }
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
