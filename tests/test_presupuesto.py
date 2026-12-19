"""Pruebas del motor de extracción y actualización de presupuestos al presente (INE IPMIC)."""
import asyncio
import json
import sqlite3

import pytest
from mcp import Client

from agente.ingesta.indice import Indice
from agente.reglas.presupuesto import (
    actualizar_presupuesto_caso,
    actualizar_presupuesto_global,
    cargar_ipmic,
    cargar_referencia_mop,
    clasificar_partida_ipmic,
    detectar_division,
    extraer_datos_presupuesto,
    extraer_fecha_base_documentos,
    normalizar_anio_mes,
)
from conector.servidor import crear_servidor
from conector.sesion import RAIZ, Sesion


def test_base_ipmic_completa_y_continua():
    datos = cargar_ipmic()
    meta = datos["metadata"]
    assert meta["rango_general"][0] == "2017-01"
    assert meta["rango_desglose"][0] == "2019-01"
    assert meta["ultimo_mes"] >= "2026-10"
    assert set(datos["divisiones"]) == {"41", "42", "43"}
    assert len(datos["grupos"]) == 18
    assert datos["general"]["serie"]["2023-08"] == 158.34
    assert datos["general"]["serie"]["2023-09"] == 158.48


def test_referencia_mop_cargada():
    ref = cargar_referencia_mop()
    assert ref is not None
    assert ref["metadata"]["n_o1_con_monto_estimado"] > 6000
    assert ref["razon_mediana_ofertas_sobre_presupuesto"]["mediana"] > 1.0
    assert len(ref["impacto_desierta_por_tramo"]) == 6


@pytest.mark.parametrize("entrada, esperado, espera_aviso", [
    ("2024-03", "2024-03", False),
    ("2024-03-15T18:00", "2024-03", False),
    ("15-03-2024", "2024-03", False),
    ("marzo de 2024", "2024-03", False),
    ("Oct. 2023", "2023-10", False),
    ("2022", "2022-06", True),
])
def test_normalizar_anio_mes(entrada, esperado, espera_aviso):
    ym, avisos = normalizar_anio_mes(entrada)
    assert ym == esperado
    assert bool(avisos) is espera_aviso


def test_normalizar_anio_mes_invalido():
    with pytest.raises(ValueError):
        normalizar_anio_mes("ayer")


@pytest.mark.parametrize("nombre, mandante, esperado", [
    ("Mejoramiento puente y accesos ruta S-10", "Dirección de Vialidad", "42"),
    ("Reposición Escuela Básica Los Álamos", "Dirección de Arquitectura", "41"),
    ("Mantención instalación eléctrica y alumbrado público", "Municipalidad", "43"),
    ("CONSTRUCCION ALUMBRADO FOTOVOLTAICO SECTOR HUENAO RUTA W-571", "Municipalidad", "43"),
    ("SERVICIO MANTENCIÓN REPARACIÓN CALDERAS A PELLET", "Escuela Rural", "43"),
])
def test_detectar_division(nombre, mandante, esperado):
    cod, _ = detectar_division(nombre, mandante)
    assert cod == esperado


def test_fecha_base_posterior_a_destino_avisa_deflactacion():
    res = actualizar_presupuesto_global(100_000_000, "2026-10", "2024-01", division="42")
    assert res["meses_desfase"] < 0
    assert any("deflactación" in a for a in res["avisos"])


@pytest.mark.parametrize("fecha_sucia", [
    "2024-13", "2024-00", "99/2024", "", "   ", "2024-03; DROP TABLE", "marzo 2024 extra"
])
def test_normalizar_anio_mes_rechaza_entradas_sucias(fecha_sucia):
    with pytest.raises(ValueError):
        normalizar_anio_mes(fecha_sucia)


@pytest.mark.parametrize("monto_malo", [float("nan"), float("inf"), float("-inf"), True, False, 0, -50])
def test_actualizar_global_rechaza_montos_no_finitos_o_booleanos(monto_malo):
    with pytest.raises(ValueError):
        actualizar_presupuesto_global(monto_malo, "2024-01")


def test_actualizar_itemizado_tolera_partidas_en_cero_y_rechaza_negativas():
    from agente.reglas.presupuesto import actualizar_itemizado
    partidas = [
        {"codigo": "1.1", "descripcion": "Hormigón G25", "unidad": "m3", "cantidad": "10", "precio_unitario": "100000"},
        {"codigo": "1.2", "descripcion": "Acero A630", "unidad": "kg", "cantidad": "0", "precio_unitario": "1500"},
    ]
    res = actualizar_itemizado(partidas, "2023-01", "2026-10")
    assert res["monto_original_clp"] == 1_000_000
    assert res["partidas"][1]["total_actualizado_clp"] == 0
    assert res["partidas"][1]["precio_unitario_actualizado_clp"] > 0

    with pytest.raises(ValueError):
        actualizar_itemizado(
            [{"codigo": "1.1", "descripcion": "Hormigón", "unidad": "m3", "cantidad": "-1", "precio_unitario": "1000"}],
            "2023-01",
        )
    with pytest.raises(ValueError):
        actualizar_itemizado(
            [{"codigo": "1.1", "descripcion": "Hormigón", "unidad": "m3", "cantidad": "0", "precio_unitario": "1000"}],
            "2023-01",
        )


@pytest.mark.parametrize("descripcion, nivel, codigo", [
    ("Hormigón G25 losa de tablero", "grupo", "95"),
    ("Pavimento de hormigón en accesos", "grupo", "95"),
    ("Carpeta asfáltica en caliente e=5cm", "grupo", "96"),
    ("Acero de refuerzo A630-420H", "grupo", "99"),
    ("Barandas metálicas", "grupo", "101"),
    ("Moldajes", "grupo", "68"),
    ("Relleno estructural compactado", "grupo", "97"),
    ("Instalación de faenas", "division", "42"),
])
def test_clasificar_partida_ipmic(descripcion, nivel, codigo):
    res = clasificar_partida_ipmic(descripcion, division_defecto="42")
    assert res["nivel"] == nivel
    assert res["codigo_serie"] == codigo


def test_actualizar_presupuesto_global_exacto_y_limites():
    res = actualizar_presupuesto_global(1_000_000_000, "2020-12", "2023-12", division="42")
    assert res["modo"] == "global"
    assert res["monto_actualizado_clp"] > 1_400_000_000
    assert res["delta_pct"] > 40.0
    assert res["meses_desfase"] == 36
    assert res["avisos"] == []

    res_fut = actualizar_presupuesto_global(100_000_000, "2024-01", "2027-06", division="42")
    assert res_fut["fecha_destino_usada"] == cargar_ipmic()["metadata"]["ultimo_mes"]
    assert any("último mes publicado" in a for a in res_fut["avisos"])

    res_pre = actualizar_presupuesto_global(100_000_000, "2018-06", "2025-06", division="42")
    assert res_pre["serie"]["nivel"] == "general"
    assert res_pre["monto_actualizado_clp"] > 140_000_000
    assert len(res_pre["avisos"]) >= 1


def test_actualizar_caso_c01_por_partida_y_estres():
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    indice.ingerir_foto("C01", RAIZ / "evals" / "casos" / "C01" / "foto")

    datos = extraer_datos_presupuesto(indice, "C01")
    assert datos["tiene_itemizado_valorizado"] is True
    assert datos["n_partidas_valorizadas"] == 10
    assert datos["division_ipmic"]["codigo"] == "42"
    assert datos["cuadratura_ficha_itemizado"] is not None

    res = actualizar_presupuesto_caso(indice, "C01", fecha_base="2020-12", fecha_destino="2026-10")
    # C01 tiene itemizado ($146,5M) vs ficha ($450M, razón 0,33): activa el freno de cuadratura
    assert res["resumen"]["metodo_principal"] == "global_freno_cuadratura"
    assert res["resumen"]["freno_cuadratura_aplicado"] is True
    assert res["resumen"]["monto_original_clp"] == 450_000_000
    assert res["cuadratura_ficha_itemizado"]["freno_aplicado"] is True
    assert res["origen_fecha_base"]["tipo"] == "usuario"
    assert res["resumen"]["monto_actualizado_clp"] > res["resumen"]["monto_original_clp"]
    cobertura = res["actualizacion_por_partida"]["cobertura_clasificacion"]
    assert cobertura["n_por_grupo_material"] >= 7
    assert len(res["actualizacion_por_partida"]["top_impulsores_desfase"]) == 5
    estres = res["prueba_estres"]
    assert (estres["suma_alzada_sin_reajuste"]["erosion_margen_pp"]
            > estres["con_reajuste_polinomico"]["erosion_margen_pp"])
    assert len(res["sensibilidad_rezago"]) == 4


def test_actualizar_por_partida_cuando_itemizado_cuadra_con_ficha():
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    db.execute(
        "INSERT INTO licitaciones (caso_id, datos_json) VALUES (?, ?)",
        ("OK1", json.dumps({
            "codigo": "OK1", "nombre": "Reposición puente", "mandante": "MOP",
            "tipo_mandante": "MOP", "tipo_licitacion": "O1",
            "monto_estimado_clp": 100_000_000,
            "fechas": {"publicacion": "2026-06-01"},
            "documentos": [{"doc_id": "IT-01", "tipo": "itemizado"}],
        })),
    )
    db.execute(
        "INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("OK1", "IT-01", 1, "1.1", "1", "Hormigón G25 losa", "m3", "100", "1000000", 0),
    )
    db.commit()
    res = actualizar_presupuesto_caso(indice, "OK1", fecha_base="2023-06", fecha_destino="2026-10")
    assert res["resumen"]["metodo_principal"] == "por_partida"
    assert res["resumen"]["freno_cuadratura_aplicado"] is False
    assert res["resumen"]["monto_original_clp"] == 100_000_000


def test_detectar_fecha_base_en_documentos_indexados():
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    db.execute(
        "INSERT INTO licitaciones (caso_id, datos_json) VALUES (?, ?)",
        ("T01", json.dumps({
            "codigo": "T01", "nombre": "Reposición puente", "mandante": "MOP",
            "tipo_mandante": "MOP", "tipo_licitacion": "O1",
            "monto_estimado_clp": 500_000_000,
            "fechas": {"publicacion": "2026-06-01"},
            "documentos": [{"doc_id": "BA-01", "tipo": "bases_administrativas"}],
        })),
    )
    db.execute(
        "INSERT INTO documentos (caso_id, doc_id, tipo, archivo, sha256, n_paginas) VALUES (?,?,?,?,?,?)",
        ("T01", "BA-01", "bases_administrativas", "BA-01.pdf", "abc", 1),
    )
    db.execute(
        "INSERT INTO paginas (caso_id, doc_id, pagina, texto, sha256, requiere_ocr, lectura) "
        "VALUES (?,?,?,?,?,?,?)",
        ("T01", "BA-01", 1,
         "El presupuesto oficial fue calculado a valores de marzo de 2024 sin reajuste. "
         "El cierre de ofertas será en agosto de 2026.", "abc", 0, "texto"),
    )
    db.commit()

    halladas = extraer_fecha_base_documentos(indice, "T01", fecha_publicacion="2026-06-01")
    assert len(halladas) == 1
    assert halladas[0]["anio_mes"] == "2024-03"
    assert halladas[0]["confianza"] == "alta"

    res = actualizar_presupuesto_caso(indice, "T01", fecha_destino="2026-10")
    assert res["origen_fecha_base"]["tipo"] == "documento"
    assert res["resumen"]["fecha_base_usada"] == "2024-03"


def test_mcp_presupuesto_actualizar_abierto_y_directo():
    sesion = Sesion(":memory:", ocr=(None, None))

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            assert "presupuesto_actualizar" in nombres

            r1 = await c.call_tool("presupuesto_actualizar", {
                "monto_clp": 500_000_000,
                "fecha_base": "2021-01",
                "fecha_destino": "2026-10",
                "division": "42",
                "plazo_meses": 18,
            })
            assert not r1.is_error
            d1 = json.loads(r1.content[0].text)
            assert d1["modo_consulta"] == "monto_directo"
            assert d1["resumen"]["monto_actualizado_clp"] > 700_000_000

            await c.call_tool("caso_abrir", {"codigo": "C01", "modo": "ofertante"})
            r2 = await c.call_tool("presupuesto_actualizar", {
                "fecha_base": "2023-06",
                "fecha_destino": "2026-10",
            })
            assert not r2.is_error
            d2 = json.loads(r2.content[0].text)
            assert d2["calculo_id"].startswith("pres-")
            assert d2["resumen"]["metodo_principal"] == "global_freno_cuadratura"
            assert d2["resumen"]["monto_original_clp"] == 450_000_000
            assert d2["calculo_id"] in sesion.registro.calculos("C01", [d2["calculo_id"]])

            # Sin mes de precios: se supone un rezago de 12 meses y la respuesta lo marca
            r3 = await c.call_tool("presupuesto_actualizar", {"monto_clp": 100_000_000,
                                                              "fecha_destino": "2026-10"})
            assert not r3.is_error
            d3 = json.loads(r3.content[0].text)
            assert d3["supuesto_fecha_base"].startswith("SUPUESTO") and "2025-10" in d3["supuesto_fecha_base"]
            assert d3["resumen"]["monto_actualizado_clp"] > 100_000_000

    asyncio.run(correr())


def _caso_moneda(caso, **lic):
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    db.execute("INSERT INTO licitaciones (caso_id, datos_json) VALUES (?, ?)", (caso, json.dumps({
        "codigo": caso, "nombre": "Reposición puente", "mandante": "MOP", "tipo_mandante": "MOP",
        "tipo_licitacion": "O1", "fechas": {"publicacion": "2026-06-01"},
        "documentos": [{"doc_id": "IT-01", "tipo": "itemizado"}], **lic})))
    db.execute("INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)",
               (caso, "IT-01", 1, "1.1", "1", "Hormigón G25 losa", "m3", "100", "100", 0))
    db.commit()
    return indice


@pytest.mark.parametrize("moneda,codigo", [("Unidad de Fomento", "CLF"), ("Dólar", "USD"),
                                           ("UTM", "UTM"), ("Euro", "EUR")])
def test_moneda_no_convertida_no_se_actualiza_como_pesos(moneda, codigo):
    """Regresión A03-06: 10.000 UF del itemizado salían como $10.000 CLP actualizados."""
    indice = _caso_moneda("UF1", moneda=moneda, moneda_codigo=codigo, monto_estimado_original=10_000,
                          monto_estimado_clp=None, monto_publicado=True)
    with pytest.raises(ValueError, match=f"publicado en {codigo}") as e:
        actualizar_presupuesto_caso(indice, "UF1", fecha_base="2023-06", fecha_destino="2026-10")
    assert "no tiene monto_estimado_clp publicado" not in str(e.value)


def test_uf_convertida_avisa_doble_indexacion():
    """Regresión A03-06: UF a CLP de 2026-06 más IPMIC desde 2021-01 reajusta dos veces."""
    indice = _caso_moneda("UF2", moneda="Unidad de Fomento", moneda_codigo="CLF",
                          monto_estimado_original=10_000, monto_estimado_clp=395_000_000,
                          conversion_moneda={"moneda_origen": "CLF", "valor_uf_clp": 39_500.0,
                                             "fecha_uf": "2026-06-01", "monto_original": 10_000})
    res = actualizar_presupuesto_caso(indice, "UF2", fecha_base="2021-01", fecha_destino="2026-10")
    assert res["resumen"]["doble_indexacion_posible"] is True
    assert any("doble indexación" in a for a in res["avisos"])
    sin = actualizar_presupuesto_caso(indice, "UF2", fecha_base="2026-06", fecha_destino="2026-10")
    assert sin["resumen"]["doble_indexacion_posible"] is False


def test_moneda_m7_reconoce_unidad_de_fomento():
    from agente.reglas.riesgo_hibrido import _normalizar_moneda_m7
    assert _normalizar_moneda_m7("Unidad de Fomento") == "CLF"
    assert _normalizar_moneda_m7("Peso Chileno") == "CLP"


def _caso_partidas(caso, partidas, monto=100_000_000):
    db = sqlite3.connect(":memory:")
    indice = Indice(db, ocr=(None, None))
    db.execute("INSERT INTO licitaciones (caso_id, datos_json) VALUES (?, ?)", (caso, json.dumps({
        "codigo": caso, "nombre": "Reposición puente", "mandante": "MOP", "tipo_mandante": "MOP",
        "tipo_licitacion": "O1", "fechas": {"publicacion": "2026-06-01"}, "monto_estimado_clp": monto,
        "monto_publicado": True, "documentos": [{"doc_id": "IT-01", "tipo": "itemizado"}]})))
    for i, (cant, pu) in enumerate(partidas):
        db.execute("INSERT INTO partidas VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (caso, "IT-01", i, f"1.{i + 1}", "1", "Hormigón G25 losa", "m3", cant, pu, 0))
    db.commit()
    return indice


@pytest.mark.parametrize("razon", [0.75, 0.79, 1.23, 1.25])
def test_freno_de_cuadratura_y_nota_brecha_usan_el_mismo_umbral(razon):
    """Regresión A03-02: entre 0,75–0,80 y 1,22–1,25 había freno sin nota de brecha."""
    indice = _caso_partidas("CU1", [("1", str(int(100_000_000 * razon)))])
    res = actualizar_presupuesto_caso(indice, "CU1", fecha_base="2025-06", fecha_destino="2026-10")
    cuad = res["cuadratura_ficha_itemizado"]
    assert cuad["freno_aplicado"] and cuad["nota_brecha"]


@pytest.mark.parametrize("cant,pu", [("0", "100000"), ("-10", "100000"), ("10", "NaN"), ("10", "Infinity"), ("10", "abc")])
def test_itemizado_invalido_no_tumba_la_ficha(cant, pu):
    """Regresión A03-07: una partida en $0, negativa o NaN botaba todo el caso."""
    indice = _caso_partidas("CU2", [(cant, pu)], monto=450_000_000)
    res = actualizar_presupuesto_caso(indice, "CU2", fecha_base="2025-06", fecha_destino="2026-10")
    assert res["resumen"]["monto_original_clp"] == 450_000_000
    assert any("CALIDAD DE DATOS" in a for a in res["avisos"])


def test_caso_base_coincide_con_su_fila_de_sensibilidad():
    """Regresión A03-09: con rezago supuesto de 12 meses, el caso base y la fila 12 diferían."""
    indice = _caso_partidas("CU3", [], monto=500_000_000)
    res = actualizar_presupuesto_caso(indice, "CU3", rezago_meses_defecto=12, fecha_destino="2026-10")
    fila = next(f for f in res["sensibilidad_rezago"] if f["rezago_meses"] == 12)
    assert res["origen_fecha_base"]["tipo"] == "supuesto_rezago"
    assert fila["fecha_base_supuesta"] == res["resumen"]["fecha_base_usada"]
    assert fila["monto_actualizado_clp"] == res["resumen"]["monto_actualizado_clp"]
