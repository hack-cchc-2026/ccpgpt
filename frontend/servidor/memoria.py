"""Memoria del agente: lo que el panel produce y que antes se perdía (docs/mer-memoria-agente.drawio).

Base propia del panel en estado/memoria.sqlite (git la ignora). No toca estado/conector.sqlite, que es del
conector: solo lo lee para saber qué hallazgos registró cada revisión. Se une a él por el código de Mercado
Público (= caso_id del conector) y por hallazgo_id.

Se usa como módulo desde puente_motor.py y como programa desde el servidor del panel:

    echo '{"op": "licitacion", "codigo_mp": "1048-93-LR26"}' | python memoria.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import statistics
import sys
import unicodedata
from contextlib import closing
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CONECTOR = Path(os.environ.get("CCPGPT_DB") or RAIZ / "estado" / "conector.sqlite")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS consulta (
  consulta_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  pedido           TEXT NOT NULL,
  aclaraciones_json TEXT NOT NULL DEFAULT '[]',
  condicion        TEXT,
  intencion        TEXT,
  interpretado_por TEXT,
  ia_cliente       TEXT,
  codigo_mp        TEXT,
  codigo_bip       TEXT,
  creada_en        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS respuesta (
  respuesta_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  consulta_id     INTEGER REFERENCES consulta(consulta_id),
  ia_cliente      TEXT NOT NULL,
  pregunta        TEXT NOT NULL,
  codigo_mp       TEXT,
  texto           TEXT NOT NULL,
  contexto_sha256 TEXT NOT NULL,
  creada_en       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS respuesta_clave ON respuesta(ia_cliente, contexto_sha256);
CREATE TABLE IF NOT EXISTS revision (
  revision_id TEXT PRIMARY KEY,
  codigo_mp   TEXT NOT NULL,
  consulta_id INTEGER REFERENCES consulta(consulta_id),
  ia_cliente  TEXT NOT NULL,
  pedido      TEXT,
  con_bases   INTEGER NOT NULL DEFAULT 0,
  estado      TEXT NOT NULL CHECK (estado IN ('corriendo', 'listo', 'error')),
  resumen     TEXT,
  error       TEXT,
  iniciada_en TEXT NOT NULL,
  segundos    INTEGER,
  -- hallazgos que el caso ya tenía al partir: no son de esta revisión
  hallazgos_previos_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS revision_codigo ON revision(codigo_mp, iniciada_en);
CREATE TABLE IF NOT EXISTS paso_revision (
  revision_id TEXT NOT NULL REFERENCES revision(revision_id) ON DELETE CASCADE,
  orden       INTEGER NOT NULL,
  herramienta TEXT NOT NULL,
  detalle     TEXT,
  PRIMARY KEY (revision_id, orden)
);
-- Qué revisión registró cada hallazgo del conector (la tabla hallazgos es del conector y no se altera).
CREATE TABLE IF NOT EXISTS revision_hallazgo (
  codigo_mp   TEXT NOT NULL,
  hallazgo_id TEXT NOT NULL,
  revision_id TEXT NOT NULL REFERENCES revision(revision_id) ON DELETE CASCADE,
  PRIMARY KEY (codigo_mp, hallazgo_id)
);
CREATE TABLE IF NOT EXISTS empresa (
  empresa_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  nombre          TEXT NOT NULL,
  experiencia_json TEXT,
  registros_json  TEXT,
  capital_clp     INTEGER,
  actualizada_en  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analisis_riesgo (
  analisis_id          INTEGER PRIMARY KEY AUTOINCREMENT,
  codigo_mp            TEXT NOT NULL,
  empresa_id           INTEGER REFERENCES empresa(empresa_id),
  supuestos_sha256     TEXT NOT NULL,
  supuestos_json       TEXT NOT NULL,
  semaforo             TEXT,
  prob_desierta        REAL,
  margen_esperado_pct  REAL,
  margen_p10_pct       REAL,
  margen_p90_pct       REAL,
  prob_perdida_pct     REAL,
  precio_recomendado_clp INTEGER,
  resultado_json       TEXT NOT NULL,
  creado_en            TEXT NOT NULL,
  UNIQUE (codigo_mp, supuestos_sha256)
);
CREATE TABLE IF NOT EXISTS decision (
  codigo_mp    TEXT NOT NULL,
  hallazgo_id  TEXT NOT NULL,
  tipo         TEXT NOT NULL CHECK (tipo IN ('aprobado', 'editado', 'descartado')),
  texto_editado TEXT,
  motivo       TEXT,
  rol          TEXT,
  decidida_en  TEXT NOT NULL,
  PRIMARY KEY (codigo_mp, hallazgo_id)
);
CREATE TABLE IF NOT EXISTS pregunta_foro (
  codigo_mp     TEXT NOT NULL,
  hallazgo_id   TEXT NOT NULL,
  texto         TEXT NOT NULL,
  redactada_por TEXT NOT NULL,
  creada_en     TEXT NOT NULL,
  PRIMARY KEY (codigo_mp, hallazgo_id)
);
-- Decisión de la empresa sobre cada licitación de su cartera (panel de control).
CREATE TABLE IF NOT EXISTS seguimiento (
  codigo_mp    TEXT PRIMARY KEY,
  decision     TEXT NOT NULL CHECK (decision IN ('en_estudio', 'postular', 'no_postular', 'postulada')),
  motivo       TEXT,
  decidida_en  TEXT NOT NULL
);
-- Proyectos que sigue la empresa (vista Seguimiento, Expediente y Panel de control). «datos» es el
-- ProyectoSeguido del panel en JSON: etapa, resultado, notas, checklist, cobertura y fechas.
CREATE TABLE IF NOT EXISTS proyecto_seguido (
  codigo         TEXT PRIMARY KEY,
  datos          TEXT NOT NULL,
  actualizado_en TEXT NOT NULL
);
-- Conversaciones del chat (copiloto): se pueden retomar después de reiniciar el panel.
CREATE TABLE IF NOT EXISTS chat_sesion (
  sesion_id         TEXT PRIMARY KEY,
  ia_cliente        TEXT NOT NULL,
  claude_session_id TEXT,
  titulo            TEXT,
  creada_en         TEXT NOT NULL,
  actualizada_en    TEXT NOT NULL,
  archivada_en      TEXT  -- archivada: sale de la lista, pero el agente la sigue recordando
);
CREATE TABLE IF NOT EXISTS chat_mensaje (
  sesion_id         TEXT NOT NULL REFERENCES chat_sesion(sesion_id) ON DELETE CASCADE,
  orden             INTEGER NOT NULL,
  rol               TEXT NOT NULL CHECK (rol IN ('usuario', 'asistente')),
  texto             TEXT NOT NULL,
  herramientas_json TEXT NOT NULL DEFAULT '[]',
  estado            TEXT,
  error             TEXT,
  duracion_ms       INTEGER,
  creado_en         TEXT NOT NULL,
  PRIMARY KEY (sesion_id, orden)
);
-- Licitaciones de las que se habló en cada conversación (para recordarlas en la próxima).
CREATE TABLE IF NOT EXISTS chat_licitacion (
  sesion_id TEXT NOT NULL REFERENCES chat_sesion(sesion_id) ON DELETE CASCADE,
  codigo_mp TEXT NOT NULL,
  PRIMARY KEY (sesion_id, codigo_mp)
);
-- Historia del proyecto: el resultado vale para un corte del BIP; con un corte nuevo se vuelve a consultar.
CREATE TABLE IF NOT EXISTS proyecto_bip (
  consulta_norm TEXT NOT NULL,
  corte         TEXT NOT NULL,
  codigo_bip    TEXT,
  nombre        TEXT,
  region        TEXT,
  etapa_actual  TEXT,
  fuente_url    TEXT,
  avisos_json   TEXT NOT NULL DEFAULT '[]',
  historia_json TEXT NOT NULL,
  consultado_en TEXT NOT NULL,
  PRIMARY KEY (consulta_norm, corte)
);
-- Análisis de un organismo comprador (cliente_analizar). Se guarda una vez por organismo y se muestra en
-- todos los proyectos que lo tienen detrás (cliente_de), también en los que se agreguen después.
CREATE TABLE IF NOT EXISTS analisis_cliente (
  clave          TEXT PRIMARY KEY,               -- ids de comprador ordenados, separados por coma
  nombre         TEXT NOT NULL,
  nombres_json   TEXT NOT NULL DEFAULT '[]',     -- formas del nombre, sin tildes ni artículos
  prefijos_json  TEXT NOT NULL DEFAULT '[]',     -- unidades de compra: lo que va antes del primer guion
  datos_json     TEXT NOT NULL,                  -- identidad, universo, avance, métricas y señales
  patrones_json  TEXT,                           -- lo que redactó la IA y aceptó el verificador
  creado_en      TEXT NOT NULL,
  actualizado_en TEXT NOT NULL
);
-- La extracción cruda de Python, licitación por licitación: fila del buscador e historial.
CREATE TABLE IF NOT EXISTS analisis_cliente_licitacion (
  clave  TEXT NOT NULL REFERENCES analisis_cliente(clave) ON DELETE CASCADE,
  codigo TEXT NOT NULL,
  propia INTEGER NOT NULL,                       -- 0: la licitó otro organismo (vínculo por el BIP)
  sha256 TEXT NOT NULL,
  datos_json TEXT NOT NULL,
  PRIMARY KEY (clave, codigo)
);
CREATE INDEX IF NOT EXISTS analisis_cliente_codigo ON analisis_cliente_licitacion(codigo);
-- Vínculo explícito: el análisis se pidió desde ese proyecto.
CREATE TABLE IF NOT EXISTS analisis_cliente_vinculo (
  codigo TEXT PRIMARY KEY,
  clave  TEXT NOT NULL REFERENCES analisis_cliente(clave) ON DELETE CASCADE
);
"""


def ruta_base() -> Path:
    return Path(os.environ.get("CCPGPT_MEMORIA") or RAIZ / "estado" / "memoria.sqlite")


def conectar() -> sqlite3.Connection:
    ruta = ruta_base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(ruta, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA journal_mode = WAL")
    c.executescript(ESQUEMA)
    # bases creadas antes de poder archivar charlas
    if "archivada_en" not in {r[1] for r in c.execute("PRAGMA table_info(chat_sesion)")}:
        c.execute("ALTER TABLE chat_sesion ADD COLUMN archivada_en TEXT")
    # la decisión de la cartera vivía en «seguimiento»: pasa a proyecto_seguido (una vez)
    viejas = c.execute("SELECT * FROM seguimiento").fetchall()
    if viejas:
        with c:
            for r in viejas:
                if not c.execute("SELECT 1 FROM proyecto_seguido WHERE codigo = ?", (r["codigo_mp"],)).fetchone():
                    datos = {"codigo": r["codigo_mp"], "nombre": r["codigo_mp"], "organismo": "—", "monto": None,
                             "fechas": {}, "origen": "caso", "notas": "", "checklist": {}, "cobertura": {},
                             "agregadoEn": r["decidida_en"], "actualizadoEn": r["decidida_en"],
                             "motivo": r["motivo"], **ETAPA_DE_DECISION[r["decision"]]}
                    c.execute("INSERT INTO proyecto_seguido VALUES (?,?,?)",
                              (r["codigo_mp"], json.dumps(datos, ensure_ascii=False), r["decidida_en"]))
            c.execute("DELETE FROM seguimiento")
    return c


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def sha(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


def _codigo(c: str | None) -> str | None:
    c = (c or "").strip().upper()
    return c or None


# ------------------------------------------------------------------ consultas y respuestas
def guardar_consulta(pedido: str, aclaraciones: list[str], plan: dict, ia_cliente: str | None) -> int:
    ruta = (plan.get("plan") or {}).get("ruta") or {}
    with closing(conectar()) as c, c:
        cur = c.execute(
            "INSERT INTO consulta (pedido, aclaraciones_json, condicion, intencion, interpretado_por, ia_cliente,"
            " codigo_mp, codigo_bip, creada_en) VALUES (?,?,?,?,?,?,?,?,?)",
            (pedido, json.dumps(aclaraciones, ensure_ascii=False), ruta.get("condicion"), plan.get("intencion"),
             plan.get("interpretado_por"), ia_cliente, _codigo(ruta.get("codigo_mp")), ruta.get("codigo_bip"), ahora()))
        return int(cur.lastrowid)


def respuesta_guardada(ia_cliente: str, pregunta: str, contexto: str) -> dict | None:
    with closing(conectar()) as c:
        r = c.execute("SELECT texto, creada_en FROM respuesta WHERE ia_cliente = ? AND contexto_sha256 = ?"
                      " ORDER BY respuesta_id DESC LIMIT 1", (ia_cliente, sha(pregunta + "\n" + contexto))).fetchone()
    return dict(r) if r else None


def guardar_respuesta(ia_cliente: str, pregunta: str, contexto: str, texto: str,
                      consulta_id: int | None = None, codigo_mp: str | None = None) -> None:
    with closing(conectar()) as c, c:
        if consulta_id and not c.execute("SELECT 1 FROM consulta WHERE consulta_id = ?", (consulta_id,)).fetchone():
            consulta_id = None
        c.execute("INSERT INTO respuesta (consulta_id, ia_cliente, pregunta, codigo_mp, texto, contexto_sha256, creada_en)"
                  " VALUES (?,?,?,?,?,?,?)",
                  (consulta_id, ia_cliente, pregunta, _codigo(codigo_mp), texto, sha(pregunta + "\n" + contexto), ahora()))


# ------------------------------------------------------------------ revisiones de bases
def iniciar_revision(revision_id: str, codigo_mp: str, ia_cliente: str, pedido: str, con_bases: bool,
                     consulta_id: int | None = None) -> None:
    with closing(conectar()) as c, c:
        if consulta_id and not c.execute("SELECT 1 FROM consulta WHERE consulta_id = ?", (consulta_id,)).fetchone():
            consulta_id = None
        previos = _hallazgos_del_conector(_codigo(codigo_mp) or "")
        c.execute("INSERT OR REPLACE INTO revision (revision_id, codigo_mp, consulta_id, ia_cliente, pedido, con_bases,"
                  " estado, iniciada_en, hallazgos_previos_json) VALUES (?,?,?,?,?,?, 'corriendo', ?, ?)",
                  (revision_id, _codigo(codigo_mp), consulta_id, ia_cliente, pedido, int(con_bases), ahora(), json.dumps(previos)))


def _hallazgos_del_conector(codigo_mp: str) -> list[str]:
    if not CONECTOR.exists():
        return []
    with closing(sqlite3.connect(f"file:{CONECTOR}?mode=ro", uri=True, timeout=10)) as c:
        return [r[0] for r in c.execute("SELECT hallazgo_id FROM hallazgos WHERE caso_id = ?", (codigo_mp,))]


def terminar_revision(revision_id: str, estado: str, resumen: str | None, error: str | None, segundos: int,
                      pasos: list[dict]) -> dict:
    """Cierra la revisión, guarda sus pasos y le atribuye los hallazgos nuevos del conector."""
    with closing(conectar()) as c, c:
        fila = c.execute("SELECT codigo_mp, hallazgos_previos_json FROM revision WHERE revision_id = ?", (revision_id,)).fetchone()
        if not fila:
            raise ValueError(f"No existe la revisión {revision_id}.")
        codigo = fila["codigo_mp"]
        c.execute("UPDATE revision SET estado = ?, resumen = ?, error = ?, segundos = ? WHERE revision_id = ?",
                  (estado, resumen, error, segundos, revision_id))
        c.execute("DELETE FROM paso_revision WHERE revision_id = ?", (revision_id,))
        c.executemany("INSERT INTO paso_revision (revision_id, orden, herramienta, detalle) VALUES (?,?,?,?)",
                      [(revision_id, i, str(p.get("herramienta") or ""), None if p.get("detalle") is None else str(p["detalle"])[:200])
                       for i, p in enumerate(pasos or [])])
        # Son de esta revisión los hallazgos que aparecieron mientras corría (y que ninguna otra se atribuyó).
        previos = set(json.loads(fila["hallazgos_previos_json"] or "[]"))
        nuevos = 0
        for h in [x for x in _hallazgos_del_conector(codigo) if x not in previos]:
            nuevos += c.execute("INSERT OR IGNORE INTO revision_hallazgo (codigo_mp, hallazgo_id, revision_id) VALUES (?,?,?)",
                                (codigo, h, revision_id)).rowcount
    return {"revision_id": revision_id, "hallazgos_nuevos": nuevos}


def _vista_revision(c: sqlite3.Connection, r: sqlite3.Row) -> dict:
    pasos = [dict(p) for p in c.execute("SELECT herramienta, detalle FROM paso_revision WHERE revision_id = ? ORDER BY orden",
                                        (r["revision_id"],))]
    hallazgos = [x[0] for x in c.execute("SELECT hallazgo_id FROM revision_hallazgo WHERE revision_id = ? ORDER BY hallazgo_id",
                                         (r["revision_id"],))]
    vista = {**dict(r), "con_bases": bool(r["con_bases"]), "pasos": pasos, "hallazgos": hallazgos}
    vista.pop("hallazgos_previos_json", None)
    return vista


def ver_revision(revision_id: str) -> dict | None:
    with closing(conectar()) as c:
        r = c.execute("SELECT * FROM revision WHERE revision_id = ?", (revision_id,)).fetchone()
        return _vista_revision(c, r) if r else None


def cerrar_huerfanas() -> int:
    """Al arrancar el panel, una revisión que quedó «corriendo» ya no tiene proceso: se marca como error."""
    with closing(conectar()) as c, c:
        return c.execute("UPDATE revision SET estado = 'error', error = 'El panel se reinició mientras corría.'"
                         " WHERE estado = 'corriendo'").rowcount


# ------------------------------------------------------------------ riesgo, decisiones y foro
def guardar_riesgo(codigo_mp: str, supuestos: dict, resultado: dict) -> None:
    sup = json.dumps(supuestos, ensure_ascii=False, sort_keys=True)
    mc = resultado.get("monte_carlo_oferta") or {}
    rec = (resultado.get("recomendaciones_precio") or {}).get("optimo_valor_esperado") or {}
    with closing(conectar()) as c, c:
        c.execute(
            "INSERT OR REPLACE INTO analisis_riesgo (codigo_mp, supuestos_sha256, supuestos_json, semaforo, prob_desierta,"
            " margen_esperado_pct, margen_p10_pct, margen_p90_pct, prob_perdida_pct, precio_recomendado_clp, resultado_json, creado_en)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (_codigo(codigo_mp), sha(sup), sup, resultado.get("semaforo_integrado"),
             (resultado.get("desierta_m7") or {}).get("probabilidad"), mc.get("margen_esperado_pct"),
             mc.get("margen_p10_pct"), mc.get("margen_p90_pct"), mc.get("prob_perdida_pct"),
             rec.get("oferta_clp"), json.dumps(resultado, ensure_ascii=False, default=str), ahora()))


def decisiones(codigo_mp: str) -> dict:
    with closing(conectar()) as c:
        return {r["hallazgo_id"]: {"tipo": r["tipo"], "texto_editado": r["texto_editado"], "motivo": r["motivo"],
                                   "rol": r["rol"], "fecha": r["decidida_en"]}
                for r in c.execute("SELECT * FROM decision WHERE codigo_mp = ?", (_codigo(codigo_mp),))}


def decidir(codigo_mp: str, hallazgo_id: str, d: dict | None) -> None:
    with closing(conectar()) as c, c:
        if d is None:
            c.execute("DELETE FROM decision WHERE codigo_mp = ? AND hallazgo_id = ?", (_codigo(codigo_mp), hallazgo_id))
            return
        if d.get("tipo") not in ("aprobado", "editado", "descartado"):
            raise ValueError("La decisión debe ser aprobado, editado o descartado.")
        c.execute("INSERT OR REPLACE INTO decision VALUES (?,?,?,?,?,?,?)",
                  (_codigo(codigo_mp), hallazgo_id, d["tipo"], d.get("texto_editado"), d.get("motivo"), d.get("rol"),
                   d.get("fecha") or ahora()))


def preguntas_foro(codigo_mp: str) -> dict:
    with closing(conectar()) as c:
        return {r["hallazgo_id"]: r["texto"] for r in
                c.execute("SELECT hallazgo_id, texto FROM pregunta_foro WHERE codigo_mp = ?", (_codigo(codigo_mp),))}


def guardar_preguntas_foro(codigo_mp: str, preguntas: dict[str, str], redactada_por: str) -> None:
    with closing(conectar()) as c, c:
        c.executemany("INSERT OR REPLACE INTO pregunta_foro VALUES (?,?,?,?,?)",
                      [(_codigo(codigo_mp), h, t, redactada_por, ahora()) for h, t in preguntas.items()])


# ------------------------------------------------------------------ seguimiento (cartera de la empresa)
# Un solo seguimiento: los proyectos que sigue la empresa (proyecto_seguido). La «decisión» del Panel de
# control y del copiloto es una forma de leer su etapa:
#   radar, estudio, foro → en_estudio · oferta → postular · cerrada+postulada → postulada · cerrada+descartada → no_postular
DECISIONES_SEGUIMIENTO = ("en_estudio", "postular", "no_postular", "postulada")
ETAPA_DE_DECISION = {"en_estudio": {"etapa": "estudio"}, "postular": {"etapa": "oferta"},
                     "postulada": {"etapa": "cerrada", "resultado": "postulada"},
                     "no_postular": {"etapa": "cerrada", "resultado": "descartada"}}
MAX_DATOS_PROYECTO = 200_000
CODIGO_PROYECTO = re.compile(r"[\w.-]{1,40}")


def decision_de(p: dict) -> str:
    if p.get("etapa") == "oferta":
        return "postular"
    if p.get("etapa") == "cerrada":
        return "no_postular" if p.get("resultado") == "descartada" else "postulada"
    return "en_estudio"


def proyectos_seguidos() -> list[dict]:
    """Cada proyecto trae en «cliente» el análisis de su mandante, si ya se hizo (se calcula, no se guarda en él)."""
    with closing(conectar()) as c:
        lista = [json.loads(r["datos"]) for r in
                 c.execute("SELECT datos FROM proyecto_seguido ORDER BY actualizado_en DESC")]
        clientes = _clientes(c)
        for p in lista:
            p.pop("cliente", None)
            vinculo = None if p.get("ficticia") else _vinculo(c, clientes, p.get("codigo"), p.get("organismo"))
            if vinculo:
                p["cliente"] = _resumen_cliente(vinculo)
    return lista


def proyecto_guardar(datos: dict) -> dict:
    """Guarda (o reemplaza) un proyecto seguido tal como lo arma el panel."""
    if not isinstance(datos, dict):
        raise ValueError("El proyecto debe ser un objeto.")
    codigo = str(datos.get("codigo") or "").strip()
    if not CODIGO_PROYECTO.fullmatch(codigo):
        raise ValueError(f"«{codigo}» no es un código de proyecto válido.")
    datos = {k: v for k, v in datos.items() if k != "cliente"}  # vive en analisis_cliente
    crudo = json.dumps(datos, ensure_ascii=False)
    if len(crudo) > MAX_DATOS_PROYECTO:
        raise ValueError("El proyecto es demasiado grande para guardarlo.")
    with closing(conectar()) as c, c:
        c.execute("INSERT OR REPLACE INTO proyecto_seguido VALUES (?,?,?)",
                  (codigo, crudo, datos.get("actualizadoEn") or ahora()))
    return datos


def proyecto_quitar(codigo: str) -> None:
    with closing(conectar()) as c, c:
        c.execute("DELETE FROM proyecto_seguido WHERE codigo = ?", (str(codigo or "").strip(),))


def seguimientos() -> dict[str, dict]:
    """Decisión de cada proyecto seguido (sin los ejemplos ficticios), para el Panel de control."""
    return {p["codigo"]: {"decision": decision_de(p), "motivo": p.get("motivo"),
                          "fecha": p.get("actualizadoEn"), "etapa": p.get("etapa"), "proyecto": p}
            for p in proyectos_seguidos() if not p.get("ficticia")}


def seguir(codigo_mp: str, decision: str | None, motivo: str | None = None, base: dict | None = None) -> None:
    """Pone la licitación en el seguimiento con la etapa de esa decisión (None deja de seguirla).
    «base» completa nombre, mandante, fechas y monto si el proyecto no existía."""
    codigo = _codigo(codigo_mp)
    if not codigo or not CODIGO_MP.fullmatch(codigo):
        raise ValueError(f"«{codigo_mp}» no es un código de licitación (ej. 6-36-LP26).")
    if decision is None:
        proyecto_quitar(codigo)
        return
    if decision not in DECISIONES_SEGUIMIENTO:
        raise ValueError("La decisión debe ser en_estudio, postular, no_postular o postulada.")
    actual = next((p for p in proyectos_seguidos() if p.get("codigo") == codigo), None)
    momento = datetime.now().isoformat(timespec="milliseconds")
    p = actual or {"codigo": codigo, "casoId": codigo, "nombre": codigo, "organismo": "—", "monto": None,
                   "moneda": "CLP", "fechas": {}, "origen": "copiloto", "notas": "", "checklist": {},
                   "checklistExtra": [], "cobertura": {}, "agregadoEn": momento}
    for k, v in (base or {}).items():
        if v not in (None, "", {}) and (not actual or p.get(k) in (None, "", "—", codigo, {})):
            p[k] = v
    etapa = ETAPA_DE_DECISION[decision]
    # «en estudio» no retrocede un proyecto que ya estaba en radar o en foro
    if not (decision == "en_estudio" and p.get("etapa") in ("radar", "estudio", "foro")):
        p.update(etapa)
        if "resultado" not in etapa:
            p.pop("resultado", None)
    p.setdefault("etapa", "estudio")
    if motivo is not None:
        p["motivo"] = (motivo or "").strip()[:500] or None
    p["actualizadoEn"] = momento
    proyecto_guardar(p)


# ------------------------------------------------------------------ análisis de clientes (organismos compradores)
_SIN_PESO = {"i", "ilustre", "de", "del", "la", "las", "el", "los", "y"}
MAX_FILAS_CLIENTE = 100
MAX_CRUDAS_CLIENTE = 10
ORDENES_CLIENTE = {"publicacion": "fecha_publicacion", "monto": "monto_estimado_clp",
                   "adjudicado": "monto_adjudicado_clp", "atraso": "atraso_resolucion_dias", "oferentes": "n_oferentes"}


def nombre_organismo(s: str | None) -> str:
    """«I. Municipalidad de Castro» y «ILUSTRE MUNICIPALIDAD DE CASTRO» dan lo mismo."""
    return " ".join(t for t in re.sub(r"[^a-z0-9]+", " ", normalizar(s or "")).split() if t not in _SIN_PESO)


def clave_cliente(ids: list) -> str:
    return ",".join(sorted(str(x) for x in ids))


def cliente_guardar(identidad: dict, datos: dict, licitaciones: list[dict]) -> dict:
    """Guarda el análisis con su extracción cruda. «licitaciones»: [{universo: fila, historial: registro | None}].

    Solo reescribe las filas que cambiaron (el MOP tiene ~6.100). Sin métricas nuevas, conserva las que había."""
    clave, momento = clave_cliente(identidad["ids"]), ahora()
    nombres, prefijos, filas = {nombre_organismo(identidad["nombre"])}, set(), []
    for x in licitaciones:
        u = x["universo"]
        propia = not u.get("otro_comprador")
        if propia:
            nombres.add(nombre_organismo(u.get("organismo")))
            prefijos.add(u["codigo"].split("-")[0])
        crudo = json.dumps(x, ensure_ascii=False, default=str)
        filas.append((clave, u["codigo"], int(propia), sha(crudo), crudo))
    with closing(conectar()) as c, c:
        previo = c.execute("SELECT datos_json FROM analisis_cliente WHERE clave = ?", (clave,)).fetchone()
        if previo and not datos.get("metricas"):
            viejo = json.loads(previo[0])
            datos = {**datos, **{k: viejo.get(k) for k in ("metricas", "metricas_id", "senales", "metricas_en")}}
        elif datos.get("metricas"):
            datos = {**datos, "metricas_en": momento}
        c.execute("INSERT INTO analisis_cliente (clave, nombre, nombres_json, prefijos_json, datos_json, creado_en,"
                  " actualizado_en) VALUES (?,?,?,?,?,?,?) ON CONFLICT(clave) DO UPDATE SET nombre = excluded.nombre,"
                  " nombres_json = excluded.nombres_json, prefijos_json = excluded.prefijos_json,"
                  " datos_json = excluded.datos_json, actualizado_en = excluded.actualizado_en",
                  (clave, identidad["nombre"], json.dumps(sorted(nombres - {""}), ensure_ascii=False),
                   json.dumps(sorted(prefijos)), json.dumps({**datos, "identidad": identidad}, ensure_ascii=False,
                                                            default=str), momento, momento))
        antes = dict(c.execute("SELECT codigo, sha256 FROM analisis_cliente_licitacion WHERE clave = ?", (clave,)).fetchall())
        c.executemany("INSERT OR REPLACE INTO analisis_cliente_licitacion VALUES (?,?,?,?,?)",
                      [f for f in filas if antes.get(f[1]) != f[3]])
        c.executemany("DELETE FROM analisis_cliente_licitacion WHERE clave = ? AND codigo = ?",
                      [(clave, x) for x in antes.keys() - {f[1] for f in filas}])
    return {"clave": clave, "licitaciones": len(filas), **proyectos_de_cliente(clave)}


def cliente_guardar_patrones(ids: list, informe: dict) -> bool:
    with closing(conectar()) as c, c:
        return c.execute("UPDATE analisis_cliente SET patrones_json = ? WHERE clave = ?",
                         (json.dumps(informe, ensure_ascii=False, default=str), clave_cliente(ids))).rowcount > 0


def _clientes(c: sqlite3.Connection) -> list[dict]:
    return [{"clave": r["clave"], "nombre": r["nombre"], "nombres": set(json.loads(r["nombres_json"])),
             "prefijos": set(json.loads(r["prefijos_json"])), "datos": json.loads(r["datos_json"]),
             "patrones": json.loads(r["patrones_json"]) if r["patrones_json"] else None,
             "actualizado_en": r["actualizado_en"]}
            for r in c.execute("SELECT * FROM analisis_cliente ORDER BY actualizado_en DESC")]


def _vinculo(c: sqlite3.Connection, clientes: list[dict], codigo: str | None, organismo: str | None = None) -> dict | None:
    """El cliente analizado que está detrás de una licitación: porque la licitó, por el nombre del mandante, por la
    unidad de compra o, si la licitó otro organismo, porque es de un proyecto BIP suyo."""
    if not clientes:
        return None
    codigo, por_clave = _codigo(codigo) or "", {x["clave"]: x for x in clientes}
    pedido = c.execute("SELECT clave FROM analisis_cliente_vinculo WHERE codigo = ?", (codigo,)).fetchone()
    if pedido and pedido["clave"] in por_clave:
        return por_clave[pedido["clave"]]
    exactas = c.execute("SELECT clave, propia FROM analisis_cliente_licitacion WHERE codigo = ? ORDER BY propia DESC",
                        (codigo,)).fetchall()
    if exactas and exactas[0]["propia"]:
        return por_clave[exactas[0]["clave"]]
    nombre, prefijo = nombre_organismo(organismo), codigo.split("-")[0] if CODIGO_MP.fullmatch(codigo) else None
    return (next((x for x in clientes if nombre and nombre in x["nombres"]), None)
            or next((x for x in clientes if prefijo and prefijo in x["prefijos"]), None)
            or (por_clave[exactas[0]["clave"]] if exactas else None))


def _resumen_cliente(x: dict) -> dict:
    d = x["datos"]
    cob = (d.get("metricas") or {}).get("cobertura") or {}
    avance = d.get("avance") or {}
    return {"ids": x["clave"].split(","), "nombre": x["nombre"], "fecha": d.get("metricas_en") or x["actualizado_en"],
            "licitaciones": cob.get("universo") or avance.get("total"),
            "con_historial": cob.get("con_historial") or avance.get("listas"),
            "preliminar": bool(cob.get("preliminar", True)), "con_metricas": bool(d.get("metricas")),
            "senales": [{k: s.get(k) for k in ("tema", "nivel", "texto", "codigos")} for s in d.get("senales") or []],
            "patrones": [p.get("afirmacion") for p in (x["patrones"] or {}).get("patrones") or []],
            "sintesis": (x["patrones"] or {}).get("sintesis"), "patrones_fecha": (x["patrones"] or {}).get("fecha")}


def cliente_vincular(codigo: str, ids: list) -> None:
    with closing(conectar()) as c, c:
        c.execute("INSERT OR REPLACE INTO analisis_cliente_vinculo VALUES (?,?)", (_codigo(codigo), clave_cliente(ids)))


def cliente_completo(codigo: str | None, organismo: str | None = None) -> dict | None:
    """Todo lo guardado del organismo que está detrás de una licitación, con su extracción cruda."""
    with closing(conectar()) as c:
        x = _vinculo(c, _clientes(c), codigo, organismo or _organismo_seguido(c, codigo))
        if not x:
            return None
        crudo = [json.loads(r[0]) for r in
                 c.execute("SELECT datos_json FROM analisis_cliente_licitacion WHERE clave = ? ORDER BY codigo", (x["clave"],))]
    return {"nombre": x["nombre"], "datos": x["datos"], "patrones": x["patrones"], "resumen": _resumen_cliente(x),
            "licitaciones": crudo}


def _organismo_seguido(c: sqlite3.Connection, codigo: str | None) -> str | None:
    r = c.execute("SELECT datos FROM proyecto_seguido WHERE codigo = ?", (_codigo(codigo),)).fetchone()
    return json.loads(r["datos"]).get("organismo") if r else None


def cliente_de(codigo: str | None, organismo: str | None = None) -> dict | None:
    """Análisis guardado del organismo que está detrás de una licitación (None si no se ha analizado)."""
    with closing(conectar()) as c:
        x = _vinculo(c, _clientes(c), codigo, organismo or _organismo_seguido(c, codigo))
    return _resumen_cliente(x) if x else None


def clientes_guardados() -> list[dict]:
    with closing(conectar()) as c:
        return [{k: r[k] for k in ("ids", "nombre", "fecha", "licitaciones", "con_historial", "preliminar")}
                for r in map(_resumen_cliente, _clientes(c))]


def proyectos_de_cliente(clave: str) -> dict:
    """Proyectos en Seguimiento, y otras licitaciones ya consultadas (chat o revisión), de ese cliente."""
    with closing(conectar()) as c:
        clientes = _clientes(c)
        seguidos = [json.loads(r[0]) for r in c.execute("SELECT datos FROM proyecto_seguido")]
        otras = [r[0] for r in c.execute("SELECT codigo_mp FROM chat_licitacion UNION SELECT codigo_mp FROM revision")]

        def es(codigo, organismo=None):
            x = _vinculo(c, clientes, codigo, organismo)
            return bool(x) and x["clave"] == clave
        en = sorted(p["codigo"] for p in seguidos if not p.get("ficticia") and es(p.get("codigo"), p.get("organismo")))
        todos = {p.get("codigo") for p in seguidos}
        return {"en_seguimiento": en, "otras_consultadas": sorted(x for x in otras if x not in todos and es(x))}


def _buscar_cliente(clientes: list[dict], cliente: str) -> list[dict]:
    """Por id de comprador, por nombre exacto o por las palabras del nombre."""
    n = nombre_organismo(cliente)
    exactos = [x for x in clientes if cliente.strip() in x["clave"].split(",") or cliente.strip() == x["clave"]
               or (n and n in x["nombres"])]
    palabras = [p for p in n.split() if p not in ("muni", "municipalidad", "municipio")] or n.split()
    return exactos or [x for x in clientes if palabras and any(set(palabras) <= set(y.split()) for y in x["nombres"])]


def _plana(x: dict) -> dict:
    """Lo principal de una licitación en una fila; el registro completo se pide por código."""
    u, h = x["universo"], x.get("historial") or {}
    f, d = h.get("fechas") or {}, h.get("dias") or {}
    return {"codigo": u["codigo"], "nombre": u.get("nombre"), "estado": h.get("estado") or u.get("estado"),
            "tipo": h.get("tipo_licitacion"), "fecha_publicacion": (f.get("publicacion") or u.get("fecha_publicacion") or "")[:10] or None,
            "cierre": (f.get("cierre_real") or u.get("fecha_cierre") or "")[:10] or None,
            "adjudicacion_programada": (f.get("adjudicacion_programada") or "")[:10] or None,
            "resolucion_real": (f.get("resolucion_real") or "")[:10] or None,
            "atraso_resolucion_dias": d.get("atraso_resolucion"),
            "monto_estimado_clp": h.get("monto_estimado_clp") or u.get("monto_clp"),
            "monto_adjudicado_clp": h.get("monto_adjudicado_clp"), "n_oferentes": h.get("n_oferentes"),
            "con_historial": bool(h), **({"licitada_por": u.get("organismo")} if u.get("otro_comprador") else {})}


def cliente_consultar(cliente: str | None = None, codigo_mp: str | None = None, ruta: str | None = None,
                      codigos: list | None = None, estado: str | None = None, anio: int | str | None = None,
                      texto: str | None = None, orden: str | None = None, limite: int = 30, desde: int = 0) -> dict:
    """Lee, sin red, la extracción guardada de un organismo: métricas (ruta), filas filtradas o registros crudos."""
    if orden and orden not in ORDENES_CLIENTE:
        raise ValueError(f"«orden» debe ser uno de: {', '.join(ORDENES_CLIENTE)}.")
    with closing(conectar()) as c:
        clientes = _clientes(c)
        guardados = [{"nombre": x["nombre"], "ids": x["clave"].split(",")} for x in clientes]
        if not cliente and not codigo_mp:
            return {"estado": "lista", "clientes": [_resumen_cliente(x) for x in clientes]}
        if cliente:
            hallados = _buscar_cliente(clientes, str(cliente))
        else:
            v = _vinculo(c, clientes, codigo_mp, _organismo_seguido(c, codigo_mp))
            hallados = [v] if v else []
        if len(hallados) != 1:
            return {"estado": "ambiguo" if hallados else "sin_analisis",
                    "clientes": [{"nombre": x["nombre"], "ids": x["clave"].split(",")} for x in hallados] or guardados}
        x = hallados[0]
        base = {"estado": "ok", "cliente": {"nombre": x["nombre"], "ids": x["clave"].split(",")},
                "actualizado_en": x["actualizado_en"], "metricas_en": x["datos"].get("metricas_en")}
        if codigos:
            pedidos = list(dict.fromkeys(_codigo(str(k)) for k in codigos))
            crudos = {k: json.loads(f[0]) for k in pedidos[:MAX_CRUDAS_CLIENTE] for f in c.execute(
                "SELECT datos_json FROM analisis_cliente_licitacion WHERE clave = ? AND codigo = ?", (x["clave"], k))}
            return {**base, "registros": crudos, "no_encontrados": [k for k in pedidos[:MAX_CRUDAS_CLIENTE] if k not in crudos],
                    "sin_leer_por_limite": pedidos[MAX_CRUDAS_CLIENTE:]}
        if ruta:
            valor = x["datos"].get("metricas")
            for parte in ruta.removeprefix("metricas").strip(".").split("."):
                if not parte:
                    continue
                if not isinstance(valor, dict) or parte not in valor:
                    raise ValueError(f"No existe «{parte}» en la ruta «{ruta}». Aquí hay: "
                                     f"{', '.join(valor) if isinstance(valor, dict) else 'un valor final'}.")
                valor = valor[parte]
            return {**base, "ruta": ruta, "valor": valor,
                    "cobertura": (x["datos"].get("metricas") or {}).get("cobertura")}
        if not any((estado, anio, texto, orden, desde)):
            return {**base, **{k: x["datos"].get(k) for k in ("universo", "avance", "metricas_id", "metricas", "senales")},
                    "patrones": x["patrones"], **proyectos_de_cliente(x["clave"])}
        filas = [_plana(json.loads(r[0])) for r in
                 c.execute("SELECT datos_json FROM analisis_cliente_licitacion WHERE clave = ?", (x["clave"],))]
    e, t = normalizar(estado or ""), normalizar(texto or "")
    filas = [f for f in filas if (not e or e in normalizar(f["estado"] or ""))
             and (not anio or (f["fecha_publicacion"] or "").startswith(str(anio)))
             and (not t or t in normalizar(f"{f['codigo']} {f['nombre']}"))]
    campo = ORDENES_CLIENTE[orden or "publicacion"]
    filas.sort(key=lambda f: (f[campo] is not None, f[campo] if f[campo] is not None else 0, f["codigo"]), reverse=True)
    desde, limite = max(0, int(desde or 0)), max(1, min(int(limite or 30), MAX_FILAS_CLIENTE))
    por_estado: dict[str, int] = {}
    for f in filas:
        por_estado[f["estado"] or "sin estado"] = por_estado.get(f["estado"] or "sin estado", 0) + 1

    def cifra(k):
        v = [f[k] for f in filas if f[k] is not None]
        return {"n": len(v), "mediana": statistics.median(v) if v else None, "suma": sum(v)}
    return {**base, "total": len(filas), "desde": desde, "mostradas": len(filas[desde:desde + limite]),
            "por_estado": dict(sorted(por_estado.items(), key=lambda kv: -kv[1])),
            "cifras_del_total": {k: {m: v for m, v in cifra(k).items() if m != "suma" or k == "monto_adjudicado_clp"}
                                 for k in ("monto_adjudicado_clp", "atraso_resolucion_dias", "n_oferentes")},
            "licitaciones": filas[desde:desde + limite]}


# ------------------------------------------------------------------ conversaciones del chat
CODIGO_MP = re.compile(r"\b\d{1,7}-\d{1,4}-[A-Za-z]{1,2}\d{2}\b")


def codigos_en(texto: str) -> list[str]:
    return sorted({c.upper() for c in CODIGO_MP.findall(texto or "")})


def chat_guardar_sesion(sesion_id: str, ia_cliente: str, claude_session_id: str | None = None,
                        cambiar_ia: bool = False) -> None:
    """`cambiar_ia`: la charla sigue con otra IA (la suya se desconectó); se olvida el hilo de la anterior."""
    with closing(conectar()) as c, c:
        if cambiar_ia:
            c.execute("UPDATE chat_sesion SET ia_cliente = ?, claude_session_id = NULL, actualizada_en = ? WHERE sesion_id = ?",
                      (ia_cliente, ahora(), sesion_id))
            return
        c.execute("INSERT INTO chat_sesion (sesion_id, ia_cliente, claude_session_id, creada_en, actualizada_en)"
                  " VALUES (?,?,?,?,?) ON CONFLICT(sesion_id) DO UPDATE SET"
                  " claude_session_id = COALESCE(excluded.claude_session_id, claude_session_id),"
                  " actualizada_en = excluded.actualizada_en",
                  (sesion_id, ia_cliente, claude_session_id, ahora(), ahora()))


def chat_guardar_mensaje(sesion_id: str, rol: str, texto: str, herramientas: list | None = None, estado: str | None = None,
                         error: str | None = None, duracion_ms: int | None = None) -> int:
    herr = json.dumps(herramientas or [], ensure_ascii=False, default=str)
    if len(herr) > 400_000:  # el panel ya resume cada herramienta; esto es solo un tope de seguridad
        herr = json.dumps([{k: h.get(k) for k in ("id", "nombre", "etiqueta", "input", "estado", "resumen")}
                           for h in (herramientas or []) if isinstance(h, dict)], ensure_ascii=False, default=str)
    with closing(conectar()) as c, c:
        if not c.execute("SELECT 1 FROM chat_sesion WHERE sesion_id = ?", (sesion_id,)).fetchone():
            raise ValueError(f"No existe la conversación {sesion_id}.")
        orden = c.execute("SELECT COALESCE(MAX(orden), -1) + 1 FROM chat_mensaje WHERE sesion_id = ?", (sesion_id,)).fetchone()[0]
        c.execute("INSERT INTO chat_mensaje VALUES (?,?,?,?,?,?,?,?,?)",
                  (sesion_id, orden, rol, texto, herr, estado, error, duracion_ms, ahora()))
        if rol == "usuario":
            c.execute("UPDATE chat_sesion SET titulo = COALESCE(titulo, ?), actualizada_en = ? WHERE sesion_id = ?",
                      (" ".join(texto.split())[:90], ahora(), sesion_id))
        else:
            c.execute("UPDATE chat_sesion SET actualizada_en = ? WHERE sesion_id = ?", (ahora(), sesion_id))
        codigos = codigos_en(texto + " " + json.dumps([h.get("input") for h in (herramientas or []) if isinstance(h, dict)],
                                                      ensure_ascii=False, default=str))
        c.executemany("INSERT OR IGNORE INTO chat_licitacion VALUES (?, ?)", [(sesion_id, x) for x in codigos])
        return int(orden)


def chat_listar(limite: int = 20, buscar: str | None = None, codigo: str | None = None,
                archivadas: bool = False) -> list[dict]:
    """Conversaciones guardadas, las más recientes primero. `buscar` mira el título y lo conversado (sin
    tildes ni mayúsculas) y devuelve el trozo donde aparece; `codigo` deja las que hablaron de esa licitación."""
    donde = ["EXISTS (SELECT 1 FROM chat_mensaje m WHERE m.sesion_id = s.sesion_id)",
             "s.archivada_en IS NOT NULL" if archivadas else "s.archivada_en IS NULL"]
    args: list = []
    if codigo:
        donde.append("EXISTS (SELECT 1 FROM chat_licitacion l WHERE l.sesion_id = s.sesion_id AND l.codigo_mp = ?)")
        args.append(_codigo(codigo))
    with closing(conectar()) as c:
        c.create_function("sin_tildes", 1, normalizar, deterministic=True)
        # lo conversado, sin las opciones que el copiloto propone al final de cada respuesta
        c.create_function("conversado", 1, lambda x: normalizar((x or "").split("<<<OPCIONES>>>")[0]), deterministic=True)
        termino = normalizar(buscar or "")
        if termino:
            donde.append("(sin_tildes(s.titulo) LIKE ? OR EXISTS (SELECT 1 FROM chat_mensaje m"
                          " WHERE m.sesion_id = s.sesion_id AND conversado(m.texto) LIKE ?)"
                         " OR EXISTS (SELECT 1 FROM chat_licitacion l WHERE l.sesion_id = s.sesion_id AND sin_tildes(l.codigo_mp) LIKE ?))")
            args += [f"%{termino}%"] * 3
        filas = c.execute(
            "SELECT s.sesion_id, s.ia_cliente, s.titulo, s.creada_en, s.actualizada_en, s.archivada_en,"
            " (SELECT COUNT(*) FROM chat_mensaje m WHERE m.sesion_id = s.sesion_id) AS n_mensajes,"
            " (SELECT GROUP_CONCAT(codigo_mp, ' ') FROM chat_licitacion l WHERE l.sesion_id = s.sesion_id) AS codigos"
            f" FROM chat_sesion s WHERE {' AND '.join(donde)}"
            " ORDER BY s.actualizada_en DESC LIMIT ?", (*args, max(1, min(int(limite), 200)))).fetchall()
        salida = [{**dict(f), "codigos": (f["codigos"] or "").split()} for f in filas]
        if termino:
            for s in salida:
                s["fragmento"] = _fragmento(c, s["sesion_id"], termino)
    return salida


def _fragmento(c: sqlite3.Connection, sesion_id: str, termino: str, ancho: int = 70) -> str | None:
    """El trozo de la conversación donde aparece lo buscado, para mostrarlo bajo el título."""
    for (texto,) in c.execute("SELECT texto FROM chat_mensaje WHERE sesion_id = ? ORDER BY orden", (sesion_id,)):
        limpio = " ".join(texto.split("<<<OPCIONES>>>")[0].split())
        # una letra por letra (sin tilde, minúscula), para que la posición calce con el texto original
        plano = "".join((unicodedata.normalize("NFKD", ch)[:1] or " ").lower() for ch in limpio)
        i = plano.find(termino)
        if i >= 0:
            ini, fin = max(0, i - ancho), min(len(limpio), i + len(termino) + ancho)
            return ("…" if ini else "") + limpio[ini:fin] + ("…" if fin < len(limpio) else "")
    return None


def chat_renombrar(sesion_id: str, titulo: str) -> bool:
    titulo = " ".join((titulo or "").split())[:120]
    if not titulo:
        raise ValueError("el título no puede quedar vacío")
    with closing(conectar()) as c, c:
        return c.execute("UPDATE chat_sesion SET titulo = ? WHERE sesion_id = ?", (titulo, sesion_id)).rowcount > 0


def chat_archivar(sesion_id: str, archivar: bool = True) -> bool:
    with closing(conectar()) as c, c:
        return c.execute("UPDATE chat_sesion SET archivada_en = ? WHERE sesion_id = ?",
                         (ahora() if archivar else None, sesion_id)).rowcount > 0


def chat_ver(sesion_id: str) -> dict | None:
    with closing(conectar()) as c:
        s = c.execute("SELECT * FROM chat_sesion WHERE sesion_id = ?", (sesion_id,)).fetchone()
        if not s:
            return None
        mensajes = [{**dict(m), "herramientas": json.loads(m["herramientas_json"] or "[]")} for m in
                    c.execute("SELECT * FROM chat_mensaje WHERE sesion_id = ? ORDER BY orden", (sesion_id,))]
    for m in mensajes:
        m.pop("herramientas_json", None)
    return {**dict(s), "mensajes": mensajes}


def chat_recientes(excepto: str | None = None, limite: int = 5) -> list[dict]:
    """Índice de las últimas conversaciones, para que una charla nueva recuerde lo conversado antes."""
    with closing(conectar()) as c:
        filas = c.execute(
            "SELECT s.sesion_id, s.titulo, s.actualizada_en,"
            " (SELECT GROUP_CONCAT(codigo_mp, ' ') FROM chat_licitacion l WHERE l.sesion_id = s.sesion_id) AS codigos,"
            " (SELECT texto FROM chat_mensaje m WHERE m.sesion_id = s.sesion_id AND m.rol = 'asistente'"
            "  AND m.estado = 'listo' ORDER BY orden DESC LIMIT 1) AS ultima"
            " FROM chat_sesion s WHERE s.sesion_id != ? AND EXISTS (SELECT 1 FROM chat_mensaje m WHERE m.sesion_id = s.sesion_id)"
            " ORDER BY s.actualizada_en DESC LIMIT ?", (excepto or "", max(1, min(int(limite), 20)))).fetchall()
    return [{"fecha": f["actualizada_en"], "tema": f["titulo"], "licitaciones": (f["codigos"] or "").split(),
             "ultima_respuesta": " ".join((f["ultima"] or "").split("<<<OPCIONES>>>")[0].split())[:600]}
            for f in filas]


def chat_borrar(sesion_id: str) -> bool:
    with closing(conectar()) as c, c:
        c.execute("PRAGMA foreign_keys = ON")
        return c.execute("DELETE FROM chat_sesion WHERE sesion_id = ?", (sesion_id,)).rowcount > 0


def chats_de_licitacion(codigo_mp: str, excepto: str | None = None, limite: int = 3) -> list[dict]:
    """Lo último que respondió el copiloto en conversaciones anteriores sobre esta licitación."""
    with closing(conectar()) as c:
        filas = c.execute(
            "SELECT s.sesion_id, s.titulo, s.actualizada_en,"
            " (SELECT texto FROM chat_mensaje m WHERE m.sesion_id = s.sesion_id AND m.rol = 'asistente'"
            "  AND m.estado = 'listo' ORDER BY orden DESC LIMIT 1) AS ultima"
            " FROM chat_sesion s JOIN chat_licitacion l ON l.sesion_id = s.sesion_id"
            " WHERE l.codigo_mp = ? AND s.sesion_id != ? ORDER BY s.actualizada_en DESC LIMIT ?",
            (_codigo(codigo_mp), excepto or "", limite)).fetchall()
    return [{"fecha": f["actualizada_en"], "tema": f["titulo"],
             "ultima_respuesta": (f["ultima"] or "").split("<<<OPCIONES>>>")[0].strip()[:1500]}
            for f in filas if f["ultima"]]


# ------------------------------------------------------------------ historia del proyecto (BIP)
def historia_guardada(consulta: str, corte: str) -> dict | None:
    with closing(conectar()) as c:
        r = c.execute("SELECT historia_json, consultado_en FROM proyecto_bip WHERE consulta_norm = ? AND corte = ?",
                      (normalizar(consulta), corte)).fetchone()
    if not r:
        return None
    return {**json.loads(r["historia_json"]), "guardada_en": r["consultado_en"]}


def guardar_historia(consulta: str, historia: dict) -> None:
    fuente = historia.get("fuente") or {}
    corte = fuente.get("corte")
    if historia.get("estado") != "ok" or not corte:
        return  # solo se guarda una historia completa y de un corte conocido
    p = historia.get("proyecto") or {}
    with closing(conectar()) as c, c:
        c.execute("INSERT OR REPLACE INTO proyecto_bip VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (normalizar(consulta), str(corte), p.get("codigo_bip"), p.get("nombre"), p.get("region"),
                   p.get("etapa_actual"), fuente.get("url"), json.dumps(fuente.get("avisos") or [], ensure_ascii=False),
                   json.dumps(historia, ensure_ascii=False, default=str), ahora()))


# ------------------------------------------------------------------ lo que el agente ya sabe de una licitación
def licitacion(codigo_mp: str) -> dict:
    codigo = _codigo(codigo_mp)
    with closing(conectar()) as c:
        revs = [_vista_revision(c, r) for r in
                c.execute("SELECT * FROM revision WHERE codigo_mp = ? ORDER BY iniciada_en DESC LIMIT 10", (codigo,))]
        riesgo = c.execute("SELECT semaforo, prob_desierta, margen_esperado_pct, prob_perdida_pct, precio_recomendado_clp,"
                           " supuestos_json, creado_en FROM analisis_riesgo WHERE codigo_mp = ? ORDER BY creado_en DESC LIMIT 1",
                           (codigo,)).fetchone()
        respuestas = [dict(r) for r in c.execute(
            "SELECT pregunta, texto, ia_cliente, creada_en FROM respuesta WHERE codigo_mp = ? ORDER BY respuesta_id DESC LIMIT 5",
            (codigo,))]
    return {"codigo_mp": codigo, "revisiones": revs, "ultimo_riesgo": dict(riesgo) if riesgo else None,
            "respuestas": respuestas, "decisiones": decisiones(codigo), "preguntas_foro": preguntas_foro(codigo),
            "seguimiento": seguimientos().get(codigo or ""), "cliente": cliente_de(codigo)}


def para_la_ia(codigo_mp: str | None, excepto_chat: str | None = None) -> dict | None:
    """Resumen breve de lo ya trabajado en esta licitación, para que la IA lo recuerde al responder."""
    if not codigo_mp:
        return None
    m = licitacion(codigo_mp)
    listas = [r for r in m["revisiones"] if r["estado"] == "listo"]
    chats = chats_de_licitacion(codigo_mp, excepto_chat)
    if not (listas or m["ultimo_riesgo"] or m["decisiones"] or m["respuestas"] or chats or m["cliente"]):
        return None
    return {
        "analisis_del_organismo_comprador": m["cliente"] and {
            **m["cliente"], "como_consultarlo": "cliente_datos con este codigo_mp: métricas, licitaciones y registros crudos"},
        "conversaciones_anteriores_con_el_copiloto": chats,
        "revisiones_anteriores": [{"fecha": r["iniciada_en"], "con_bases": r["con_bases"], "resumen": (r["resumen"] or "")[:1500],
                                   "hallazgos": r["hallazgos"]} for r in listas[:2]],
        "decisiones_de_la_empresa_sobre_hallazgos": m["decisiones"],
        "ultimo_analisis_de_riesgo": m["ultimo_riesgo"] and {k: v for k, v in m["ultimo_riesgo"].items() if k != "supuestos_json"},
        "preguntas_anteriores": [{"fecha": r["creada_en"], "pregunta": r["pregunta"]} for r in m["respuestas"][:3]],
    }


# ------------------------------------------------------------------ programa (stdin → stdout)
def ejecutar(e: dict) -> object:
    op = e.get("op")
    if op == "licitacion":
        return licitacion(str(e.get("codigo_mp") or ""))
    if op == "decisiones":
        return decisiones(str(e.get("codigo_mp") or ""))
    if op == "decidir":
        decidir(str(e.get("codigo_mp") or ""), str(e.get("hallazgo_id") or ""), e.get("decision"))
        return {"ok": True}
    if op == "importar_decisiones":  # las que estaban en el navegador (localStorage), una vez
        n = 0
        for clave, d in (e.get("decisiones") or {}).items():
            caso, _, hid = str(clave).partition("/")
            if caso and hid and isinstance(d, dict) and d.get("tipo") in ("aprobado", "editado", "descartado"):
                if hid not in decisiones(caso):
                    decidir(caso, hid, d)
                    n += 1
        return {"importadas": n}
    if op == "iniciar_revision":
        iniciar_revision(str(e["revision_id"]), str(e["codigo_mp"]), str(e["ia_cliente"]), str(e.get("pedido") or ""),
                         bool(e.get("con_bases")), e.get("consulta_id"))
        return {"ok": True}
    if op == "terminar_revision":
        return terminar_revision(str(e["revision_id"]), str(e["estado"]), e.get("resumen"), e.get("error"),
                                 int(e.get("segundos") or 0), e.get("pasos") or [])
    if op == "ver_revision":
        return ver_revision(str(e.get("revision_id") or "")) or {"error": "No encontré esa revisión."}
    if op == "para_la_ia":
        return {"memoria": para_la_ia(str(e.get("codigo_mp") or ""), e.get("excepto_chat"))}
    if op == "chat_guardar_sesion":
        chat_guardar_sesion(str(e["sesion_id"]), str(e.get("ia_cliente") or "claude-code"), e.get("claude_session_id"),
                            bool(e.get("cambiar_ia")))
        return {"ok": True}
    if op == "chat_guardar_mensaje":
        return {"orden": chat_guardar_mensaje(str(e["sesion_id"]), str(e["rol"]), str(e.get("texto") or ""),
                                              e.get("herramientas"), e.get("estado"), e.get("error"), e.get("duracion_ms"))}
    if op == "chat_listar":
        return chat_listar(int(e.get("limite") or 20), e.get("buscar"), e.get("codigo"), bool(e.get("archivadas")))
    if op == "chat_renombrar":
        return {"ok": chat_renombrar(str(e.get("sesion_id") or ""), str(e.get("titulo") or ""))}
    if op == "chat_archivar":
        return {"ok": chat_archivar(str(e.get("sesion_id") or ""), bool(e.get("archivar", True)))}
    if op == "chat_recientes":
        return chat_recientes(e.get("excepto"), int(e.get("limite") or 5))
    if op == "chat_borrar":
        return {"ok": chat_borrar(str(e.get("sesion_id") or ""))}
    if op == "chat_ver":
        return chat_ver(str(e.get("sesion_id") or "")) or {"error": "No encontré esa conversación."}
    if op == "clientes":
        return {"clientes": clientes_guardados()}
    if op == "cliente_de":
        return {"cliente": cliente_de(str(e.get("codigo_mp") or ""), e.get("organismo"))}
    if op == "proyectos":
        return {"proyectos": proyectos_seguidos()}
    if op == "proyecto_guardar":
        return {"ok": True, "proyecto": proyecto_guardar(e.get("proyecto"))}
    if op == "proyecto_quitar":
        proyecto_quitar(e.get("codigo"))
        return {"ok": True}
    if op == "seguir":
        seguir(str(e.get("codigo_mp") or ""), e.get("decision"), e.get("motivo"), e.get("base"))
        return {"ok": True, "seguimiento": seguimientos().get(_codigo(str(e.get("codigo_mp") or "")) or "")}
    if op == "cerrar_huerfanas":
        return {"cerradas": cerrar_huerfanas()}
    raise ValueError(f"Operación de memoria desconocida: {op}")


def main() -> None:
    try:
        salida = ejecutar(json.load(sys.stdin))
    except (ValueError, KeyError) as err:
        salida = {"error": str(err)}
    print(json.dumps(salida, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
