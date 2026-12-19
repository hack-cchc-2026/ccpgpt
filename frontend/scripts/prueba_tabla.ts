import assert from 'node:assert/strict'
import { celdas, empiezaTabla, leerTabla } from '../src/ui/tablaMarkdown.ts'

const md = (s: string) => s.split('\n')

// Tabla normal, con números a la derecha aunque el separador no lo diga
let l = md('| Año | Licitaciones | Desiertas |\n|---|---|---|\n| 2024 | 51 | **36%** |\n| 2025 | 34 | — |\n\nSigue')
assert.ok(empiezaTabla(l, 0))
let t = leerTabla(l, 0)
assert.deepEqual(t.encabezado, ['Año', 'Licitaciones', 'Desiertas'])
assert.deepEqual(t.filas, [['2024', '51', '**36%**'], ['2025', '34', '—']])
assert.deepEqual(t.alineacion, ['izq', 'der', 'der'])
assert.equal(l[t.siguiente], '')

// Sin barras en los bordes, alineación explícita, filas disparejas y texto pegado después
l = md('Obra | Monto\n:-- | :-:\nPlaza | $12.345.678\nSin monto\nCalle | $1 | extra')
t = leerTabla(l, 0)
assert.deepEqual(t.alineacion.slice(0, 2), ['izq', 'centro'])
assert.equal(t.siguiente, 3)
l = md('| a | b |\n|--|--|\n| 1 |\n| 1 | 2 | 3 |')
t = leerTabla(l, 0)
assert.deepEqual(t.filas, [['1', '', ''], ['1', '2', '3']])
assert.equal(t.encabezado.length, 3)

// Barras escapadas o dentro de código
assert.deepEqual(celdas('| a \\| b | `x|y` | c |'), ['a | b', '`x|y`', 'c'])
assert.deepEqual(celdas('| a |  | c |'), ['a', '', 'c'])
// Códigos de licitación y fechas no son números
assert.deepEqual(leerTabla(md('| n | c |\n|---|---|\n| x | 966131-8-LQ25 |'), 0).alineacion, ['izq', 'izq'])

assert.deepEqual(leerTabla(md('| n | c |\n|---|---|\n| x | **13** |\n| y | 5 (38%) |'), 0).alineacion, ['izq', 'der'])

// Lo que no es tabla
assert.ok(!empiezaTabla(md('usa a | b para elegir\notra línea'), 0))
assert.ok(!empiezaTabla(md('Título\n---'), 0))
// A medio escribir no se ve cruda; terminada sin separador, sí es texto
assert.ok(empiezaTabla(md('| Año | Monto'), 0, true))
assert.ok(empiezaTabla(md('| Año | Monto |\n|--'), 0, true))
assert.ok(!empiezaTabla(md('| Año | Monto |'), 0, false))
console.log('tablas: ok')
