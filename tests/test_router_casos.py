"""Fase 1 del flujo (pedido → condición): casos reales probados en loop por 5 subagentes.

Cada caso es un pedido como lo escribiría una persona (constructora, a veces un mandante, con tipeos,
códigos raros, datos personales o argumentos MCP mal formados) y lo que el enrutador debe
decidir según el criterio del equipo. El producto atiende solo a la constructora: el
modo es siempre «ofertante». Corre por el mismo camino que la herramienta MCP
`pedido_enrutar` (determinista, sin API).
"""
import json
from pathlib import Path

import pytest

from conector.servidor import ejecutar
from conector.sesion import Sesion

CASOS = json.loads((Path(__file__).parent / "golden" / "router_casos.json").read_text(encoding="utf-8"))
SESION = Sesion(":memory:", ocr=(None, None))


def _resumen(plan: dict) -> dict:
    r = plan["ruta"]
    return {"condicion": "aclarar" if plan["accion"] == "preguntar_usuario" else r["condicion"],
            "accion": plan["accion"], "modo": r["modo"], "codigo_mp": r["codigo_mp"],
            "codigo_bip": r["codigo_bip"], "consulta_proyecto": r["consulta_proyecto"],
            "dato_solicitado": r["dato_solicitado"], "modulos_desconectados": plan["modulos_desconectados"],
            "herramientas": [p["herramienta"] for p in plan["pasos"]]}


@pytest.mark.parametrize("caso", CASOS, ids=[f"{i:03d}" for i in range(len(CASOS))])
def test_caso_del_loop(caso):
    args = {"consulta": caso["consulta"]}
    if caso["aclaraciones"] is not None:
        args["aclaraciones"] = caso["aclaraciones"]
    texto, error = ejecutar(SESION, "pedido_enrutar", args)
    assert not error, texto
    obtenido = _resumen(json.loads(texto))
    for clave, esperado in caso["esperado"].items():
        if clave == "herramientas":
            assert set(esperado) <= set(obtenido["herramientas"]), (caso["consulta"], obtenido)
        else:
            assert obtenido[clave] == esperado, (clave, caso["consulta"], obtenido)


@pytest.mark.parametrize("args", [{"consulta": 123}, {"consulta": ["historia del puente"]}, {"consulta": {"a": 1}},
                                  {"consulta": None}, {}, {"consulta": "   "}])
def test_consulta_que_no_es_texto_da_error_legible(args):
    texto, error = ejecutar(SESION, "pedido_enrutar", args)
    assert error and "consulta" in texto and "error interno" not in texto


@pytest.mark.parametrize("aclaraciones", ["la 6-36-LP26", ["la 6-36-LP26", None, 5], [["x"]], 5, {"a": "b"}])
def test_aclaraciones_mal_formadas_no_rompen(aclaraciones):
    texto, error = ejecutar(SESION, "pedido_enrutar", {"consulta": "cuándo cierra", "aclaraciones": aclaraciones})
    assert not error, texto
    plan = json.loads(texto)
    if isinstance(aclaraciones, str) or (isinstance(aclaraciones, list) and "la 6-36-LP26" in aclaraciones):
        assert plan["ruta"]["codigo_mp"] == "6-36-LP26" and plan["ruta"]["dato_solicitado"] == "fechas"


def test_corregir_el_codigo_en_la_aclaracion_gana():
    texto, _ = ejecutar(SESION, "pedido_enrutar", {"consulta": "cuándo cierra la 1234-56-LP26",
                                                   "aclaraciones": ["perdón, era la 6-36-LE25"]})
    ruta = json.loads(texto)["ruta"]
    assert ruta["codigo_mp"] == "6-36-LE25" and ruta["codigos_mp_adicionales"] == ["1234-56-LP26"]


def test_pasos_traen_args_y_la_pregunta_es_una_sola():
    plan = json.loads(ejecutar(SESION, "pedido_enrutar", {"consulta": "¿Conviene ofertar en la 3768-26-LP26? "
                                                          "somos constructora"})[0])
    pasos = {p["herramienta"]: p.get("argumentos", {}) for p in plan["pasos"]}
    assert pasos["licitacion_descargar"] == {"codigo": "3768-26-LP26"}
    assert pasos["caso_abrir"] == {"codigo": "3768-26-LP26", "modo": "ofertante"}
    assert "riesgo_hibrido_evaluar" in pasos
    pregunta = json.loads(ejecutar(SESION, "pedido_enrutar", {"consulta": "hola"})[0])["pregunta"]
    assert pregunta.count("?") == 1


def test_presupuesto_directo_lleva_monto_y_fecha_base():
    plan = json.loads(ejecutar(SESION, "pedido_enrutar", {
        "consulta": "Tengo un presupuesto de 850 millones de marzo 2024, actualízalo a hoy"})[0])
    paso = next(p for p in plan["pasos"] if p["herramienta"] == "presupuesto_actualizar")
    assert plan["accion"] == "output_1_simulacion_ofertante"
    assert paso["argumentos"]["monto_clp"] == 850000000 and paso["argumentos"]["fecha_base"] == "2024-03"


def test_datos_personales_no_llegan_a_la_consulta():
    texto, _ = ejecutar(SESION, "pedido_enrutar", {
        "consulta": "Soy Juan Pérez, RUT 12.345.678-5, juan@correo.cl, +56 9 8765 4321: historia del hospital de Ancud"})
    ruta = json.loads(texto)["ruta"]
    assert ruta["consulta_proyecto"] and "Juan" not in ruta["consulta_proyecto"] \
        and "345" not in ruta["consulta_proyecto"] and "correo" not in ruta["consulta_proyecto"]
    assert ruta["codigo_bip"] is None
