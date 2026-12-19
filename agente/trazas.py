"""Trazas en SQLite (§10): una fila por llamada a la API y una por herramienta.

También guarda el estado de cada ciclo (lista messages) para poder retomar.
"""
import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass

from agente import config
from agente.ingesta.pii import TablaPII, borrar_pii

COLUMNAS_PASOS = """
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL,                 -- 'api' | 'herramienta'
    caso_id TEXT, fase TEXT, modulo TEXT, iteracion INTEGER,
    ts_inicio REAL, latencia_ms REAL,
    modelo_pedido TEXT, modelo_respondio TEXT,
    effort TEXT, stop_reason TEXT, stop_details_category TEXT,
    input_tokens INTEGER, output_tokens INTEGER,
    cache_creation_input_tokens INTEGER, cache_read_input_tokens INTEGER,
    costo_usd REAL,
    herramienta TEXT, input_hash TEXT, is_error INTEGER, error_msg TEXT,
    duracion_herramienta_ms REAL,
    hash_prefijo TEXT
"""


@dataclass(frozen=True)
class Ctx:
    caso_id: str
    fase: str
    modulo: str | None = None


def _n(x) -> int:
    return int(x or 0)


def costo_usd(usage) -> float:
    """Costo de un paso con los precios de Opus 5.5 (escritura de caché a 5 minutos)."""
    return (_n(usage.input_tokens) * config.PRECIO_ENTRADA
            + _n(usage.cache_creation_input_tokens) * config.PRECIO_ESCRITURA_CACHE_5M
            + _n(usage.cache_read_input_tokens) * config.PRECIO_LECTURA_CACHE
            + _n(usage.output_tokens) * config.PRECIO_SALIDA) / 1e6


def tasa_acierto_cache(lectura: int, escritura: int, entrada: int) -> float:
    total = lectura + escritura + entrada
    return lectura / total if total else 0.0


def hash_prefijo(kwargs: dict) -> str:
    """Hash de tools + system tal como se envían. Si cambia entre pasos, la caché se rompió."""
    from agente.cliente import normalizar
    prefijo = {"tools": normalizar(kwargs.get("tools", [])),
               "system": normalizar(kwargs.get("system", []))}
    texto = json.dumps(prefijo, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(texto.encode()).hexdigest()


def _sanitizar_pii(obj, tabla: TablaPII | None = None):
    """Redacta PII en cualquier estructura serializable antes de persistirla en SQLite."""
    t = tabla if tabla is not None else TablaPII()
    if isinstance(obj, str):
        return borrar_pii(obj, t)
    if isinstance(obj, list):
        return [_sanitizar_pii(x, t) for x in obj]
    if isinstance(obj, tuple):
        return [_sanitizar_pii(x, t) for x in obj]
    if isinstance(obj, dict):
        return {k: _sanitizar_pii(v, t) for k, v in obj.items()}
    return obj


class Trazas:
    def __init__(self, ruta: str = ":memory:", db: sqlite3.Connection | None = None):
        self.db = db or sqlite3.connect(ruta)
        self.db.execute(f"CREATE TABLE IF NOT EXISTS pasos ({COLUMNAS_PASOS})")
        self.db.execute("""CREATE TABLE IF NOT EXISTS estado (
            caso_id TEXT, fase TEXT, modulo TEXT, iteracion INTEGER, ts REAL,
            mensajes_json TEXT, estado TEXT,
            PRIMARY KEY (caso_id, fase, modulo))""")
        cols_estado = {f[1] for f in self.db.execute("PRAGMA table_info(estado)")}
        if "estado" not in cols_estado:
            self.db.execute("ALTER TABLE estado ADD COLUMN estado TEXT")
        self.db.commit()

    def _insertar(self, fila: dict):
        cols = ", ".join(fila)
        self.db.execute(f"INSERT INTO pasos ({cols}) VALUES ({', '.join('?' * len(fila))})",
                        list(fila.values()))
        self.db.commit()

    def registrar_llamada(self, ctx: Ctx, iteracion: int, resp, *, ts_inicio: float,
                          latencia_ms: float, modelo_pedido: str, effort: str,
                          hash_prefijo: str):
        u = resp.usage
        self._insertar({
            "tipo": "api", "caso_id": ctx.caso_id, "fase": ctx.fase, "modulo": ctx.modulo,
            "iteracion": iteracion, "ts_inicio": ts_inicio, "latencia_ms": latencia_ms,
            "modelo_pedido": modelo_pedido, "modelo_respondio": resp.model,
            "effort": effort, "stop_reason": resp.stop_reason,
            "stop_details_category": getattr(resp.stop_details, "category", None),
            "input_tokens": _n(u.input_tokens), "output_tokens": _n(u.output_tokens),
            "cache_creation_input_tokens": _n(u.cache_creation_input_tokens),
            "cache_read_input_tokens": _n(u.cache_read_input_tokens),
            "costo_usd": costo_usd(u), "hash_prefijo": hash_prefijo,
        })

    def registrar_herramienta(self, ctx: Ctx, iteracion: int, nombre: str, entrada: dict,
                              *, is_error: bool, error_msg: str | None, duracion_ms: float):
        from agente.cliente import normalizar
        h = hashlib.sha256(json.dumps(normalizar(entrada), sort_keys=True).encode()).hexdigest()
        error_limpio = borrar_pii(error_msg, TablaPII()) if isinstance(error_msg, str) else error_msg
        self._insertar({
            "tipo": "herramienta", "caso_id": ctx.caso_id, "fase": ctx.fase,
            "modulo": ctx.modulo, "iteracion": iteracion, "ts_inicio": time.time(),
            "herramienta": nombre, "input_hash": h[:16], "is_error": int(is_error),
            "error_msg": error_limpio, "duracion_herramienta_ms": duracion_ms,
        })

    def costo_caso(self, caso_id: str) -> float:
        fila = self.db.execute("SELECT COALESCE(SUM(costo_usd), 0) FROM pasos WHERE caso_id=?",
                               (caso_id,)).fetchone()
        return float(fila[0])

    def resumen(self, caso_id: str) -> dict:
        f = self.db.execute("""
            SELECT COUNT(*), COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0),
                   COALESCE(SUM(cache_creation_input_tokens),0),
                   COALESCE(SUM(cache_read_input_tokens),0), COALESCE(SUM(costo_usd),0),
                   COALESCE(SUM(latencia_ms),0), COUNT(DISTINCT hash_prefijo)
            FROM pasos WHERE caso_id=? AND tipo='api'""", (caso_id,)).fetchone()
        llamadas, ent, sal, esc, lec, costo, lat, prefijos = f
        return {"llamadas": llamadas, "input_tokens": ent, "output_tokens": sal,
                "cache_creation_input_tokens": esc, "cache_read_input_tokens": lec,
                "costo_usd": costo, "latencia_ms": lat,
                "tasa_acierto_cache": tasa_acierto_cache(lec, esc, ent),
                "prefijos_distintos": prefijos}

    # --- Estado para retomar ---------------------------------------------------
    def guardar_estado(self, ctx: Ctx, iteracion: int, mensajes: list, *, estado: str | None = None):
        from agente.cliente import normalizar
        limpios = _sanitizar_pii(normalizar(mensajes))
        self.db.execute(
            "INSERT OR REPLACE INTO estado "
            "(caso_id, fase, modulo, iteracion, ts, mensajes_json, estado) "
            "VALUES (?,?,?,?,?,?,?)",
            (ctx.caso_id, ctx.fase, ctx.modulo or "", iteracion, time.time(),
             json.dumps(limpios, ensure_ascii=False), estado))
        self.db.commit()

    def cargar_estado(self, ctx: Ctx) -> list | None:
        fila = self.db.execute(
            "SELECT mensajes_json FROM estado WHERE caso_id=? AND fase=? AND modulo=?",
            (ctx.caso_id, ctx.fase, ctx.modulo or "")).fetchone()
        return json.loads(fila[0]) if fila else None

    def estado_guardado(self, ctx: Ctx) -> str | None:
        fila = self.db.execute(
            "SELECT estado FROM estado WHERE caso_id=? AND fase=? AND modulo=?",
            (ctx.caso_id, ctx.fase, ctx.modulo or "")).fetchone()
        return fila[0] if fila else None
