"""Estructura de costos de la empresa: validación, importación de APU y cruce con el presupuesto."""
import json

import pytest

from agente.reglas.estructura_costos import (
    cruzar_con_presupuesto,
    importar_costos_unitarios,
    normalizar_codigo,
    normalizar_estructura,
    parsear_monto,
)
from conector import servidor
from conector.sesion import Sesion


def _partida(codigo, cantidad, pu, desc="Partida"):
    return {"codigo": codigo, "descripcion": desc, "unidad": "m3", "cantidad": str(cantidad),
            "precio_unitario_actualizado_clp": pu, "total_actualizado_clp": cantidad * pu,
            "ipmic_aplicado": {"nivel": "division", "codigo": "42"}}


# --- Validación ---------------------------------------------------------------------------

def test_normaliza_porcentajes_y_codigos():
    e = normalizar_estructura({
        "composicion": {"materiales": 50, "mano_obra": 30, "equipos": 10, "subcontratos": 10},
        "gastos_generales_pct": 12, "utilidad_pct": 0.08,
        "costos_unitarios": {"02.01.": 1000, "3.1": "12.500"},
    })
    assert e["composicion"] == {"materiales": 0.5, "mano_obra": 0.3, "equipos": 0.1, "subcontratos": 0.1}
    assert e["gastos_generales_pct"] == 0.12 and e["utilidad_pct"] == 0.08
    cus = {c["codigo_norm"]: c["costo_unitario_clp"] for c in e["costos_unitarios"]}
    assert cus == {"2.1": 1000.0, "3.1": 12500.0}
    assert normalizar_codigo(" 4.2.1 ") == normalizar_codigo("04.02.01.") == "4.2.1"


@pytest.mark.parametrize("raw,palabra", [
    ({}, "no trae datos"),
    ({"composicion": {"cemento": 1}}, "claves desconocidas"),
    ({"gastos_generales_pct": 95}, "90 %"),
    ({"costos_unitarios": [{"codigo": "1.1", "costo_unitario_clp": -5}]}, "menor"),
    ({"costos_unitarios": [{"costo_unitario_clp": 5}]}, "codigo"),
    ({"costo_directo_clp": 0}, "mayor a cero"),
])
def test_rechaza_estructuras_invalidas(raw, palabra):
    with pytest.raises(ValueError, match=palabra):
        normalizar_estructura(raw)


def test_parsear_montos_chilenos():
    assert parsear_monto("$ 12.500") == 12500
    assert parsear_monto("1.234.567") == 1234567
    assert parsear_monto("12.500,75") == 12500.75
    assert parsear_monto("12500.5") == 12500.5
    assert parsear_monto("Capítulo 2") is None


# --- Cruce --------------------------------------------------------------------------------

def test_cruce_por_partida_detecta_partidas_que_no_cubren_y_extrapola():
    partidas = [_partida("1.1", 100, 1000), _partida("1.2", 10, 5000), _partida("1.3", 50, 2000)]
    est = normalizar_estructura({
        "gastos_generales_pct": 10, "utilidad_pct": 10,
        "composicion": {"materiales": 0.6, "mano_obra": 0.4},
        # 1.1: costo 800 → con GG 880 < 1000 (cubre). 1.2: costo 4800 → 5280 > 5000 (no cubre).
        "costos_unitarios": [{"codigo": "1.1", "costo_unitario_clp": 800},
                             {"codigo": "1.2", "costo_unitario_clp": 4800},
                             {"codigo": "9.9", "costo_unitario_clp": 1}],
    })
    r = cruzar_con_presupuesto(est, monto_actualizado_clp=250_000, partidas_actualizadas=partidas)
    assert r["partidas_cruzadas"] == 2
    assert [p["codigo"] for p in r["partidas_que_no_cubren_costo"]] == ["1.2"]
    assert r["partidas_que_no_cubren_costo"][0]["deficit_clp"] == 2800
    assert r["codigos_empresa_sin_partida"] == ["9.9"]
    res = r["resumen"]
    # Cubierto: precio 150.000, costo 128.000 (razón 0,8533); resto 100.000 → 85.333.
    assert res["cobertura_itemizado_con_apu"] == 0.6
    assert res["origen_costo"] == "apu_empresa_por_partida_mas_extrapolacion"
    assert res["costo_directo_empresa_clp"] == 213_333
    assert res["costo_total_empresa_clp"] == 234_667
    assert res["precio_minimo_con_utilidad_clp"] == 258_133
    assert res["holgura_vs_presupuesto_clp"] == 250_000 - 258_133
    assert r["para_motores"] == {"costo_estimado_clp": 234_667, "peso_materiales": 0.6,
                                 "margen_meta_pct": 10.0}
    assert any("supera el presupuesto" in a for a in r["avisos"])
    assert any("supuesto" in a for a in r["avisos"])


def test_cruce_sin_itemizado_usa_costo_directo_total():
    est = normalizar_estructura({"costo_directo_clp": 80_000_000, "gastos_generales_pct": 15,
                                 "costos_unitarios": [{"codigo": "1.1", "costo_unitario_clp": 10}]})
    r = cruzar_con_presupuesto(est, monto_actualizado_clp=100_000_000)
    assert r["resumen"]["origen_costo"] == "costo_directo_total_empresa"
    assert r["para_motores"]["costo_estimado_clp"] == 92_000_000
    assert r["para_motores"]["peso_materiales"] is None
    assert any("no tiene itemizado" in a for a in r["avisos"])


def test_cruce_reajusta_costos_de_la_empresa_a_la_fecha_del_presupuesto():
    est = normalizar_estructura({"costo_directo_clp": 100_000_000, "fecha_costos": "2021-01"})
    r = cruzar_con_presupuesto(est, monto_actualizado_clp=200_000_000, fecha_destino="2026-10")
    assert r["resumen"]["costo_directo_empresa_clp"] > 100_000_000
    assert any("se reajustó" in a for a in r["avisos"])


def test_cruce_solo_composicion_no_inventa_costo():
    est = normalizar_estructura({"composicion": {"materiales": 70, "mano_obra": 30}})
    r = cruzar_con_presupuesto(est, monto_actualizado_clp=1_000_000)
    assert r["para_motores"] == {"costo_estimado_clp": None, "peso_materiales": 0.7, "margen_meta_pct": None}


# --- Importación de planillas -------------------------------------------------------------

def test_importa_csv_con_titulos_y_formato_chileno(tmp_path):
    f = tmp_path / "apu.csv"
    f.write_text("Constructora Demo;;\n"
                 "Ítem;Descripción;Costo unitario\n"
                 "1;INSTALACIÓN DE FAENAS;\n"
                 "1.1;Instalación de faenas;$ 15.000.000\n"
                 "2.1;Excavación;12.500,50\n"
                 "2.4;Relleno;-3\n", encoding="utf-8")
    r = importar_costos_unitarios(f)
    assert r["fila_cabecera"] == 2 and r["n_filas_leidas"] == 2
    assert [c["costo_unitario_clp"] for c in r["costos_unitarios"]] == [15_000_000, 12500.5]
    assert r["filas_omitidas"][0]["motivo"] == "costo negativo"


def test_importa_xlsx(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Partida", "Designación", "Unidad", "P.U."])
    ws.append(["4.2.1", "Hormigón G25", "m3", 410000])
    f = tmp_path / "apu.xlsx"
    wb.save(f)
    r = importar_costos_unitarios(f)
    assert r["costos_unitarios"] == [{"codigo": "4.2.1", "costo_unitario_clp": 410000.0,
                                      "descripcion": "Hormigón G25"}]


def test_importacion_rechaza_formato_y_cabecera(tmp_path):
    with pytest.raises(ValueError, match="Formato"):
        importar_costos_unitarios(tmp_path / "apu.pdf")
    f = tmp_path / "x.csv"
    f.write_text("a;b\n1;2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cabecera"):
        importar_costos_unitarios(f)


# --- Conector -----------------------------------------------------------------------------

ESTRUCTURA_C01 = {
    "empresa": "Demo", "gastos_generales_pct": 12, "utilidad_pct": 9,
    "composicion": {"materiales": 62, "mano_obra": 25, "equipos": 13},
    "costos_unitarios": [{"codigo": "4.2.1", "costo_unitario_clp": 640000},
                         {"codigo": "5.1", "costo_unitario_clp": 1500},
                         {"codigo": "3.1", "costo_unitario_clp": 70000}],
}


@pytest.fixture
def s_c01():
    s = Sesion(":memory:", ocr=(None, None))
    s.abrir("C01", "ofertante")
    return s


def _llamar(s, nombre, args):
    texto, error = servidor.ejecutar(s, nombre, args)
    assert not error, texto
    return json.loads(texto)


def test_herramienta_registrada_y_esquemas():
    nombres = {h.name: h for h in servidor.catalogo()}
    assert "empresa_costos" in nombres
    for n in ("presupuesto_actualizar", "riesgo_hibrido_evaluar", "diagnostico_armar"):
        assert "estructura_costos" in nombres[n].input_schema["properties"]


def test_empresa_costos_guarda_y_presupuesto_cruza(s_c01):
    assert _llamar(s_c01, "empresa_costos", {"accion": "ver"})["estructura_costos"] is None
    g = _llamar(s_c01, "empresa_costos", {"accion": "definir", "estructura": ESTRUCTURA_C01})
    assert g["guardada"] and g["estructura_costos"]["n_costos_unitarios"] == 3

    p = _llamar(s_c01, "presupuesto_actualizar", {"fecha_base": "2020-12", "fecha_destino": "2026-10"})
    cruce = p["cruce_estructura_costos"]
    assert cruce["partidas_cruzadas"] == 3
    # 4.2.1: 640.000 × 1,12 > precio oficial actualizado 570.233 → no cubre.
    assert "4.2.1" in [x["codigo"] for x in cruce["partidas_que_no_cubren_costo"]]
    assert p["prueba_estres"]["supuestos"]["peso_materiales_en_presupuesto"] == 0.62
    assert cruce["resumen"]["presupuesto_oficial_actualizado_clp"] == p["resumen"]["monto_actualizado_clp"]


def test_riesgo_usa_costo_y_utilidad_de_la_empresa(s_c01):
    _llamar(s_c01, "empresa_costos", {"accion": "definir", "estructura": ESTRUCTURA_C01})
    base = {"fecha_base": "2020-12", "fecha_destino": "2026-10", "n_iteraciones": 200}
    h = _llamar(s_c01, "riesgo_hibrido_evaluar", base)
    ps = h["parametros_simulacion"]
    motores = h["cruce_estructura_costos"]["para_motores"]
    assert ps["origen_costo_base"] == "estructura_costos_empresa" and not ps["costo_base_es_supuesto"]
    assert ps["costo_esperado_base_clp"] == motores["costo_estimado_clp"]
    assert ps["peso_materiales"] == 0.62

    # Un costo explícito manda sobre la estructura.
    h2 = _llamar(s_c01, "riesgo_hibrido_evaluar", {**base, "costo_estimado_clp": 600_000_000})
    assert h2["parametros_simulacion"]["origen_costo_base"] == "parametro_usuario"
    assert h2["parametros_simulacion"]["costo_esperado_base_clp"] == 600_000_000

    # Sin la guardada vuelven los supuestos.
    h3 = _llamar(s_c01, "riesgo_hibrido_evaluar", {**base, "usar_estructura_guardada": False})
    assert "cruce_estructura_costos" not in h3
    assert h3["parametros_simulacion"]["origen_costo_base"] == "supuesto_ratio_presupuesto"


def test_monto_directo_con_estructura_en_la_llamada():
    s = Sesion(":memory:", ocr=(None, None))
    p = _llamar(s, "presupuesto_actualizar", {
        "monto_clp": 500_000_000, "fecha_base": "2023-06",
        "estructura_costos": {"costo_directo_clp": 400_000_000, "gastos_generales_pct": 10,
                              "composicion": {"materiales": 40, "mano_obra": 60}}})
    assert p["cruce_estructura_costos"]["para_motores"]["costo_estimado_clp"] == 440_000_000
    assert p["prueba_estres"]["supuestos"]["peso_materiales_en_presupuesto"] == 0.4


def test_empresa_costos_importa_planilla_y_borra(s_c01, tmp_path):
    f = tmp_path / "apu.csv"
    f.write_text("codigo,costo unitario\n2.1,14000\n6.1,120000\n", encoding="utf-8")
    r = _llamar(s_c01, "empresa_costos", {"accion": "importar", "archivo": str(f), "fecha_costos": "2026-06"})
    assert r["importacion"]["n_filas_leidas"] == 2
    assert r["estructura_costos"]["fecha_costos"] == "2026-06"
    assert _llamar(s_c01, "empresa_costos", {"accion": "borrar"})["borrada"]
    assert _llamar(s_c01, "empresa_costos", {"accion": "ver"})["estructura_costos"] is None


def test_errores_accionables():
    s = Sesion(":memory:", ocr=(None, None))
    texto, error = servidor.ejecutar(s, "empresa_costos", {"accion": "definir", "estructura": {}})
    assert error and "no trae datos" in texto
    texto, error = servidor.ejecutar(s, "presupuesto_actualizar", {
        "monto_clp": 1e8, "estructura_costos": {"utilidad_pct": 200}})
    assert error and "estructura_costos" in texto


# --- Puente del panel web (pantalla «Costos de mi empresa» y Riesgo) ------------------------

def test_puente_del_panel_guarda_importa_y_aplica_costos(tmp_path):
    import base64
    import os
    import subprocess
    import sys
    from pathlib import Path
    raiz = Path(__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(raiz), "CCPGPT_DB": str(tmp_path / "c.sqlite"),
           "CCPGPT_MEMORIA": str(tmp_path / "m.sqlite")}

    def puente(entrada):
        r = subprocess.run([sys.executable, str(raiz / "frontend" / "servidor" / "puente_motor.py")],
                           input=json.dumps(entrada), capture_output=True, text=True, env=env, cwd=raiz, timeout=120)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    evaluar = {"codigo": "1-1-LP26", "monto": 500_000_000, "moneda": "CLP", "organismo": "Municipalidad",
               "publicacion": "2026-06-01", "costo_pct": 0.8}
    sin = puente(evaluar)
    assert sin["estructura_costos_aplicada"] is None and sin["parametros_simulacion"]["peso_materiales"] == 0.55

    g = puente({"accion": "costos", "op": "definir",
                "estructura": {"gastos_generales_pct": 0.1, "utilidad_pct": 0.09, "composicion": {"materiales": 0.6, "mano_obra": 0.4}}})
    assert g["guardada"] and g["completa"]["gastos_generales_pct"] == 0.1
    imp = puente({"accion": "costos", "op": "importar", "nombre": "apu.csv",
                  "base64": base64.b64encode("codigo;costo unitario\n2.1;14.000\n".encode()).decode()})
    assert imp["importacion"]["n_filas_leidas"] == 1
    assert puente({"accion": "costos", "op": "ver"})["completa"]["costos_unitarios"][0]["costo_unitario_clp"] == 14000

    con = puente(evaluar)
    ap = con["estructura_costos_aplicada"]
    assert ap["costo_total_pct"] == pytest.approx(0.88) and ap["utilidad_pct"] == pytest.approx(9.0)
    ps = con["parametros_simulacion"]
    assert ps["peso_materiales"] == 0.6
    assert ps["costo_esperado_base_clp"] == pytest.approx(sin["parametros_simulacion"]["costo_esperado_base_clp"] * 1.1, rel=1e-6)

    assert "Formato" in puente({"accion": "costos", "op": "importar", "nombre": "x.pdf", "base64": "aGk="})["error"]
    assert puente({"accion": "costos", "op": "borrar"})["borrada"]


def test_puente_cruza_apu_con_itemizado_y_nunca_rompe(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    raiz = Path(__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(raiz), "CCPGPT_DB": str(tmp_path / "c.sqlite"),
           "CCPGPT_MEMORIA": str(tmp_path / "m.sqlite")}

    def puente(entrada):
        r = subprocess.run([sys.executable, str(raiz / "frontend" / "servidor" / "puente_motor.py")],
                           input=json.dumps(entrada), capture_output=True, text=True, env=env, cwd=raiz, timeout=120)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    puente({"accion": "costos", "op": "definir", "estructura": ESTRUCTURA_C01})
    ev = {"monto": 450_000_000, "moneda": "CLP", "organismo": "MOP", "publicacion": "2021-12-01", "costo_pct": 0.8}
    c01 = puente({**ev, "codigo": "C01"})
    assert c01["estructura_costos_aplicada"]["usa_apu"] and c01["cruce_apu"]["partidas_cruzadas"] == 3
    assert c01["parametros_simulacion"]["origen_costo_base"] == "apu_empresa"
    assert c01["parametros_simulacion"]["costo_esperado_base_clp"] == c01["cruce_apu"]["para_motores"]["costo_estimado_clp"]
    assert "4.2.1" in [p["codigo"] for p in c01["cruce_apu"]["partidas_que_no_cubren_costo"]]

    apagado = puente({**ev, "codigo": "C01", "usar_apu": False})
    assert not apagado["estructura_costos_aplicada"]["usa_apu"]
    assert apagado["parametros_simulacion"]["origen_costo_base"] == "supuesto_ratio_presupuesto"

    for codigo in ("6-36-LP26", "NO-EXISTE"):   # sin itemizado o sin descargar: sigue como antes
        r = puente({**ev, "codigo": codigo})
        assert "error" not in r and r["cruce_apu"] is None
        assert r["estructura_costos_aplicada"]["motivo_sin_apu"]


def test_puente_encuentra_la_foto_por_codigo_de_mercado_publico(tmp_path):
    """El panel manda 9999-1-LP26 (código MP), pero la carpeta de la foto se llama C01."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    raiz = Path(__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(raiz), "CCPGPT_DB": str(tmp_path / "c.sqlite"),
           "CCPGPT_MEMORIA": str(tmp_path / "m.sqlite")}

    def puente(entrada):
        r = subprocess.run([sys.executable, str(raiz / "frontend" / "servidor" / "puente_motor.py")],
                           input=json.dumps(entrada), capture_output=True, text=True, env=env, cwd=raiz, timeout=120)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    puente({"accion": "costos", "op": "definir", "estructura": ESTRUCTURA_C01})
    r = puente({"codigo": "9999-1-LP26", "monto": 450_000_000, "moneda": "CLP", "publicacion": "2021-12-01"})
    assert r["cruce_apu"]["partidas_cruzadas"] == 3
