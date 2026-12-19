#!/usr/bin/env node
/**
 * Baja una muestra de obras públicas reales desde la API de Mercado Público y la deja en
 * src/datos/mercado.json para que la demo funcione sin red.
 *
 *   MP_TICKET=<tu ticket> node scripts/mercado.mjs
 *
 * - El ticket se lee solo de la variable de entorno: nunca se escribe en disco.
 * - Se descartan los datos de personas (funcionarios, responsables, proveedores y sus RUT).
 * - La API rechaza consultas simultáneas: se piden de a una, con pausa.
 */
import { writeFile } from 'node:fs/promises'
import path from 'node:path'

const TICKET = process.env.MP_TICKET
if (!TICKET) {
  console.error('Falta MP_TICKET en el entorno.')
  process.exit(1)
}
const BASE = 'https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json'
const MAX_ABIERTAS = Number(process.env.MP_ABIERTAS ?? 40)
const MAX_ADJUDICADAS = Number(process.env.MP_ADJUDICADAS ?? 60)
const DIAS_HISTORIA = Number(process.env.MP_DIAS ?? 21)
const PAUSA_MS = 1100

const dormir = (ms) => new Promise((r) => setTimeout(r, ms))

async function pedir(params, intentos = 3) {
  const url = `${BASE}?${new URLSearchParams({ ...params, ticket: TICKET })}`
  for (let i = 1; i <= intentos; i++) {
    await dormir(PAUSA_MS)
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(60_000) })
      if (r.ok) return await r.json()
      if (i === intentos) throw new Error(`HTTP ${r.status}`)
    } catch (e) {
      if (i === intentos) throw e
    }
    await dormir(2000 * i)
  }
}

// Obras: por el nombre, sin servicios, compras ni consultorías.
const ES_OBRA = /\b(construcci[oó]n|mejoramiento|reposici[oó]n|conservaci[oó]n|pavimentaci[oó]n|ampliaci[oó]n|habilitaci[oó]n|normalizaci[oó]n|obras?)\b/i
const NO_OBRA = /^(servicio|consultor|asesor|adq|adquisici|suministro|arriendo|insumo|dise[nñ]o|estudio|compra|contrataci[oó]n de servicio)/i
const pareceObra = (nombre) => ES_OBRA.test(nombre) && !NO_OBRA.test(nombre.trim())

const limpio = (s) => (typeof s === 'string' ? s.replace(/\s+/g, ' ').trim() : s ?? null)
const fecha = (s) => (s && s !== 'None' ? String(s).slice(0, 16) : null)
const numero = (s) => (s == null || s === 'None' || s === '' ? null : Number(s))
const UNIDAD_PLAZO = { 1: 'horas', 2: 'días', 3: 'semanas', 4: 'meses', 5: 'años' }

function ficha(L) {
  const visible = String(L.VisibilidadMonto) === '1'
  const items = L.Items?.Listado ?? []
  return {
    codigo: L.CodigoExterno,
    nombre: limpio(L.Nombre),
    descripcion: limpio(L.Descripcion)?.slice(0, 600) ?? null,
    estado: limpio(L.Estado),
    tipo: limpio(L.Tipo),
    organismo: limpio(L.Comprador?.NombreOrganismo),
    unidad: limpio(L.Comprador?.NombreUnidad),
    comuna: limpio(L.Comprador?.ComunaUnidad),
    region: limpio(L.Comprador?.RegionUnidad)?.replace(/^Regi[oó]n (de |del )?/i, ''),
    moneda: limpio(L.Moneda),
    monto_estimado: visible ? numero(L.MontoEstimado) : null,
    plazo: numero(L.TiempoDuracionContrato) ? { valor: numero(L.TiempoDuracionContrato), unidad: UNIDAD_PLAZO[L.UnidadTiempoDuracionContrato] ?? null } : null,
    financiamiento: limpio(L.FuenteFinanciamiento),
    subcontratacion: String(L.SubContratacion) === '1',
    codigo_bip: L.CodigoBIP && L.CodigoBIP !== 'None' ? String(L.CodigoBIP) : null,
    reclamos_organismo: numero(L.CantidadReclamos),
    categoria: limpio(items[0]?.NombreProducto),
    fechas: {
      publicacion: fecha(L.Fechas?.FechaPublicacion),
      preguntas_inicio: fecha(L.Fechas?.FechaInicio),
      preguntas_fin: fecha(L.Fechas?.FechaFinal),
      respuestas: fecha(L.Fechas?.FechaPubRespuestas),
      visita_terreno: fecha(L.Fechas?.FechaVisitaTerreno),
      cierre: fecha(L.Fechas?.FechaCierre),
      apertura_tecnica: fecha(L.Fechas?.FechaActoAperturaTecnica),
      adjudicacion_estimada: fecha(L.Fechas?.FechaEstimadaAdjudicacion ?? L.Fechas?.FechaAdjudicacion),
    },
  }
}

function adjudicada(L) {
  const base = ficha(L)
  const items = L.Items?.Listado ?? []
  const monto = items.reduce((s, i) => s + (numero(i.Adjudicacion?.Cantidad) ?? 0) * (numero(i.Adjudicacion?.MontoUnitario) ?? 0), 0)
  return {
    codigo: base.codigo, nombre: base.nombre, tipo: base.tipo, region: base.region, organismo: base.organismo,
    moneda: base.moneda, categoria: base.categoria,
    monto_estimado: base.monto_estimado,
    monto_adjudicado: monto || null,
    oferentes: numero(L.Adjudicacion?.NumeroOferentes),
    fecha_adjudicacion: fecha(L.Adjudicacion?.Fecha),
  }
}

const ddmmaaaa = (d) => `${String(d.getDate()).padStart(2, '0')}${String(d.getMonth() + 1).padStart(2, '0')}${d.getFullYear()}`

async function main() {
  console.log('Licitaciones activas…')
  const activas = (await pedir({ estado: 'activas' })).Listado ?? []
  const ahora = Date.now()
  const candidatas = activas
    .filter((x) => pareceObra(x.Nombre) && x.FechaCierre && new Date(x.FechaCierre).getTime() > ahora + 86_400_000)
    .sort((a, b) => a.FechaCierre.localeCompare(b.FechaCierre))
  console.log(`  ${activas.length} activas, ${candidatas.length} parecen obras`)

  // repartidas a lo largo del calendario, no solo las que cierran mañana
  const paso = Math.max(1, Math.floor(candidatas.length / MAX_ABIERTAS))
  const abiertas = []
  for (const c of candidatas.filter((_, i) => i % paso === 0).slice(0, MAX_ABIERTAS)) {
    try {
      const L = (await pedir({ codigo: c.CodigoExterno })).Listado?.[0]
      if (L) abiertas.push(ficha(L))
      process.stdout.write('.')
    } catch (e) { console.warn(`\n  ${c.CodigoExterno}: ${e.message}`) }
  }
  console.log(`\n  ${abiertas.length} fichas abiertas`)

  console.log(`Historia de ${DIAS_HISTORIA} días (adjudicadas y desiertas)…`)
  const historia = { adjudicadas: 0, desiertas: 0, desde: null, hasta: null }
  const porDetallar = []
  for (let d = 1; d <= DIAS_HISTORIA; d++) {
    const dia = new Date(ahora - d * 86_400_000)
    if (dia.getDay() === 0 || dia.getDay() === 6) continue
    for (const estado of ['adjudicada', 'desierta']) {
      try {
        const obras = ((await pedir({ fecha: ddmmaaaa(dia), estado })).Listado ?? []).filter((x) => pareceObra(x.Nombre))
        if (estado === 'adjudicada') { historia.adjudicadas += obras.length; porDetallar.push(...obras) } else historia.desiertas += obras.length
      } catch (e) { console.warn(`  ${ddmmaaaa(dia)} ${estado}: ${e.message}`) }
    }
    const iso = dia.toISOString().slice(0, 10)
    historia.hasta ??= iso
    historia.desde = iso
    process.stdout.write('.')
  }
  console.log(`\n  ${historia.adjudicadas} obras adjudicadas, ${historia.desiertas} desiertas`)

  const adjudicadas = []
  for (const c of porDetallar.slice(0, MAX_ADJUDICADAS)) {
    try {
      const L = (await pedir({ codigo: c.CodigoExterno })).Listado?.[0]
      if (L) adjudicadas.push(adjudicada(L))
      process.stdout.write('.')
    } catch (e) { console.warn(`\n  ${c.CodigoExterno}: ${e.message}`) }
  }
  console.log(`\n  ${adjudicadas.length} fichas adjudicadas`)

  const salida = {
    fuente: 'API de Mercado Público (ChileCompra)',
    generado_en: new Date().toISOString(),
    activas_total: activas.length,
    obras_abiertas_total: candidatas.length,
    abiertas,
    historia,
    adjudicadas,
  }
  const destino = path.resolve(import.meta.dirname, '..', 'src', 'datos', 'mercado.json')
  await writeFile(destino, JSON.stringify(salida, null, 1))
  console.log(`Listo: ${destino}`)
}

main().catch((e) => { console.error(e); process.exit(1) })
