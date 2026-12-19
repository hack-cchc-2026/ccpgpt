"""Qué expedientes del SEIA corresponden a un proyecto del BIP. El SEIA no publica el código BIP.

confianza: "confirmada" (una persona los unió) | "probable" (calzan nombre y fechas) | "posible" (calza en parte).
"""
import json
import logging
import re
from pathlib import Path

from sea import almacen
from sea.red import ErrorSeia

PROBABLE, POSIBLE = 0.85, 0.6
_BIP_RE = re.compile(r"(\d{6,8})(?:-[\dkK])?")    # el BIP tiene códigos de 6, 7 y 8 dígitos
_log = logging.getLogger(__name__)


def _normalizar_bip(codigo_bip) -> str | None:
    limpio = re.sub(r"[.\s]", "", str(codigo_bip or ""))
    m = _BIP_RE.fullmatch(limpio)
    return m.group(1) if m else None


def _ruta(dir_):
    return (dir_ or almacen.carpeta()) / "vinculos.json"


def _leer(dir_) -> dict:
    r = _ruta(dir_)
    if not r.exists():
        return {}
    try:
        data = json.loads(r.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        _log.warning("No se pudo leer %s (archivo dañado): %s", r.name, e)
        return {}
    if not isinstance(data, dict):
        _log.warning("Formato inválido en %s: se esperaba un objeto JSON.", r.name)
        return {}
    return data


def vincular(codigo_bip: str, ide: str, dir_: Path | None = None):
    codigo = _normalizar_bip(codigo_bip)
    if not codigo:
        raise ErrorSeia(f"«{codigo_bip}» no es un código BIP (6 a 8 dígitos, con o sin dígito verificador).")
    v = _leer(dir_)
    existentes = v.get(codigo, [])
    if not isinstance(existentes, list):
        existentes = []
    v[codigo] = sorted({*existentes, almacen.validar_id(ide)})
    ruta = _ruta(dir_)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(v, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def buscar_expedientes(codigo_bip, calce, nombres=(), desde=None, hasta=None, dir_: Path | None = None, **_) -> dict:
    """-> {estado, expedientes, aviso}. `calce(nombres, texto)` da de 0 a 1 cuánto del nombre aparece.

    estado "sin_consultar" NO significa que el proyecto no tenga evaluación ambiental: nadie la ha buscado.
    """
    codigo = _normalizar_bip(codigo_bip) or str(codigo_bip or "")
    vinculos = _leer(dir_)
    unidos = vinculos.get(codigo)
    if not isinstance(unidos, list):
        crudo = vinculos.get(str(codigo_bip or ""))
        unidos = crudo if isinstance(crudo, list) else []
    salida = []
    for e in almacen.guardados(dir_):
        if e["id_expediente"] in unidos:
            salida.append({**e, "confianza": "confirmada", "evidencia": "una persona lo unió a este proyecto"})
            continue
        c = calce(list(nombres), e.get("nombre") or "")
        if c < POSIBLE:
            continue
        ingreso = next((h["fecha"] for h in e.get("hitos", []) if h["fecha"]), None)
        a = int(ingreso[:4]) if ingreso else None
        en_fecha = a is not None and (desde or a) - 3 <= a <= (hasta or a) + 6
        salida.append({**e, "confianza": "probable" if c >= PROBABLE and en_fecha else "posible",
                       "evidencia": "su nombre contiene %d%% del nombre del proyecto%s" % (
                           round(100 * c), "" if en_fecha else "; sin fecha o fuera de los años del BIP")})
    orden = {"confirmada": 0, "probable": 1, "posible": 2}
    salida.sort(key=lambda e: (orden[e["confianza"]], e["id_expediente"]))
    return {"estado": "ok" if salida else "sin_consultar", "expedientes": salida,
            "aviso": None if salida else (
                "No hay expedientes del SEIA guardados para este proyecto; no significa que no existan. "
                f"Búscalo en {almacen.URL_BUSCADOR} y sigue docs/sea.md.")}
