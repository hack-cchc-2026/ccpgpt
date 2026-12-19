"""Índice local por página en SQLite con FTS5, más las partidas del itemizado (F0).

Todo lo que entra aquí ya pasó por el borrado de datos personales.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

from agente.ingesta.docx import paginas_docx
from agente.ingesta.estructura import tipo_por_contenido
from agente.ingesta.ocr import CACHE_POR_DEFECTO, CacheOCR, motor
from agente.ingesta.pdf import paginas_pdf
from agente.ingesta.pii import TablaPII, borrar_pii
from agente.ingesta.planillas import leer_itemizado, paginas_itemizado
from agente.ingesta.terminos import equivalentes, palabras_utiles

ESQUEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    caso_id TEXT, doc_id TEXT, tipo TEXT, archivo TEXT, sha256 TEXT, n_paginas INTEGER,
    tipo_contenido TEXT,
    PRIMARY KEY (caso_id, doc_id));
CREATE TABLE IF NOT EXISTS paginas (
    caso_id TEXT, doc_id TEXT, pagina INTEGER, texto TEXT, sha256 TEXT, requiere_ocr INTEGER,
    lectura TEXT DEFAULT 'texto',
    PRIMARY KEY (caso_id, doc_id, pagina));
CREATE VIRTUAL TABLE IF NOT EXISTS paginas_fts USING fts5(
    texto, caso_id UNINDEXED, doc_id UNINDEXED, pagina UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS partidas (
    caso_id TEXT, doc_id TEXT, orden INTEGER, codigo TEXT, capitulo TEXT, descripcion TEXT,
    unidad TEXT, cantidad TEXT, precio_unitario TEXT, es_titulo INTEGER,
    PRIMARY KEY (caso_id, doc_id, orden));
CREATE TABLE IF NOT EXISTS lecturas (
    caso_id TEXT, doc_id TEXT, pagina INTEGER, PRIMARY KEY (caso_id, doc_id, pagina));
CREATE TABLE IF NOT EXISTS licitaciones (caso_id TEXT PRIMARY KEY, datos_json TEXT);
CREATE TABLE IF NOT EXISTS pii_mapa (caso_id TEXT, marcador TEXT, original TEXT);
"""


class Indice:
    def __init__(self, db: sqlite3.Connection, ocr=None, cache_ocr: Path | None = CACHE_POR_DEFECTO):
        """ocr: (nombre, función) de agente.ingesta.ocr.motor(); None usa CCPGPT_OCR."""
        self.db = db
        self.db.executescript(ESQUEMA)
        columnas = {f[1] for f in self.db.execute("PRAGMA table_info(paginas)")}
        if "lectura" not in columnas:                  # bases creadas antes del OCR
            self.db.execute("ALTER TABLE paginas ADD COLUMN lectura TEXT DEFAULT 'texto'")
        columnas = {f[1] for f in self.db.execute("PRAGMA table_info(documentos)")}
        if "tipo_contenido" not in columnas:           # bases anteriores al mapa de documentos
            self.db.execute("ALTER TABLE documentos ADD COLUMN tipo_contenido TEXT")
        # Bases con la clave antigua (caso, doc, codigo): un itemizado real puede repetir
        # códigos, así que la clave pasa a ser el orden de la fila.
        pk = [f[1] for f in sorted(self.db.execute("PRAGMA table_info(partidas)"), key=lambda f: f[5])
              if f[5]]
        if pk == ["caso_id", "doc_id", "codigo"]:
            self.db.executescript(
                "ALTER TABLE partidas RENAME TO partidas_vieja;"
                + ESQUEMA.split("CREATE TABLE IF NOT EXISTS partidas")[1].split(";")[0].join(
                    ["CREATE TABLE partidas", ";"])
                + "INSERT INTO partidas SELECT * FROM partidas_vieja; DROP TABLE partidas_vieja;")
        self.ocr = ocr if ocr is not None else motor()
        self.cache_ocr = CacheOCR(cache_ocr)

    # --- Ingesta ---------------------------------------------------------------
    def ingerir_foto(self, caso_id: str, dir_foto: Path) -> dict:
        """Ingesta atómica: si algo falla a medio camino, la base queda como estaba."""
        try:
            return self._ingerir_foto(caso_id, dir_foto)
        except BaseException:
            self.db.rollback()
            raise

    def _ingerir_foto(self, caso_id: str, dir_foto: Path) -> dict:
        dir_foto = Path(dir_foto)
        licitacion = json.loads((dir_foto / "licitacion.json").read_text(encoding="utf-8"))
        # El mapa PII del caso continúa desde lo ya guardado: los documentos que salen de caché
        # conservan sus marcadores y los nuevos siguen la numeración ([RUT_2], no otro [RUT_1]).
        tabla = TablaPII.desde(self.db.execute(
            "SELECT marcador, original FROM pii_mapa WHERE caso_id=?", (caso_id,)).fetchall())
        resumen = {}
        reprocesados = False
        tiene_ocr = bool(self.ocr and self.ocr[0])
        documentos = licitacion.get("documentos") or []
        # Hashes primero: un archivo cambiado se detecta antes de tocar la base.
        hashes = {}
        for d in documentos:
            with (dir_foto / d["archivo"]).open("rb") as f:
                hashes[d["doc_id"]] = hashlib.file_digest(f, "sha256").hexdigest()
            if hashes[d["doc_id"]] != d["sha256"]:
                raise ValueError(f"{d['archivo']} no calza con el hash de la foto")
        self._quitar_documentos_ausentes(caso_id, {d["doc_id"] for d in documentos})
        for d in documentos:
            ruta = dir_foto / d["archivo"]
            sha = hashes[d["doc_id"]]
            previo = self.db.execute(
                "SELECT tipo, archivo, sha256, n_paginas FROM documentos "
                "WHERE caso_id=? AND doc_id=?",
                (caso_id, d["doc_id"]),
            ).fetchone()
            if previo and previo[:3] == (d["tipo"], d["archivo"], sha):
                con_ocr, sin_texto = self.db.execute(
                    "SELECT SUM(lectura='ocr'), SUM(requiere_ocr=1) "
                    "FROM paginas WHERE caso_id=? AND doc_id=?",
                    (caso_id, d["doc_id"]),
                ).fetchone()
                if not ((sin_texto or 0) and tiene_ocr):
                    resumen[d["doc_id"]] = {"paginas": previo[3],
                                            "leidas_con_ocr": con_ocr or 0,
                                            "requieren_ocr": sin_texto or 0,
                                            "cache": True}
                    continue
            reprocesados = True
            sufijo = ruta.suffix.lower()
            try:
                if d["tipo"] == "itemizado" and sufijo not in (".pdf", ".docx"):
                    partidas = leer_itemizado(ruta)
                    self._guardar_partidas(caso_id, d["doc_id"], partidas, tabla)
                    paginas = paginas_itemizado(partidas, d["doc_id"])
                elif sufijo == ".docx":
                    # Un itemizado en PDF o Word se indexa por páginas (sin partidas tabuladas).
                    paginas = paginas_docx(ruta)
                else:
                    paginas = paginas_pdf(ruta, self.ocr, self.cache_ocr)
            except Exception as e:                 # un adjunto roto no tumba el resto del caso
                self._quitar_documentos_ausentes(caso_id, {x["doc_id"] for x in documentos}
                                                 - {d["doc_id"]})
                resumen[d["doc_id"]] = {"paginas": 0, "error": f"{type(e).__name__}: {e}"}
                continue
            for p in paginas:
                p["texto"] = borrar_pii(p["texto"], tabla)
            self._guardar_paginas(caso_id, d, sha, paginas)
            resumen[d["doc_id"]] = {"paginas": len(paginas),
                                    "leidas_con_ocr": sum(p.get("lectura") == "ocr" for p in paginas),
                                    "requieren_ocr": sum(p["requiere_ocr"] for p in paginas)}
        datos = json.loads(borrar_pii(json.dumps(licitacion, ensure_ascii=False), tabla))
        self.db.execute("INSERT OR REPLACE INTO licitaciones VALUES (?,?)",
                        (caso_id, json.dumps(datos, ensure_ascii=False)))
        if reprocesados:
            self.db.execute("DELETE FROM pii_mapa WHERE caso_id=?", (caso_id,))
            self.db.executemany("INSERT INTO pii_mapa VALUES (?,?,?)",
                                [(caso_id, m, o) for m, o in tabla.mapa.items()])
            resumen["datos_personales_borrados"] = len(tabla.mapa)
        else:
            previos_pii = self.db.execute(
                "SELECT COUNT(*) FROM pii_mapa WHERE caso_id=?", (caso_id,)).fetchone()[0]
            resumen["datos_personales_borrados"] = max(previos_pii, len(tabla.mapa))
        self.db.commit()
        return resumen

    def _quitar_documentos_ausentes(self, caso_id: str, vigentes: set[str]):
        """Borra del índice los documentos del caso que ya no están en licitacion.json."""
        previos = {f[0] for f in self.db.execute("SELECT doc_id FROM documentos WHERE caso_id=?",
                                                 (caso_id,))}
        for doc_id in previos - vigentes:
            for tabla in ("documentos", "paginas", "paginas_fts", "partidas", "lecturas"):
                self.db.execute(f"DELETE FROM {tabla} WHERE caso_id=? AND doc_id=?", (caso_id, doc_id))

    def _guardar_paginas(self, caso_id, d, sha, paginas):
        self.db.execute("DELETE FROM paginas WHERE caso_id=? AND doc_id=?", (caso_id, d["doc_id"]))
        self.db.execute("DELETE FROM paginas_fts WHERE caso_id=? AND doc_id=?",
                        (caso_id, d["doc_id"]))
        self.db.execute("DELETE FROM lecturas WHERE caso_id=? AND doc_id=?", (caso_id, d["doc_id"]))
        contenido = tipo_por_contenido([(p["pagina"], p["texto"]) for p in paginas])
        self.db.execute("INSERT OR REPLACE INTO documentos (caso_id, doc_id, tipo, archivo, sha256, "
                        "n_paginas, tipo_contenido) VALUES (?,?,?,?,?,?,?)",
                        (caso_id, d["doc_id"], d["tipo"], d["archivo"], sha, len(paginas), contenido or ""))
        for p in paginas:
            h = hashlib.sha256(p["texto"].encode()).hexdigest()
            self.db.execute("INSERT INTO paginas VALUES (?,?,?,?,?,?,?)",
                            (caso_id, d["doc_id"], p["pagina"], p["texto"], h,
                             int(p["requiere_ocr"]), p.get("lectura", "texto")))
            self.db.execute("INSERT INTO paginas_fts VALUES (?,?,?,?)",
                            (p["texto"], caso_id, d["doc_id"], p["pagina"]))

    def _guardar_partidas(self, caso_id, doc_id, partidas, tabla):
        self.db.execute("DELETE FROM partidas WHERE caso_id=? AND doc_id=?", (caso_id, doc_id))
        for p in partidas:
            self.db.execute("INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)", (
                caso_id, doc_id, p["orden"], p["codigo"], p["capitulo"],
                borrar_pii(p["descripcion"], tabla), p["unidad"],
                None if p["cantidad"] is None else str(p["cantidad"]),
                None if p["precio_unitario"] is None else str(p["precio_unitario"]),
                int(p["es_titulo"])))

    # --- Consultas ---------------------------------------------------------------
    def documentos(self, caso_id: str) -> list[dict]:
        """Documentos del caso. Si el nombre del archivo no dijo qué es («otro»), manda el contenido."""
        filas = self.db.execute("SELECT doc_id, tipo, n_paginas, tipo_contenido FROM documentos "
                                "WHERE caso_id=? ORDER BY doc_id", (caso_id,)).fetchall()
        salida = []
        for d, t, n, c in filas:
            if c is None:                              # indexado antes de existir esta columna
                c = tipo_por_contenido(self.textos(caso_id, d)) or ""
                self.db.execute("UPDATE documentos SET tipo_contenido=? WHERE caso_id=? AND doc_id=?",
                                (c, caso_id, d))
                self.db.commit()
            doc = {"doc_id": d, "tipo": t, "paginas": n}
            if t == "otro" and c:
                doc |= {"tipo": c, "tipo_segun": "contenido"}
            elif c and c != t and t in ("bases_administrativas", "eett"):
                doc["contenido_parece"] = c
            salida.append(doc)
        return salida

    def textos(self, caso_id: str, doc_id: str) -> list[tuple[int, str]]:
        """Todas las páginas del documento: [(número, texto)]."""
        return self.db.execute("SELECT pagina, texto FROM paginas WHERE caso_id=? AND doc_id=? "
                               "ORDER BY pagina", (caso_id, doc_id)).fetchall()

    def paginas_ilegibles(self, caso_id: str, doc_id: str) -> list[int]:
        return [f[0] for f in self.db.execute("SELECT pagina FROM paginas WHERE caso_id=? AND doc_id=? AND "
                                              "requiere_ocr=1 ORDER BY pagina", (caso_id, doc_id))]

    def anotar_lectura(self, caso_id: str, doc_id: str, paginas: list[int]):
        """Qué páginas leyó completas el modelo: permite decir qué quedó sin revisar."""
        self.db.executemany("INSERT OR IGNORE INTO lecturas VALUES (?,?,?)", [(caso_id, doc_id, p) for p in paginas])
        self.db.commit()

    def leidas(self, caso_id: str) -> set[tuple[str, int]]:
        return set(self.db.execute("SELECT doc_id, pagina FROM lecturas WHERE caso_id=?", (caso_id,)).fetchall())

    def pagina(self, caso_id: str, doc_id: str, pagina: int) -> str | None:
        f = self.db.execute("SELECT texto FROM paginas WHERE caso_id=? AND doc_id=? AND pagina=?",
                            (caso_id, doc_id, pagina)).fetchone()
        return f[0] if f else None

    def lectura(self, caso_id: str, doc_id: str, pagina: int) -> str | None:
        f = self.db.execute("SELECT lectura FROM paginas WHERE caso_id=? AND doc_id=? AND pagina=?",
                            (caso_id, doc_id, pagina)).fetchone()
        return f[0] if f else None

    def paginas_lote(self, caso_id: str, doc_id: str,
                     paginas: list[int]) -> dict[int, tuple[str, str]]:
        """Lee texto y modo de lectura de varias páginas en una sola consulta SQLite."""
        if not paginas:
            return {}
        marcadores = ",".join("?" * len(paginas))
        filas = self.db.execute(
            f"SELECT pagina, texto, lectura FROM paginas "
            f"WHERE caso_id=? AND doc_id=? AND pagina IN ({marcadores})",
            (caso_id, doc_id, *paginas),
        ).fetchall()
        return {int(p): (t, lec) for p, t, lec in filas}

    def n_paginas(self, caso_id: str, doc_id: str) -> int | None:
        f = self.db.execute("SELECT n_paginas FROM documentos WHERE caso_id=? AND doc_id=?",
                            (caso_id, doc_id)).fetchone()
        return f[0] if f else None

    def buscar(self, caso_id: str, consulta: str, doc_id: str | None, limite: int) -> list[dict]:
        """Primero las palabras tal cual; si faltan resultados, plurales y sinónimos; al final, cualquiera."""
        palabras = palabras_utiles(consulta)
        if not palabras or limite < 1:
            return []
        literal = [f'"{p}"' for p in palabras]
        amplia = ["(" + " OR ".join(f'"{e}"' for e in equivalentes(p)) + ")" for p in palabras]
        salida, vistas = [], set()
        for modo, q in (("todas", " ".join(literal)), ("ampliada", " AND ".join(amplia)),
                        ("parcial", " OR ".join(amplia))):
            if len(salida) >= limite or (modo == "parcial" and salida):
                break
            sql = ("SELECT doc_id, pagina, snippet(paginas_fts, 0, '«', '»', '…', 40) "
                   "FROM paginas_fts WHERE paginas_fts MATCH ? AND caso_id=?")
            params: list = [q, caso_id]
            if doc_id:
                sql += " AND doc_id=?"
                params.append(doc_id)
            sql += " ORDER BY bm25(paginas_fts) LIMIT ?"
            params.append(limite)
            for d, p, s in self.db.execute(sql, params).fetchall():
                if (d, p) not in vistas and len(salida) < limite:
                    vistas.add((d, p))
                    salida.append({"doc_id": d, "pagina": int(p), "fragmento": s[:300], "coincidencia": modo})
        return salida

    def partidas(self, caso_id: str, codigo: str | None, capitulo: str | None) -> list[dict]:
        sql = ("SELECT doc_id, codigo, descripcion, unidad, cantidad, precio_unitario, es_titulo "
               "FROM partidas WHERE caso_id=?")
        params: list = [caso_id]
        if codigo:
            sql += " AND (codigo=? OR codigo LIKE ?)"
            params += [codigo, codigo + ".%"]
        elif capitulo:
            sql += " AND capitulo=?"
            params.append(capitulo)
        sql += " ORDER BY orden"
        cols = ["doc_id", "codigo", "descripcion", "unidad", "cantidad", "precio_unitario",
                "es_titulo"]
        return [dict(zip(cols, f)) for f in self.db.execute(sql, params).fetchall()]

    def licitacion(self, caso_id: str) -> dict | None:
        f = self.db.execute("SELECT datos_json FROM licitaciones WHERE caso_id=?",
                            (caso_id,)).fetchone()
        return json.loads(f[0]) if f else None
