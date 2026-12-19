"""Riesgo de que una licitación de obras quede desierta, contando también las sin ofertas (modelo M8).

Solo librería estándar. Se entrena con entrenar.py; el semáforo del chat sigue usando M7 (predecir.py),
que estima otra cosa: ver «M7 y M8» en el README.

    python -m modelos.riesgo_desierta.predecir_m8 966131-1-LP24 80000000 --organismo "I Municipalidad de Castro"
"""
import argparse
import csv
import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "modelo"
NIVELES = ((1.5, "alto"), (1.1, "medio"), (0.0, "bajo"))      # veces la tasa base


@lru_cache(maxsize=1)
def _modelo() -> dict:
    return json.loads((CARPETA / "modelo_m8.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _unidades() -> dict[str, tuple[int, int]]:
    with open(CARPETA / "historial_unidades_m8.csv", encoding="utf-8") as f:
        return {r["unidad"]: (int(r["n_resueltas"]), int(r["desiertas"])) for r in csv.DictReader(f)}


def institucion(nombre: str | None) -> str:
    n = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().upper()
    if "OBRAS PUBLICAS" in n:
        return "MOP"
    if re.search(r"VIVIENDA Y URBANI|SERVIU", n):
        return "SERVIU"
    if "MUNICIPALIDAD" in n:
        return "Municipalidad"
    return "Otra"


def probabilidad(x: dict) -> float:
    """Desde las variables ya transformadas (las de verificacion_m8.csv)."""
    c = _modelo()["coeficientes"]
    z = c["const"] + sum(v * x.get(k, 0.0) for k, v in c.items() if k != "const")
    return 1 / (1 + math.exp(-z))


def predecir_desierta(codigo: str, presupuesto_clp: float | None, organismo: str | None = None) -> dict:
    """presupuesto_clp: el publicado, en pesos; None si no se publicó. organismo: nombre del comprador."""
    m = re.fullmatch(r"(\d{1,7})-\d{1,5}-([A-Z][A-Z0-9])\d{2}", codigo.strip().upper())
    if not m:
        raise ValueError(f"«{codigo}» no es un código de licitación (ej. 6-36-LP26).")
    if presupuesto_clp is not None and not (math.isfinite(presupuesto_clp) and presupuesto_clp > 0):
        raise ValueError("El presupuesto debe ser un monto positivo en pesos, o None si no se publicó.")
    mod = _modelo()
    a, p0, esc = mod["historial"]["A"], mod["historial"]["P0"], mod["estandarizacion"]
    n, k = _unidades().get(m[1], (0, 0))
    crudas = {"tasa_unidad": (k + a * p0) / (n + a), "log_n_unidad": math.log1p(n),
              "log10_monto": math.log10(presupuesto_clp) if presupuesto_clp else mod["mediana_log10_monto"]}
    x = {c: (v - esc[c]["media"]) / esc[c]["desv"] for c, v in crudas.items()}
    x["sin_presupuesto"] = float(presupuesto_clp is None)
    x[f"institucion_{institucion(organismo)}"] = 1.0
    x[f"tipo_{m[2]}" if f"tipo_{m[2]}" in mod["coeficientes"] or m[2] == "LE" else "tipo_otro"] = 1.0
    p = probabilidad(x)
    return {"licitacion": codigo, "probabilidad": round(p, 4), "tasa_base": round(p0, 4),
            "veces_tasa_base": round(p / p0, 2), "nivel": next(t for v, t in NIVELES if p / p0 >= v),
            "unidad": m[1], "historial_unidad": {"resueltas": n, "desiertas": k}, "modelo": mod["nombre"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("codigo")
    ap.add_argument("presupuesto", type=float, nargs="?")
    ap.add_argument("--organismo")
    a = ap.parse_args()
    print(json.dumps(predecir_desierta(a.codigo, a.presupuesto, a.organismo), ensure_ascii=False, indent=2))
