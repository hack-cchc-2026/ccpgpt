// Piezas sueltas del panel y de la app de escritorio: errores de red, datos por RUT, enlaces y renovación del código.
// Correr: node --experimental-strip-types frontend/scripts/prueba_panel.ts
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { ErrorSinServidor, pedir } from '../src/pedir.ts'
import { errorLegible } from '../src/ui/errorChat.ts'
import { deEsteRut, mismoRut } from '../src/ui/rut.ts'

const { esPropia, renovarCodigo } = await import(pathToFileURL(path.resolve(import.meta.dirname, '../electron/apoyo.mjs')).href) as {
  esPropia: (url: string, origen: string) => boolean
  renovarCodigo: (codigo: string, raiz: string) => void
}
const fallas: string[] = []
const igual = (que: string, tiene: unknown, espera: unknown) => {
  if (JSON.stringify(tiene) !== JSON.stringify(espera)) fallas.push(`${que}: ${JSON.stringify(tiene)} (esperaba ${JSON.stringify(espera)})`)
}

// errores de red con un motivo entendible
const conRespuesta = async (r: () => Promise<Response>) => {
  globalThis.fetch = r as typeof fetch
  return pedir('/api/x').then((d) => d, (e: Error) => e)
}
igual('servidor apagado', await conRespuesta(async () => { throw new TypeError('Failed to fetch') }) instanceof ErrorSinServidor, true)
igual('Vite sin servidor', await conRespuesta(async () => new Response('', { status: 502 })) instanceof ErrorSinServidor, true)
igual('respuesta sin JSON', /no se pudo leer \(500\)/.test(String(await conRespuesta(async () => new Response('<html>', { status: 500 })))), true)
igual('error con motivo', String(await conRespuesta(async () => Response.json({ error: 'Falta el RUT' }, { status: 400 }))), 'Error: Falta el RUT')
igual('corte en medio de la charla', /Se cortó la conexión/.test(errorLegible('network error')), true)

// lo verificado para un RUT no se usa con otro
const e = { rut: '76.123.456-K', perfil: { rut: '76123456-k' }, minvu: { a: 1 }, rutMinvu: '76123456K' }
igual('mismo RUT con otro formato', mismoRut('76.123.456-K', '76123456k'), true)
igual('se conserva con su RUT', deEsteRut(e), e)
igual('otro RUT no hereda la empresa anterior', deEsteRut({ ...e, rut: '77.000.000-1' }), { ...e, rut: '77.000.000-1', perfil: null, minvu: null })

// enlaces de la app de escritorio
const O = 'http://127.0.0.1:5180'
igual('panel', esPropia(`${O}/#/explorar`, O), true)
igual('informe generado', esPropia(`blob:${O}/8d0c`, O), true)
igual('puerto que empieza igual', esPropia(`${O}0/`, O), false)
igual('usuario en la dirección', esPropia(`${O}@otra.example/`, O), false)
igual('blob ajeno', esPropia('blob:https://otra.example/1', O), false)
igual('dirección rota', esPropia('::', O), false)

// actualizar la app quita el código retirado y no toca los datos
const t = fs.mkdtempSync(path.join(os.tmpdir(), 'panel-'))
const esc = (r: string, x: string) => { fs.mkdirSync(path.dirname(path.join(t, r)), { recursive: true }); fs.writeFileSync(path.join(t, r), x) }
const hay = (r: string) => fs.existsSync(path.join(t, 'datos', r))
esc('v1/agente/viejo.py', '1'); esc('v1/agente/a.py', '1')
esc('v2/agente/a.py', '2')
esc('datos/estado/conector.sqlite', 'mío'); esc('datos/notas.txt', 'mío')
renovarCodigo(path.join(t, 'v1'), path.join(t, 'datos'))
igual('primera copia', hay('agente/viejo.py'), true)
renovarCodigo(path.join(t, 'v2'), path.join(t, 'datos'))
igual('código retirado', hay('agente/viejo.py'), false)
igual('código nuevo', fs.readFileSync(path.join(t, 'datos/agente/a.py'), 'utf8'), '2')
igual('datos intactos', [hay('estado/conector.sqlite'), hay('notas.txt')], [true, true])
fs.rmSync(t, { recursive: true, force: true })

if (fallas.length) { console.error('Fallas del panel:', fallas); process.exit(1) }
console.log('ok: piezas del panel')
