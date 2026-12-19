"""El análisis de un cliente queda en los proyectos que lo tienen detrás y la IA lee la extracción cruda."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from conector import servidor
from conector.sesion import Sesion
from tests.test_historial_cliente import _sesion_con_universo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frontend" / "servidor"))
import memoria  # noqa: E402

CASTRO = {"nombre": "I MUNICIPALIDAD DE CASTRO", "ids": ["100127"], "region": 10}
METRICAS = {"cobertura": {"universo": 4, "con_historial": 3, "pct": 75.0, "preliminar": False},
            "plazos": {"atraso": {"n": 3, "mediana": 2}}}
SENALES = [{"id": "x", "tema": "plazos", "nivel": "medio", "texto": "Resuelve tarde.", "codigos": ["966131-1-LE24"]}]


def _fila(codigo, estado="Adjudicada", organismo="I MUNICIPALIDAD DE CASTRO", publicada="2024-03-01", atraso=None,
          adjudicado=None, **mas):
    u = {"codigo": codigo, "nombre": f"Plaza {codigo}", "estado": estado, "organismo": organismo,
         "fecha_publicacion": publicada, "monto_clp": 100, **mas}
    h = None if atraso is None else {"codigo": codigo, "estado": estado, "fechas": {"publicacion": publicada + "T10:00"},
                                     "dias": {"atraso_resolucion": atraso}, "monto_adjudicado_clp": adjudicado,
                                     "n_oferentes": 2, "criterios": [{"nombre": "Precio", "ponderacion_pct": 60.0}]}
    return {"universo": u, "historial": h}


FILAS = [_fila("966131-1-LE24", atraso=5, adjudicado=90), _fila("966131-2-LE25", "Desierta", publicada="2025-01-10", atraso=1),
         _fila("2730-9-LP24", atraso=-2, adjudicado=50),
         _fila("5000-7-LR24", organismo="MOP DIRECCION DE VIALIDAD", otro_comprador=True, codigos_bip=["30099535"])]


def _guardar(**mas):
    return memoria.cliente_guardar(CASTRO, {"metricas": METRICAS, "metricas_id": "m1", "senales": SENALES,
                                            "avance": {"total": 4, "listas": 3}, **mas}, FILAS)


def _seguir(codigo, organismo):
    memoria.seguir(codigo, "en_estudio", base={"nombre": "Obra", "organismo": organismo})


def test_queda_en_todos_los_proyectos_del_organismo_y_no_en_otros():
    _seguir("966131-1-LE24", "I MUNICIPALIDAD DE CASTRO")           # está en el universo
    _seguir("777-3-LE26", "Ilustre Municipalidad de Castro")        # otro código, mismo mandante escrito distinto
    _seguir("5000-7-LR24", "MOP Dirección de Vialidad")             # la licitó otro, pero es un proyecto BIP suyo
    _seguir("888-1-LE26", "I MUNICIPALIDAD DE ANCUD")
    _seguir("5000-8-LR24", "MOP Dirección de Vialidad")             # del otro organismo, sin relación con Castro
    r = _guardar()
    assert r["en_seguimiento"] == ["5000-7-LR24", "777-3-LE26", "966131-1-LE24"]
    _seguir("966131-99-LE26", "—")                                  # se agrega después: entra por la unidad de compra
    con = {p["codigo"]: p.get("cliente") for p in memoria.proyectos_seguidos()}
    assert {c for c, x in con.items() if x} == {"5000-7-LR24", "777-3-LE26", "966131-1-LE24", "966131-99-LE26"}
    assert con["777-3-LE26"]["licitaciones"] == 4 and con["777-3-LE26"]["senales"][0]["texto"] == "Resuelve tarde."


def test_el_panel_puede_devolver_el_proyecto_sin_congelar_el_analisis():
    _seguir("966131-1-LE24", "I MUNICIPALIDAD DE CASTRO")
    _guardar()
    p = memoria.proyectos_seguidos()[0]
    memoria.proyecto_guardar({**p, "notas": "mía", "cliente": {**p["cliente"], "licitaciones": 999}})
    with sqlite3.connect(memoria.ruta_base()) as c:
        assert "cliente" not in json.loads(c.execute("SELECT datos FROM proyecto_seguido").fetchone()[0])
    p = memoria.proyectos_seguidos()[0]
    assert p["notas"] == "mía" and p["cliente"]["licitaciones"] == 4


def test_reanalizar_actualiza_filas_y_conserva_metricas_y_patrones():
    _guardar()
    assert memoria.cliente_guardar_patrones(["100127"], {"patrones": [{"afirmacion": "Deja desiertas."}], "fecha": "2026-12-19"})
    memoria.cliente_guardar(CASTRO, {"avance": {"total": 2, "listas": 0}}, FILAS[:1] + [_fila("966131-5-LE26", "Publicada")])
    r = memoria.cliente_consultar("castro")
    assert r["metricas"] == METRICAS and r["patrones"]["patrones"][0]["afirmacion"] == "Deja desiertas."
    assert {x["codigo"] for x in memoria.cliente_consultar("castro", orden="publicacion")["licitaciones"]} == {
        "966131-1-LE24", "966131-5-LE26"}
    assert len(memoria.clientes_guardados()) == 1


def test_la_memoria_de_una_licitacion_trae_el_analisis_de_su_cliente():
    assert memoria.para_la_ia("966131-77-LE26") is None
    _guardar()
    m = memoria.para_la_ia("966131-77-LE26")["analisis_del_organismo_comprador"]
    assert m["nombre"] == CASTRO["nombre"] and "cliente_datos" in m["como_consultarlo"]


def _datos(args, error=False):
    texto, es_error = servidor.ejecutar(Sesion(":memory:"), "cliente_datos", args)
    assert es_error is error, texto
    return texto if error else json.loads(texto)


def test_cliente_datos_lee_metricas_filas_y_registros_crudos():
    _guardar()
    assert _datos({})["clientes"][0]["ids"] == ["100127"]
    assert _datos({"cliente": "muni de castro"})["metricas"] == METRICAS
    assert _datos({"cliente": "100127", "ruta": "plazos.atraso"})["valor"] == {"n": 3, "mediana": 2}
    assert "plazos" in _datos({"cliente": "castro", "ruta": "inventada"}, error=True)
    r = _datos({"codigo_mp": "966131-1-LE24", "orden": "atraso", "limite": 1})
    assert r["total"] == 4 and r["mostradas"] == 1 and r["licitaciones"][0]["atraso_resolucion_dias"] == 5
    assert r["cifras_del_total"]["monto_adjudicado_clp"] == {"n": 2, "mediana": 70, "suma": 140}
    assert [x["codigo"] for x in _datos({"cliente": "castro", "estado": "desierta", "anio": 2025})["licitaciones"]] == ["966131-2-LE25"]
    crudo = _datos({"cliente": "castro", "codigos": ["966131-1-LE24", "1-1-LE20"]})
    assert crudo["registros"]["966131-1-LE24"] == FILAS[0] and crudo["no_encontrados"] == ["1-1-LE20"]


def test_cliente_datos_sin_analisis_o_ambiguo():
    r = _datos({"cliente": "ancud"})
    assert r["estado"] == "sin_analisis" and "cliente_analizar" in r["siguiente_paso"]
    _guardar()
    memoria.cliente_guardar({"nombre": "HOSPITAL DE CASTRO", "ids": ["5"], "region": 10}, {}, [])
    assert _datos({"cliente": "castro"})["estado"] == "ambiguo"
    assert _datos({"cliente": "Municipalidad de Castro"})["estado"] == "ok"


@pytest.mark.parametrize("n, n_listas, con", [(70, 60, True), (70, 30, False)])
def test_cliente_analizar_guarda_la_extraccion(tmp_path, monkeypatch, n, n_listas, con):
    s = _sesion_con_universo(tmp_path, n_listas, monkeypatch, n=n)
    _seguir("3-1-LE25", "X")
    r = s.cliente_analizar({"nombre": "x"})
    assert r["guardado"]["estado"] == "ok" and r["guardado"]["proyectos_en_seguimiento"] == ["3-1-LE25"]
    d = memoria.cliente_consultar("9")
    assert bool(d["metricas"]) is con
    filas = memoria.cliente_consultar("9", orden="publicacion", limite=100)
    assert filas["total"] == n and sum(x["con_historial"] for x in filas["licitaciones"]) == n_listas
    if con:
        assert d["metricas"] == r["metricas"]


def test_si_no_se_puede_guardar_el_analisis_sigue(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 60, monkeypatch)
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path))             # una carpeta: no es una base
    r = s.cliente_analizar({"nombre": "x"})
    assert r["metricas"] and r["guardado"]["estado"] == "error"
