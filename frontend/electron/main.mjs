// Proceso principal de la app de escritorio de Blueprint.
// Arranca el servidor propio (servidor/servidor.ts) en un puerto fijo y abre el panel en una ventana.
// El puerto es fijo a propósito: Seguimiento, Mi empresa y el recorrido se guardan en el navegador
// atados a la dirección, y con otro puerto se perderían.
import { app, BrowserWindow, dialog, shell } from 'electron'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { esPropia, renovarCodigo } from './apoyo.mjs'

const PUERTO = Number(process.env.BLUEPRINT_PUERTO ?? 5180)
const ORIGEN = `http://127.0.0.1:${PUERTO}`
const RAIZ_APP = app.getAppPath() // carpeta frontend/ (o la copia dentro de la app instalada)

let servidor = null
let ventana = null
let rutaPendiente = null

function rutaDesdeProtocolo(rawUrl) {
  if (!rawUrl || typeof rawUrl !== 'string' || !rawUrl.startsWith('blueprint://')) return null
  try {
    const u = new URL(rawUrl)
    const destino = `${u.hostname}${u.pathname}`.replace(/^\/+|\/+$/g, '')
    if (!destino || destino === 'inicio') return '/'
    if (destino === 'demo') return `/?demo=1&t=${Date.now()}`
    return `/${destino}${u.search || ''}`
  } catch {
    return null
  }
}

function abrirRutaEnVentana(ruta) {
  if (!ruta) return
  if (ventana && servidor) {
    if (ventana.isMinimized()) ventana.restore()
    ventana.loadURL(`${ORIGEN}${ruta}`)
    ventana.show()
    ventana.focus()
    return
  }
  rutaPendiente = ruta
  if (servidor && !ventana) crearVentana()
}

// Registrar el esquema blueprint:// para abrir la app desde el pitch u otros enlaces locales.
if (app.isPackaged) {
  app.setAsDefaultProtocolClient('blueprint')
}

// En Windows/Linux el deep link llega en argv; en macOS llega por el evento open-url.
const urlInicial = process.argv.find((a) => typeof a === 'string' && a.startsWith('blueprint://'))
if (urlInicial) rutaPendiente = rutaDesdeProtocolo(urlInicial)

app.on('open-url', (evento, url) => {
  evento.preventDefault()
  const ruta = rutaDesdeProtocolo(url)
  if (ruta) abrirRutaEnVentana(ruta)
})

// Una sola instancia: abrir la app de nuevo trae la ventana existente al frente.
// app.exit corta de inmediato: con app.quit esta segunda instancia alcanzaba a arrancar y mostraba «puerto ocupado».
if (!app.requestSingleInstanceLock()) app.exit(0)
app.on('second-instance', (_evento, argv) => {
  const url = Array.isArray(argv) ? argv.find((a) => typeof a === 'string' && a.startsWith('blueprint://')) : null
  const ruta = rutaDesdeProtocolo(url)
  if (ruta) {
    abrirRutaEnVentana(ruta)
    return
  }
  if (!ventana) return
  if (ventana.isMinimized()) ventana.restore()
  ventana.show()
  ventana.focus()
})

/**
 * Abierta desde el Finder, una app de macOS recibe un PATH mínimo y no encuentra claude, codex ni
 * gemini (instaladas con npm, Homebrew o nvm). Se toma el PATH del shell de inicio de la persona.
 */
function tomarPathDelShell() {
  if (process.platform === 'win32') return
  const shell = process.env.SHELL || '/bin/zsh'
  try {
    const salida = execFileSync(shell, ['-ilc', 'printf "__RUTA__%s__RUTA__" "$PATH"'], {
      encoding: 'utf8',
      timeout: 8000,
      stdio: ['ignore', 'pipe', 'ignore'],
    })
    const ruta = salida.match(/__RUTA__(.*)__RUTA__/)?.[1]
    if (ruta) process.env.PATH = ruta
  } catch {
    // sin shell de inicio: queda el PATH que haya
  }
}

const pythonDelVenv = (raiz) =>
  process.platform === 'win32' ? path.join(raiz, '.venv', 'Scripts', 'python.exe') : path.join(raiz, '.venv', 'bin', 'python')

/**
 * Dónde está Blueprint y con qué Python corre.
 * - En desarrollo: el repo y su .venv (o BLUEPRINT_RAIZ, si se define).
 * - En la app instalada: el Python portátil va dentro de la app (Resources/blueprint/python) y el código se
 *   copia a la carpeta de datos del usuario, donde también viven estado/ y fotos/. La copia se renueva cuando
 *   cambia la versión de la app; nunca se borran los datos.
 */
function resolverEntorno() {
  if (process.env.BLUEPRINT_RAIZ) {
    const raiz = path.resolve(process.env.BLUEPRINT_RAIZ)
    return { raiz, python: pythonDelVenv(raiz) }
  }
  if (!app.isPackaged) {
    const raiz = path.resolve(RAIZ_APP, '..')
    return { raiz, python: pythonDelVenv(raiz) }
  }
  const incluido = path.join(process.resourcesPath, 'blueprint')
  const python = process.platform === 'win32'
    ? path.join(incluido, 'python', 'python.exe')
    : path.join(incluido, 'python', 'bin', 'python3')
  const raiz = path.join(app.getPath('userData'), 'blueprint')
  const marca = path.join(raiz, '.version-app.json')
  const version = fs.readFileSync(path.join(incluido, 'version.json'), 'utf8')
  let copiada = null
  try { copiada = fs.readFileSync(marca, 'utf8') } catch { /* primera vez */ }
  if (copiada !== version) {
    // sobrescribe el código y deja intactos estado/, fotos/ y demás datos
    renovarCodigo(path.join(incluido, 'codigo'), raiz)
    fs.writeFileSync(marca, version)
  }
  return { raiz, python }
}

const faltaEn = ({ raiz, python }) =>
  !fs.existsSync(path.join(raiz, 'conector')) ? `la carpeta «conector» en ${raiz}`
  : !fs.existsSync(python) ? `Python en ${python}`
  : null

// Enlaces externos (Mercado Público, SEIA, páginas de inicio de sesión) en el navegador de la persona.
// Vale para todas las ventanas, también las que abre el panel (informes, documentos).
app.on('web-contents-created', (_evento, contenido) => {
  contenido.setWindowOpenHandler(({ url }) => {
    if (esPropia(url, ORIGEN)) return { action: 'allow' }
    if (/^https?:\/\//.test(url)) shell.openExternal(url)
    return { action: 'deny' }
  })
  contenido.on('will-navigate', (evento, url) => {
    if (esPropia(url, ORIGEN)) return
    evento.preventDefault()
    if (/^https?:\/\//.test(url)) shell.openExternal(url)
  })
})

function crearVentana() {
  ventana = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 680,
    title: 'Blueprint',
    icon: path.join(RAIZ_APP, 'recursos-app', 'icon.png'), // Windows y Linux en desarrollo
    backgroundColor: '#0b0c0f',
    show: false,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  })
  ventana.once('ready-to-show', () => {
    ventana.show()
    ventana.focus()
  })
  ventana.on('closed', () => { ventana = null })
  const destino = rutaPendiente || '/'
  rutaPendiente = null
  ventana.loadURL(`${ORIGEN}${destino}`)
}

async function arrancar() {
  tomarPathDelShell()
  let entorno
  try {
    entorno = resolverEntorno()
  } catch (e) {
    dialog.showErrorBox('Blueprint no pudo prepararse', String(e?.message ?? e))
    return app.quit()
  }
  const falta = faltaEn(entorno)
  if (falta) {
    dialog.showErrorBox('No se encontró Blueprint', `Falta ${falta}.`)
    return app.quit()
  }
  const { raiz, python } = entorno
  const { iniciarServidor } = await import('../servidor/servidor.ts')
  try {
    servidor = await iniciarServidor({
      raiz,
      python,
      simulado: false,
      // los scripts de Python del panel calculan la raíz desde su ubicación: se usan los de la copia de Blueprint
      dirScripts: path.join(raiz, 'frontend', 'servidor'),
      dist: path.join(RAIZ_APP, 'dist'),
      puerto: PUERTO,
    })
  } catch (e) {
    dialog.showErrorBox(
      'Blueprint no pudo arrancar',
      e?.code === 'EADDRINUSE'
        ? `El puerto ${PUERTO} está ocupado por otro programa. Ciérralo y vuelve a abrir Blueprint.`
        : String(e?.message ?? e),
    )
    return app.quit()
  }
  crearVentana()
}

app.whenReady().then(() => {
  // en desarrollo Electron muestra su propio ícono en el Dock; la app empaquetada ya trae el de Blueprint
  if (!app.isPackaged && process.platform === 'darwin') {
    const icono = path.join(RAIZ_APP, 'recursos-app', 'icon.png')
    if (fs.existsSync(icono)) app.dock?.setIcon(icono)
  }
  return arrancar()
})

app.on('activate', () => {
  if (servidor && !ventana) crearVentana()
})

// en macOS la app sigue viva sin ventanas, como es costumbre; en Windows y Linux se cierra
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

// al salir se detienen el servidor y los agentes que estén corriendo
let saliendo = false
app.on('before-quit', (evento) => {
  if (saliendo || !servidor) return
  evento.preventDefault()
  saliendo = true
  servidor.detener().finally(() => app.quit())
})
