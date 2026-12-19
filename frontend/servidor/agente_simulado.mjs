/**
 * Agente SIMULADO: solo para desarrollar y probar la interfaz sin clave ni grabaciones.
 * Escribe en SQLite las mismas tablas que el harness (docs/contrato-puente.md §3), paso a paso.
 * No llama a ningún modelo. Se habilita con AGENTE_SIMULADO=1 y en la interfaz se rotula así.
 *
 * Uso: node agente_simulado.mjs <db> <resultado.json> <caso> <modulo>
 */
import fs from 'node:fs'
import path from 'node:path'
import { DatabaseSync } from 'node:sqlite'

const [db_ruta, resultado_ruta, caso, modulo] = process.argv.slice(2)
const RAPIDO = process.env.SIMULADO_RAPIDO === '1'
const esperar = (ms) => new Promise((r) => setTimeout(r, RAPIDO ? 5 : ms))

fs.mkdirSync(path.dirname(db_ruta), { recursive: true })
fs.rmSync(db_ruta, { force: true })
const db = new DatabaseSync(db_ruta)
db.exec(`
CREATE TABLE pasos (id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT, caso_id TEXT, fase TEXT, modulo TEXT,
  iteracion INTEGER, ts_inicio REAL, latencia_ms REAL, modelo_respondio TEXT, stop_reason TEXT,
  input_tokens INTEGER, output_tokens INTEGER, cache_read_input_tokens INTEGER, costo_usd REAL,
  herramienta TEXT, is_error INTEGER, error_msg TEXT);
CREATE TABLE candidatos (candidato_id TEXT, caso_id TEXT, modulo TEXT, tipo TEXT, datos_json TEXT,
  estado TEXT DEFAULT 'abierto', motivo TEXT);
CREATE TABLE hallazgos (hallazgo_id TEXT, caso_id TEXT, modulo TEXT, tipo TEXT, severidad TEXT, doc_id TEXT,
  pagina INTEGER, pagina_indicada INTEGER, cita_textual TEXT, explicacion TEXT, calculo_ids TEXT,
  candidato_id TEXT, estado TEXT DEFAULT 'pendiente', citas_adicionales TEXT DEFAULT '[]');
`)

const ahora = () => Date.now() / 1000
const api = (it, entrada, salida, cache) =>
  db.prepare(`INSERT INTO pasos (tipo, caso_id, fase, modulo, iteracion, ts_inicio, latencia_ms, modelo_respondio,
    stop_reason, input_tokens, output_tokens, cache_read_input_tokens, costo_usd)
    VALUES ('api', ?, 'F3', ?, ?, ?, ?, 'claude-opus-5-5', 'tool_use', ?, ?, ?, ?)`)
    .run(caso, modulo, it, ahora(), 2400 + it * 150, entrada, salida, cache, (entrada * 4 + salida * 20 + cache * 0.2) / 1e6)
const herramienta = (it, nombre, error = null) =>
  db.prepare(`INSERT INTO pasos (tipo, caso_id, fase, modulo, iteracion, ts_inicio, herramienta, is_error, error_msg)
    VALUES ('herramienta', ?, 'F3', ?, ?, ?, ?, ?, ?)`).run(caso, modulo, it, ahora(), nombre, error ? 1 : 0, error)

db.prepare(`INSERT INTO candidatos (candidato_id, caso_id, modulo, tipo, datos_json) VALUES
  ('K-001', ?, 'C', 'cantidad_distinta', '{}'), ('K-002', ?, 'C', 'partida_faltante', '{}')`).run(caso, caso)

const guion = [
  [1, 'licitacion_ver'], [1, 'docs_buscar'], [1, 'itemizado_ver'],
  [2, 'docs_leer_pagina'],
  [3, 'hallazgo_registrar', 'La cita no aparece en la página indicada (ET-01 p. 5). Revisa la página.'],
  [4, 'docs_leer_pagina'], [4, 'hallazgo_registrar'],
  [5, 'docs_leer_pagina'], [5, 'hallazgo_registrar'],
  [6, 'docs_leer_pagina'], [6, 'dato_validar'],
]
const hallazgos = {
  4: ['H-001', 'inconsistencia_itemizado_eett', 'alta', 'ET-01', 6,
    'El volumen total de hormigón G25 para la partida 4.2.1 es de 150 m3',
    'El itemizado indica 120 m3 para la partida 4.2.1 y las EETT 150 m3. La diferencia de 30 m3 afecta el precio ofertado.', 'K-001'],
  5: ['H-002', 'inconsistencia_itemizado_eett', 'media', 'ET-01', 7,
    'Se colocará malla electrosoldada ACMA C-139 en 120 m² de',
    'La partida 5.3 Malla ACMA está especificada en las EETT pero no aparece en el itemizado.', 'K-002'],
}

let it_previa = 0
for (const [it, nombre, error] of guion) {
  if (it !== it_previa) {
    await esperar(1100)
    api(it, 3200, 380 + it * 40, it > 1 ? 18000 : 0)
    it_previa = it
  }
  await esperar(500)
  herramienta(it, nombre, error ?? null)
  if (nombre === 'hallazgo_registrar' && !error) {
    const h = hallazgos[it]
    db.prepare(`INSERT INTO hallazgos (hallazgo_id, caso_id, modulo, tipo, severidad, doc_id, pagina, pagina_indicada,
      cita_textual, explicacion, calculo_ids, candidato_id) VALUES (?, ?, 'C', ?, ?, ?, ?, ?, ?, ?, '[]', ?)`)
      .run(h[0], caso, h[1], h[2], h[3], h[4], h[4], h[5], h[6], h[7])
    db.prepare("UPDATE candidatos SET estado='hallazgo' WHERE candidato_id=?").run(h[7])
  }
}
await esperar(900)
api(7, 3400, 210, 21000)

const totales = db.prepare(`SELECT SUM(input_tokens) e, SUM(output_tokens) s, SUM(cache_read_input_tokens) l,
  SUM(costo_usd) c, SUM(latencia_ms) lat FROM pasos WHERE tipo='api'`).get()
db.close()

fs.mkdirSync(path.dirname(resultado_ruta), { recursive: true })
fs.writeFileSync(resultado_ruta, JSON.stringify({
  caso, modulo, cliente: 'simulado', estado_ciclo: 'completa', motivo: null, iteraciones: 7,
  costo_usd: totales.c, tasa_acierto_cache: totales.l / (totales.l + totales.e),
  latencia_s: totales.lat / 1000, tokens: { input_tokens: totales.e, output_tokens: totales.s, cache_creation_input_tokens: 0, cache_read_input_tokens: totales.l },
}, null, 1))
