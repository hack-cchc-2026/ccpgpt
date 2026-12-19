"""Paso 4 del expediente: panel, documento, planilla y análisis en Python del organismo comprador."""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import pytest

from agente.reglas import panel_cliente as pc
from agente.reglas.metricas_cliente import metricas_cliente
from tests.test_historial_cliente import _sesion_con_universo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frontend" / "servidor"))
import cliente_panel  # noqa: E402
import memoria  # noqa: E402


def _lic(codigo, estado, publicada, atraso=None, prorroga=None, oferentes=None, adjudicado=None, nombre="Plaza | norte"):
    final = not estado.startswith(("Cerrada", "Publicada"))
    return {"universo": {"codigo": codigo, "nombre": nombre, "estado": estado, "organismo": "I MUNICIPALIDAD DE X",
                         "fecha_publicacion": publicada, "monto_clp": 100, "reclamos_pago_12m": 7, "compras_12m": 100},
            "historial": {"codigo": codigo, "estado": estado, "final": final, "mandante": "I MUNICIPALIDAD DE X",
                          "fechas": {"publicacion": publicada, "cierre_programado": None, "cierre_real": None,
                                     "adjudicacion_programada": None, "resolucion_real": None},
                          "dias": {"atraso_resolucion": atraso, "prorroga_cierre": prorroga, "cierre_a_resolucion": None,
                                   "publicacion_a_cierre": None},
                          "monto_adjudicado_clp": adjudicado, "n_oferentes": oferentes, "omitidas": {},
                          "criterios": [{"nombre": "Precio", "ponderacion_pct": 60.0}], "garantias": ["Seriedad"],
                          "origen_foto": "base_masiva" if prorroga is None else "descarga"}}


LICS = [_lic("1-1-LE24", "Adjudicada", "2024-01-05", atraso=40, prorroga=0, oferentes=3, adjudicado=90),
        _lic("1-2-LE24", "Desierta (o art. 3 ó 9 Ley 19.886)", "2024-02-05", atraso=1, prorroga=5, oferentes=0),
        _lic("1-3-LE25", "Revocada", "2025-02-05", atraso=-9),
        _lic("1-4-LE25", "Cerrada", "2025-03-05", prorroga=20, oferentes=6),
        _lic("1-5-LE26", "Publicada", "2026-03-05", nombre="=SUMA(A1)")]
IDENTIDAD = {"nombre": "I MUNICIPALIDAD DE X", "ids": ["9"], "region": 10}


def _datos():
    m = metricas_cliente([x["universo"] for x in LICS], [x["historial"] for x in LICS], historial_completo=True)
    return {"metricas": m, "senales": [{"tema": "plazos", "nivel": "alto", "texto": "Resuelve tarde."}],
            "universo": {"periodo": {"desde": "2021-12-19", "hasta": "2026-12-19"}}, "avance": {"total": 5, "listas": 5}}


def test_panel_cuenta_por_anio_y_por_tramo_igual_que_las_metricas():
    d = _datos()
    p = pc.panel(d, LICS)
    assert p["desenlaces"] == {"adjudicada": 1, "desierta": 1, "revocada": 1, "sin_resolver": 2}
    a = {x["anio"]: x for x in p["por_anio"]}
    assert (a["2024"]["total"], a["2024"]["tarde"], a["2024"]["n_atraso"], a["2024"]["adjudicado_clp"]) == (2, 1, 2, 90)
    assert a["2026"]["atraso_mediano_dias"] is None
    n = lambda k: {t["etiqueta"]: t["n"] for t in p[k]["tramos"]}  # noqa: E731
    assert n("atraso") == {"Antes de lo programado": 1, "En la fecha (±1 día)": 1, "2 a 7 días tarde": 0,
                           "8 a 30 días tarde": 0, "Más de 30 días tarde": 1}
    assert sum(list(n("atraso").values())[2:]) == p["atraso"]["casos"] and sum(n("atraso").values()) == p["atraso"]["n"]
    assert n("prorroga")["Sin cambio"] == 1 and sum(n("prorroga").values()) == p["prorroga"]["n"] == 3
    assert p["prorroga"]["casos"] == 2
    assert sum(n("oferentes").values()) == p["oferentes"]["n"] == d["metricas"]["competencia"]["oferentes"]["n"] == 3


def test_los_criterios_se_muestran_con_tildes():
    filas = [{"criterios": [{"nombre": n}]} for n in ("Plazo de Ejecucion", "PLAZO DE EJECUCION", "Plazo de ejecución")]
    assert pc._como_se_escribe(filas) == {"plazo de ejecucion": "plazo de ejecución"}


def test_panel_de_castro_calza_con_sus_metricas():
    f = json.loads((Path(__file__).parent / "fixtures" / "cliente" / "castro_metricas.json").read_text(encoding="utf-8"))
    p = pc.panel({"metricas": f["metricas"]}, [])
    assert p["prorroga"]["casos"] == 53 and p["prorroga"]["n"] == 231 and p["pago"]["reclamos_pago_12m"] == 17


def test_documento_trae_todo_y_no_rompe_sus_tablas():
    t = pc.documento("I MUNICIPALIDAD DE X", "2026-12-19T10:00", _datos(), LICS,
                     {"patrones": [{"afirmacion": "Deja desiertas."}], "sintesis": "Ojo con los plazos."})
    for s in ("Conclusiones verificadas", "Deja desiertas.", "Resuelve tarde.", "Adjudicadas y desiertas", "Retraso en resolver",
              "Ampliaciones del plazo de postulación", "Reclamos por pago no oportuno en 12 meses: 7", "Competencia", "Montos",
              "Cómo evalúa", "1-5-LE26"):
        assert s in t, s
    for bloque in t.split("\n\n"):
        filas = [x for x in bloque.split("\n") if x.startswith("|")]
        assert len({f.count("|") for f in filas}) <= 1, bloque


def test_planilla_para_excel_sin_formulas():
    filas = list(csv.DictReader(io.StringIO(pc.planilla(LICS)), delimiter=";"))
    assert len(filas) == 5 and filas[0]["codigo"] == "1-5-LE26" and filas[0]["nombre"] == "'=SUMA(A1)"
    assert next(f for f in filas if f["codigo"] == "1-3-LE25")["dias_atraso_resolucion"] == "-9"   # un número no se altera


def test_leer_desde_el_proyecto_y_sin_analisis():
    assert cliente_panel.leer("panel", "1-9-LE26", "I MUNICIPALIDAD DE X") == {"cliente": None}
    memoria.cliente_guardar(IDENTIDAD, {"avance": {}}, LICS)
    assert cliente_panel.leer("panel", "1-9-LE26", None) == {"cliente": None}       # guardado, pero aún sin métricas
    memoria.cliente_guardar(IDENTIDAD, _datos(), LICS)
    assert cliente_panel.leer("panel", "1-9-LE26", None)["panel"]["desenlaces"]["adjudicada"] == 1
    assert "# Análisis del cliente" in cliente_panel.leer("documento", "77-1-LE26", "Ilustre Municipalidad de X")["texto"]
    assert cliente_panel.leer("panel", "77-1-LE26", "Otro")["cliente"] is None
    memoria.cliente_vincular("77-1-LE26", ["9"])                                    # se pidió desde ese proyecto
    assert cliente_panel.leer("panel", "77-1-LE26", "Otro")["cliente"]["nombre"] == IDENTIDAD["nombre"]


def test_muestra_de_detalle_solo_las_que_no_tienen_cronograma():
    assert cliente_panel.muestra_detalle(LICS) == ["1-3-LE25"]
    assert cliente_panel.muestra_detalle(LICS, n=3) == []


def _analizar(s, **mas):
    avances = []
    cliente_panel.analizar("3-1-LE25", "x", None, avances.append, sesion=s, **mas)
    return avances


def test_analizar_termina_guardado_y_vinculado(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 12, monkeypatch, n=12)
    av = _analizar(s)
    assert av[0]["estado"] == "corriendo" and av[0]["historial"] == {"listas": 12, "total": 12}
    assert av[-1] == {"estado": "listo", "nombre": "X", "con_metricas": True}
    assert cliente_panel.leer("panel", "3-1-LE25", None)["cliente"]["con_metricas"]


@pytest.mark.parametrize("respuesta, estado", [
    ({"estado": "ambiguo", "candidatos": [{"nombre": "A", "ids": ["1", "2"], "region": 10}]}, "ambiguo"),
    ({"estado": "no_encontrado"}, "no_encontrado")])
def test_analizar_pregunta_cual_es_o_avisa(tmp_path, monkeypatch, respuesta, estado):
    s = _sesion_con_universo(tmp_path, 12, monkeypatch, n=12)
    monkeypatch.setattr(s, "cliente_analizar", lambda a: respuesta)
    av = _analizar(s)
    assert [x["estado"] for x in av] == [estado]
    if estado == "ambiguo":
        assert av[0]["candidatos"] == [{"id": "1", "nombre": "A", "region": 10}]


def test_analizar_se_detiene_al_pasarse_del_limite(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 60, monkeypatch)
    av = _analizar(s, limite_s=-1)
    assert av[-1]["estado"] == "error" and "continuarlo" in av[-1]["mensaje"]


def test_un_grafico_por_dato_del_documento_y_cuadran():
    d = _datos()
    g = {x["id"]: x for x in pc.panel(d, LICS)["graficos"]}
    assert {"atraso", "atraso_anio", "prorroga", "oferentes", "adjudicado_anio", "tamano", "criterios", "precio", "garantias"} <= set(g)
    assert "relicitadas" not in g and "resolver" not in g                     # sin datos no se ofrecen
    suma = lambda k, campo="n": sum(f[campo] for f in g[k]["filas"])  # noqa: E731
    assert suma("atraso_anio") == suma("atraso") == d["metricas"]["plazos"]["resueltas_despues_de_lo_programado"]["n"]
    assert suma("atraso_anio", "tarde") == d["metricas"]["plazos"]["resueltas_despues_de_lo_programado"]["casos"]
    assert suma("adjudicado_anio") == d["metricas"]["montos"]["total_adjudicado_clp"]
    assert suma("precio") == d["metricas"]["condiciones"]["peso_precio_pct"]["n"] == 5
    assert [f["etiqueta"] for f in g["precio"]["filas"] if f["destacado"]] == ["51 a 70 %"]
    for x in g.values():
        assert x["titulo"] and x["boton"] and x["nota"]


def test_la_ampliacion_se_ofrece_aunque_falten_los_cronogramas():
    g = {x["id"]: x for x in pc.panel(_datos() | {"metricas": {}}, [])["graficos"]}
    assert list(g) == ["prorroga"] and not g["prorroga"]["filas"] and "Actualizar" in g["prorroga"]["vacio"]


def test_capacidad_economica_no_es_precio():
    from agente.reglas.metricas_cliente import es_precio
    assert es_precio("oferta economica") and es_precio("precio")
    assert not es_precio("capacidad economica") and not es_precio("situacion financiera")
