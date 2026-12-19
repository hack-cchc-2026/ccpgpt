// Regresión A10-12 / A10-13: el puente HTTP responde 400 ante entradas inválidas (nunca lanza
// la CLI con flags ni un proceso condenado) y entrega calculo_ids/citas_adicionales como listas.
// Correr: node --experimental-strip-types frontend/scripts/prueba_puente.ts
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { conListas, crearPuente } from '../servidor/agente.ts'

const raiz = fs.mkdtempSync(path.join(os.tmpdir(), 'puente-'))
fs.mkdirSync(path.join(raiz, 'evals', 'casos', 'VACIO'), { recursive: true })   // sin foto/licitacion.json
fs.mkdirSync(path.join(raiz, 'estado'), { recursive: true })
const puente = crearPuente({ raiz, python: '/bin/echo-no-existe', simulado: false })

async function pedir(method: string, url: string, cuerpo?: string) {
  const req = Object.assign((async function* () { if (cuerpo !== undefined) yield cuerpo })(), { method, url })
  let estado = 0
  let texto = ''
  await new Promise<void>((listo) => {
    const res = { statusCode: 0, setHeader() {}, end(t: string) { estado = this.statusCode; texto = t; listo() } }
    puente.middleware(req as never, res as never, () => { estado = -1; listo() })
  })
  return { estado, datos: texto ? JSON.parse(texto) : null }
}

const fallas: string[] = []
const espera = async (desc: string, p: Promise<{ estado: number }>, codigo: number) => {
  const r = await p
  if (r.estado !== codigo) fallas.push(`${desc}: ${r.estado} (esperaba ${codigo})`)
}
await espera('cliente --help', pedir('POST', '/api/conector/instalar', '{"cliente": "--help"}'), 400)
await espera('cliente lista', pedir('POST', '/api/conector/instalar', '{"cliente": ["claude_code"]}'), 400)
await espera('json roto', pedir('POST', '/api/conector/instalar', '{bad json'), 400)
await espera('percent roto', pedir('GET', '/api/casos/C01/docs/%E0%A4%A'), 400)
await espera('caso sin foto', pedir('POST', '/api/corridas', '{"caso": "VACIO", "cliente": "vivo"}'), 400)
await espera('caso no texto', pedir('POST', '/api/corridas', '{"caso": 5}'), 400)
await espera('login constructor', pedir('POST', '/api/ia/login', '{"cliente": "constructor"}'), 400)
await espera('login __proto__', pedir('POST', '/api/ia/login', '{"cliente": "__proto__"}'), 400)

// A10-13: hallazgos con calculo_ids y citas_adicionales como listas (también si faltan o vienen rotos)
const [h1, h2] = conListas([{ calculo_ids: '["it-1"]', citas_adicionales: '[]' }, { calculo_ids: '{roto' }])
if (JSON.stringify([h1.calculo_ids, h1.citas_adicionales, h2.calculo_ids, h2.citas_adicionales]) !== '[["it-1"],[],[],[]]') {
  fallas.push('conListas no entrega listas')
}
fs.rmSync(raiz, { recursive: true, force: true })
if (fallas.length) { console.error('Fallas del puente:', fallas); process.exit(1) }
console.log('ok: el puente rechaza entradas inválidas con 400')
