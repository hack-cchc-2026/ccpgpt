/** El servidor de Blueprint no contestó (se cerró, se está reiniciando): se puede volver a intentar. */
export class ErrorSinServidor extends Error {
  constructor() {
    super('Blueprint no responde. Revisa que siga abierto y vuelve a intentarlo.')
  }
}

/** Pide JSON al servidor propio; si falla, el error trae un motivo que se puede mostrar. */
export async function pedir<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response
  try {
    r = await fetch(url, init)
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ErrorSinServidor()
  }
  let datos: unknown
  try {
    datos = await r.json()
  } catch {
    // con el servidor caído, Vite contesta 502 o 504 sin JSON
    throw r.status >= 502 ? new ErrorSinServidor() : new Error(`El servidor contestó algo que no se pudo leer (${r.status}).`)
  }
  if (!r.ok) throw new Error((datos as { error?: string } | null)?.error ?? `Error ${r.status}`)
  return datos as T
}
