/** Lectura de tablas Markdown (GFM) del chat. Sin React, para poder probarla con Node. */

export type Alineacion = 'izq' | 'centro' | 'der'
export interface TablaMarkdown {
  encabezado: string[]
  filas: string[][]
  alineacion: Alineacion[]
  /** Primera línea después de la tabla. */
  siguiente: number
}

/** Separa una fila por «|», respetando «\|» y los «|» dentro de `código`. */
export function celdas(linea: string): string[] {
  const t = linea.trim()
  const partes: string[] = []
  let actual = ''
  let enCodigo = false
  for (let i = 0; i < t.length; i++) {
    const c = t[i]
    if (c === '\\' && t[i + 1] === '|') {
      actual += '|'
      i++
    } else if (c === '|' && !enCodigo) {
      partes.push(actual.trim())
      actual = ''
    } else {
      if (c === '`') enCodigo = !enCodigo && t.indexOf('`', i + 1) !== -1
      actual += c
    }
  }
  partes.push(actual.trim())
  if (t.startsWith('|')) partes.shift()
  if (partes.length > 1 && partes[partes.length - 1] === '') partes.pop()
  return partes
}

const GUIONES = /^:?-+:?$/

function esSeparador(linea: string | undefined): boolean {
  if (!linea || !linea.includes('-') || !linea.includes('|')) return false
  const c = celdas(linea)
  return c.length > 0 && c.every((x) => GUIONES.test(x.replace(/\s/g, '')))
}

/** Montos, porcentajes, días, «85 de 222»: se alinean a la derecha para poder compararlos. */
const NUMERO = /^[~≈<>≤≥+\-−]?\s*(?:\$|UF|UTM|CLP)?\s*[+\-−]?\d[\d.,]*\s*(?:%|días?|d|años?|meses|min|s|h|MM|M|UF|UTM|CLP|millones|mil|pp)?\s*(?:\([+\-−]?[\d.,]+\s*%?\))?\.?$/i
const SIN_DATO = /^(?:[-–—]|n\/?[ad]|s\/?d|sin datos?)?$/i

const limpia = (s: string) => s.replace(/\*\*|`/g, '').trim()

/** ¿Empieza una tabla en la línea i? Con «escribiendo», también si el separador todavía no llega. */
export function empiezaTabla(lineas: string[], i: number, escribiendo = false): boolean {
  const linea = lineas[i]
  if (!linea?.includes('|')) return false
  if (esSeparador(lineas[i + 1])) return !esSeparador(linea)
  if (!escribiendo || !linea.trim().startsWith('|')) return false
  // a medio escribir: solo el encabezado, o el encabezado y parte del separador
  const resto = lineas.slice(i + 1)
  return resto.length === 0 || (resto.length === 1 && /^[\s|:-]*$/.test(resto[0]))
}

export function leerTabla(lineas: string[], i: number): TablaMarkdown {
  const encabezado = celdas(lineas[i])
  const separador = esSeparador(lineas[i + 1]) ? celdas(lineas[i + 1]) : []
  let j = Math.min(i + 2, lineas.length)
  const filas: string[][] = []
  while (j < lineas.length && lineas[j].trim() !== '' && lineas[j].includes('|')) {
    if (!esSeparador(lineas[j])) filas.push(celdas(lineas[j]))
    j++
  }
  // filas cortas se completan y las columnas de más se conservan: no se pierde ningún dato
  const n = Math.max(encabezado.length, ...filas.map((f) => f.length))
  const completar = (f: string[]) => [...f, ...Array<string>(n - f.length).fill('')]
  const completas = filas.map(completar)
  const alineacion = Array.from({ length: n }, (_, k): Alineacion => {
    const s = (separador[k] ?? '').replace(/\s/g, '')
    if (s.startsWith(':') && s.endsWith(':') && s.length > 1) return 'centro'
    if (s.endsWith(':')) return 'der'
    if (s.startsWith(':')) return 'izq'
    const valores = completas.map((f) => limpia(f[k])).filter((v) => !SIN_DATO.test(v))
    return k > 0 && valores.length > 0 && valores.every((v) => NUMERO.test(v)) ? 'der' : 'izq'
  })
  return { encabezado: completar(encabezado), filas: completas, alineacion, siguiente: j }
}
