/**
 * Servidor propio de Blueprint, sin Vite: sirve el panel ya compilado (dist/) y el mismo puente
 * al agente que en desarrollo monta Vite (agente.ts). Es lo que arrancará la app de escritorio.
 *
 *   npm run build && npm run servir        → http://127.0.0.1:5180
 *
 * Se configura con las mismas variables que el desarrollo (AGENTE_RAIZ, AGENTE_PYTHON,
 * AGENTE_SIMULADO, leídas también de .env.local y .env) más BLUEPRINT_PUERTO.
 */
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { crearPuente, type Opciones } from './agente.ts'

const TIPOS: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.wasm': 'application/wasm',
  '.pdf': 'application/pdf',
  '.map': 'application/json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
}

export interface OpcionesServidor extends Opciones {
  dist: string // carpeta con el panel compilado (vite build)
  puerto: number // 0 = el sistema elige uno libre
  host?: string // por defecto solo este equipo
}

/** Arranca el servidor y resuelve con su dirección cuando ya escucha. */
export function iniciarServidor(op: OpcionesServidor) {
  const puente = crearPuente(op)
  const raizDist = path.resolve(op.dist)

  const servirArchivo = (req: http.IncomingMessage, res: http.ServerResponse) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405).end()
      return
    }
    let ruta: string
    try {
      ruta = decodeURIComponent(new URL(req.url ?? '/', 'http://localhost').pathname)
    } catch {
      res.writeHead(400).end()
      return
    }
    if (ruta.endsWith('/')) ruta += 'index.html'
    const archivo = path.resolve(raizDist, '.' + ruta)
    // nada fuera de dist/
    const dentro = archivo === raizDist || archivo.startsWith(raizDist + path.sep)
    const existe = dentro && fs.existsSync(archivo) && fs.statSync(archivo).isFile()
    // el panel usa rutas con # (HashRouter): cualquier otra ruta sin extensión cae en index.html
    const final = existe ? archivo : !path.extname(ruta) ? path.join(raizDist, 'index.html') : null
    if (!final || !fs.existsSync(final)) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' }).end('No encontrado')
      return
    }
    // solo lo que Vite nombra con su hash puede guardarse para siempre; system.css y motion/ cambian con cada versión
    const cache = /^(?=.*[A-Z0-9_]).{8}$/.test(path.basename(final).match(/-([\w-]{8})\.\w+$/)?.[1] ?? '') ? 'public, max-age=31536000, immutable' : 'no-cache'
    res.writeHead(200, { 'Content-Type': TIPOS[path.extname(final).toLowerCase()] ?? 'application/octet-stream', 'Cache-Control': cache })
    if (req.method === 'HEAD') return res.end()
    fs.createReadStream(final).pipe(res)
  }

  const servidor = http.createServer((req, res) => {
    Promise.resolve(puente.middleware(req, res, () => servirArchivo(req, res))).catch((e: unknown) => {
      if (!res.headersSent) res.writeHead(500, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ error: e instanceof Error ? e.message : String(e) }))
    })
  })
  servidor.on('close', puente.detenerTodo)

  return new Promise<{ servidor: http.Server; url: string; detener: () => Promise<void> }>((resolve, reject) => {
    servidor.once('error', reject)
    servidor.listen(op.puerto, op.host ?? '127.0.0.1', () => {
      const dir = servidor.address()
      const puerto = typeof dir === 'object' && dir ? dir.port : op.puerto
      resolve({
        servidor,
        url: `http://${op.host ?? '127.0.0.1'}:${puerto}`,
        detener: () => new Promise<void>((fin) => {
          puente.detenerTodo()
          servidor.closeAllConnections()
          servidor.close(() => fin())
        }),
      })
    })
  })
}

// `node servidor/servidor.ts`: configuración desde el entorno, como en desarrollo
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(import.meta.filename)) {
  const frontend = path.resolve(import.meta.dirname, '..')
  // como Vite: .env.local manda sobre .env, y el entorno real sobre ambos
  for (const f of ['.env.local', '.env']) {
    const ruta = path.join(frontend, f)
    if (fs.existsSync(ruta)) process.loadEnvFile(ruta)
  }
  const raiz = path.resolve(frontend, process.env.AGENTE_RAIZ ?? '..')
  const dist = path.join(frontend, 'dist')
  if (!fs.existsSync(path.join(dist, 'index.html'))) {
    console.error('No hay panel compilado en dist/. Corre primero: npm run build')
    process.exit(1)
  }
  const { url, detener } = await iniciarServidor({
    raiz,
    python: process.env.AGENTE_PYTHON ?? path.join(raiz, '.venv', ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python'])),
    simulado: process.env.AGENTE_SIMULADO === '1',
    dist,
    puerto: Number(process.env.BLUEPRINT_PUERTO ?? 5180),
  })
  console.log(`Blueprint listo en ${url}`)
  const salir = () => void detener().then(() => process.exit(0))
  process.on('SIGINT', salir)
  process.on('SIGTERM', salir)
}
