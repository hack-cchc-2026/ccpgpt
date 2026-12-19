"""Pruebas del motor determinista de validación de calidad de datos."""
import pytest

from agente.reglas.validacion import validar_datos


def test_detecta_monto_redondeado_y_fuera_de_entrenamiento_6_36_lp26():
    lic = {
        "tipo_mandante": "SERVIU",
        "tipo_licitacion": "LP",
        "monto_estimado_clp": 90_000_000,
        "fechas": {
            "publicacion": "2026-12-16",
            "cierre_foro": "2026-12-21",
            "cierre_ofertas": "2026-12-31",
            "adjudicacion": "2027-03-31",
        },
        "discrepancias": [
            {"campo": "adjudicacion", "ficha": "2027-03-31", "ocds": "2027-02-01"},
        ],
    }
    r = validar_datos(lic, "todo")
    codigos = {b["codigo"] for b in r["banderas"]}
    assert r["ok"] is False
    assert codigos == {
        "monto_redondeado",
        "mandante_fuera_entrenamiento",
        "tipo_licitacion_fuera_entrenamiento",
        "discrepancia_fuentes",
    }


def test_detecta_monto_no_publicado():
    r = validar_datos({"tipo_mandante": "MOP", "tipo_licitacion": "O1",
                       "monto_estimado_clp": None}, "monto_estimado")
    assert r["banderas"][0]["codigo"] == "monto_no_publicado"


def test_detecta_posible_mezcla_iva():
    r = validar_datos({"monto_estimado_clp": 100_000_000}, "iva",
                      razones_oferta_presupuesto=[0.84, 1.05])
    assert r["banderas"][0]["codigo"] == "posible_mezcla_iva"
    assert r["banderas"][0]["severidad"] == "alta"


def test_detecta_fechas_fuera_de_orden():
    lic = {"fechas": {"publicacion": "2026-12-20", "cierre_foro": "2026-12-15"}}
    r = validar_datos(lic, "fechas")
    assert r["banderas"][0]["codigo"] == "fechas_fuera_de_orden"


def test_licitacion_limpia_mop_o1_pasa_ok():
    lic = {
        "tipo_mandante": "MOP",
        "tipo_licitacion": "O1",
        "monto_estimado_clp": 453_781_512,
        "fechas": {
            "publicacion": "2026-12-01",
            "cierre_foro": "2026-12-15",
            "cierre_ofertas": "2027-01-05",
            "adjudicacion": "2027-02-20",
        },
        "discrepancias": [],
    }
    r = validar_datos(lic, "todo", razones_oferta_presupuesto=[1.02, 1.08])
    assert r["ok"] is True and r["banderas"] == []


def test_campo_invalido():
    with pytest.raises(ValueError, match="Campo inválido"):
        validar_datos({}, "no_existe")
