// El seguimiento no pierde notas ni etapas si el servidor falla, tarda o responde con una lista antigua.
// Correr: node --experimental-strip-types frontend/scripts/prueba_cola.ts
import { crearCola } from '../src/ui/colaGuardado.ts'
import { completarProyectos } from '../src/ui/proyectoCompleto.ts'

type P = { codigo: string; notas: string }
const fallas: string[] = []
const igual = (que: string, tiene: unknown, espera: unknown) => {
  if (JSON.stringify(tiene) !== JSON.stringify(espera)) fallas.push(`${que}: ${JSON.stringify(tiene)} (esperaba ${JSON.stringify(espera)})`)
}
const tic = () => new Promise((r) => setTimeout(r, 0))

const enviados: string[] = []
let cae = false
let soltar: (() => void) | null = null
let frenar = false
const cola = crearCola<P>(async (codigo, v) => {
  enviados.push(`${codigo}:${v?.notas ?? 'borrar'}`)
  if (frenar) await new Promise<void>((r) => { soltar = r })
  if (cae) throw new Error('sin servidor')
})

// cada tecla no es un pedido: sale uno, y al terminar sale el último valor
frenar = true
for (const n of ['h', 'ho', 'hol', 'hola']) cola.guardar('A', { codigo: 'A', notas: n })
igual('un solo pedido en curso', enviados, ['A:h'])
frenar = false
soltar!()
await tic()
igual('después sale el último valor', enviados, ['A:h', 'A:hola'])
igual('sin pendientes', cola.pendientes(), [])

// si falla, manda lo local y se reintenta
cae = true
cola.guardar('A', { codigo: 'A', notas: 'importante' })
await tic()
igual('avisa la falla', cola.conFalla(), true)
igual('la recarga no pisa lo escrito', cola.mezclar([{ codigo: 'A', notas: 'hola' }, { codigo: 'B', notas: '' }], cola.marca()),
  [{ codigo: 'A', notas: 'importante' }, { codigo: 'B', notas: '' }])
cae = false
cola.reintentar()
await tic()
igual('se guardó al volver', [enviados.at(-1), cola.conFalla(), cola.pendientes()], ['A:importante', false, []])

// una lista pedida antes de guardar llega después: no revierte el cambio; una pedida después, sí manda
const antes = cola.marca()
cola.guardar('A', { codigo: 'A', notas: 'nueva' })
cola.guardar('C', null)
await tic()
igual('lista antigua', cola.mezclar([{ codigo: 'A', notas: 'importante' }, { codigo: 'C', notas: 'x' }], antes), [{ codigo: 'A', notas: 'nueva' }])
igual('lista nueva', cola.mezclar([{ codigo: 'A', notas: 'desde el copiloto' }], cola.marca()), [{ codigo: 'A', notas: 'desde el copiloto' }])

// un registro incompleto (versión anterior, otra herramienta) no deja la app en blanco
igual('proyecto incompleto', completarProyectos([{ codigo: 'A', etapa: 'rara', notas: 'ñ' }, null, { nombre: 'sin código' }]),
  [{ codigo: 'A', etapa: 'estudio', notas: 'ñ', nombre: 'A', organismo: '—', monto: null, fechas: {}, checklist: {}, cobertura: {} }])
igual('lista ausente', completarProyectos(undefined), [])

if (fallas.length) { console.error('Fallas de la cola:', fallas); process.exit(1) }
console.log('ok: cola de guardado')
