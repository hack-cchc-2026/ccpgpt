import { useSyncExternalStore } from 'react'
import type { PerfilMOP } from '../api.ts'
import { diasVigenciaCertificado, type DeclaracionMINVU, type PerfilRENAC } from './minvu.ts'
import { deEsteRut } from './rut.ts'

/**
 * Estado compartido de la empresa (RUT, certificado vigente MOP y, si la
 * constructora está en el Registro de Contratistas MINVU, su inscripción DS 127).
 * Se guarda una sola vez desde «Mi empresa» (o «Cruce masivo MOP») y alimenta
 * automáticamente Seguimiento, Explorar y cada Expediente.
 */
const CLAVE_RUT_LEGADO = 'ccpgpt_rut_empresa'
const CLAVE_PERFIL = 'ccpgpt:empresa-mop-v1'

export interface EstadoEmpresaMOP {
  rut: string
  perfil: PerfilMOP | null
  actualizadoEn: string | null
  /** Inscripción en el Registro Nacional de Contratistas MINVU, declarada por la empresa. */
  minvu: DeclaracionMINVU | null
  /** RUT con el que se guardó esa inscripción. */
  rutMinvu?: string | null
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
        minvu: parsed.minvu ?? null,
        // lo guardado antes de este campo es del RUT que había
        rutMinvu: parsed.rutMinvu ?? parsed.perfil?.rut ?? parsed.rut ?? null,
      }
    }
  } catch {
    /* sin datos previos */
  }
  return {
    rut: localStorage.getItem(CLAVE_RUT_LEGADO) ?? '',
    perfil: null,
    actualizadoEn: null,
    minvu: null,
  }
}

/** Todo lo guardado; hacia afuera sale `visible`, solo con lo que es del RUT escrito. */
let estado: EstadoEmpresaMOP = cargarInicial()
let visible: EstadoEmpresaMOP = deEsteRut(estado)
const oyentes = new Set<() => void>()

function emitir() {
  visible = deEsteRut(estado)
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
  return visible
}

export function guardarRutEmpresa(rut: string) {
  if (estado.rut === rut) return
  estado = { ...estado, rut }
  emitir()
}

export function guardarPerfilMOP(perfil: PerfilMOP) {
  estado = {
    ...estado,
    rut: perfil.rut || estado.rut,
    perfil,
    actualizadoEn: new Date().toISOString(),
  }
  emitir()
}

export function limpiarEmpresaMOP() {
  estado = { rut: '', perfil: null, actualizadoEn: null, minvu: null }
  emitir()
}

export function guardarDeclaracionMINVU(minvu: DeclaracionMINVU) {
  estado = { ...estado, minvu, rutMinvu: estado.rut }
  emitir()
}

/** Guarda en «Mi empresa» la inscripción leída del RENAC, si trae registros vigentes. */
export function guardarDesdeRENAC(perfil: PerfilRENAC): boolean {
  if (!perfil.declaracion) return false
  guardarDeclaracionMINVU({
    ...perfil.declaracion,
    declaradoEn: new Date().toISOString(),
    fuente: 'renac',
    rol: perfil.rol ?? null,
    region: perfil.region ?? null,
  })
  return true
}

export function limpiarDeclaracionMINVU() {
  estado = { ...estado, minvu: null }
  emitir()
}

/** true si la empresa declaró una inscripción MINVU con certificado dentro de sus 60 días. */
export function minvuVigente(minvu: DeclaracionMINVU | null): boolean {
  if (!minvu || minvu.inscripciones.length === 0) return false
  const dias = diasVigenciaCertificado(minvu.emitido)
  return dias === null || dias >= 0
}

function suscribir(fn: () => void) {
  oyentes.add(fn)
  return () => {
    oyentes.delete(fn)
  }
}

export function useEmpresaMOP(): EstadoEmpresaMOP {
  return useSyncExternalStore(suscribir, () => visible)
}
