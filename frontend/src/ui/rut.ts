/** El mismo RUT escrito con o sin puntos, guion o minúscula. */
export function mismoRut(a: string | null | undefined, b: string | null | undefined): boolean {
  const limpio = (r: string | null | undefined) => (r ?? '').replace(/[^0-9k]/gi, '').toUpperCase()
  return limpio(a) === limpio(b)
}

interface DatosPorRut<P, M> { rut: string; perfil: P | null; minvu: M | null; rutMinvu?: string | null }

/**
 * Lo verificado pertenece a un RUT: si la persona escribe otro, deja de mostrarse (y de usarse en los cruces)
 * el certificado MOP y la inscripción MINVU de la empresa anterior. No se borran: vuelven si se repone el RUT.
 */
export function deEsteRut<P extends { rut: string }, M, E extends DatosPorRut<P, M>>(e: E): E {
  const perfil = e.perfil && e.perfil.rut && !mismoRut(e.perfil.rut, e.rut) ? null : e.perfil
  const minvu = e.minvu && e.rutMinvu != null && !mismoRut(e.rutMinvu, e.rut) ? null : e.minvu
  return { ...e, perfil, minvu }
}
