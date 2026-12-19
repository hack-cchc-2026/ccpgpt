"""Registro local en SQLite: cálculos, candidatos, hallazgos e intentos (§3 y §8).

Nada sale de aquí hacia afuera. Los hallazgos quedan en estado 'pendiente'.
Los ids son deterministas (secuencia o hash), para que grabar y repetir funcionen.
"""
import hashlib
import json
import sqlite3

from agente.ingesta.pii import TablaPII, borrar_pii


def _limpio(texto: str | None) -> str | None:
    """Nada con RUT, correos, teléfonos o nombres llega en claro a la base del conector."""
    return borrar_pii(texto, TablaPII()) if isinstance(texto, str) else texto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS calculos (
    calculo_id TEXT PRIMARY KEY, caso_id TEXT, herramienta TEXT, entrada_json TEXT,
    resultado_json TEXT);
CREATE TABLE IF NOT EXISTS candidatos (
    candidato_id TEXT, caso_id TEXT, modulo TEXT, tipo TEXT, datos_json TEXT,
    estado TEXT DEFAULT 'abierto', motivo TEXT,
    PRIMARY KEY (caso_id, candidato_id));
CREATE TABLE IF NOT EXISTS hallazgos (
    hallazgo_id TEXT, caso_id TEXT, modulo TEXT, tipo TEXT, severidad TEXT, doc_id TEXT,
    pagina INTEGER, pagina_indicada INTEGER, cita_textual TEXT, explicacion TEXT,
    calculo_ids TEXT, candidato_id TEXT, estado TEXT DEFAULT 'pendiente',
    citas_adicionales TEXT DEFAULT '[]',
    PRIMARY KEY (caso_id, hallazgo_id));
CREATE TABLE IF NOT EXISTS intentos (
    caso_id TEXT, herramienta TEXT, resultado TEXT, motivo TEXT, entrada_json TEXT);
"""


class Registro:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.db.executescript(ESQUEMA)
        columnas = {f[1] for f in self.db.execute("PRAGMA table_info(hallazgos)")}
        if "citas_adicionales" not in columnas:        # bases creadas antes de las citas múltiples
            self.db.execute("ALTER TABLE hallazgos ADD COLUMN citas_adicionales TEXT DEFAULT '[]'")
            self.db.commit()

    # --- Cálculos ------------------------------------------------------------------
    def guardar_calculo(self, caso_id: str, herramienta: str, entrada: dict,
                        resultado: dict, prefijo: str) -> str:
        # Inmutable (D14): conserva el id determinista por entrada si el resultado coincide,
        # pero si cambian datos en vivo (mindicador/OCDS/INE) crea un id nuevo con hash del
        # resultado para nunca sobrescribir un calculo_id ya citado por un hallazgo.
        res_json = _limpio(json.dumps(resultado, sort_keys=True, ensure_ascii=False))
        entrada = json.loads(_limpio(json.dumps(entrada, ensure_ascii=False)))
        base = json.dumps([caso_id, herramienta, entrada], sort_keys=True, ensure_ascii=False)
        semilla, largo = base, 6
        while True:
            calculo_id = f"{prefijo}-{hashlib.sha256(semilla.encode()).hexdigest()[:largo]}"
            previo = self.db.execute(
                "SELECT caso_id, resultado_json FROM calculos WHERE calculo_id=?", (calculo_id,)
            ).fetchone()
            if previo is None:
                break
            if previo == (caso_id, res_json):
                return calculo_id
            # El id ya existe con otro resultado o en otro caso (el id es global): se alarga el
            # hash hasta dar con uno libre, en vez de devolver un id que no es de este caso.
            semilla = json.dumps([caso_id, herramienta, entrada, res_json],
                                 sort_keys=True, ensure_ascii=False)
            largo += 2
        self.db.execute("INSERT INTO calculos VALUES (?,?,?,?,?)",
                        (calculo_id, caso_id, herramienta,
                         json.dumps(entrada, ensure_ascii=False),
                         res_json))
        self.db.commit()
        return calculo_id

    def calculos(self, caso_id: str, ids: list[str]) -> dict[str, str]:
        if not ids:
            return {}
        marcas = ",".join("?" * len(ids))
        filas = self.db.execute(f"SELECT calculo_id, resultado_json FROM calculos "
                                f"WHERE caso_id=? AND calculo_id IN ({marcas})",
                                [caso_id, *ids]).fetchall()
        return dict(filas)

    def ultima_entrada(self, caso_id: str, herramienta: str) -> dict | None:
        """Entrada del último cálculo de `herramienta` en el caso (None si no hay)."""
        fila = self.db.execute("SELECT entrada_json FROM calculos WHERE caso_id=? AND herramienta=? "
                               "ORDER BY rowid DESC LIMIT 1", (caso_id, herramienta)).fetchone()
        return json.loads(fila[0]) if fila else None

    def ultimo_resultado(self, caso_id: str, herramienta: str) -> tuple[str, dict] | None:
        """(calculo_id, resultado) del último cálculo de `herramienta` en el caso."""
        fila = self.db.execute("SELECT calculo_id, resultado_json FROM calculos WHERE caso_id=? AND "
                               "herramienta=? ORDER BY rowid DESC LIMIT 1", (caso_id, herramienta)).fetchone()
        return (fila[0], json.loads(fila[1])) if fila else None

    # --- Candidatos ----------------------------------------------------------------
    def guardar_candidatos(self, caso_id: str, candidatos: list[dict]):
        # Solo se reemplazan los abiertos: un candidato ya resuelto (hallazgo o descartado) conserva
        # su estado y motivo al reabrir una foto actualizada, aunque la regla ya no lo genere.
        self.db.execute("DELETE FROM candidatos WHERE caso_id=? AND estado='abierto'", (caso_id,))
        for c in candidatos:
            self.db.execute("INSERT OR IGNORE INTO candidatos (candidato_id, caso_id, modulo, tipo, "
                            "datos_json) VALUES (?,?,?,?,?)",
                            (c["id"], caso_id, c["modulo"], c["tipo"],
                             json.dumps(c, ensure_ascii=False)))
        self.db.commit()

    def candidato(self, caso_id: str, candidato_id: str) -> dict | None:
        f = self.db.execute("SELECT datos_json, estado FROM candidatos WHERE caso_id=? AND "
                            "candidato_id=?", (caso_id, candidato_id)).fetchone()
        return {**json.loads(f[0]), "estado": f[1]} if f else None

    def cerrar_candidato(self, caso_id: str, candidato_id: str, estado: str, motivo: str | None,
                         confirmar: bool = True):
        self.db.execute("UPDATE candidatos SET estado=?, motivo=? WHERE caso_id=? AND "
                        "candidato_id=?", (estado, _limpio(motivo), caso_id, candidato_id))
        if confirmar:
            self.db.commit()

    # --- Hallazgos -----------------------------------------------------------------
    def registrar_hallazgo(self, caso_id: str, h: dict, entrada: dict) -> str:
        """Hallazgo + cierre de su candidato + intento aceptado, en una sola transacción."""
        try:
            hid = self.nuevo_hallazgo(caso_id, h, confirmar=False)
            if h.get("candidato_id"):
                self.cerrar_candidato(caso_id, h["candidato_id"], "hallazgo", hid, confirmar=False)
            self.intento(caso_id, "hallazgo_registrar", "aceptado", None, entrada, confirmar=False)
        except BaseException:
            self.db.rollback()
            raise
        self.db.commit()
        return hid

    def nuevo_hallazgo(self, caso_id: str, h: dict, confirmar: bool = True) -> str:
        # Siguiente número tras el mayor existente (no COUNT+1: con huecos repetía ids).
        n = self.db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(hallazgo_id, 3) AS INTEGER)), 0) "
                            "FROM hallazgos WHERE caso_id=?", (caso_id,)).fetchone()[0]
        hallazgo_id = f"H-{n + 1:03d}"
        self.db.execute(
            "INSERT INTO hallazgos (hallazgo_id, caso_id, modulo, tipo, severidad, doc_id, "
            "pagina, pagina_indicada, cita_textual, explicacion, calculo_ids, candidato_id, "
            "citas_adicionales) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (hallazgo_id, caso_id, h["modulo"], h["tipo"], h["severidad"], h["doc_id"],
             h["pagina"], h["pagina_indicada"], h["cita_textual"], _limpio(h["explicacion"]),
             json.dumps(h["calculo_ids"]), h["candidato_id"],
             json.dumps(h.get("citas_adicionales") or [], ensure_ascii=False)))
        if confirmar:
            self.db.commit()
        return hallazgo_id

    def hallazgos(self, caso_id: str) -> list[dict]:
        cols = ["hallazgo_id", "modulo", "tipo", "severidad", "doc_id", "pagina",
                "pagina_indicada", "cita_textual", "explicacion", "calculo_ids",
                "candidato_id", "estado", "citas_adicionales"]
        filas = self.db.execute(f"SELECT {', '.join(cols)} FROM hallazgos WHERE caso_id=? "
                                "ORDER BY hallazgo_id", (caso_id,)).fetchall()
        salida = [dict(zip(cols, f)) for f in filas]
        for h in salida:
            h["citas_adicionales"] = json.loads(h["citas_adicionales"] or "[]")
            h["calculo_ids"] = json.loads(h["calculo_ids"] or "[]")
        return salida

    # --- Intentos (para medir citas válidas antes del filtro) ------------------------
    def intento(self, caso_id: str, herramienta: str, resultado: str, motivo: str | None,
                entrada: dict, confirmar: bool = True):
        self.db.execute("INSERT INTO intentos VALUES (?,?,?,?,?)",
                        (caso_id, herramienta, resultado, _limpio(motivo),
                         _limpio(json.dumps(entrada, ensure_ascii=False))))
        if confirmar:
            self.db.commit()

    def intentos(self, caso_id: str) -> list[dict]:
        filas = self.db.execute("SELECT herramienta, resultado, motivo FROM intentos "
                                "WHERE caso_id=?", (caso_id,)).fetchall()
        return [{"herramienta": h, "resultado": r, "motivo": m} for h, r, m in filas]
