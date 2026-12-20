// Regresiones del servidor propio (el que usa la app de escritorio), con un Python y un Claude de mentira.
// Correr: node --experimental-strip-types frontend/scripts/prueba_servidor.ts
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { iniciarServidor } from '../servidor/servidor.ts'

const raiz = fs.mkdtempSync(path.join(os.tmpdir(), 'servidor-'))
const escribir = (ruta: string, texto: string, modo = 0o644) => {
  fs.mkdirSync(path.dirname(path.join(raiz, ruta)), { recursive: true })
  fs.writeFileSync(path.join(raiz, ruta), texto, { mode: modo })
}
escribir('fotos/1-1-LP26/licitacion.json', '{"codigo":"1-1-LP26","documentos":[]}')
escribir('fotos/2-2-LP26/licitacion.json', '{roto')
escribir('dist/index.html', '<p>panel</p>')
escribir('dist/assets/system.css', 'a{}')
escribir('dist/assets/panel-B5Fk4JpK.js', '1')
escribir('bin/python', `#!/usr/bin/env node
const fs = require('node:fs')
const a = process.argv.slice(2)
if (a[0] === '-m') {
  if (a[1] === 'conector') console.log(JSON.stringify([{ id: 'claude_code', conectado: true }]))
  else { fs.writeFileSync(${JSON.stringify(path.join(raiz, 'anexos.pid'))}, String(process.pid)); setInterval(() => {}, 1000) }
} else {
  const e = JSON.parse(fs.readFileSync(0, 'utf8') || '{}')
  let r = { ok: true }
  if (e.op === 'ver_revision') r = e.revision_id === 'rev-1' ? { estado: 'error', error: 'La IA falló', pasos: [], resumen: null, segundos: 3 } : { error: 'No encontré esa revisión.' }
  if (e.op === 'proyectos') {
    // «ñ» partida entre dos trozos de salida, como pasa con respuestas largas
    const b = Buffer.from(JSON.stringify({ proyectos: ['Ñuñoa'] }))
    const corte = b.indexOf(Buffer.from('ñ')) + 1
    fs.writeSync(1, b.subarray(0, corte)); Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300); fs.writeSync(1, b.subarray(corte))
  } else console.log(JSON.stringify(r))
}
`, 0o755)
escribir('bin/claude', `#!/usr/bin/env node
require('node:fs').writeFileSync(${JSON.stringify(path.join(raiz, 'claude.pid'))}, String(process.pid)); setInterval(() => {}, 1000)
`, 0o755)
process.env.PATH = `${path.join(raiz, 'bin')}${path.delimiter}${process.env.PATH}`
for (const k of ['CCPGPT_FOTOS', 'CCPGPT_DB', 'CCPGPT_CARPETA_CONFIG']) delete process.env[k]

const { url, detener } = await iniciarServidor({
  raiz, python: path.join(raiz, 'bin', 'python'), simulado: false, dist: path.join(raiz, 'dist'), puerto: 0,
})
const fallas: string[] = []
const igual = (que: string, tiene: unknown, espera: unknown) => {
  if (tiene !== espera) fallas.push(`${que}: ${String(tiene)} (esperaba ${String(espera)})`)
}
const pedir = (ruta: string, cabeceras: Record<string, string> = {}, metodo = 'GET', cuerpo?: string) =>
  new Promise<{ estado: number; texto: string; cache: string | undefined }>((ok, mal) => {
    const req = http.request(url + ruta, { method: metodo, headers: cabeceras }, (res) => {
      let texto = ''
      res.setEncoding('utf8').on('data', (d) => (texto += d)).on('end', () => ok({ estado: res.statusCode ?? 0, texto, cache: res.headers['cache-control'] }))
    })
    req.on('error', mal).end(cuerpo)
  })
const esperar = async (listo: () => boolean) => {
  for (let i = 0; i < 100 && !listo(); i++) await new Promise((r) => setTimeout(r, 50))
  return listo()
}
const vivo = (archivo: string) => {
  try { process.kill(Number(fs.readFileSync(path.join(raiz, archivo), 'utf8')), 0); return true } catch { return false }
}

const propio = new URL(url).host
igual('otra web', (await pedir('/api/casos', { origin: 'https://otra.example' })).estado, 403)
igual('dominio que apunta a este equipo', (await pedir('/api/casos', { host: `otra.example:${new URL(url).port}` })).estado, 403)
igual('otra app local', (await pedir('/api/casos', { origin: 'http://localhost:1' })).estado, 403)
igual('el propio panel', (await pedir('/api/casos', { origin: `http://${propio}` })).estado, 200)

const casos = await pedir('/api/casos')
igual('una ficha dañada no oculta las demás', casos.estado === 200 && JSON.parse(casos.texto).length, 1)

const rev = await pedir('/api/revision/rev-1')
igual('revisión guardada que terminó en error', rev.estado, 200)
igual('motivo de la revisión', JSON.parse(rev.texto).lineas?.[0], 'La IA falló')
igual('revisión inexistente', (await pedir('/api/revision/rev-9')).estado, 404)

igual('tildes partidas', JSON.parse((await pedir('/api/seguimiento')).texto).proyectos?.[0], 'Ñuñoa')
igual('caché sin hash', (await pedir('/assets/system.css')).cache, 'no-cache')
igual('caché con hash', /immutable/.test((await pedir('/assets/panel-B5Fk4JpK.js')).cache ?? ''), true)
igual('ruta mal codificada', (await pedir('/%E0%A4%A')).estado, 400)

// cerrar la pestaña en medio de una respuesta detiene a la IA
const sesion = JSON.parse((await pedir('/api/chat/sesiones', {}, 'POST', '{}')).texto).id
const turno = http.request(`${url}/api/chat/sesiones/${sesion}/mensajes`, { method: 'POST' })
turno.on('error', () => {}).on('response', (r) => r.on('error', () => {}).resume()).end('{"mensaje":"hola"}')
igual('la IA parte', await esperar(() => vivo('claude.pid')), true)
turno.destroy()
igual('la IA se detiene al cerrar la pestaña', await esperar(() => !vivo('claude.pid')), true)

// al cerrar la app no quedan procesos
await pedir('/api/revision/anexos', {}, 'POST', '{"codigo":"1-1-LP26"}')
igual('la descarga parte', await esperar(() => vivo('anexos.pid')), true)
await detener()
igual('la descarga termina al cerrar', await esperar(() => !vivo('anexos.pid')), true)

for (const f of ['claude.pid', 'anexos.pid']) if (vivo(f)) process.kill(Number(fs.readFileSync(path.join(raiz, f), 'utf8')))
fs.rmSync(raiz, { recursive: true, force: true })
if (fallas.length) { console.error('Fallas del servidor:', fallas); process.exit(1) }
console.log('ok: servidor propio')
process.exit(0)
