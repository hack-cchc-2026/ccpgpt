"""El predictor M8 reproduce a statsmodels y responde a sus entradas."""
import csv
from pathlib import Path

import pytest

from modelos.riesgo_desierta import predecir_m8 as m8

VERIF = Path(m8.CARPETA) / "verificacion_m8.csv"


def test_reproduce_statsmodels():
    filas = list(csv.DictReader(VERIF.open(encoding="utf-8")))
    assert len(filas) >= 30
    for r in filas:
        x = {k: float(v) for k, v in r.items()}
        assert m8.probabilidad(x) == pytest.approx(x["p_statsmodels"], rel=1e-6)


def test_el_historial_de_la_unidad_manda_en_la_direccion_correcta(monkeypatch):
    monkeypatch.setattr(m8, "_unidades", lambda: {"1": (100, 60), "2": (100, 5)})
    alta, baja = (m8.predecir_desierta(f"{u}-1-LE24", 5e7, "I MUNICIPALIDAD DE X") for u in "12")
    assert alta["probabilidad"] > baja["probabilidad"]
    assert alta["historial_unidad"] == {"resueltas": 100, "desiertas": 60}


def test_unidad_nueva_y_sin_presupuesto():
    r = m8.predecir_desierta("9999999-1-XX24", None)
    assert 0 < r["probabilidad"] < 1 and r["historial_unidad"]["resueltas"] == 0


@pytest.mark.parametrize("codigo, monto", [("no es código", 1e7), ("1-1-LE24", 0), ("1-1-LE24", float("nan"))])
def test_entradas_invalidas(codigo, monto):
    with pytest.raises(ValueError):
        m8.predecir_desierta(codigo, monto)


@pytest.mark.parametrize("nombre, esperada", [
    ("MINISTERIO DE OBRAS PUBLICAS DIREC CION GRAL DE OO PP DCYF", "MOP"),
    ("SERVICIO DE VIVIENDA Y URBANIZACION X REGION", "SERVIU"), ("I MUNICIPALIDAD DE CASTRO", "Municipalidad"),
    ("HOSPITAL", "Otra"), (None, "Otra")])
def test_institucion(nombre, esperada):
    assert m8.institucion(nombre) == esperada
