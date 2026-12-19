/**
 * Decisiones humanas sobre hallazgos. Viven en la memoria del agente (estado/memoria.sqlite), así que se ven
 * desde cualquier navegador del equipo. Las que estaban solo en este navegador (localStorage) se suben una vez.
 */
import { useCallback, useEffect, useState } from 'react'
import { api } from './api.ts'

export type TipoDecision = 'aprobado' | 'editado' | 'descartado'

export interface Decision {
  tipo: TipoDecision
  motivo?: string
  texto_editado?: string
  rol: string
  fecha: string
}

const ANTIGUAS = 'decisiones-v1'
type Almacen = Record<string, Decision> // clave: hallazgo_id

let importacion: Promise<unknown> | null = null
/** Sube una sola vez las decisiones que quedaron en el navegador antes de existir la memoria del agente. */
function importarAntiguas() {
  importacion ??= (async () => {
    let viejas: Record<string, Decision> = {}
    try { viejas = JSON.parse(localStorage.getItem(ANTIGUAS) ?? '{}') } catch { /* sin decisiones antiguas */ }
    if (!Object.keys(viejas).length) return
    await api.importarDecisiones(viejas)
    localStorage.removeItem(ANTIGUAS)
  })().catch(() => { importacion = null })
  return importacion
}

export function useDecisiones(caso: string) {
  const [todas, setTodas] = useState<Almacen>({})
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let vigente = true
    importarAntiguas()
      .then(() => api.decisiones(caso))
      .then((d) => { if (vigente) { setTodas(d); setError(null) } })
      .catch((e: Error) => { if (vigente) setError(`No se pudieron leer las decisiones guardadas: ${e.message}`) })
    return () => { vigente = false }
  }, [caso])

  const decidir = useCallback(
    (hallazgo_id: string, d: Omit<Decision, 'fecha'> | null) => {
      const nueva = d ? { ...d, fecha: new Date().toISOString() } : null
      setTodas((t) => {
        const nuevo = { ...t }
        if (nueva) nuevo[hallazgo_id] = nueva
        else delete nuevo[hallazgo_id]
        return nuevo
      })
      api.decidir(caso, hallazgo_id, nueva)
        .then(() => setError(null))
        .catch((e: Error) => setError(`No se guardó la decisión: ${e.message}`))
    },
    [caso],
  )
  const de = useCallback((hallazgo_id: string) => todas[hallazgo_id], [todas])
  return { de, decidir, error }
}
