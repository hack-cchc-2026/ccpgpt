"""Pruebas del extractor de información de mercado (mindicador, INE IPMIC, comparables OCDS y MCP)."""
import asyncio
import json
from pathlib import Path

import pytest
from mcp import Client

from agente.reglas.riesgo_hibrido import evaluar_riesgo_hibrido
from conector.servidor import crear_servidor
from conector.sesion import Sesion
from extractor.mercado import (
    actualizar_ipmic_ine,
    consultar_mercado,
    extraer_comparables_mercado,
    obtener_indicadores_macro,
    resumen_ipmic_local,
)
from extractor.red import ErrorRed, Respuesta

MINDICADOR_OK = json.dumps({
    "fecha": "2026-12-19T12:00:00.000Z",
    "uf": {"valor": 38950.5, "unidad_medida": "Pesos", "fecha": "2026-12-19T03:00:00.000Z"},
    "utm": {"valor": 67890.0, "unidad_medida": "Pesos", "fecha": "2026-12-01T03:00:00.000Z"},
    "dolar": {"valor": 965.2, "unidad_medida": "Pesos", "fecha": "2026-12-19T03:00:00.000Z"},
    "ipc": {"valor": 0.4, "unidad_medida": "Porcentaje", "fecha": "2026-11-01T03:00:00.000Z"},
    "tpm": {"valor": 5.0, "unidad_medida": "Porcentaje", "fecha": "2026-12-19T03:00:00.000Z"},
    "libra_cobre": {"valor": 4.25, "unidad_medida": "Dólar", "fecha": "2026-12-19T03:00:00.000Z"},
}).encode("utf-8")

CSV_INE_NUEVO_MES = (
    "Año;Mes;División;Grupo;Glosa;Ponderación;Índice;VarM;VarA;Var12;IncM;IncA;Inc12\n"
    "2026;11;;;Índice de Precios de Materiales e Insumos de Construcción (IPMIC);1,0;180,10;1,0;8,0;7,5;;;\n"
    "2026;11;41;;Construcción de edificios;0,29;182,40;1,1;7,0;7,0;0,1;0,1;0,1\n"
    "2026;11;42;;Construcción de obras de ingeniería civil;0,26;184,20;1,0;8,5;8,0;0,1;0,1;0,1\n"
    "2026;11;42;95;Hormigón premezclado;0,15;215,50;0,9;5,0;5,0;0,1;0,1;0,1\n"
    "2026;11;43;;Actividades especializadas de construcción;0,45;176,30;0,8;6,0;6,0;0,1;0,1;0,1\n"
).encode("latin-1")


from tests.test_busqueda import FalsoBuscador


def _resp(url: str, cuerpo: bytes, estado: int = 200) -> Respuesta:
    return Respuesta(url=url, url_final=url, estado=estado, cuerpo=cuerpo, ms=12)


def _get_falso(url: str) -> Respuesta:
    if "mindicador.cl/api" in url:
        return _resp(url, MINDICADOR_OK)
    if "ine.gob.cl" in url:
        return _resp(url, CSV_INE_NUEVO_MES)
    if "BuscarComprador" in url:
        return _resp(url, json.dumps([{"id": "100127", "text": "I MUNICIPALIDAD DE CASTRO"}]).encode())
    if "/OCDS/award/2730-139-LE26" in url:
        return _resp(url, json.dumps({
            "releases": [{
                "awards": [{"statusDetails": "Adjudicada", "date": "2026-10-15",
                            "value": {"amount": 25_920_000, "currency": "CLP"},
                            "suppliers": [{"id": "s1"}]}],
                "parties": [{"roles": ["tenderer"]} for _ in range(7)],
            }]
        }).encode("utf-8"))
    if "/OCDS/award/" in url:
        return _resp(url, json.dumps({
            "releases": [{
                "awards": [{"statusDetails": "Adjudicada", "date": "2026-09-20",
                            "value": {"amount": 315_000_000, "currency": "CLP"},
                            "suppliers": [{"id": "s2"}]}],
                "parties": [{"roles": ["tenderer"]} for _ in range(9)],
            }]
        }).encode("utf-8"))
    if "/OCDS/tender/" in url:
        return _resp(url, json.dumps({
            "releases": [{
                "tender": {"id": "X", "title": "Obra", "value": {"amount": 300_000_000, "currency": "CLP"}}
            }]
        }).encode("utf-8"))
    return _resp(url, b"{}", estado=404)


def test_obtener_indicadores_macro_ok_y_error():
    r = obtener_indicadores_macro(obtener=_get_falso, usar_cache=False)
    assert r["estado"] == "ok"
    assert r["indicadores"]["uf"]["valor"] == 38950.5
    assert r["indicadores"]["tpm"]["valor"] == 5.0
    assert r["costo_financiero_referencia"]["tasa_anual_estimada_pct"] == 9.0

    def _roto(url):
        raise ErrorRed("timeout")

    err = obtener_indicadores_macro(obtener=_roto, usar_cache=False)
    assert err["estado"] == "error" and "timeout" in err["error"]


def test_actualizar_ipmic_ine_fusiona_nuevo_mes_en_copia_temporal(tmp_path):
    destino = tmp_path / "ipmic_test.json"
    from agente.datos.construir_bases import SALIDA_IPMIC
    destino.write_text(SALIDA_IPMIC.read_text(encoding="utf-8"), encoding="utf-8")

    res = actualizar_ipmic_ine(obtener=_get_falso, ruta_salida=destino, solo_serie_oficial=True)
    assert res["estado"] == "ok"
    assert res["ultimo_mes_nuevo"] == "2026-11"
    assert "2026-11" in res["meses_agregados"]

    actualizado = json.loads(destino.read_text(encoding="utf-8"))
    assert actualizado["general"]["serie"]["2026-11"] == 180.1
    assert actualizado["grupos"]["95"]["serie"]["2026-11"] == 215.5
    # Mantiene la historia previa intacta
    assert actualizado["general"]["serie"]["2019-01"] == 97.98


def test_resumen_ipmic_local():
    res = resumen_ipmic_local()
    assert res["ultimo_mes"] >= "2026-10"
    assert set(res["divisiones"]) == {"41", "42", "43"}
    assert res["indice_general_actual"] > 150


def test_extraer_comparables_y_alimentar_modelo_hibrido():
    mkt = consultar_mercado(
        region="Los Lagos",
        comprador="castro",
        tipo="LE",
        refrescar_ine=False,
        incluir_comparables=True,
        max_comparables=2,
        obtener=_get_falso,
        obtener_post=FalsoBuscador(),
    )
    comp = mkt["comparables_recientes"]
    assert comp["estado"] == "ok"
    assert comp["resumen"]["competencia_mediana_oferentes"] == 8  # mediana de [7, 9]
    assert 1.05 <= comp["resumen"]["brecha_mediana_adjudicado_sobre_presupuesto"] <= 1.20
    assert comp["resumen"]["pct_adjudicadas_sobre_presupuesto"] == 100.0

    # El modelo híbrido adopta automáticamente competencia real (8) y TPM real (9,0% anual)
    hib = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-99-O126",
        n_iteraciones=1000,
        datos_mercado=mkt,
    )
    assert hib["parametros_simulacion"]["n_competidores_esperados"] == 8
    assert hib["parametros_simulacion"]["origen_competencia"] == "comparables_mercado_publico"
    assert hib["parametros_simulacion"]["tasa_financiera_anual_pct"] == 9.0
    assert hib["mercado_vivo"] is not None


def test_mcp_mercado_consultar_y_hibrido_con_mercado_vivo():
    sesion = Sesion(":memory:", ocr=(None, None), get=_get_falso, post=FalsoBuscador())

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            assert "mercado_consultar" in nombres

            await c.call_tool("caso_abrir", {"codigo": "C01", "modo": "ofertante"})
            # incluir_comparables=None (JSON null) debe respetar el default True
            r_mkt = await c.call_tool("mercado_consultar", {
                "max_comparables": 2,
                "incluir_comparables": None,
            })
            assert not r_mkt.is_error
            d_mkt = json.loads(r_mkt.content[0].text)
            assert d_mkt["calculo_id"].startswith("mkt-")
            assert d_mkt["macro"]["indicadores"]["uf"]["valor"] == 38950.5
            assert d_mkt["comparables_recientes"]["total_encontradas_buscador"] == 3
            assert d_mkt["comparables_recientes"]["resumen"]["competencia_mediana_oferentes"] == 8

            r_hib = await c.call_tool("riesgo_hibrido_evaluar", {
                "fecha_base": "2023-06",
                "usar_mercado_vivo": True,
                "max_comparables": 2,
                "n_iteraciones": 800,
            })
            assert not r_hib.is_error
            d_hib = json.loads(r_hib.content[0].text)
            assert d_hib["parametros_simulacion"]["n_competidores_esperados"] == 8
            assert d_hib["parametros_simulacion"]["origen_competencia"] == "comparables_mercado_publico"
            assert d_hib["parametros_simulacion"]["tasa_financiera_anual_pct"] == 9.0

            # Verificación F4 end-to-end citando cifras de mercado_consultar + riesgo_hibrido_evaluar
            pag = json.loads((await c.call_tool("docs_leer_pagina", {"doc_id": "BA-01", "paginas": [1]})).content[0].text)[0]["texto"]
            cita = pag.strip().splitlines()[0][:50]
            r_h = await c.call_tool("hallazgo_registrar", {
                "modulo": "B",
                "tipo": "presupuesto_riesgo",
                "severidad": "media",
                "doc_id": "BA-01",
                "pagina": 1,
                "cita_textual": cita,
                "explicacion": (
                    f"Con UF en {d_mkt['macro']['indicadores']['uf']['valor']} y 8 oferentes "
                    f"comparables, el margen esperado queda en {d_hib['monte_carlo_oferta']['margen_esperado_pct']}%."
                ),
                "citas_adicionales": [],
                "calculo_ids": [d_mkt["calculo_id"], d_hib["calculo_id"]],
                "candidato_id": None,
            })
            assert not r_h.is_error, r_h.content[0].text

    asyncio.run(correr())


@pytest.mark.parametrize("cuerpo", [b"[1,2,3]", b"null", b'"texto"'])
def test_mindicador_con_json_no_objeto_es_error_controlado(cuerpo):
    """Regresión A03-12: antes lanzaba AttributeError."""
    r = obtener_indicadores_macro(obtener=lambda u: Respuesta(u, u, 200, cuerpo, 1), usar_cache=False)
    assert r["estado"] == "error" and r["indicadores"] == {}


def test_mindicador_rechaza_bool_nan_e_infinito_y_no_corrompe_monte_carlo():
    """Regresión A03-12: NaN en la TPM dejaba factor_costo=0.5 en todas las iteraciones."""
    cuerpo = b'{"uf":{"valor":true},"tpm":{"valor":NaN},"dolar":{"valor":Infinity}}'
    r = obtener_indicadores_macro(obtener=lambda u: Respuesta(u, u, 200, cuerpo, 1), usar_cache=False)
    assert r["indicadores"] == {}
    assert r.get("costo_financiero_referencia") is None

    base = evaluar_riesgo_hibrido(100_000_000, n_iteraciones=200)
    nan = {"macro": {"costo_financiero_referencia": {"tasa_anual_estimada_pct": float("nan")}}}
    con_nan = evaluar_riesgo_hibrido(100_000_000, n_iteraciones=200, datos_mercado=nan)
    assert con_nan["valor_esperado_oferta"] == base["valor_esperado_oferta"]


# --- Regresión A03-13: actualización IPMIC robusta ---------------------------------------------
def _copia_ipmic(tmp_path):
    from agente.datos.construir_bases import SALIDA_IPMIC
    destino = tmp_path / "ipmic_test.json"
    destino.write_text(SALIDA_IPMIC.read_text(encoding="utf-8"), encoding="utf-8")
    return destino


def test_ipmic_descarta_mes_13_e_indices_no_positivos(tmp_path):
    destino = _copia_ipmic(tmp_path)
    malo = CSV_INE_NUEVO_MES.decode("latin-1") + (
        "2026;13;;;IPMIC;1,0;181,00;;;;;;\n2026;12;;;IPMIC;1,0;-50,00;;;;;;\n")
    res = actualizar_ipmic_ine(obtener=lambda u: _resp(u, malo.encode("latin-1")), ruta_salida=destino)
    serie = json.loads(destino.read_text(encoding="utf-8"))["general"]["serie"]
    assert res["estado"] == "ok" and res["ultimo_mes_nuevo"] == "2026-11"
    assert "2026-13" not in serie and "2026-12" not in serie


@pytest.mark.parametrize("codif", ["utf-8", "utf-8-sig"])
def test_ipmic_acepta_csv_utf8(tmp_path, codif):
    destino = _copia_ipmic(tmp_path)
    cuerpo = CSV_INE_NUEVO_MES.decode("latin-1").encode(codif)
    assert actualizar_ipmic_ine(obtener=lambda u: _resp(u, cuerpo), ruta_salida=destino)["estado"] == "ok"


def test_ipmic_grupo_alfanumerico_y_base_corrupta(tmp_path):
    destino = _copia_ipmic(tmp_path)
    con_g = CSV_INE_NUEVO_MES.decode("latin-1") + "2026;11;42;G95;Otro;0,1;200,00;;;;;;\n"
    assert actualizar_ipmic_ine(obtener=lambda u: _resp(u, con_g.encode("latin-1")), ruta_salida=destino)["estado"] == "ok"
    destino.write_text("{corrupto", encoding="utf-8")
    r = actualizar_ipmic_ine(obtener=_get_falso, ruta_salida=destino)
    assert r["estado"] == "error" and destino.read_text(encoding="utf-8") == "{corrupto"


def test_comparables_ampliados_reportan_los_filtros_usados(monkeypatch):
    """Regresión A03-13(e): al ampliar sin comprador, filtros_usados seguía con el comprador."""
    import extractor.mercado as m
    llamadas = []

    def buscar_falso(**f):
        llamadas.append(f)
        return {"resultados": []}

    monkeypatch.setattr(m, "buscar", buscar_falso)
    r = m.extraer_comparables_mercado(comprador="inexistente", obtener=_get_falso, obtener_post=_get_falso)
    assert len(llamadas) == 2 and "comprador" not in llamadas[1]
    assert "comprador" not in (r.get("filtros_usados") or r.get("filtros") or {})
