// Regresión A10-20: Enter con el campo del código vacío no envía; una ficha sin anexos no muestra
// «No reconozco esta página». DOM mínimo, sin dependencias. Correr: node frontend/scripts/prueba_extension.mjs
import fs from 'node:fs'
import vm from 'node:vm'

const codigo = fs.readFileSync(new URL('../../extension-chrome/asistente.js', import.meta.url), 'utf8')

function elemento(props = {}) {
  const oyentes = {}
  return {
    ...props, children: [], classList: { add() {}, toggle() {} }, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null },
    addEventListener(t, f) { (oyentes[t] ??= []).push(f) }, disparar(t, e) { (oyentes[t] ?? []).forEach((f) => f(e)) },
    append(...h) { this.children.push(...h) }, appendChild(h) { this.children.push(h) }, remove() {}, focus() {},
    set innerHTML(_) { this.children = [] }, textContent: '',
  }
}

function correr(ruta, dom) {
  const cuerpo = elemento()
  const document = {
    body: cuerpo,
    createElement: () => elemento(),
    querySelector: (s) => (s === '#ccpgpt-panel' ? cuerpo.children.find((c) => c.id === 'ccpgpt-panel') ?? null : dom[s] ?? null),
    querySelectorAll: (s) => dom[`*${s}`] ?? [],
  }
  const almacen = new Map()
  const sessionStorage = { getItem: (k) => almacen.get(k) ?? null, setItem: (k, v) => almacen.set(k, v), removeItem: (k) => almacen.delete(k) }
  vm.runInNewContext(codigo, { document, location: { pathname: ruta }, sessionStorage })
  const panel = cuerpo.children.find((c) => c.id === 'ccpgpt-panel')
  return panel ? panel.children.find((c) => c.tagName === undefined && c.textContent && !c.className)?.textContent ?? '' : null
}

const fallas = []
// 1. Ficha con ícono de anexos deshabilitado → no pide hacer clic ni dice «No reconozco».
const titulo1 = correr('/Procurement/Modules/RFB/DetailsAcquisition.aspx', { '#imgAdjuntos': elemento({ disabled: true }) })
if (!/no tiene documentos/.test(titulo1 ?? '')) fallas.push(`ficha sin anexos: «${titulo1}»`)
// 2. Ficha sin ícono → tampoco «No reconozco».
const titulo2 = correr('/Procurement/Modules/RFB/DetailsAcquisition.aspx', {})
if (/No reconozco/.test(titulo2 ?? '')) fallas.push('ficha sin ícono cae en «No reconozco»')
// 3. Enter con el campo vacío no envía.
let clics = 0
const campo = elemento({ value: '' })
const boton = elemento({ value: 'Descargar seleccionados', click() { clics++ } })
correr('/Procurement/Modules/Attachment/ViewAttachment.aspx', {
  'input[type=text][name="DWNL$ctl10"]': campo,
  '*input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]': [elemento({ checked: true })],
  '*input[type=submit]': [boton],
})
campo.disparar('keydown', { key: 'Enter', preventDefault() {} })
if (clics !== 0) fallas.push('Enter con campo vacío envió el formulario')
campo.value = 'AB12'
campo.disparar('keydown', { key: 'Enter', preventDefault() {} })
if (clics !== 1) fallas.push('Enter con letras no envió')

if (fallas.length) { console.error(fallas); process.exit(1) }
console.log('ok: extensión (ficha sin anexos, Enter vacío)')
