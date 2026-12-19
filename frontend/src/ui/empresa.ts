import { useSyncExternalStore } from 'react'
import type { PerfilMOP } from '../api.ts'

/**
 * Estado compartido de la empresa (RUT y certificado vigente MOP).
 * Se guarda una sola vez desde «Mi empresa» (o «Cruce masivo MOP») y alimenta
 * automáticamente Seguimiento, Explorar y cada Expediente.
 */
const CLAVE_RUT_LEGADO = 'ccpgpt_rut_empresa'
const CLAVE_PERFIL = 'ccpgpt:empresa-mop-v1'

export interface EstadoEmpresaMOP {
  rut: string
  perfil: PerfilMOP | null
  actualizadoEn: string | null
}

function cargarInicial(): EstadoEmpresaMOP {
  try {
    const crudo = localStorage.getItem(CLAVE_PERFIL)
    if (crudo) {
      const parsed = JSON.parse(crudo) as Partial<EstadoEmpresaMOP>
      return {
        rut: parsed.rut ?? localStorage.getItem(CLAVE_RUT_LEGADO) ?? '',
        perfil: parsed.perfil ?? null,
        actualizadoEn: parsed.actualizadoEn ?? null,
      }
    }
  } catch {
    /* sin datos previos */
  }
  return {
    rut: localStorage.getItem(CLAVE_RUT_LEGADO) ?? '',
    perfil: null,
    actualizadoEn: null,
  }
}

let estado: EstadoEmpresaMOP = cargarInicial()
const oyentes = new Set<() => void>()

function emitir() {
  try {
    localStorage.setItem(CLAVE_PERFIL, JSON.stringify(estado))
    if (estado.rut) localStorage.setItem(CLAVE_RUT_LEGADO, estado.rut)
    else localStorage.removeItem(CLAVE_RUT_LEGADO)
  } catch {
    /* cuota llena */
  }
  oyentes.forEach((fn) => fn())
}

export function leerEmpresaMOP(): EstadoEmpresaMOP {
  return estado
}

export function guardarRutEmpresa(rut: string) {
  if (estado.rut === rut) return
  estado = { ...estado, rut }
  emitir()
}

export function guardarPerfilMOP(perfil: PerfilMOP) {
  estado = {
    rut: perfil.rut || estado.rut,
    perfil,
    actualizadoEn: new Date().toISOString(),
  }
  emitir()
}

export function limpiarEmpresaMOP() {
  estado = { rut: '', perfil: null, actualizadoEn: null }
  emitir()
}

function suscribir(fn: () => void) {
  oyentes.add(fn)
  return () => {
    oyentes.delete(fn)
  }
}

export function useEmpresaMOP(): EstadoEmpresaMOP {
  return useSyncExternalStore(suscribir, () => estado)
}
