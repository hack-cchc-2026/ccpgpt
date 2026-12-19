// Regresión A10-20: Enter con el campo del código vacío no envía; una ficha sin anexos no muestra
// «No reconozco esta página». DOM mínimo, sin dependencias. Correr: node frontend/scripts/prueba_extension.mjs
import fs from 'node:fs'
import vm from 'node:vm'

const codigo = fs.readFileSync(new URL('../../extension-chrome/asistente.js', import.meta.url), 'utf8')
const reglas = fs.readFileSync(new URL('../../extension-chrome/reglas.js', import.meta.url), 'utf8')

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
  const ctx = vm.createContext({ document, location: { pathname: ruta, search: '?enc=x' }, sessionStorage, localStorage: sessionStorage })
  vm.runInContext(reglas, ctx)
  vm.runInContext(codigo, ctx)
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
  '*input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]': [elemento({ checked: true, click() { this.checked = !this.checked } })],
  '*input[type=submit]': [boton],
})
campo.disparar('keydown', { key: 'Enter', preventDefault() {} })
if (clics !== 0) fallas.push('Enter con campo vacío envió el formulario')
campo.value = 'AB12'
campo.disparar('keydown', { key: 'Enter', preventDefault() {} })
if (clics !== 1) fallas.push('Enter con letras no envió')

// 4. Tandas: marca lo esencial dentro del límite, deja la foto afuera y lo demás para la siguiente.
function fila(nombre, tamano) {
  const chk = elemento({ checked: false, id: nombre })
  chk.click = function () { this.checked = !this.checked }
  chk.closest = () => ({ cells: [{ innerText: nombre }, { innerText: 'Anexo' }, { innerText: tamano }, { innerText: 'Ver' }] })
  return chk
}
const filas = [fila('Bases Administrativas.pdf', '800 Kb'), fila('EETT parte 1.pdf', '15.000 Kb'), fila('EETT parte 2.pdf', '9.000 Kb'),
  fila('Itemizado.xlsx', '60 Kb'), fila('Foto terreno.jpg', '3 MB'), fila('Lamina 1.pdf', '6.000 Kb')]
correr('/Procurement/Modules/Attachment/ViewAttachmentLC.aspx', {
  'input[type=text][name="DWNL$ctl10"]': elemento({ value: '' }),
  '*input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]': filas,
  '*input[type=submit]': [elemento({ value: 'Descargar seleccionados', click() {} })],
})
const marcados = filas.filter((f) => f.checked).map((f) => f.id)
const esperados = ['Bases Administrativas.pdf', 'EETT parte 1.pdf', 'Itemizado.xlsx']
if (marcados.join('|') !== esperados.join('|')) fallas.push(`tanda 1 marcó ${marcados.join(', ')}`)

// 5. Lo esencial no cabe junto: van primero bases, EETT e itemizado; las aclaraciones a la tanda 2.
const filas2 = [fila('Aclaraciones.pdf', '6.000 Kb'), fila('Bases Administrativas.pdf', '800 Kb'), fila('EETT.pdf', '12.000 Kb'), fila('Itemizado.xlsx', '3.000 Kb')]
correr('/Procurement/Modules/Attachment/ViewAttachmentLC.aspx', {
  'input[type=text][name="DWNL$ctl10"]': elemento({ value: '' }),
  '*input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]': filas2,
  '*input[type=submit]': [elemento({ value: 'Descargar seleccionados', click() {} })],
})
const marcados2 = filas2.filter((f) => f.checked).map((f) => f.id).join('|')
if (marcados2 !== 'Bases Administrativas.pdf|EETT.pdf|Itemizado.xlsx') fallas.push(`esenciales: tanda 1 marcó ${marcados2}`)

// 6. Tabla real de Mercado Público (558836-7-LP26): Sel | Anexo | Tipo | Descripción | Tamaño | Fecha | Ver.
function filaReal(nombre, tipo, desc, tamano) {
  const chk = elemento({ checked: false, id: nombre })
  chk.click = function () { this.checked = !this.checked }
  chk.closest = () => ({ cells: [{ innerText: '' }, { innerText: nombre }, { innerText: tipo }, { innerText: desc }, { innerText: tamano }, { innerText: '19-11-2026 10:17:12' }, { innerText: 'Ver' }] })
  return chk
}
const ADM = 'Anexos Administrativos de Adquisición'
const reales = [
  filaReal('2_Resol 3612 25.09.2026 aprueba transferencia de recursos.pdf', ADM, 'Anexo Administrativo', '310 KB'),
  filaReal('SET FOTOTGRAFICO Y COORDENADAS 4 PUNTOS.pdf', 'Anexos Técnicos de Adquisición', 'Anexo Técnico', '4.100 KB'),
  filaReal('EETT CAMARAS DE SEGURIDAD 2026.pdf', 'Otros Anexos de adquisición', 'Especificaciones Tecnicas', '1.900 KB'),
  filaReal('Factibilidad Frontel Los Alamos.pdf', ADM, 'Anexo Administrativo', '7.044 KB'),
  filaReal('DA №9402 02 nov 2026 Aprueba Convenio y Bases Cámaras de Seguerid.pdf', ADM, 'Anexo Administrativo', '353 KB'),
  filaReal('Presupuesto Detallado.xlsx', 'Anexos Económicos de Adquisición', 'Anexo Económico', '41 KB'),
  filaReal('ARCHIVOS KMZ.rar', 'Anexos Técnicos de Adquisición', 'Anexo Técnico', '9.000 KB'),
]
correr('/Procurement/Modules/Attachment/ViewAttachmentLC.aspx', {
  'input[type=text][name="DWNL$ctl10"]': elemento({ value: '' }),
  '*input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]': reales,
  '*input[type=submit]': [elemento({ value: 'Descargar seleccionados', click() {} })],
})
const realesMarcados = reales.filter((f) => f.checked).map((f) => f.id)
for (const esencial of ['EETT CAMARAS DE SEGURIDAD 2026.pdf', 'DA №9402 02 nov 2026 Aprueba Convenio y Bases Cámaras de Seguerid.pdf', 'Presupuesto Detallado.xlsx']) {
  if (!realesMarcados.includes(esencial)) fallas.push(`tabla real: no marcó ${esencial}`)
}
for (const fuera of ['SET FOTOTGRAFICO Y COORDENADAS 4 PUNTOS.pdf', 'ARCHIVOS KMZ.rar']) {
  if (realesMarcados.includes(fuera)) fallas.push(`tabla real: marcó ${fuera}`)
}

if (fallas.length) { console.error(fallas); process.exit(1) }
console.log('ok: extensión (ficha sin anexos, Enter vacío, tandas bajo el límite)')
