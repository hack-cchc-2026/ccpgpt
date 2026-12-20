// Arma lo que la app de escritorio lleva de Python, en frontend/empaquetado/blueprint/:
//
//   python/   un CPython portátil (python-build-standalone, vía uv) con los mismos paquetes que el .venv
//   codigo/   el código de Blueprint versionado en git (conector, agente, extractor…), sin tests ni docs
//
// Al abrir la app, codigo/ se copia a la carpeta de datos del usuario (ahí también viven estado/ y fotos/)
// y python/ se usa en su lugar, dentro de la app.
//
//   node scripts/preparar_python.mjs        (lo corre npm run app:empaquetar)
//
// Necesita uv (https://docs.astral.sh/uv/) y el .venv del repo, del que copia la lista exacta de paquetes.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const FRONTEND = path.resolve(import.meta.dirname, '..')
const REPO = path.resolve(FRONTEND, '..')
const SALIDA = path.join(FRONTEND, 'empaquetado', 'blueprint')
const WIN = process.platform === 'win32'
const VENV_PY = WIN ? path.join(REPO, '.venv', 'Scripts', 'python.exe') : path.join(REPO, '.venv', 'bin', 'python')

const correr = (cmd, args, opciones = {}) =>
  execFileSync(cmd, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'inherit'], ...opciones })

// lo que no hace falta para que Blueprint corra
const FUERA = [/^tests\//, /^docs\//, /^frontend\//, /^\.github\//, /^[^/]+\.md$/, /^\.gitignore$/, /^\.env\.example$/]
// del frontend solo viajan los scripts de Python del panel
const DENTRO = [/^frontend\/servidor\/[^/]+\.py$/]

function paso(texto) {
  console.log(`\n▸ ${texto}`)
}

if (!fs.existsSync(VENV_PY)) {
  console.error(`No está el .venv del repo (${VENV_PY}): de ahí sale la lista de paquetes.`)
  process.exit(1)
}

fs.rmSync(SALIDA, { recursive: true, force: true })
fs.mkdirSync(SALIDA, { recursive: true })

// 1. Python portátil, de la misma versión que el .venv
const version = correr(VENV_PY, ['-c', 'import platform; print(platform.python_version())']).trim()
paso(`Python ${version} portátil`)
const tmpPy = path.join(SALIDA, '.instalando')
correr('uv', ['python', 'install', version, '--install-dir', tmpPy, '--no-bin'], { stdio: 'inherit' })
// uv deja también un acceso directo con la versión corta: se toma la carpeta real
const carpeta = fs.readdirSync(tmpPy).find((n) => n.startsWith('cpython-') && fs.lstatSync(path.join(tmpPy, n)).isDirectory())
if (!carpeta) throw new Error('uv no dejó un CPython en la carpeta esperada')
fs.renameSync(path.join(tmpPy, carpeta), path.join(SALIDA, 'python'))
fs.rmSync(tmpPy, { recursive: true, force: true })
const PY = WIN ? path.join(SALIDA, 'python', 'python.exe') : path.join(SALIDA, 'python', 'bin', 'python3')

// 2. los mismos paquetes que el .venv (sin Blueprint mismo: su código va aparte, en codigo/)
paso('Paquetes de Python')
const requisitos = correr('uv', ['pip', 'freeze', '--python', VENV_PY])
  .split('\n')
  .filter((l) => l.trim() && !l.startsWith('-e ') && !/ @ file:/.test(l))
const archivoReq = path.join(SALIDA, '.requisitos.txt')
fs.writeFileSync(archivoReq, requisitos.join('\n') + '\n')
correr('uv', ['pip', 'install', '--python', PY, '--break-system-packages', '--link-mode', 'copy', '--no-deps', '-r', archivoReq], {
  stdio: 'inherit',
})
fs.rmSync(archivoReq)

// 3. el código versionado
paso('Código de Blueprint')
const archivos = correr('git', ['ls-files', '-z'], { cwd: REPO })
  .split('\0')
  .filter((f) => f && (DENTRO.some((r) => r.test(f)) || !FUERA.some((r) => r.test(f))))
const CODIGO = path.join(SALIDA, 'codigo')
for (const f of archivos) {
  const origen = path.join(REPO, f)
  if (!fs.existsSync(origen)) continue // borrado y aún sin commit
  fs.mkdirSync(path.dirname(path.join(CODIGO, f)), { recursive: true })
  fs.copyFileSync(origen, path.join(CODIGO, f))
}

// 4. Python viaja ya compilado: si compilara al usarse, escribiría dentro de la app instalada, lo que en macOS rompe
// su firma y en una carpeta sin permiso de escritura la haría partir lento siempre
paso('Compilar Python')
try {
  correr(PY, ['-m', 'compileall', '-q', '-f', '-j', '0', '--invalidation-mode', 'unchecked-hash', path.join(SALIDA, 'python', WIN ? 'Lib' : 'lib')])
} catch {
  // compileall termina en error si algún archivo de ejemplo de un paquete no compila: el resto queda listo
  console.warn('Algunos archivos de Python no se pudieron compilar.')
}

// 5. comprobación: el conector arranca con este Python y este código
paso('Comprobación')
const salida = correr(PY, ['-c', 'import conector.servidor, agente, extractor, playwright, pypdf, requests, polars; print("ok")'], {
  cwd: CODIGO,
  env: { ...process.env, PYTHONPATH: CODIGO, PYTHONDONTWRITEBYTECODE: '1' },
}).trim()
if (salida !== 'ok') throw new Error(`El conector no carga con el Python portátil: ${salida}`)

const commit = correr('git', ['rev-parse', '--short', 'HEAD'], { cwd: REPO }).trim()
fs.writeFileSync(
  path.join(SALIDA, 'version.json'),
  JSON.stringify({ python: version, commit, archivos: archivos.length, fecha: new Date().toISOString() }, null, 2),
)
console.log(`\n✓ Listo en ${path.relative(FRONTEND, SALIDA)}: Python ${version}, ${archivos.length} archivos de código.`)
