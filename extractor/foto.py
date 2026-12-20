"""Arma la foto local de una licitación: fotos/<codigo>/licitacion.json + crudo/.

La foto es la frontera entre red y no red: todo lo que viene después (F0 a F5 y las
herramientas del LLM) lee solo la foto. Cada fuente queda con URL, estado, bytes,
milisegundos y sha256, y su respuesta cruda en crudo/ (no se sube al repositorio).

Precedencia: la ficha pública manda (es lo que ve el ofertante); OCDS completa lo que la
ficha no trae. Cuando las dos traen un dato distinto se guarda en «discrepancias» con
ambos valores, sin elegir en silencio.
"""
import hashlib
import json
import os
import re
import shutil
import time
from datetime import date
from pathlib import Path
from typing import Callable

from extractor import ficha as ficha_mp
from extractor import ocds
from extractor.moneda import obtener_uf
from extractor.normalizar import (CODIGO, codigo_moneda, comparable,
                                  tipo_licitacion, tipo_mandante)
from agente.ingesta.pii import tapar_contactos
from extractor.red import ErrorRed, Respuesta, get

FUENTE = "Mercado Público: ficha pública + API OCDS de ChileCompra"
TIPOS_DOC = {"bases_administrativas": "BA", "eett": "ET", "itemizado": "IT",
             "laminas": "LA", "otro": "OT"}
# Lo que hoy lee agente/ingesta: PDF (con OCR si es escaneado), Word .docx e itemizado en CSV/Excel (.xlsx).
# .xls antiguo, .doc antiguo, planos .dwg e imágenes todavía no: quedan omitidos con aviso.
# El itemizado llega como planilla o como PDF/DOCX (la ingesta indexa estos como páginas).
EXTENSIONES = {"itemizado": {".csv", ".xlsx", ".pdf", ".docx"}}
EXTENSION_POR_DEFECTO = {".pdf", ".docx"}
ADJUNTOS_MOTIVO = ("Los adjuntos (bases, EETT, itemizado) no están en la foto. Para traerlos, pide "
                   "al usuario que corra «python -m extractor adjuntos CODIGO»: se le abre el "
                   "listado en su navegador, él resuelve el CAPTCHA y pulsa «Descargar "
                   "seleccionados», y el sistema los registra solo. Tú no puedes descargarlos.")


class ErrorExtraccion(Exception):
    """sin_conexion=True: Mercado Público no respondió (error de su lado o de la red)."""

    def __init__(self, mensaje: str, sin_conexion: bool = False):
        super().__init__(mensaje)
        self.sin_conexion = sin_conexion

    """Ninguna fuente devolvió la licitación."""


def _sin_contactos(obj):
    """Quita correos y teléfonos que vengan dentro de textos libres (cláusulas, glosas)."""
    if isinstance(obj, str):
        # Teléfonos fijos (+56 2 …, +56 65 …) y móviles, correos y RUT; los códigos BIP y de
        # Mercado Público se respetan (misma regla que la ingesta).
        return tapar_contactos(obj)
    if isinstance(obj, list):
        return [_sin_contactos(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _sin_contactos(v) for k, v in obj.items()}
    return obj


def _consultar(nombre: str, url: str, obtener, crudo: dict[str, bytes], archivo: str,
               leer: Callable[[bytes], dict | None]) -> tuple[dict | None, dict]:
    registro = {"fuente": nombre, "url": url, "estado": "error", "http": None, "ms": None,
                "bytes": None, "sha256": None, "archivo_crudo": None, "error": None}
    try:
        r: Respuesta = obtener(url)
    except ErrorRed as e:
        registro["error"] = str(e)
        return None, registro
    crudo[archivo] = r.cuerpo          # se escribe a disco solo si la extracción resulta (A08-10)
    registro.update(http=r.estado, ms=r.ms, bytes=len(r.cuerpo), sha256=r.sha256,
                    archivo_crudo=f"crudo/{archivo}")
    datos = leer(r.cuerpo) if r.estado == 200 else None
    registro["estado"] = "ok" if datos else ("no_encontrada" if r.estado in (200, 404)
                                             else "error")
    if r.estado not in (200, 404):
        registro["error"] = f"HTTP {r.estado}"
    return datos, registro


def _discrepancias(fic: dict | None, ten: dict | None) -> list[dict]:
    if not fic or not ten:
        return []
    pares = [("nombre", fic.get("nombre"), ten.get("nombre")),
             ("monto_estimado_clp", fic.get("monto_estimado_clp"), ten.get("monto_estimado_clp")),
             # En UF/USD el monto en CLP es None en ambas: se comparan el monto y la moneda de origen.
             ("monto_estimado_original", fic.get("monto_estimado_original"),
              ten.get("monto_estimado_original")),
             ("moneda_codigo", fic.get("moneda_codigo"), ten.get("moneda_codigo")),
             ("estado", fic.get("estado"), re.sub(r"^\d+-", "", ten.get("estado") or ""))]
    pares += [(f"fechas.{k}", fic["fechas"].get(k), v) for k, v in ten["fechas"].items()]
    salida = []
    def distintos(a, b) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b)) > 0.005      # 6559 y 6559.0 son lo mismo
        return comparable(a) != comparable(b)

    for campo, a, b in pares:
        if a is not None and b not in (None, "") and distintos(a, b):
            salida.append({"campo": campo, "ficha": a, "ocds": b,
                           "se_usa": "ficha", "nota": "Las fuentes oficiales no coinciden."})
    return salida


def _ficha_anterior(dir_foto: Path, codigo: str, ten: dict) -> dict | None:
    """Ficha ya guardada, para no perder garantías, criterios ni requisitos (OCDS no los trae) cuando hoy
    falla solo la ficha. El estado y las fechas, que cambian, salen de OCDS si las tiene."""
    try:
        html = (dir_foto / "crudo" / "ficha.html").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fic = ficha_mp.leer(html, codigo)
    if fic:
        fic["estado"] = ten.get("estado") or fic.get("estado")
        fic["fechas"] = {**fic["fechas"], **{k: v for k, v in ten["fechas"].items() if v}}
    return fic


def _omitida(nombre: str, url: str, motivo: str, **extra) -> tuple[None, dict]:
    return None, {"fuente": nombre, "url": url, "estado": "omitida", "http": None, "ms": None,
                  "bytes": None, "sha256": None, "archivo_crudo": None, "error": None,
                  "motivo": motivo, **extra}


def _reutilizada(nombre: str, url: str, cuerpo: bytes, crudo: dict[str, bytes], archivo: str,
                 leer: Callable[[bytes], dict | None], origen: str) -> tuple[dict | None, dict]:
    datos = leer(cuerpo)
    crudo[archivo] = cuerpo
    return datos, {"fuente": nombre, "url": url, "estado": "ok" if datos else "no_encontrada",
                   "http": None, "ms": 0, "bytes": len(cuerpo),
                   "sha256": hashlib.sha256(cuerpo).hexdigest(), "archivo_crudo": f"crudo/{archivo}",
                   "error": None, "reutilizada": origen}


def extraer(codigo: str, dir_fotos: Path, obtener=get, hoy: date | None = None, *,
            paralelo: bool = False, omitir: dict[str, dict] | None = None,
            reusar: dict[str, bytes] | None = None, reusar_origen: str = "caché local") -> dict:
    """Descarga la licitación y escribe fotos/<codigo>/licitacion.json. Devuelve la foto.

    Opciones del historial del análisis de cliente; apagadas, la foto se baja como siempre:
    - paralelo: la ficha (www.mercadopublico.cl) se pide en otro hilo mientras se piden las de
      OCDS (api.mercadopublico.cl). Cada dominio respeta su propio turno en red.py.
    - omitir: {"ocds_award": {"motivo": ..., ...}}: esa consulta no se hace y su registro en
      «fuentes» queda con estado «omitida», el motivo y los datos extra que se pasen.
    - reusar: {"ocds_tender.json": bytes, ...}: crudos OCDS ya bajados que no se vuelven a pedir
      (la ficha nunca se reutiliza: la foto debe traer la ficha al día y su crudo, que usan los
      adjuntos)."""
    codigo = codigo.strip().upper()
    if not CODIGO.match(codigo):
        raise ValueError(f"Código con formato inesperado: {codigo} (ej. 6-36-LP26)")
    dir_foto = Path(dir_fotos) / codigo
    crudo: dict[str, bytes] = {}

    t0 = time.monotonic()
    url_ficha = ficha_mp.URL.format(codigo)
    omitir, reusar = omitir or {}, reusar or {}

    def pedir_ficha():
        return _consultar("ficha_publica", url_ficha, obtener, crudo, "ficha.html",
                          lambda b: ficha_mp.leer(b.decode("utf-8", "replace"), codigo))

    def pedir_ocds(nombre, url, archivo, leer):
        if nombre in omitir:
            return _omitida(nombre, url, **omitir[nombre])
        if archivo in reusar:
            return _reutilizada(nombre, url, reusar[archivo], crudo, archivo, leer, reusar_origen)
        return _consultar(nombre, url, obtener, crudo, archivo, leer)

    if paralelo:
        # Un hilo simple y no ThreadPoolExecutor: este rechaza tareas mientras el intérprete se
        # cierra, y el historial corre en hilos de fondo que pueden seguir hasta ese momento.
        import threading
        res: dict = {}

        def hilo():
            try:
                res["ficha"] = pedir_ficha()
            except BaseException as e:      # noqa: BLE001 — se relanza en el hilo que llama
                res["error"] = e
        h = threading.Thread(target=hilo, name=f"ficha-{codigo}", daemon=True)
        h.start()
        ten, f2 = pedir_ocds("ocds_tender", ocds.url_tender(codigo), "ocds_tender.json", ocds.leer_tender)
        adj, f3 = pedir_ocds("ocds_award", ocds.url_award(codigo), "ocds_award.json", ocds.leer_award)
        h.join()
        if "error" in res:
            raise res["error"]
        fic, f1 = res["ficha"]
    else:
        fic, f1 = pedir_ficha()
        ten, f2 = pedir_ocds("ocds_tender", ocds.url_tender(codigo), "ocds_tender.json", ocds.leer_tender)
        adj, f3 = pedir_ocds("ocds_award", ocds.url_award(codigo), "ocds_award.json", ocds.leer_award)
    if not fic and not ten:
        sin_conexion = f1["estado"] == "error" and f2["estado"] == "error"
        detalle = "; ".join(x["error"] for x in (f1, f2) if x.get("error"))
        # el mensaje llega tal cual a la constructora (expediente, copiloto): en palabras simples
        if sin_conexion:
            mensaje = (f"No pudimos conectarnos con Mercado Público para traer {codigo}. "
                       f"Intenta de nuevo en unos minutos" + (f" (detalle: {detalle})." if detalle else "."))
        elif f1["estado"] == "no_encontrada" and f2["estado"] == "no_encontrada":
            mensaje = f"Mercado Público no tiene una licitación con el código {codigo}. Revisa que esté bien escrito."
        else:
            mensaje = (f"Mercado Público no entregó los datos de {codigo} (ficha: {f1['estado']}, OCDS: {f2['estado']})"
                       + (f": {detalle}" if detalle else "."))
        raise ErrorExtraccion(mensaje, sin_conexion=sin_conexion)
    if not fic and f1["estado"] == "error":
        fic = _ficha_anterior(dir_foto, codigo, ten)
        if fic:
            f1["reutilizada"] = "la ficha descargada antes: Mercado Público no entregó la de hoy"
    fic, ten = fic or {"fechas": {}}, ten or {"fechas": {}}

    def primero(campo):
        return fic.get(campo) if fic.get(campo) is not None else ten.get(campo)

    mandante = primero("mandante")
    fechas = {**{k: v for k, v in ten["fechas"].items() if v},
              **{k: v for k, v in fic["fechas"].items() if v}}
    fecha_hoy = (hoy or date.today()).isoformat()
    # Monto y moneda salen juntos de UNA fuente (la ficha si trae monto; si no, OCDS): mezclar
    # la moneda de una con el monto de la otra guardaba UF como si fueran pesos.
    fuente_monto = fic if fic.get("monto_estimado_original") is not None else (
        ten if ten.get("monto_estimado_original") is not None else fic)
    otra = ten if fuente_monto is fic else fic
    moneda_texto = fuente_monto.get("moneda") or (
        otra.get("moneda") if fuente_monto.get("moneda_codigo") is None else None)
    moneda_cod = fuente_monto.get("moneda_codigo") or codigo_moneda(moneda_texto)
    monto_original = fuente_monto.get("monto_estimado_original")
    monto_clp = fuente_monto.get("monto_estimado_clp")
    conversion_moneda = None
    if monto_clp is None and monto_original is not None and moneda_cod == "CLF":
        uf = obtener_uf(fechas.get("publicacion") or fecha_hoy, obtener=obtener)
        if uf is not None:
            monto_clp = round(monto_original * uf["valor_uf_clp"])
            conversion_moneda = {**uf, "monto_original": monto_original}

    if adj and adj.get("adjudicaciones"):
        for a in adj["adjudicaciones"]:
            if (a.get("monto_clp") is None and a.get("monto_original") is not None
                    and a.get("moneda_codigo") == "CLF"):
                uf_adj = obtener_uf(a.get("fecha") or fecha_hoy, obtener=obtener)
                if uf_adj is not None:
                    a["monto_clp"] = round(a["monto_original"] * uf_adj["valor_uf_clp"])
                    a["conversion_moneda"] = {**uf_adj, "monto_original": a["monto_original"]}

    previa = dir_foto / "licitacion.json"
    documentos = (json.loads(previa.read_text(encoding="utf-8")).get("documentos", [])
                  if previa.exists() else [])
    foto = {
        "codigo": codigo,
        "fuente": FUENTE,
        "fecha_descarga": fecha_hoy,
        "url_ficha": url_ficha,
        "nombre": primero("nombre"),
        "descripcion": primero("descripcion"),
        "estado": primero("estado"),
        "mandante": mandante,
        "mandante_id_mp": ten.get("mandante_id"),
        "unidad_compra": fic.get("unidad_compra"),
        "tipo_mandante": tipo_mandante(mandante),
        "tipo_licitacion": tipo_licitacion(codigo),
        "tipo_texto": fic.get("tipo_texto") or ten.get("metodo"),
        "region": fic.get("region"),
        "comuna": fic.get("comuna"),
        "monto_estimado_clp": monto_clp,
        "monto_estimado_original": monto_original,
        "monto_publicado": monto_clp is not None or monto_original is not None,
        "moneda": moneda_texto,
        "moneda_codigo": moneda_cod,
        "conversion_moneda": conversion_moneda,
        "fechas": fechas,
        "fechas_otras": fic.get("fechas_otras", []),
        "items": fic.get("items") or ten.get("items", []),
        "criterios_evaluacion": fic.get("criterios_evaluacion", []),
        "garantias": fic.get("garantias", []),
        "requisitos_oferta": fic.get("requisitos_oferta", {}),
        "clausulas": fic.get("clausulas", []),
        "condiciones": {k: fic.get(k) for k in (
            "estimacion_base", "financiamiento", "tipo_contratacion", "ambito", "tipo_gasto",
            "codigo_safi", "plazos_pago", "subcontratacion", "contrato_renovacion",
            "toma_razon", "etapas_apertura", "publicidad_ofertas", "readjudicacion")},
        "reclamos_pago_12m": fic.get("reclamos_pago_12m"),
        "demandas_tdcp": fic.get("demandas_tdcp"),
        "adjudicacion": adj,
        "campos_ficha": fic.get("campos", []),
        "discrepancias": _discrepancias(fic if fic.get("codigo") else None,
                                        ten if ten.get("codigo") else None),
        "fuentes": [f1, f2, f3],
        "tiempo_extraccion_ms": int((time.monotonic() - t0) * 1000),
        "adjuntos": {"estado": "pendiente_humano" if not documentos else "registrados",
                     "registrados": len(documentos),
                     "motivo": ADJUNTOS_MOTIVO if not documentos else None,
                     "url_ficha": url_ficha},
        "documentos": documentos,
    }
    foto = _sin_contactos(foto)
    # Recién aquí se toca el disco, y cada archivo se reemplaza entero (os.replace): una
    # extracción fallida no deja carpetas sueltas ni pisa los crudos de una foto válida.
    dir_crudo = dir_foto / "crudo"
    dir_crudo.mkdir(parents=True, exist_ok=True)
    for archivo, cuerpo in crudo.items():
        _escribir_atomico(dir_crudo / archivo, cuerpo)
    _escribir_atomico(previa, json.dumps(foto, ensure_ascii=False, indent=1).encode("utf-8"))
    return foto


def _escribir_atomico(destino: Path, datos: bytes) -> None:
    tmp = destino.with_name(destino.name + ".tmp")
    tmp.write_bytes(datos)
    os.replace(tmp, destino)


def adjuntar(codigo: str, ruta: Path, tipo: str, dir_fotos: Path,
             nombre_original: str | None = None, origen: str = "descarga_humana") -> dict:
    """Registra un adjunto bajado por una persona: lo copia a la foto con su sha256."""
    codigo, ruta = codigo.strip().upper(), Path(ruta)
    if not CODIGO.match(codigo):          # sin esto, «../otra» escapaba de dir_fotos (A08-11)
        raise ValueError(f"Código con formato inesperado: {codigo} (ej. 6-36-LP26)")
    dir_foto = Path(dir_fotos) / codigo
    if not dir_foto.resolve().is_relative_to(Path(dir_fotos).resolve()):
        raise ValueError(f"Código con formato inesperado: {codigo}")
    archivo_foto = dir_foto / "licitacion.json"
    if not archivo_foto.exists():
        raise FileNotFoundError(f"No hay foto de {codigo}: corre primero «extraer».")
    if tipo not in TIPOS_DOC:
        raise ValueError(f"Tipo {tipo} no válido. Usa uno de: {', '.join(TIPOS_DOC)}.")
    ext = ruta.suffix.lower()
    permitidas = EXTENSIONES.get(tipo, EXTENSION_POR_DEFECTO)
    if ext not in permitidas:
        if ext == ".xls":
            raise ValueError("El formato Excel antiguo (.xls) no se puede leer directamente; "
                             "guárdalo como .xlsx o .csv y vuelve a registrarlo.")
        raise ValueError(f"Un documento de tipo {tipo} debe ser {', '.join(sorted(permitidas))}; "
                         f"llegó {ext or 'sin extensión'}. Conviértelo antes de registrarlo.")
    foto = json.loads(archivo_foto.read_text(encoding="utf-8"))
    sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
    for d in foto["documentos"]:
        if d["sha256"] == sha:
            return d                                    # ya registrado: no se duplica
    prefijo = TIPOS_DOC[tipo]
    n = 1 + sum(d["doc_id"].startswith(prefijo + "-") for d in foto["documentos"])
    doc = {"doc_id": f"{prefijo}-{n:02d}", "archivo": f"{prefijo}-{n:02d}{ext}", "tipo": tipo,
           "sha256": sha, "nombre_original": nombre_original or ruta.name,
           "registrado": date.today().isoformat(), "origen": origen}
    shutil.copyfile(ruta, dir_foto / doc["archivo"])
    foto["documentos"].append(doc)
    foto["adjuntos"].update(estado="registrados", registrados=len(foto["documentos"]), motivo=None)
    archivo_foto.write_text(json.dumps(foto, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc
