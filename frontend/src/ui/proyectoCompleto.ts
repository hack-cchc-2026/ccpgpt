const objeto = (v: unknown) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {})
const texto = (v: unknown, si: string) => (typeof v === 'string' && v ? v : si)
const ETAPAS_VALIDAS = ['radar', 'estudio', 'foro', 'oferta', 'cerrada']

/**
 * Los proyectos guardados vienen de varias fuentes (panel, copiloto, versiones anteriores). Uno al que le falte un
 * campo no debe botar todas las pantallas: se completa con valores vacíos, y lo que no trae código se deja fuera.
 */
export function completarProyectos<T extends { codigo: string }>(lista: unknown): T[] {
  if (!Array.isArray(lista)) return []
  return lista.filter((p) => p && typeof p === 'object' && typeof p.codigo === 'string' && p.codigo).map((p) => ({
    ...p,
    nombre: texto(p.nombre, p.codigo),
    organismo: texto(p.organismo, '—'),
    monto: typeof p.monto === 'number' ? p.monto : null,
    etapa: ETAPAS_VALIDAS.includes(p.etapa) ? p.etapa : 'estudio',
    notas: texto(p.notas, ''),
    fechas: objeto(p.fechas),
    checklist: objeto(p.checklist),
    cobertura: objeto(p.cobertura),
  })) as unknown as T[]
}
