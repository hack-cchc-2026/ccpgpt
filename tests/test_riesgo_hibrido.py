"""Pruebas del motor híbrido (Presupuesto al Presente + Logit M7 + Monte Carlo correlacionado)."""
import asyncio
import json
import sqlite3

import pytest
from mcp import Client

from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.riesgo_hibrido import (
    estimar_prob_ganar,
    competencia_esperada_unidad,
    evaluar_desierta_brecha_o1,
    evaluar_desierta_m7,
    evaluar_desierta_mercado_o1,
    evaluar_riesgo_hibrido,
    evaluar_riesgo_hibrido_caso,
    puertos_hibridos_para_caso,
    spearman,
)
from agente.router import armar_salida_condicion_1, clasificar_rapido
from conector.servidor import crear_servidor
from conector.sesion import RAIZ, Sesion


def test_spearman_exacto_monotono_y_empates():
    assert spearman([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4, 5], [50, 40, 30, 20, 10]) == pytest.approx(-1.0)
    # Con empates, correlación negativa limpia
    assert spearman([1, 1, 2, 3, 4], [10, 9, 5, 2, 1]) < -0.95


def test_m7_integrado_mapea_instituciones_y_monedas():
    r_serviu = evaluar_desierta_m7("1019-86-LE24", 45_000_000, moneda="Peso Chileno", tipo_mandante="SERVIU")
    r_mop = evaluar_desierta_m7("1019-86-LE24", 45_000_000, moneda="CLP", tipo_mandante="MOP")
    r_uf = evaluar_desierta_m7("1019-86-LE24", 1500, moneda="Unidad de Fomento (UF)", tipo_mandante="MOP")
    assert r_serviu["institucion_usada"] == "SERVIU"
    assert r_serviu["moneda_usada"] == "CLP"
    assert r_serviu["probabilidad"] > r_mop["probabilidad"]
    assert r_uf["moneda_usada"] == "CLF"
    assert r_uf["probabilidad"] > r_mop["probabilidad"]
    assert "descargar_presupuestos_api.py" in r_mop["advertencia_monto"]


def test_curva_prob_ganar_provisional_y_modelo_calibrado():
    # Por defecto carga modelo_ganar.json calibrado out-of-time en obras MOP O1
    p_barato = estimar_prob_ganar(0.90, n_competidores=5, monto_clp=500_000_000)
    p_base = estimar_prob_ganar(1.00, n_competidores=5, monto_clp=500_000_000)
    p_caro = estimar_prob_ganar(1.12, n_competidores=5, monto_clp=500_000_000)
    assert p_base["estado"] == "calibrado_o1_mop"
    assert p_base["advertencia"] is None
    assert p_barato["prob_ganar"] > p_base["prob_ganar"] > p_caro["prob_ganar"]
    # Métrica honesta: competencia esperada causal (no los oferentes reales) y mejor que la tasa constante
    met = p_base["metricas_prueba"]
    assert 0.62 <= met["roc_auc"] < met["roc_auc_con_oferentes_reales_no_usar"]
    assert met["brier_score"] < met["brier_tasa_constante"]

    # Fallback provisional explícito cuando se pasa modelo_ganar vacío
    p_prov = estimar_prob_ganar(1.00, n_competidores=5, modelo_ganar={})
    assert p_prov["estado"] == "provisional_sin_presupuestos_api"
    assert p_prov["prob_ganar"] == pytest.approx(0.20, abs=0.01)

    # Enchufe de modelo calibrado con el contrato JSON
    modelo_fake = {
        "version": "logit_ganar_api_v1",
        "coeficientes": {"const": -1.0, "razon_oferta_presupuesto": -10.0},
        "estandarizacion": {"razon_oferta_presupuesto": {"media": 1.0, "desv": 1.0}},
    }
    p_cal = estimar_prob_ganar(0.95, modelo_ganar=modelo_fake)
    assert p_cal["estado"] == "calibrado_api"
    assert p_cal["advertencia"] is None


def test_hibrido_reajuste_y_tipo_contrato_reducen_riesgo():
    base_sa = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-86-LE24",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        tipo_contrato="suma_alzada",
        reajuste_polinomico=False,
        n_iteraciones=2000,
        semilla=42,
    )
    con_reajuste = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-86-LE24",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        tipo_contrato="suma_alzada",
        reajuste_polinomico=True,
        n_iteraciones=2000,
        semilla=42,
    )
    precios_unit = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-86-LE24",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        tipo_contrato="precios_unitarios",
        reajuste_polinomico=True,
        n_iteraciones=2000,
        semilla=42,
    )

    # Mismo presupuesto y oferta: reajuste polinómico y precios unitarios mejoran P10 y bajan P(pérdida)
    assert con_reajuste["monte_carlo_oferta"]["margen_p10_pct"] > base_sa["monte_carlo_oferta"]["margen_p10_pct"]
    assert precios_unit["monte_carlo_oferta"]["prob_perdida_pct"] <= con_reajuste["monte_carlo_oferta"]["prob_perdida_pct"]

    # Tornado Spearman presente, ordenado por impacto absoluto, con signo negativo (más costo => menos margen)
    tornado = base_sa["monte_carlo_oferta"]["tornado_spearman"]
    assert len(tornado) >= 4
    assert tornado[0]["impacto_absoluto"] >= tornado[-1]["impacto_absoluto"]
    assert all(t["correlacion_spearman"] <= 0.1 for t in tornado)

    # Curva de valor esperado tiene todos los puntos y recomendaciones
    assert len(base_sa["curva_valor_esperado"]) >= 7
    assert "optimo_valor_esperado" in base_sa["recomendaciones_precio"]
    assert "conservador_max_15pct_perdida" in base_sa["recomendaciones_precio"]


def test_hibrido_sobre_caso_c01_y_puertos_router():
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    registro = Registro(db)
    indice.ingerir_foto("C01", RAIZ / "evals" / "casos" / "C01" / "foto")

    res = evaluar_riesgo_hibrido_caso(
        indice, "C01", fecha_base="2021-01", fecha_destino="2026-10", n_iteraciones=1500
    )
    # C01 tiene itemizado ($146,5M) vs ficha ($450M): aplica freno de cuadratura usando ficha
    assert res["presupuesto_al_presente"]["resumen"]["metodo_principal"] == "global_freno_cuadratura"
    assert res["presupuesto_al_presente"]["resumen"]["monto_original_clp"] == 450_000_000
    assert res["desierta_m7"]["institucion_usada"] == "MOP"
    assert "grupo:95" in res["parametros_simulacion"]["canasta_ine"]

    # Inyección limpia en Output 1 del router único
    ruta = clasificar_rapido("Quiero el diagnóstico integral y toda la vida del proyecto 9999-1-LP26")
    salida = armar_salida_condicion_1(
        ruta,
        resumen="Diagnóstico integral con motor híbrido.",
        fuentes_consultadas=["MP"],
        puertos=puertos_hibridos_para_caso(indice, "C01", registro=registro, fecha_base="2021-01", n_iteraciones=800),
    )
    assert salida.presupuesto.estado == "conectado"
    assert salida.modelo_predictivo.estado == "conectado"
    assert salida.matriz_riesgo.estado == "conectado"
    assert salida.presupuesto.calculo_id and salida.presupuesto.calculo_id.startswith("hib-")


def test_mcp_riesgo_hibrido_evaluar_abierto_y_directo():
    sesion = Sesion(":memory:", ocr=(None, None))

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            assert "riesgo_hibrido_evaluar" in nombres

            # Modo directo sin abrir caso
            r1 = await c.call_tool("riesgo_hibrido_evaluar", {
                "monto_clp": 400_000_000,
                "fecha_base": "2022-06",
                "institucion": "SERVIU",
                "tipo_contrato": "suma_alzada",
                "reajuste_polinomico": False,
                "n_iteraciones": 1000,
            })
            assert not r1.is_error
            d1 = json.loads(r1.content[0].text)
            assert d1["modo_consulta"] == "monto_directo"
            assert d1["desierta_m7"]["institucion_usada"] == "SERVIU"
            assert d1["presupuesto_al_presente"]["monto_actualizado_clp"] > 400_000_000

            # Modo caso abierto (C01) con calculo_id registrado para F4
            await c.call_tool("caso_abrir", {"codigo": "C01", "modo": "ofertante"})
            r2 = await c.call_tool("riesgo_hibrido_evaluar", {
                "fecha_base": "2023-06",
                "reajuste_polinomico": True,
                "n_iteraciones": 1000,
            })
            assert not r2.is_error
            d2 = json.loads(r2.content[0].text)
            assert d2["calculo_id"].startswith("hib-")
            assert d2["calculo_id"] in sesion.registro.calculos("C01", [d2["calculo_id"]])
            assert len(d2["monte_carlo_oferta"]["tornado_spearman"]) >= 4

            # Error limpio si pasa n_iteraciones=0 (no silenciado por fallback)
            r_err = await c.call_tool("riesgo_hibrido_evaluar", {"n_iteraciones": 0})
            assert r_err.is_error and "n_iteraciones" in r_err.content[0].text

    asyncio.run(correr())


def test_hibrido_licitacion_pequena_normaliza_canasta_y_valida_entradas():
    # Licitación pequeña ($4M): costo de ofertar no puede ser $1,5M
    peq = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=4_000_000,
        codigo="1388974-34-L126",
        pesos_canasta={"grupo:95": 60, "grupo:99": 40},  # sin normalizar -> debe normalizar a 0.6/0.4
        n_iteraciones=500,
    )
    assert peq["parametros_simulacion"]["costo_ofertar_clp"] == 150_000
    assert peq["parametros_simulacion"]["canasta_ine"] == {"grupo:95": 0.6, "grupo:99": 0.4}

    # Cuando costo_estimado > presupuesto_actualizado, extiende grilla hasta 1.25x
    ajustado = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=100_000_000,
        costo_estimado_clp=105_000_000,
        n_iteraciones=500,
    )
    razones = [c["razon_sobre_presupuesto_actualizado"] for c in ajustado["curva_valor_esperado"]]
    assert 1.25 in razones

    # Validación estricta de parámetros inválidos
    for kwargs in [
        {"plazo_meses": 0},
        {"plazo_meses": True},
        {"n_iteraciones": 10},
        {"n_iteraciones": False},
        {"peso_materiales": 1.5},
        {"peso_materiales": float("nan")},
        {"cobertura_reajuste": -0.1},
        {"cobertura_reajuste": float("inf")},
        {"margen_meta_pct": float("nan")},
        {"oferta_clp": float("nan")},
        {"costo_estimado_clp": float("inf")},
        {"n_competidores": 0},
        {"costo_ofertar_clp": -100},
        {"pesos_canasta": {"grupo:95": -1}},
    ]:
        with pytest.raises(ValueError):
            evaluar_riesgo_hibrido(100_000_000, **kwargs)

    for bad_pres in [float("nan"), float("inf"), True, 0, -1]:
        with pytest.raises(ValueError):
            evaluar_riesgo_hibrido(bad_pres, n_iteraciones=200)


def test_propiedades_matematicas_cuantiles_monotonicidad_y_plazos_largos():
    kw = dict(
        presupuesto_actualizado_clp=300_000_000,
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        n_iteraciones=1500,
        semilla=12345,
    )
    r1 = evaluar_riesgo_hibrido(**kw)
    r2 = evaluar_riesgo_hibrido(**kw)
    assert r1 == r2  # determinismo exacto

    mc = r1["monte_carlo_oferta"]
    assert mc["cvar_10_pct"] <= mc["margen_p10_pct"] <= mc["margen_mediano_pct"] <= mc["margen_p90_pct"]

    # Monotonicidad estricta en la curva de precios (Common Random Numbers)
    curva = r1["curva_valor_esperado"]
    for a, b in zip(curva, curva[1:]):
        assert b["margen_esperado_pct"] >= a["margen_esperado_pct"]
        assert b["prob_perdida_si_gana_pct"] <= a["prob_perdida_si_gana_pct"]
        assert b["prob_ganar_pct"] <= a["prob_ganar_pct"]

    # Reajuste polinómico reduce la dispersión (P90 - P10)
    r_reaj = evaluar_riesgo_hibrido(**kw, reajuste_polinomico=True)
    disp_sin = mc["margen_p90_pct"] - mc["margen_p10_pct"]
    disp_con = r_reaj["monte_carlo_oferta"]["margen_p90_pct"] - r_reaj["monte_carlo_oferta"]["margen_p10_pct"]
    assert disp_con < disp_sin

    # Plazos largos (>24m) usan composición multi-bloque: 8 años sin reajuste destruye margen,
    # pero con reajuste polinómico el P10 queda contenido.
    # (Con triangular real hasta 13% desvío / 4m atraso + acoplamiento de cola, P10 a 48m ronda -26%.)
    r_48 = evaluar_riesgo_hibrido(**kw, plazo_meses=48)
    r_96_sin = evaluar_riesgo_hibrido(**kw, plazo_meses=96, reajuste_polinomico=False)
    r_96_con = evaluar_riesgo_hibrido(**kw, plazo_meses=96, reajuste_polinomico=True)
    assert r_48["monte_carlo_oferta"]["margen_p10_pct"] > -30.0
    assert r_96_con["monte_carlo_oferta"]["margen_p10_pct"] > r_96_sin["monte_carlo_oferta"]["margen_p10_pct"] + 20.0
    assert r_96_con["monte_carlo_oferta"]["margen_p10_pct"] > -20.0


def test_matriz_riesgo_y_reduccion_incertidumbre_invariantes_completos():
    res = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-86-LE24",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        tipo_contrato="suma_alzada",
        reajuste_polinomico=False,
        n_iteraciones=1500,
        semilla=77,
    )
    # Serialización JSON estricta sin NaN ni Infinity
    json.dumps(res, allow_nan=False)

    mr = res["matriz_riesgo"]
    riesgos = mr["riesgos"]
    # 5 riesgos de erosión y calidad + desierta O1 (si hay logit) + insuficiencia de margen
    assert {"alza_materiales", "desvio_ejecucion", "extension_plazo", "licitacion_desierta_m7",
            "calidad_datos_presupuesto", "insuficiencia_margen"} <= {r["id"] for r in riesgos}
    ids_celdas = [rid for fila in mr["celdas_3x3"].values() for col in fila.values() for rid in col]
    assert sorted(ids_celdas) == sorted(r["id"] for r in riesgos)
    assert sum(mr["resumen"]["conteo_severidad"].values()) == len(riesgos)
    assert 0 <= mr["resumen"]["puntaje_riesgo_total_0_100"] <= 100
    for r in riesgos:
        assert 0 <= r["puntaje_0_100"] <= 100
        assert 0 <= r["probabilidad_pct"] <= 100
        assert r["impacto_p90_margen_pp"] >= 0 and r["impacto_p90_clp"] >= 0

    ri = res["reduccion_incertidumbre"]
    assert ri["linea_base"]["amplitud_p90_p10_pp"] > 0
    assert ri["accion_mayor_reduccion"]["id"] == "reajuste_polinomico"
    assert ri["accion_mayor_reduccion"]["reduccion_amplitud_pct"] > 30.0
    assert any(p["id"] == "cierre_precio_insumo_critico" for p in ri["palancas"])

    # Si el reajuste y precios unitarios ya están activos, no deben aparecer como acción pendiente
    res_protegido = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        codigo="1019-86-LE24",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2},
        tipo_contrato="precios_unitarios",
        reajuste_polinomico=True,
        n_iteraciones=1500,
        semilla=77,
    )
    ri_p = res_protegido["reduccion_incertidumbre"]
    p_reaj = next(p for p in ri_p["palancas"] if p["id"] == "reajuste_polinomico")
    p_mod = next(p for p in ri_p["palancas"] if p["id"] == "modalidad_precios_unitarios")
    assert p_reaj["ya_aplicada"] is True and p_reaj["reduccion_amplitud_pp"] > 0
    assert p_mod["ya_aplicada"] is True and p_mod["reduccion_amplitud_pp"] > 0
    assert ri_p["accion_mayor_reduccion"]["id"] == "cotizaciones_y_apu_internos"

    # Sin itemizado (solo division:42), NO debe ofrecer "fijar precio con proveedor" para una división genérica
    res_global = evaluar_riesgo_hibrido(300_000_000, division="42", n_iteraciones=1000, semilla=77)
    assert not any(p["id"] == "cierre_precio_insumo_critico" for p in res_global["reduccion_incertidumbre"]["palancas"])

    # Reajuste activo con cobertura 0% no debe afirmar "80%" en la etiqueta
    res_cob0 = evaluar_riesgo_hibrido(
        300_000_000, reajuste_polinomico=True, cobertura_reajuste=0.0, n_iteraciones=1000, semilla=77
    )
    p_reaj0 = next(p for p in res_cob0["reduccion_incertidumbre"]["palancas"] if p["id"] == "reajuste_polinomico")
    assert "0%" in p_reaj0["nombre"]


def test_matriz_detecta_riesgo_critico_por_mezcla_iva():
    db = sqlite3.connect(":memory:")
    idx = Indice(db, ocr=(None, None))
    db.execute("INSERT INTO licitaciones VALUES (?, ?)", ("IVA1", json.dumps({
        "codigo": "1019-1-O126", "nombre": "Reposición puente", "mandante": "Dirección de Vialidad",
        "tipo_mandante": "MOP", "tipo_licitacion": "O1", "monto_estimado_clp": 119_000_000,
        "fechas": {"publicacion": "2026-06-01"}, "documentos": [{"doc_id": "IT-01", "tipo": "itemizado"}],
    })))
    db.execute("INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("IVA1", "IT-01", 1, "1.1", "1", "Hormigón G25 losa", "m3", "100", "1000000", 0))
    db.commit()

    res = evaluar_riesgo_hibrido_caso(idx, "IVA1", fecha_base="2025-06", n_iteraciones=800)
    cal = next(r for r in res["matriz_riesgo"]["riesgos"] if r["id"] == "calidad_datos_presupuesto")
    assert cal["severidad"] == "critico"
    assert cal["impacto_p90_margen_pp"] == pytest.approx(15.97, abs=0.05)
    assert res["semaforo_integrado"] == "alto_riesgo"


def test_robustez_brecha_desfase_sin_inversion_de_signo_y_acoplamiento_cola():
    # 1. Presupuesto desfasado (+30% sobre oficial) DEBE subir el riesgo de desierta, nunca bajarlo
    al_dia = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        tipo_mandante="MOP",
        n_iteraciones=1500,
        semilla=99,
    )
    desfasado = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=650_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        tipo_mandante="MOP",
        n_iteraciones=1500,
        semilla=99,
    )
    assert desfasado["desierta_brecha_o1"]["disponible"] is True
    assert desfasado["desierta_brecha_o1"]["probabilidad"] > al_dia["desierta_brecha_o1"]["probabilidad"]
    # M7 recibe el monto oficial en ambos casos -> no invierte el signo al inflar por IPMIC
    assert desfasado["desierta_m7"]["probabilidad"] == al_dia["desierta_m7"]["probabilidad"]

    # 2. A lo largo de la curva VE(p), mayor precio => menor P(ganar) y mayor P(desierta)
    curva = desfasado["curva_valor_esperado"]
    for a, b in zip(curva, curva[1:]):
        assert b["prob_desierta_pct"] >= a["prob_desierta_pct"]
        assert b["prob_ganar_pct"] <= a["prob_ganar_pct"]

    # 3. Acoplamiento de cola en Monte Carlo refleja mayor pérdida extrema (CVaR10 más conservador)
    sin_cola = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.5},
        n_iteraciones=2000,
        semilla=99,
        acoplamiento_cola=0.0,
    )
    con_cola = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=500_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.5},
        n_iteraciones=2000,
        semilla=99,
        acoplamiento_cola=0.35,
    )
    assert con_cola["monte_carlo_oferta"]["cvar_10_pct"] < sin_cola["monte_carlo_oferta"]["cvar_10_pct"]
    assert con_cola["monte_carlo_oferta"]["cvar_10_pct"] <= con_cola["monte_carlo_oferta"]["margen_p10_pct"]

    # 4. Logit brecha O1 avisa explícitamente si el mandante está fuera del alcance MOP O1
    fuera = evaluar_desierta_brecha_o1("1019-86-LE24", 100_000_000, 1.25, tipo_mandante="SERVIU")
    assert fuera["confianza"] == "referencia_fuera_o1" and fuera["advertencia"] is not None


def test_prob_ganar_sin_fuga_y_condicionada_a_no_desierta():
    modelo = json.loads((RAIZ / "modelos" / "riesgo_ganar" / "modelo_ganar.json").read_text(encoding="utf-8"))
    assert modelo["condicionado_a"] == "licitacion_no_desierta"
    assert "antes" in modelo["competencia_esperada"]["definicion"]
    # Sin parámetro, la competencia sale del historial de la unidad o de la mediana global O1, no de un 5 fijo
    _, origen = competencia_esperada_unidad("UNIDAD-INEXISTENTE-X")
    assert origen == "mediana_global_o1"
    un = next(iter(modelo["competencia_esperada"]["por_unidad"]))
    valor, origen = competencia_esperada_unidad(f"{un}-1-O124")
    assert origen == "historial_unidad_o1" and valor == modelo["competencia_esperada"]["por_unidad"][un]


def test_desierta_usa_oferta_minima_esperada_no_la_propia():
    # Mercado al presupuesto: ofertar bajo baja el riesgo; ofertar sobre el mercado ya no lo cambia
    bajo = evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.0, razon_oferta_propia=0.80)
    sobre = evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.0, razon_oferta_propia=1.60)
    muy_sobre = evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.0, razon_oferta_propia=3.0)
    solo_mercado = evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.0)
    assert bajo["probabilidad"] < sobre["probabilidad"]
    assert muy_sobre["probabilidad"] - sobre["probabilidad"] < 0.01
    assert muy_sobre["probabilidad"] == pytest.approx(solo_mercado["probabilidad"], abs=0.002)
    # Mercado caro sube el riesgo aunque mi oferta sea la misma
    caro = evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.35, razon_oferta_propia=1.0)
    assert caro["probabilidad"] > evaluar_desierta_mercado_o1("1369-30-O126", 500_000_000, 1.0, 1.0)["probabilidad"]


def test_valor_esperado_descuenta_la_desierta_una_sola_vez():
    res = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=600_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        tipo_mandante="MOP",
        n_iteraciones=800,
        semilla=7,
    )
    costo = res["parametros_simulacion"]["costo_ofertar_clp"]
    assert res["parametros_simulacion"]["origen_brecha_mercado"] == "desfase_ipmic_presupuesto_actualizado"
    for c in res["curva_valor_esperado"]:
        ve = (1 - c["prob_desierta_pct"] / 100) * (c["prob_ganar_pct"] / 100) * c["margen_esperado_clp"] - costo
        assert c["valor_esperado_clp"] == pytest.approx(ve, rel=0.002, abs=2_000)


def test_mandante_con_monto_directo_usa_el_desfase_contra_el_oficial():
    sesion = Sesion(":memory:", ocr=(None, None))
    r = sesion.evaluar_riesgo_hibrido({"monto_clp": 800_000_000, "fecha_base": "2022-01",
                                       "fecha_destino": "2026-10", "institucion": "MOP",
                                       "n_iteraciones": 500})
    ps = r["parametros_simulacion"]
    assert ps["presupuesto_oficial_clp"] == 800_000_000
    assert ps["brecha_desfase_actualizado_sobre_oficial"] > 1.05
    sin_fecha = sesion.evaluar_riesgo_hibrido({"monto_clp": 800_000_000, "n_iteraciones": 500})
    assert sin_fecha["supuesto_fecha_base"].startswith("SUPUESTO")
    assert sin_fecha["advertencias"][0].startswith("SUPUESTO")


def test_semaforo_no_lo_enciende_un_supuesto_y_marca_optimo_en_borde():
    res = evaluar_riesgo_hibrido(presupuesto_actualizado_clp=650_000_000, presupuesto_oficial_clp=500_000_000,
                                 codigo="1369-30-O126", n_iteraciones=800)
    mr = res["matriz_riesgo"]
    assert all(r["base"] in ("datos", "supuesto_editable") for r in mr["riesgos"])
    assert res["motivos_semaforo"]
    if res["semaforo_integrado"] == "alto_riesgo":
        assert not any("supuestos editables" in m for m in res["motivos_semaforo"])
    opt = res["recomendaciones_precio"]["optimo_valor_esperado"]
    bordes = (res["curva_valor_esperado"][0]["oferta_clp"], res["curva_valor_esperado"][-1]["oferta_clp"])
    assert opt["en_borde_de_grilla"] == (opt["oferta_clp"] in bordes)
    if opt["en_borde_de_grilla"]:
        assert any("borde de la grilla" in a for a in res["advertencias"])


def test_presupuesto_oficial_es_el_de_la_ficha_con_itemizado_con_iva():
    """Regresión A03-11: con ficha neta 100M e itemizado 119M (con IVA) se usaba el itemizado."""
    import json
    import sqlite3

    from agente.ingesta.indice import Indice
    from agente.reglas.riesgo_hibrido import evaluar_riesgo_hibrido_caso

    db = sqlite3.connect(":memory:")
    idx = Indice(db, ocr=(None, None), cache_ocr=None)
    db.execute("INSERT INTO licitaciones VALUES (?,?)", ("IVA1", json.dumps({
        "codigo": "IVA1", "nombre": "Reposición puente", "mandante": "MOP", "tipo_mandante": "MOP",
        "tipo_licitacion": "O1", "monto_estimado_clp": 100_000_000,
        "fechas": {"publicacion": "2026-06-01"}, "documentos": [{"doc_id": "IT-01", "tipo": "itemizado"}]})))
    db.execute("INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("IVA1", "IT-01", 1, "1.1", "1", "Hormigón G25 losa", "m3", "119", "1000000", 0))
    db.commit()
    res = evaluar_riesgo_hibrido_caso(idx, "IVA1", fecha_base="2026-01", n_iteraciones=200)
    assert res["parametros_simulacion"]["presupuesto_oficial_clp"] == 100_000_000


def test_confianza_o1_solo_para_mop_o1():
    """Regresión A01-04: LP y mandante desconocido salían con confianza alta_o1_mop."""
    from agente.reglas.riesgo_hibrido import evaluar_desierta_brecha_o1
    assert evaluar_desierta_brecha_o1("6-23-O126", 1e8, 1.1, tipo_mandante="MOP")["confianza"] == "alta_o1_mop"
    lp = evaluar_desierta_brecha_o1("C01", 1e8, 1.1, tipo_mandante="MOP", tipo_licitacion="LP")
    assert lp["confianza"] == "referencia_fuera_o1" and "LP" in lp["advertencia"]
    sin = evaluar_desierta_brecha_o1("SIMULACION", 1e8, 1.1)
    assert sin["confianza"] == "referencia_fuera_o1" and sin["advertencia"]
    supone = evaluar_desierta_brecha_o1("SIMULACION", 1e8, 1.1, tipo_mandante="MOP")
    assert supone["confianza"] == "media_supone_o1"


def test_cli_monto_con_fecha_base_conserva_presupuesto_oficial(capsys):
    """Regresión A04-02: la CLI tomaba el monto actualizado como oficial y fijaba 5 competidores."""
    import json as _json

    from agente.reglas.riesgo_hibrido import _cli
    _cli(["--monto", "500000000", "--fecha-base", "2021-01", "--iteraciones", "200"])
    r = _json.loads(capsys.readouterr().out)
    assert r["parametros_simulacion"]["presupuesto_oficial_clp"] == 500_000_000


def test_cola_estable_entre_plazos_con_bloque_de_resto():
    """Regresión A04-03: la cola se activaba en ~50% a 47 meses y ~18% a 48."""
    from agente.reglas.presupuesto import cargar_ipmic
    from agente.reglas.riesgo_hibrido import _generar_escenarios_base
    ip = cargar_ipmic()
    c = {"grupo:95": 0.5, "grupo:99": 0.3, "division:42": 0.2}
    tasas = []
    for plazo in (36, 47, 48):
        a = _generar_escenarios_base(c, plazo, "suma_alzada", False, 0.8, 0.55, 2000, 77, ip, acoplamiento_cola=0.0)[0]
        b = _generar_escenarios_base(c, plazo, "suma_alzada", False, 0.8, 0.55, 2000, 77, ip, acoplamiento_cola=0.35)[0]
        tasas.append(sum(y["desvio_obra"] > x["desvio_obra"] + 1e-12 for x, y in zip(a, b)) / 2000)
    assert all(0.10 <= t <= 0.30 for t in tasas), tasas


def test_contrafactuales_usan_el_mismo_acoplamiento_de_cola():
    """Regresión A04-07: con cobertura 0% el reajuste debe tener efecto exactamente 0."""
    r = evaluar_riesgo_hibrido(5e8, pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.5}, reajuste_polinomico=True,
                               cobertura_reajuste=0.0, acoplamiento_cola=0.8, n_iteraciones=600, semilla=42)
    p = next(x for x in r["reduccion_incertidumbre"]["palancas"] if x["id"] == "reajuste_polinomico")
    assert p["reduccion_amplitud_pp"] == 0.0 and p["mejora_p10_pp"] == 0.0


def test_matriz_incluye_desierta_o1_y_margen_insuficiente():
    """Regresión A04-08: 62% desierta O1 quedaba como riesgo bajo; pérdida 100% puntuaba 33/100."""
    r1 = evaluar_riesgo_hibrido(9e8, presupuesto_oficial_clp=5e8, codigo="5268-1-O126", oferta_clp=9e8,
                                costo_estimado_clp=7e8, tipo_contrato="precios_unitarios", reajuste_polinomico=True,
                                cobertura_reajuste=0.9, tipo_mandante="MOP", n_iteraciones=600, semilla=42)
    o1 = next(x for x in r1["matriz_riesgo"]["riesgos"] if x["id"] == "licitacion_desierta_o1")
    assert o1["severidad"] in ("alto", "critico")
    assert any("desierta O1" in m for m in r1["motivos_semaforo"]) or r1["semaforo_integrado"] == "alto_riesgo"
    r2 = evaluar_riesgo_hibrido(5e8, presupuesto_oficial_clp=5e8, codigo="1369-30-O126", oferta_clp=5e8,
                                costo_estimado_clp=5.6e8, tipo_contrato="precios_unitarios", reajuste_polinomico=True,
                                cobertura_reajuste=0.9, n_iteraciones=600, semilla=42)
    assert r2["matriz_riesgo"]["resumen"]["conteo_severidad_con_datos"]["critico"] >= 1
    assert r2["matriz_riesgo"]["resumen"]["puntaje_riesgo_total_0_100"] >= 60


def test_sensibilidad_arana_calcula_quiebre_exacto_y_reacciona_a_reajuste():
    r_sin = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=1_000_000_000,
        oferta_clp=1_000_000_000,
        costo_estimado_clp=880_000_000,
        pesos_canasta={"grupo:95": 0.6, "grupo:99": 0.4},
        peso_materiales=0.55,
        reajuste_polinomico=False,
        plazo_meses=12,
        n_iteraciones=500,
        semilla=11,
    )
    arana = r_sin["sensibilidad_arana"]
    por_id = {v["id"]: v for v in arana["variables"]}
    assert {"costo_directo_total", "materiales_total", "mano_obra_y_equipos", "extension_plazo", "grupo:95", "grupo:99"} <= set(por_id)

    # Oferta=1000, Costo=880 -> margen=120; con materiales peso=0.55 sin reajuste:
    # quiebre = 120 / (880 * 0.55) = 24.79% -> con +30% entra en pérdida.
    mat = por_id["materiales_total"]
    assert mat["quiebre_margen_cero_pct"] == pytest.approx(24.8, abs=0.2)
    assert mat["pierde_si_sube_30pct"] is True
    assert mat["margen_en_mas_30_pct"] < 0.0
    assert any(a["id"] == "materiales_total" for a in arana["alertas_alza_30pct"])

    # Con reajuste polinómico (80% cubierto), la pendiente cae a 0.55 * 0.20 = 0.11 y resiste +30%
    r_con = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=1_000_000_000,
        oferta_clp=1_000_000_000,
        costo_estimado_clp=880_000_000,
        pesos_canasta={"grupo:95": 0.6, "grupo:99": 0.4},
        peso_materiales=0.55,
        reajuste_polinomico=True,
        cobertura_reajuste=0.80,
        plazo_meses=12,
        n_iteraciones=500,
        semilla=11,
    )
    mat_con = next(v for v in r_con["sensibilidad_arana"]["variables"] if v["id"] == "materiales_total")
    assert mat_con["quiebre_margen_cero_pct"] > 100.0
    assert mat_con["pierde_si_sube_30pct"] is False


def test_informe_determinista_y_tool_mcp(tmp_path):
    from pathlib import Path
    from agente.reglas.informe_riesgo import construir_informe_html
    from conector.servidor import ejecutar
    from conector.sesion import Sesion

    r = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=600_000_000,
        presupuesto_oficial_clp=500_000_000,
        codigo="1369-30-O126",
        pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.5},
        tipo_mandante="MOP",
        n_iteraciones=600,
        semilla=21,
    )
    inf = construir_informe_html(r, nombre="Puente prueba", mandante="Dirección de Vialidad")
    assert inf["generado_ms"] < 500.0
    assert "svg-arana" in inf["html"]
    assert "Matriz de riesgo" in inf["html"]
    assert "Quiebre (margen 0%)" in inf["html"]
    assert inf["archivo_sugerido"] == "informe_riesgo_1369-30-O126.html"

    # Llamada vía dispatcher MCP riesgo_informe_generar
    ses = Sesion(db_ruta=tmp_path / "c.sqlite", ocr=(None, None))
    texto, es_error = ejecutar(ses, "riesgo_informe_generar", {
        "monto_clp": 500_000_000,
        "codigo": "TEST-INF-26",
        "nombre": "Obra informe rápido",
        "institucion": "MOP",
        "n_iteraciones": 400,
    })
    assert not es_error, texto
    datos = json.loads(texto)
    ruta_inf = Path(datos["ruta_informe"])
    assert ruta_inf.exists()
    assert "Obra informe rápido" in ruta_inf.read_text(encoding="utf-8")
    ruta_inf.unlink(missing_ok=True)


def test_flujo_caja_van_exigencia_propietario_y_tir():
    from agente.reglas.riesgo_hibrido import _van_flujos

    r_12 = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=1_000_000_000,
        oferta_clp=1_000_000_000,
        costo_estimado_clp=880_000_000,
        costo_ofertar_clp=5_000_000,
        plazo_meses=12,
        tasa_exigencia_anual_pct=12.0,
        desfase_pago_meses=1,
        retencion_pct=0.05,
        n_iteraciones=800,
        semilla=33,
    )
    r_25 = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=1_000_000_000,
        oferta_clp=1_000_000_000,
        costo_estimado_clp=880_000_000,
        costo_ofertar_clp=5_000_000,
        plazo_meses=12,
        tasa_exigencia_anual_pct=25.0,
        desfase_pago_meses=1,
        retencion_pct=0.05,
        n_iteraciones=800,
        semilla=33,
    )
    v12 = r_12["flujo_caja_van"]
    v25 = r_25["flujo_caja_van"]

    # 13 períodos (mes 0 a mes 13 con 1 mes de desfase); suma de curva S = 100%
    assert len(v12["flujo_mensual"]) == 14
    assert sum(f["avance_curva_s_pct"] for f in v12["flujo_mensual"]) == pytest.approx(100.0, abs=0.1)
    assert v12["resumen"]["capital_trabajo_max_clp"] > 0

    # A mayor exigencia del propietario, menor VAN base y menor VAN esperado
    assert v25["resumen"]["van_base_clp"] < v12["resumen"]["van_base_clp"]
    assert v25["resumen"]["van_esperado_clp"] < v12["resumen"]["van_esperado_clp"]

    # Sensibilidad por exigencia estrictamente decreciente
    sens = v12["sensibilidad_exigencia"]
    for a, b in zip(sens, sens[1:]):
        assert b["van_base_clp"] <= a["van_base_clp"]

    # Si existe TIR base, evaluar el VAN a esa TIR debe dar ~0
    tir = v12["resumen"]["tir_anual_base_pct"]
    if tir is not None:
        flujos = [f["flujo_neto_clp"] for f in v12["flujo_mensual"]]
        assert abs(_van_flujos(flujos, tir)) < 50_000

    # Quiebre VAN = 0 es más estricto que quiebre margen nominal = 0% cuando exigencia > 0
    mat = next(v for v in r_12["sensibilidad_arana"]["variables"] if v["id"] == "materiales_total")
    assert mat["quiebre_van_cero_pct"] is not None
    assert mat["quiebre_van_cero_pct"] < mat["quiebre_margen_cero_pct"]
