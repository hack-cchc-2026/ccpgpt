/**
 * Guardado del seguimiento en el servidor, sin perder cambios.
 *
 * Antes cada tecla en las notas lanzaba su propio pedido: podían llegar desordenados, y si uno fallaba, la siguiente
 * recarga (cada 30 s) reemplazaba lo escrito por lo último del servidor. Aquí cada código guarda de a un pedido, con
 * el valor más reciente, y lo que no se pudo guardar queda pendiente y manda sobre lo que diga el servidor.
 */
export interface ColaGuardado<T> {
  /** Deja `valor` por guardar (null = borrar) y parte si no hay otro pedido de ese código en curso. */
  guardar(codigo: string, valor: T | null): void
  /** Vuelve a intentar lo que falló. */
  reintentar(): void
  /** Códigos con cambios que el servidor todavía no confirma. */
  pendientes(): string[]
  /** Último intento fallido: hay cambios que siguen solo en este equipo. */
  conFalla(): boolean
  /** Momento actual de la cola: se toma antes de pedir la lista al servidor. */
  marca(): number
  /** Lista del servidor más lo que se cambió aquí desde `marca` (esa lista puede venir de antes del cambio). */
  mezclar(lista: T[], desde: number): T[]
}

export function crearCola<T extends { codigo: string }>(
  enviar: (codigo: string, valor: T | null) => Promise<void>,
  alCambiar: () => void = () => {},
): ColaGuardado<T> {
  const porGuardar = new Map<string, T | null>()
  const enCurso = new Set<string>()
  /** Último valor local de cada código y cuándo quedó confirmado (Infinity mientras no lo esté). */
  const locales = new Map<string, { valor: T | null; momento: number }>()
  let reloj = 0
  let falla = false

  async function vaciar(codigo: string) {
    if (enCurso.has(codigo)) return
    enCurso.add(codigo)
    try {
      while (porGuardar.has(codigo)) {
        const valor = porGuardar.get(codigo) as T | null
        await enviar(codigo, valor)
        if (porGuardar.get(codigo) === valor) {
          porGuardar.delete(codigo)
          locales.set(codigo, { valor, momento: ++reloj })
        }
      }
      if (!porGuardar.size) falla = false
    } catch {
      falla = true
    } finally {
      enCurso.delete(codigo)
      alCambiar()
    }
  }

  return {
    guardar(codigo, valor) {
      porGuardar.set(codigo, valor)
      locales.set(codigo, { valor, momento: Infinity })
      alCambiar()
      void vaciar(codigo)
    },
    reintentar() {
      for (const codigo of [...porGuardar.keys()]) void vaciar(codigo)
    },
    pendientes: () => [...porGuardar.keys()],
    conFalla: () => falla,
    marca: () => reloj,
    mezclar(lista, desde) {
      const mandan = new Map([...locales].filter(([, l]) => l.momento > desde))
      const vistos = new Set(lista.map((p) => p.codigo))
      const nuevos = [...mandan].flatMap(([codigo, l]) => (l.valor && !vistos.has(codigo) ? [l.valor] : []))
      const resto = lista.flatMap((p) => {
        const l = mandan.get(p.codigo)
        return !l ? [p] : l.valor ? [l.valor] : []
      })
      return [...nuevos, ...resto]
    },
  }
}
