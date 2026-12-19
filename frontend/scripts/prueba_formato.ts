// Regresión A10-15. Correr con: TZ=America/Santiago node --experimental-strip-types frontend/scripts/prueba_formato.ts
import { cierreRelativo, esRechazoF4, textoErrorPaso, fechaCorta, formatoCLP, formatoFecha, formatoPct, formatoUSD, montoCorto } from '../src/formato.ts'

const casos: [string, unknown, unknown][] = [
  ['fechaCorta de fecha sola no cae el día anterior', fechaCorta('2026-12-21'), '21 dic'],
  ['formatoFecha con hora', formatoFecha('2026-12-21T15:00:00'), '21/12/2026'],
  ['formatoFecha inválida', formatoFecha('ayer'), '—'],
  ['fechaCorta inválida', fechaCorta('invalida'), '—'],
  ['cierreRelativo inválida', cierreRelativo('invalida').texto, '—'],
  ['formatoCLP NaN', formatoCLP(NaN), '—'],
  ['formatoUSD Infinity', formatoUSD(Infinity), '—'],
  ['formatoPct NaN', formatoPct(NaN), '—'],
  ['montoCorto NaN', montoCorto(NaN), '—'],
  // A10-19
  ['error de hallazgo_registrar es rechazo F4', esRechazoF4({ is_error: 1, herramienta: 'hallazgo_registrar' }), true],
  ['error de docs_leer_pagina no es rechazo F4', esRechazoF4({ is_error: 1, herramienta: 'docs_leer_pagina' }), false],
  ['texto de error de otra herramienta', textoErrorPaso({ herramienta: 'docs_leer_pagina' }), 'Error en «Lee una página»'],
]
const fallas = casos.filter(([, obtenido, esperado]) => obtenido !== esperado)
for (const [desc, obtenido, esperado] of fallas) console.error(`${desc}: ${String(obtenido)} ≠ ${String(esperado)}`)
if (fallas.length) process.exit(1)
console.log(`ok: ${casos.length} casos de formato`)
