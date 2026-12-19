"""Conversión de UF (CLF) a CLP usando mindicador.cl a través de extractor.red.

Nunca importa librerías de red directamente: toda consulta pasa por `obtener`
(por defecto `extractor.red.get`), lo que mantiene la frontera de red única y
permite pruebas 100% deterministas sin conexión.
"""
import json
import math
import re

from extractor.red import ErrorRed, get

URL_UF = "https://mindicador.cl/api/uf"
_CACHE_UF: dict[str, dict | None] = {}


def _fecha_dmy(fecha_iso: str | None) -> str | None:
    if not fecha_iso:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(fecha_iso).strip())
    if not m:
        return None
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


def _parsear_serie_uf(cuerpo: bytes) -> dict | None:
    try:
        datos = json.loads(cuerpo)
    except (ValueError, TypeError):
        return None
    if not isinstance(datos, dict):
        return None
    serie = datos.get("serie")
    if not isinstance(serie, list) or not serie:
        return None
    primero = serie[0]
    if not isinstance(primero, dict):
        return None
    valor = primero.get("valor")
    fecha = primero.get("fecha")
    if (isinstance(valor, bool) or not isinstance(valor, (int, float))
            or not math.isfinite(valor) or valor <= 0):
        return None
    fecha_iso = str(fecha)[:10] if fecha else None
    return {
        "moneda_origen": "CLF",
        "valor_uf_clp": float(valor),
        "fecha_uf": fecha_iso,
        "fuente": "mindicador.cl",
    }


def obtener_uf(fecha_iso: str | None = None, obtener=get) -> dict | None:
    """Consulta el valor de la UF en CLP para `fecha_iso` (o la última disponible).

    Si la red falla o la respuesta no trae serie válida, devuelve None para que el
    llamador deje `monto_clp` en None en vez de guardar UF como si fueran pesos.
    """
    dmy = _fecha_dmy(fecha_iso)
    clave_cache = dmy or "actual"
    usar_cache = obtener is get
    if usar_cache and clave_cache in _CACHE_UF:
        return _CACHE_UF[clave_cache]

    urls = [f"{URL_UF}/{dmy}", URL_UF] if dmy else [URL_UF]
    resultado = None
    for url in urls:
        try:
            r = obtener(url)
        except ErrorRed:
            continue
        if r.estado != 200:
            continue
        resultado = _parsear_serie_uf(r.cuerpo)
        if resultado is not None:
            break

    if usar_cache and resultado is not None:
        _CACHE_UF[clave_cache] = resultado
    return resultado
