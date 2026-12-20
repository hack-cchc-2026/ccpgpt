// Piezas de la app de escritorio que no dependen de Electron (se prueban con Node: scripts/prueba_panel.ts).
import fs from 'node:fs'
import path from 'node:path'

/** La dirección es del panel: mismo origen exacto, o un informe (blob:) que creó el propio panel. */
export function esPropia(url, origen) {
  try {
    return new URL(url.startsWith('blob:') ? url.slice(5) : url).origin === origen
  } catch {
    return false
  }
}

const INDICE = '.archivos-app.json'

/**
 * Copia el código de la app a la carpeta de datos y quita los archivos de la versión anterior que ya no existen.
 * Solo borra lo que esta misma función copió (queda en el índice): estado/, fotos/ y lo demás no se toca.
 */
export function renovarCodigo(codigo, raiz) {
  const nuevos = fs.readdirSync(codigo, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile())
    .map((e) => path.relative(codigo, path.join(e.parentPath, e.name)).split(path.sep).join('/'))
  let anteriores = []
  try { anteriores = JSON.parse(fs.readFileSync(path.join(raiz, INDICE), 'utf8')) } catch { /* primera vez */ }
  fs.mkdirSync(raiz, { recursive: true })
  fs.cpSync(codigo, raiz, { recursive: true, force: true })
  const quedan = new Set(nuevos)
  for (const f of Array.isArray(anteriores) ? anteriores : []) {
    if (typeof f !== 'string' || quedan.has(f) || /^(estado|fotos)\//.test(f)) continue
    const ruta = path.resolve(raiz, f)
    if (ruta.startsWith(path.resolve(raiz) + path.sep)) fs.rmSync(ruta, { force: true })
  }
  fs.writeFileSync(path.join(raiz, INDICE), JSON.stringify(nuevos))
}
