"""Riesgo de que una licitación de obras quede desierta (modelo M7, regresión logística).

Solo usa la librería estándar. Uso desde código:

    from modelos.riesgo_desierta.predecir import predecir_riesgo
    predecir_riesgo("1019-86-LE24", monto=45_000_000, moneda="CLP", institucion="SERVIU")

Uso por consola:

    python -m modelos.riesgo_desierta.predecir 1019-86-LE24 45000000 --institucion SERVIU

El resultado es un semáforo de riesgo, no una predicción: la tasa base es ~1% y el modelo
discrimina débilmente (ROC-AUC 0,64 en 2024-2025). Ver advertencia sobre el monto en el README.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "modelo"
INSTITUCIONES = {"MOP", "SERVIU", "MINVU Subsecretaría", "Otra"}


@dataclass
class ResultadoRiesgo:
    licitacion: str
    probabilidad: float          # probabilidad estimada de quedar desierta
    veces_tasa_base: float       # probabilidad / tasa base de entrenamiento
    nivel: str                   # bajo, medio o alto
    unidad: str
    unidad_conocida: bool        # False: la unidad no está en el historial y se usa la tasa base
    contribuciones: dict         # aporte de cada variable al logit (log-odds)


@lru_cache(maxsize=1)
def _modelo() -> dict:
    return json.loads((CARPETA / "modelo_m7.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _historial() -> dict:
    with open(CARPETA / "historial_unidades.csv", encoding="utf-8") as f:
        return {r["unidad"]: (int(r["n_resueltas"]), int(r["desiertas"])) for r in csv.DictReader(f)}


def probabilidad(x: dict) -> tuple[float, dict]:
    """Probabilidad a partir de las variables en su escala original (sin estandarizar)."""
    m = _modelo()
    coef, est = m["coeficientes"], m["estandarizacion"]
    z = dict(x)
    for k, v in est.items():
        z[k] = (z[k] - v["media"]) / v["desv"]
    contrib = {k: coef[k] * z[k] for k in coef if k != "const"}
    logit = coef["const"] + sum(contrib.values())
    if not math.isfinite(logit):
        raise ValueError("El logit calculado no es finito; revisa las variables de entrada.")
    logit_acotado = max(-30.0, min(30.0, logit))
    return 1.0 / (1.0 + math.exp(-logit_acotado)), contrib


def unidad_de(codigo: str) -> str:
    """La unidad de compra es el prefijo del código: «1019» en «1019-86-LE24»."""
    return codigo.strip().split("-")[0]


def predecir_riesgo(codigo: str, monto: float | None, moneda: str | None = "CLP",
                    institucion: str = "Otra") -> ResultadoRiesgo:
    """Calcula la probabilidad de desierta para una licitación.

    codigo: código de Mercado Público (define la unidad de compra y su historial).
    monto: presupuesto publicado, en la moneda indicada. None si no se publica.
    moneda: "CLP" o cualquier otra («CLF», «USD»…), que el modelo trata como «otra moneda».
    institucion: "MOP", "SERVIU", "MINVU Subsecretaría" u "Otra".
    """
    if institucion not in INSTITUCIONES:
        raise ValueError(f"institucion debe ser una de {sorted(INSTITUCIONES)}")
    if monto is not None:
        if isinstance(monto, bool) or not isinstance(monto, (int, float)):
            raise ValueError("monto debe ser numérico o None.")
        if not math.isfinite(monto):
            raise ValueError("monto debe ser un número finito.")
        if monto < 0:
            raise ValueError("monto no puede ser negativo.")
    m = _modelo()
    A, P0 = m["historial"]["A"], m["historial"]["P0"]

    unidad = unidad_de(codigo)
    n, des = _historial().get(unidad, (0, 0))
    x = {
        "hist_tasa_unidad": (des + A * P0) / (n + A),
        "log_hist_n": math.log(n + 1),
    }
    moneda_norm = (moneda or "CLP").strip().upper() or "CLP"
    otra_moneda = moneda_norm != "CLP"
    if otra_moneda or monto is None or monto == 0:
        x["log10_monto_clp"] = m["imputacion_log10_monto_otra_moneda"]
    else:
        x["log10_monto_clp"] = math.log10(monto)
    x["institucion_SERVIU"] = 1.0 if institucion == "SERVIU" else 0.0
    x["tramo_monto_Otra moneda"] = 1.0 if otra_moneda else 0.0
    x["tramo_monto_<5"] = 1.0 if (not otra_moneda and monto is not None and 0 < monto <= 5_000_000) else 0.0
    p, contrib = probabilidad(x)
    veces = p / P0
    nivel = "alto" if veces >= 2 else "medio" if veces >= 1.2 else "bajo"
    return ResultadoRiesgo(codigo, round(p, 5), round(veces, 2), nivel, unidad, unidad in _historial(),
                           {k: round(v, 4) for k, v in contrib.items()})


def main() -> None:
    ap = argparse.ArgumentParser(description="Riesgo de licitación desierta (modelo M7)")
    ap.add_argument("codigo")
    ap.add_argument("monto", type=float, nargs="?")
    ap.add_argument("--moneda", default="CLP")
    ap.add_argument("--institucion", default="Otra", choices=sorted(INSTITUCIONES))
    a = ap.parse_args()
    r = predecir_riesgo(a.codigo, a.monto, a.moneda, a.institucion)
    print(json.dumps(asdict(r), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
