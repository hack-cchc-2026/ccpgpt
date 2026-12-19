"""Expedientes del SEIA guardados en local y su búsqueda. Dos formas de llenarlo:

- Asistida (funciona hoy): una persona abre las páginas en su navegador, las guarda y se importan.
- En línea (apagada, ver sea/red.py): el mismo resultado, consultando el SEIA.
"""
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from sea import red
from sea.expediente import BASE, leer_documentos, leer_ficha

_log = logging.getLogger(__name__)

URL_BUSCADOR = BASE + "/busqueda/buscarProyecto.php"


def carpeta() -> Path:
    raiz = os.environ.get("RASTREADOR_DATOS") or Path(__file__).resolve().parents[1] / "datos"
    return Path(raiz) / "seia"


def validar_id(ide) -> str:
    """Acepta el número o el enlace del expediente."""
    m = re.search(r"(?:id_expediente|idExpediente)=(\d+)", str(ide)) or re.fullmatch(r"\s*(\d{1,12})\s*", str(ide))
    if not m:
        raise red.ErrorSeia(f"«{ide}» no es un expediente del SEIA. Usa el número o el enlace que trae id_expediente=.")
    return m[1]


def urls(ide: str) -> dict:
    return {"ficha": f"{BASE}/expediente/expediente.php?id_expediente={ide}&modo=ficha",
            "documentos": f"{BASE}/expediente/xhr_documentos.php?id_expediente={ide}"}


def _decodificar(b: bytes) -> str:
    """El servidor usa ISO-8859-1; el navegador puede guardar en UTF-8."""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1")


def _guardar(ide: str, ficha: dict | None, docs: dict | None, origen: str, dir_: Path) -> dict:
    ruta = dir_ / f"{ide}.json"
    previo = {}
    if ruta.exists():
        try:
            cargado = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(cargado, dict):
                previo = cargado
        except (ValueError, OSError) as e:
            _log.warning("Se sobrescribe %s dañado al guardar expediente %s: %s", ruta.name, ide, e)
    exp = {**previo, "id_expediente": ide, "url": urls(ide)["ficha"], "origen": origen,
           "fecha_captura": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    if ficha:
        exp.update({k: v for k, v in ficha.items() if k != "id_expediente"})
    if docs:
        exp.update(docs)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(exp, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)
    return exp


def importar(ide, archivos, dir_: Path | None = None) -> dict:
    """Lee páginas guardadas desde el navegador. Reconoce sola cuál es la ficha y cuál la de documentos."""
    ide, ficha, docs = validar_id(ide), None, None
    for a in archivos:
        t = _decodificar(Path(a).read_bytes())
        if red.es_bloqueo(t):
            raise red.ErrorSeia(f"{Path(a).name} es la página de bloqueo del SEIA, no el expediente. Ábrelo de nuevo.")
        d, f = leer_documentos(t), leer_ficha(t)
        tiene_docs = bool(d["hitos"] or d["documentos"])
        tiene_ficha = bool(f["nombre"])
        if not tiene_docs and not tiene_ficha:
            raise red.ErrorSeia(f"{Path(a).name} no parece la ficha ni los documentos de un expediente del SEIA.")
        if tiene_ficha:
            if f["id_expediente"] and f["id_expediente"] != ide:
                raise red.ErrorSeia(f"{Path(a).name} es del expediente {f['id_expediente']}, no del {ide}.")
            ficha = f
        if tiene_docs:
            duenos = set(re.findall(r"(?:EIA|DIA)_(\d+)_DOC|admin_seia_web/archivos/(\d+)_", t))
            duenos = {x for par in duenos for x in par if x}
            if duenos and ide not in duenos:
                raise red.ErrorSeia(f"{Path(a).name} es del expediente {', '.join(sorted(duenos))}, no del {ide}.")
            docs = d
    if not ficha and not docs:
        raise red.ErrorSeia("No se indicó ninguna página guardada.")
    return _guardar(ide, ficha, docs, "guardado desde el navegador", dir_ or carpeta())


def descargar(ide, dir_: Path | None = None, pedir=red.pedir) -> dict:
    ide, dir_ = validar_id(ide), dir_ or carpeta()
    u = urls(ide)
    ficha = leer_ficha(pedir(u["ficha"][len(BASE):], None, dir_))
    docs = leer_documentos(pedir(u["documentos"][len(BASE):], None, dir_))
    if not ficha["nombre"]:
        raise red.ErrorSeia(f"No pude leer la ficha del expediente {ide}: el sitio puede haber cambiado.")
    return _guardar(ide, ficha, docs, "consulta en línea", dir_)


def buscar_en_linea(nombre: str, dir_: Path | None = None, pedir=red.pedir) -> list[dict]:
    t = pedir("/busqueda/buscarProyectoResumenAction.php",
              {"nombre": nombre, "_paginador_refresh": "1", "_paginador_fila_actual": "1", "offset": "1", "limit": "100"},
              dir_ or carpeta())
    try:
        filas = json.loads(t)["data"] or []
    except (ValueError, KeyError) as e:
        raise red.ErrorSeia("No pude leer la respuesta del buscador del SEIA: puede haber cambiado.") from e
    return [{"id_expediente": x["EXPEDIENTE_ID"], "nombre": x["EXPEDIENTE_NOMBRE"], "forma": x.get("WORKFLOW_DESCRIPCION"),
             "estado": x.get("ESTADO_PROYECTO"), "titular": x.get("TITULAR"), "region": x.get("REGION_NOMBRE"),
             "comuna": x.get("COMUNA_NOMBRE"), "fecha_presentacion": x.get("FECHA_PRESENTACION_FORMAT")} for x in filas]


def leer(ide, dir_: Path | None = None) -> dict | None:
    ruta = (dir_ or carpeta()) / f"{validar_id(ide)}.json"
    if not ruta.exists():
        return None
    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        raise red.ErrorSeia(
            f"El archivo del expediente {ruta.name} está dañado o ilegible. Reimpórtalo con «python -m sea importar»."
        ) from e
    if not isinstance(data, dict):
        raise red.ErrorSeia(
            f"El archivo del expediente {ruta.name} tiene formato inválido. Reimpórtalo con «python -m sea importar»."
        )
    return data


def guardados(dir_: Path | None = None) -> list[dict]:
    salida = []
    for r in sorted((dir_ or carpeta()).glob("[0-9]*.json")):
        try:
            data = json.loads(r.read_text(encoding="utf-8"))
        except (ValueError, OSError) as e:
            _log.warning("Se omite expediente SEIA dañado %s: %s", r.name, e)
            continue
        if not isinstance(data, dict) or not data.get("id_expediente"):
            _log.warning("Se omite expediente SEIA inválido %s.", r.name)
            continue
        salida.append(data)
    return salida
