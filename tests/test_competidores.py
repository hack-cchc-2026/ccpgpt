"""Pruebas para inteligencia competitiva de rivales (agente.reglas.competidores y MCP)."""
import json

import pytest

from agente.datos.construir_competidores import normalizar_rut
from agente.reglas.competidores import (
    AVISO_LIBRE_COMPETENCIA,
    analizar_competidores,
    buscar_competidor,
    cargar_base_competidores,
    extraer_competidores_de_texto,
)
from conector.sesion import Sesion
from tests.test_conector import conversar


def test_normalizar_rut():
    assert normalizar_rut("76509732-0") == "76.509.732-0"
    assert normalizar_rut("76.509.732-k") == "76.509.732-K"
    assert normalizar_rut("84458856") == "8.445.885-6"
    assert normalizar_rut("invalido") is None
    assert normalizar_rut("") is None


def test_base_competidores_cargada_y_consistente():
    base = cargar_base_competidores()
    assert base["metadatos"]["n_empresas_total"] >= 1000
    assert base["metadatos"]["n_empresas_mop"] >= 500
    assert "76.509.732-0" in base["empresas"]


def test_buscar_competidor_por_rut_y_nombre():
    por_rut = buscar_competidor("76509732-0")
    assert len(por_rut) == 1
    assert por_rut[0]["match_tipo"] == "rut_exacto"
    assert por_rut[0]["match_confianza"] == 1.0

    por_nombre = buscar_competidor("Hydroproject")
    assert por_nombre
    assert "hydroproject" in por_nombre[0]["nombre"].lower()
    assert por_nombre[0]["ficha"]["perfil"] == "agresivo"

    conservadora = buscar_competidor("Constructora Harr")
    assert conservadora
    assert "harr" in conservadora[0]["nombre"].lower()
    assert conservadora[0]["ficha"]["perfil"] == "conservador"

    assert buscar_competidor("Empresa Inexistente ZZZ 999") == []


def test_extraer_competidores_de_acta_con_ruts_bip_y_nombres_anonimizados():
    acta = """
    ACTA DE VISITA A TERRENO OBLIGATORIA
    Proyecto BIP 40077951-0 - Mejoramiento Ruta Costera
    Asistentes:
    1. Empresa Constructora A — RUT 76.509.732-0
    2. Hydroproject — RUT [rut]
    3. MOUNTAIN ROAD SPA — sin rut en planilla
    4. Constructora Nueva Fantasma SpA — RUT 11.111.111-1
    """
    extraidos = extraer_competidores_de_texto(acta)
    ruts = [x["rut"] for x in extraidos]
    # No debe confundir el código BIP con un RUT
    assert "40.077.951-0" not in ruts
    # Detecta RUT en base, RUT válido sin historial y nombres conocidos aunque el RUT esté redactado
    assert "76.509.732-0" in ruts
    assert "11.111.111-1" in ruts
    nombres_ok = [x["nombre"].lower() for x in extraidos if x["ficha"]]
    assert any("hydroproject" in n for n in nombres_ok)
    assert any("mountain road" in n for n in nombres_ok)


def test_rival_agresivo_baja_piso_y_probabilidad_frente_a_conservador():
    pres = 1_000_000_000
    oferta = 1_000_000_000

    res_agresivo = analizar_competidores(
        competidores=["Hydroproject", "MOUNTAIN ROAD SPA"],
        presupuesto_oficial_clp=pres,
        oferta_propia_clp=oferta,
        costo_estimado_clp=950_000_000,
    )
    res_conservador = analizar_competidores(
        competidores=["Empresa Constructora Harr s.a.", "Quinta Ingeniería"],
        presupuesto_oficial_clp=pres,
        oferta_propia_clp=oferta,
        costo_estimado_clp=950_000_000,
    )

    piso_agr = res_agresivo["piso_rivales"]
    piso_con = res_conservador["piso_rivales"]
    assert piso_agr["ratio_p25"] < piso_agr["ratio_mediana"] < piso_agr["ratio_p75"]
    assert piso_agr["ratio_mediana"] < piso_con["ratio_mediana"]
    assert (
        res_agresivo["evaluacion_oferta_propia"]["prob_menor_que_rivales_pct"]
        < res_conservador["evaluacion_oferta_propia"]["prob_menor_que_rivales_pct"]
    )
    assert res_agresivo["resumen"]["nivel_presion_competitiva"] == "alta"
    assert any("margen negativo" in a.lower() for a in res_agresivo["alertas"])
    assert res_agresivo["aviso_libre_competencia"] == AVISO_LIBRE_COMPETENCIA

    # Curva estrictamente decreciente con el precio
    probs = [p["prob_menor_que_rivales_pct"] for p in res_agresivo["curva_precio_vs_rivales"]]
    assert all(probs[i] >= probs[i + 1] for i in range(len(probs) - 1))
    assert probs[0] > probs[-1]


def test_excluir_rut_y_no_encontrados():
    res = analizar_competidores(
        competidores=["76.509.732-0", "Hydroproject", "NoExisteXYZ123"],
        excluir_rut="76509732-0",
    )
    ruts = [c["rut"] for c in res["competidores"]]
    assert "76.509.732-0" not in ruts
    assert len(res["competidores"]) == 1
    assert len(res["no_encontrados"]) == 1
    assert res["no_encontrados"][0]["consulta"] == "NoExisteXYZ123"


def test_validaciones_de_entrada():
    with pytest.raises(ValueError):
        analizar_competidores(competidores=["Hydroproject"], presupuesto_oficial_clp=-100)
    with pytest.raises(ValueError):
        analizar_competidores(competidores=["Hydroproject"], prob_asistente_oferte=1.5)


def test_competidores_analizar_por_mcp_standalone_y_con_caso():
    sesion = Sesion(":memory:", ocr=(None, None))
    nombres, salidas = conversar([
        ("competidores_analizar", {
            "competidores": ["Hydroproject", "Empresa Constructora Harr s.a."],
            "presupuesto_oficial_clp": 500_000_000,
            "oferta_propia_clp": 480_000_000,
            "costo_estimado_clp": 440_000_000,
        }),
        ("caso_abrir", {"codigo": "C01"}),
        ("competidores_analizar", {
            "competidores": ["MOUNTAIN ROAD SPA"],
            "oferta_propia_clp": 200_000_000,
        }),
        ("competidores_analizar", {"prob_asistente_oferte": 2.0}),
    ], sesion)

    assert "competidores_analizar" in nombres
    (txt_standalone, err0), (_, err1), (txt_caso, err2), (txt_err, err3) = salidas
    assert not err0 and not err1 and not err2
    assert err3 and "prob_asistente_oferte" in txt_err

    r0 = json.loads(txt_standalone)
    assert "calculo_id" not in r0
    assert r0["resumen"]["n_identificados"] == 2
    assert r0["piso_rivales"]["mediana_clp"] > 0
    assert r0["evaluacion_oferta_propia"]["prob_menor_que_rivales_pct"] > 0

    r2 = json.loads(txt_caso)
    assert r2["caso"] == "C01"
    assert r2["calculo_id"].startswith("comp-")
    assert r2["resumen"]["n_identificados"] == 1
