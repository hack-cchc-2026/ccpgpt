"""Qué expedientes del SEIA corresponden a un proyecto del BIP. El SEIA no publica el código BIP.

confianza: "confirmada" (una persona los unió) | "probable" (calzan nombre y fechas) | "posible" (calza en parte).
"""
import json
from pathlib import Path

from sea import almacen
from sea.red import ErrorSeia

PROBABLE, POSIBLE = 0.85, 0.6


def _ruta(dir_):
    return (dir_ or almacen.carpeta()) / "vinculos.json"


def _leer(dir_) -> dict:
    r = _ruta(dir_)
    return json.loads(r.read_text(encoding="utf-8")) if r.exists() else {}


def vincular(codigo_bip: str, ide: str, dir_: Path | None = None):
    codigo = "".join(c for c in str(codigo_bip).split("-")[0] if c.isdigit())
    if len(codigo) != 8:
        raise ErrorSeia(f"«{codigo_bip}» no es un código BIP (8 dígitos).")
    v = _leer(dir_)
    v[codigo] = sorted({*v.get(codigo, []), almacen.validar_id(ide)})
    _ruta(dir_).parent.mkdir(parents=True, exist_ok=True)
    _ruta(dir_).write_text(json.dumps(v, indent=1), encoding="utf-8")


def buscar_expedientes(codigo_bip, calce, nombres=(), desde=None, hasta=None, dir_: Path | None = None, **_) -> dict:
    """-> {estado, expedientes, aviso}. `calce(nombres, texto)` da de 0 a 1 cuánto del nombre aparece.

    estado "sin_consultar" NO significa que el proyecto no tenga evaluación ambiental: nadie la ha buscado.
    """
    unidos = _leer(dir_).get(codigo_bip, [])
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
