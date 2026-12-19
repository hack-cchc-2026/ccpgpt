"""El predictor del modelo M7 reproduce las probabilidades de statsmodels y responde bien a sus entradas."""
import csv
from pathlib import Path

import pytest

from modelos.riesgo_desierta.predecir import predecir_riesgo, probabilidad, unidad_de

VERIF = Path(__file__).resolve().parents[1] / "modelos" / "riesgo_desierta" / "modelo" / "verificacion_m7.csv"


def test_reproduce_statsmodels():
    with open(VERIF, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    assert len(filas) >= 10
    for r in filas:
        x = {k: float(v) for k, v in r.items() if k != "p_statsmodels"}
        p, _ = probabilidad(x)
        assert p == pytest.approx(float(r["p_statsmodels"]), rel=1e-6)


def test_unidad():
    assert unidad_de("1019-86-LE24") == "1019"


def test_direcciones():
    base = predecir_riesgo("1019-86-LE24", 45_000_000, institucion="MOP").probabilidad
    assert predecir_riesgo("1019-86-LE24", 45_000_000, institucion="SERVIU").probabilidad > base
    assert predecir_riesgo("1019-86-LE24", 450_000_000, institucion="MOP").probabilidad < base
    assert predecir_riesgo("1019-86-LE24", 45_000, moneda="CLF", institucion="MOP").probabilidad > base


def test_unidad_desconocida_usa_tasa_base():
    r = predecir_riesgo("999999-1-LE24", 45_000_000)
    assert not r.unidad_conocida
    assert 0 < r.probabilidad < 0.05


def test_institucion_invalida():
    with pytest.raises(ValueError):
        predecir_riesgo("1019-86-LE24", 1e7, institucion="JUNJI")
