import { createContext, useContext } from 'react'
import { useOutletContext } from 'react-router-dom'
import type { Hallazgo, Licitacion, Perfil, useCorrida } from '../api.ts'
import type { useDecisiones } from '../decisiones.ts'

export interface Ctx { perfil: Perfil }
export const usePerfilGlass = () => useOutletContext<Ctx>()

/** Lo que comparten las pestañas de un caso: la corrida sigue viva al cambiar de pestaña. */
export interface CasoCtx extends Ctx {
  caso: string
  licitacion: Licitacion
  esReal: boolean
  origen?: 'evals' | 'conector'
  hallazgos: Hallazgo[]
  corrida: ReturnType<typeof useCorrida>
  decisiones: ReturnType<typeof useDecisiones>
}

export const CasoContext = createContext<CasoCtx | null>(null)

export function useCaso(): CasoCtx {
  const directo = useContext(CasoContext)
  const outlet = useOutletContext<CasoCtx | null>()
  return (directo ?? outlet) as CasoCtx
}
