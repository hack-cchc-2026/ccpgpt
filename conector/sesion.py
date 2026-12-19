"""Estado del conector: qué licitaciones hay, cuál está abierta y su índice local.

Sin red y sin modelo: la IA de la persona razona, este código pone F0, F2, las
herramientas y F4. Todo queda en una base SQLite local (fuera del repositorio).
"""
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from agente.contexto.armado import SYSTEM_MODO, herramientas_disponibles
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.consistencia import candidatos_itemizado_eett

RAIZ = Path(__file__).resolve().parent.parent
MODOS = ("mandante", "ofertante")


def _carpetas_fotos() -> list[Path]:
    """fotos/ del extractor y los casos de ejemplo de evals/ (CCPGPT_FOTOS agrega más)."""
    extra = [Path(p) for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    return extra + [RAIZ / "fotos", RAIZ / "evals" / "casos"]


class ErrorConector(Exception):
    """Error esperado: el mensaje dice qué hacer."""


def _dir_descargas_por_defecto() -> Path:
    """Donde baja licitacion_descargar: la primera de CCPGPT_FOTOS o fotos/ del repo.

    Es la misma regla que usa «python -m extractor», para que los adjuntos que la persona
    registra en la terminal caigan en la carpeta que abre el conector.
    """
    extra = [p for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    return Path(extra[0]) if extra else RAIZ / "fotos"


class Sesion:
    def __init__(self, db_ruta: Path | str | None = None, ocr=None, get=None, post=None,
                 dir_descargas: Path | None = None):
        ruta = db_ruta or os.environ.get("CCPGPT_DB") or RAIZ / "estado" / "conector.sqlite"
        if str(ruta) != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(ruta), check_same_thread=False)
        self.indice, self.registro = Indice(self.db, ocr=ocr), Registro(self.db)
        from extractor.red import get as get_real, post_buscador
        self._get, self._post = get or get_real, post or post_buscador
        self.dir_descargas = Path(dir_descargas) if dir_descargas else _dir_descargas_por_defecto()
        self.db.execute("CREATE TABLE IF NOT EXISTS conector (clave TEXT PRIMARY KEY, valor TEXT)")
        self.db.commit()

    # --- Licitaciones disponibles -----------------------------------------------------
    def fotos(self) -> dict[str, Path]:
        """código → carpeta de la foto. Una carpeta es foto si trae licitacion.json."""
        salida = {}
        # La primera carpeta que tiene el código gana: las explícitas (CCPGPT_FOTOS y la de
        # descargas) antes que fotos/ del repo y los casos de ejemplo.
        for base in dict.fromkeys([*_carpetas_fotos()[:-2], self.dir_descargas,
                                   *_carpetas_fotos()[-2:]]):
            if not base.is_dir():
                continue
            for lic in sorted(base.glob("*/licitacion.json")) + sorted(base.glob("*/foto/licitacion.json")):
                codigo = lic.parent.name if lic.parent.name != "foto" else lic.parent.parent.name
                salida.setdefault(codigo, lic.parent)
        return salida

    def listar(self) -> list[dict]:
        salida = []
        for codigo, carpeta in self.fotos().items():
            lic = json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8"))
            salida.append({
                "codigo": codigo, "nombre": lic.get("nombre"),
                "documentos": len(lic.get("documentos", [])),
                "adjuntos": (lic.get("adjuntos") or {}).get("estado"),
                "hallazgos_registrados": len(self.registro.hallazgos(codigo)),
            })
        return salida

    # --- Caso abierto -----------------------------------------------------------------
    def _guardar(self, clave: str, valor: str):
        self.db.execute("INSERT OR REPLACE INTO conector VALUES (?,?)", (clave, valor))
        self.db.commit()

    def _leer(self, clave: str) -> str | None:
        f = self.db.execute("SELECT valor FROM conector WHERE clave=?", (clave,)).fetchone()
        return f[0] if f else None

    def abrir(self, codigo: str, modo: str) -> dict:
        if modo not in MODOS:
            raise ErrorConector(f"modo debe ser mandante u ofertante, no {modo}.")
        fotos = self.fotos()
        if codigo not in fotos:
            raise ErrorConector(
                f"No hay foto local de {codigo}. Descárgala primero con licitacion_descargar. "
                f"Licitaciones ya descargadas: {', '.join(fotos) or 'ninguna'}.")
        carpeta = fotos[codigo]
        firma = hashlib.sha256((carpeta / "licitacion.json").read_bytes()).hexdigest()
        resumen_f0 = None
        if self._leer(f"firma:{codigo}") != firma:          # foto nueva o cambiada: F0 y F2
            resumen_f0 = self.indice.ingerir_foto(codigo, carpeta)
            self.registro.guardar_candidatos(codigo, candidatos_itemizado_eett(self.indice, codigo))
            self._guardar(f"firma:{codigo}", firma)
        self._guardar("caso", codigo)
        self._guardar("modo", modo)
        self._guardar(f"modo:{codigo}", modo)
        h = self.herramientas()
        ficha = json.loads(h("licitacion_ver", {"seccion": "resumen"}))
        candidatos = self._candidatos(codigo)
        return {
            "caso": codigo, "modo": modo, "ficha": ficha,
            "documentos": self.indice.documentos(codigo),
            "ingesta": resumen_f0 or "ya indexada",
            "candidatos": candidatos,
            "hallazgos_registrados": len(self.registro.hallazgos(codigo)),
            "instrucciones_del_modo": SYSTEM_MODO[modo],
            "siguiente_paso": (
                "Resuelve cada candidato abierto (hallazgo_registrar o candidato_descartar) y "
                "busca otros problemas con docs_buscar y docs_leer_pagina. Pide en paralelo las "
                "lecturas que no dependen entre sí. Al terminar, usa hallazgos_ver y entrega un "
                "resumen corto: los hallazgos quedan pendientes de aprobación humana."),
        }

    # --- Mercado Público (red, solo lectura, vía extractor/red.py) ---------------------
    def buscar(self, args: dict) -> dict:
        from extractor.busqueda import ErrorBusqueda, buscar
        campos = ("palabras", "texto", "region", "comunas", "zona", "estado", "tipo", "categoria",
                  "rubros", "comprador", "garantias", "presupuesto_publicado", "cierre", "desde",
                  "hasta", "monto_min_clp", "monto_max_clp", "orden", "max_resultados")
        kwargs = {k: args[k] for k in campos if args.get(k) not in (None, "", [])}
        try:
            r = buscar(**kwargs, obtener=self._post, obtener_get=self._get)
        except ErrorBusqueda as e:
            raise ErrorConector(str(e)) from e
        descargadas = set(self.fotos())
        for x in r["resultados"]:
            x["ya_descargada"] = x["codigo"] in descargadas
        r["siguiente_paso"] = ("Muestra al usuario las candidatas (código, nombre, organismo, monto, "
                               "cierre). Para revisar una: licitacion_descargar y luego caso_abrir.")
        return r

    def descargar(self, codigo: str) -> dict:
        from extractor.foto import ErrorExtraccion, extraer
        from extractor.normalizar import CODIGO
        if not CODIGO.match(codigo or ""):
            raise ErrorConector(f"«{codigo}» no es un código de licitación (ej. 6-36-LP26).")
        try:
            foto = extraer(codigo, self.dir_descargas, obtener=self._get)
        except ErrorExtraccion as e:
            raise ErrorConector(f"No se pudo descargar {codigo}: {e}") from e
        return {"codigo": codigo, "nombre": foto.get("nombre"), "estado": foto.get("estado"),
                "mandante": foto.get("mandante"), "monto_estimado_clp": foto.get("monto_estimado_clp"),
                "fechas": foto.get("fechas"), "discrepancias": foto.get("discrepancias"),
                "tiempo_ms": foto.get("tiempo_extraccion_ms"),
                "adjuntos": (foto.get("adjuntos") or {}).get("estado"),
                "siguiente_paso": (
                    "Abre la licitación con caso_abrir. Las bases y EETT (adjuntos) no se bajan "
                    "solas: Mercado Público pide un CAPTCHA. Si el usuario las quiere, que corra "
                    f"«python -m extractor adjuntos {codigo}» con la extensión ccpgpt de Chrome.")}

    def _candidatos(self, codigo: str) -> list[dict]:
        filas = self.db.execute("SELECT datos_json, estado FROM candidatos WHERE caso_id=?",
                                (codigo,)).fetchall()
        return [{**json.loads(d), "estado": e} for d, e in filas]

    def caso(self) -> tuple[str, str]:
        codigo, modo = self._leer("caso"), self._leer("modo")
        if not codigo:
            raise ErrorConector("No hay licitación abierta. Usa casos_listar y luego caso_abrir.")
        return codigo, modo

    def herramientas(self) -> Herramientas:
        codigo, modo = self.caso()
        return Herramientas(codigo, modo, self.indice, self.registro)

    def revision(self) -> dict:
        codigo, modo = self.caso()
        cands = self._candidatos(codigo)
        return {"caso": codigo, "modo": modo,
                "hallazgos": self.registro.hallazgos(codigo),
                "candidatos": {e: [c["id"] for c in cands if c["estado"] == e]
                               for e in ("abierto", "hallazgo", "descartado")},
                "nota": "Todos los hallazgos están pendientes: una persona los aprueba o descarta."}


HERRAMIENTAS_CASO = [h["name"] for h in herramientas_disponibles()]
