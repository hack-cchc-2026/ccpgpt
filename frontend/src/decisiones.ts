/** Decisiones humanas sobre hallazgos. Por ahora viven en el navegador (localStorage). */
import { useCallback, useEffect, useState } from 'react'

export type TipoDecision = 'aprobado' | 'editado' | 'descartado'

export interface Decision {
  tipo: TipoDecision
  motivo?: string
  texto_editado?: string
  rol: string
  fecha: string
}

const CLAVE = 'decisiones-v1'
type Almacen = Record<string, Decision> // clave: `${caso}/${hallazgo_id}`

function leer(): Almacen {
  try {
    return JSON.parse(localStorage.getItem(CLAVE) ?? '{}')
  } catch {
    return {}
  }
}

export function useDecisiones(caso: string) {
  const [todas, setTodas] = useState<Almacen>(leer)
  useEffect(() => {
    localStorage.setItem(CLAVE, JSON.stringify(todas))
  }, [todas])

  const decidir = useCallback(
    (hallazgo_id: string, d: Omit<Decision, 'fecha'> | null) =>
      setTodas((t) => {
        const nuevo = { ...t }
        if (d) nuevo[`${caso}/${hallazgo_id}`] = { ...d, fecha: new Date().toISOString() }
        else delete nuevo[`${caso}/${hallazgo_id}`]
        return nuevo
      }),
    [caso],
  )
  const de = useCallback((hallazgo_id: string) => todas[`${caso}/${hallazgo_id}`], [todas, caso])
  return { de, decidir }
}
