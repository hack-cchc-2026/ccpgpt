import { useCallback, useSyncExternalStore } from 'react'

/**
 * Memoria de la sesión: estado que sobrevive al cambiar de menú (la vista se desmonta) y a
 * recargar la pestaña (sessionStorage). Cada valor tiene una clave; quien lo escribe avisa a
 * quien lo lee, aunque la vista que lanzó el pedido ya no esté en pantalla.
 */
const ALMACEN = 'ccpgpt:memoria'
const valores = new Map<string, unknown>()
const volatiles = new Set<string>()
const oyentes = new Map<string, Set<() => void>>()
// El valor inicial se fija una vez por clave: useSyncExternalStore necesita una referencia estable.
const iniciales = new Map<string, unknown>()

try {
  const guardado = JSON.parse(sessionStorage.getItem(ALMACEN) ?? '{}') as Record<string, unknown>
  for (const [k, v] of Object.entries(guardado)) valores.set(k, v)
} catch { /* sin memoria previa */ }

let pendiente: ReturnType<typeof setTimeout> | null = null
function persistir() {
  if (pendiente) return
  pendiente = setTimeout(() => {
    pendiente = null
    const obj: Record<string, unknown> = {}
    for (const [k, v] of valores) if (!volatiles.has(k)) obj[k] = v
    try { sessionStorage.setItem(ALMACEN, JSON.stringify(obj)) } catch { /* lleno: queda solo en memoria */ }
  }, 300)
}

export function leerMemoria<T>(clave: string): T | undefined {
  return valores.get(clave) as T | undefined
}

export function escribirMemoria<T>(clave: string, valor: T) {
  if (valores.get(clave) === valor) return
  valores.set(clave, valor)
  persistir()
  oyentes.get(clave)?.forEach((f) => f())
}

/** Borra todas las claves que empiezan con `prefijo` (por ejemplo, al empezar una consulta nueva). */
export function olvidarMemoria(prefijo: string) {
  for (const k of [...valores.keys()]) if (k.startsWith(prefijo)) { valores.delete(k); oyentes.get(k)?.forEach((f) => f()) }
  persistir()
}

/** Como useState, pero el valor vive en la memoria de la sesión. `volatil`: no se guarda al recargar. */
export function useMemoria<T>(clave: string, inicial: T, opciones?: { volatil?: boolean }): [T, (v: T | ((previo: T) => T)) => void] {
  if (opciones?.volatil) volatiles.add(clave)
  const suscribir = useCallback((f: () => void) => {
    const s = oyentes.get(clave) ?? new Set()
    s.add(f)
    oyentes.set(clave, s)
    return () => { s.delete(f) }
  }, [clave])
  if (!iniciales.has(clave)) iniciales.set(clave, inicial)
  const valor = useSyncExternalStore(suscribir, () => (valores.has(clave) ? valores.get(clave) : iniciales.get(clave)) as T)
  const fijar = useCallback((v: T | ((previo: T) => T)) => {
    const previo = (valores.has(clave) ? valores.get(clave) : iniciales.get(clave)) as T
    escribirMemoria(clave, typeof v === 'function' ? (v as (p: T) => T)(previo) : v)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clave])
  return [valor, fijar]
}

/** Un mismo pedido en curso se comparte: si la vista vuelve a montarse, se engancha al que ya corre. */
const enCurso = new Map<string, Promise<unknown>>()
export function unaVez<T>(clave: string, f: () => Promise<T>): Promise<T> {
  const ya = enCurso.get(clave)
  if (ya) return ya as Promise<T>
  const p = f().finally(() => enCurso.delete(clave))
  enCurso.set(clave, p)
  return p
}
