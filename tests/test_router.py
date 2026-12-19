"""Pruebas del router único (Condición 1 vs Condición 2), el plan y los puertos de la salida 1."""
import json

import pytest

from agente.cliente import ClienteFalso, bloque_texto, paso
from agente.ingesta.pii import ErrorPII
from agente.router import (
    MAX_ACLARACIONES,
    PuertosCondicion1,
    armar_salida_condicion_1,
    armar_salida_condicion_2,
    clasificar_rapido,
    enrutar_pedido,
    plan_ejecucion,
)
from agente.tipos import ModuloDesconectado


def test_condicion_2_dato_especifico_por_codigo_mp():
    r = clasificar_rapido("¿Cuándo cierra la licitación 6-36-LP26?")
    assert r.condicion == "condicion_2_dato_especifico"
    assert r.necesita_aclaracion is False
    assert r.codigo_mp == "6-36-LP26"
    assert r.dato_solicitado == "fechas"
    assert r.fuentes == ["MP"]

    plan = plan_ejecucion(r)
    assert plan["accion"] == "output_2_fast_path"
    assert [p["herramienta"] for p in plan["pasos"]] == [
        "licitacion_descargar", "caso_abrir", "licitacion_ver", "dato_validar"
    ]


def test_condicion_1_vida_completa_del_proyecto_por_bip_o_historia():
    r1 = clasificar_rapido("Cuéntame toda la vida del proyecto Hospital de Concepción")
    assert r1.condicion == "condicion_1_vida_proyecto"
    assert r1.necesita_aclaracion is False
    assert set(r1.fuentes) == {"MP", "BIP", "SEIA"}

    r2 = clasificar_rapido("Qué pasó con el BIP 40077951-0, cuántas veces se licitó?")
    assert r2.condicion == "condicion_1_vida_proyecto"
    assert r2.codigo_bip == "40077951-0"
    assert "BIP" in r2.fuentes and "MP" in r2.fuentes

    plan = plan_ejecucion(r2)
    assert plan["accion"] == "output_1_vida_proyecto"
    assert plan["modulos_conectados"] == ["presupuesto", "modelo_predictivo", "matriz_riesgo"]
    assert plan["modulos_desconectados"] == []
    herramientas = [p["herramienta"] for p in plan["pasos"]]
    assert herramientas[0] == "proyecto_historial"
    assert plan["pasos"][0]["argumentos"] == {"consulta": "40077951-0"}
    assert {"caso_abrir", "presupuesto_actualizar", "riesgo_hibrido_evaluar"} <= set(herramientas)
    assert "desconectad" not in plan["nota"] + json.dumps(plan["pasos"], ensure_ascii=False)


def test_pedido_ambiguo_pide_una_aclaracion_y_respeta_tope():
    r = clasificar_rapido("ayúdame a revisar esto")
    assert r.necesita_aclaracion is True
    assert r.pregunta_usuario is not None
    assert plan_ejecucion(r)["accion"] == "preguntar_usuario"

    # Al alcanzar MAX_ACLARACIONES deja de pedir aclaraciones
    r_tope = clasificar_rapido("ayúdame", aclaraciones=["revisa", "obra"])
    assert r_tope.necesita_aclaracion is False
    assert r_tope.pregunta_usuario is None


def test_router_con_llm_una_sola_llamada_estructurada():
    salida_llm = {
        "condicion": "condicion_1_vida_proyecto",
        "necesita_aclaracion": False,
        "pregunta_usuario": None,
        "modo": "ofertante",
        "codigo_mp": "6-23-O126",
        "codigo_bip": "40077951-0",
        "consulta_proyecto": "Calzadas sector sur Iquique",
        "dato_solicitado": None,
        "fuentes": ["MP", "BIP", "SEIA"],
        "motivo": "El usuario pide análisis completo como constructora.",
    }
    cliente = ClienteFalso([paso([bloque_texto(json.dumps(salida_llm))], "end_turn")])
    r = enrutar_pedido(
        "Como constructora quiero el análisis completo de la 6-23-O126 y el BIP 40077951-0",
        cliente=cliente,
    )
    assert len(cliente.pedidos) == 1
    assert r.condicion == "condicion_1_vida_proyecto"
    assert r.modo == "ofertante"
    assert r.codigo_mp == "6-23-O126"
    assert r.codigo_bip == "40077951-0"


def test_router_llm_cae_a_clasificador_rapido_en_refusal_o_json_roto():
    c_refusal = ClienteFalso([paso([bloque_texto("No puedo.")], "refusal")])
    r1 = enrutar_pedido("¿Cuál es el monto de 6-36-LP26?", cliente=c_refusal)
    assert r1.condicion == "condicion_2_dato_especifico" and r1.codigo_mp == "6-36-LP26"

    c_roto = ClienteFalso([paso([bloque_texto("no es json")], "end_turn")])
    r2 = enrutar_pedido("Historia completa del BIP 40077951", cliente=c_roto)
    assert r2.condicion == "condicion_1_vida_proyecto" and r2.codigo_bip == "40077951"


def test_router_llm_bloquea_pii_antes_de_enviar():
    cliente = ClienteFalso([])
    with pytest.raises(ErrorPII):
        enrutar_pedido("Revisa la licitación de Juan RUT 12.345.678-9", cliente=cliente)
    assert cliente.pedidos == []


def test_salidas_condicion_1_desconectadas_y_enchufables():
    r1 = clasificar_rapido("Historia completa del BIP 40077951")
    out1 = armar_salida_condicion_1(
        r1,
        resumen="Línea de tiempo BIP + MP consolidada.",
        fuentes_consultadas=["BIP", "MP"],
        hallazgos_pendientes=2,
    )
    assert out1.tipo_salida == "output_1"
    assert out1.estado_aprobacion == "esperando_aprobacion"
    assert out1.presupuesto.estado == "pendiente_integracion"
    assert out1.modelo_predictivo.estado == "pendiente_integracion"
    assert out1.matriz_riesgo.estado == "pendiente_integracion"

    # Cuando el equipo paralelo entregue un puerto, se enchufa sin cambiar el contrato
    out1_conectado = armar_salida_condicion_1(
        r1,
        resumen="Línea de tiempo + presupuesto conectado.",
        fuentes_consultadas=["BIP", "MP"],
        puertos=PuertosCondicion1(
            analizar_presupuesto=lambda: ModuloDesconectado(
                estado="conectado",
                calculo_id="pres-001",
                resumen="Presupuesto actualizado +14% IPMIC.",
                nota="Conectado por equipo paralelo.",
            )
        ),
    )
    assert out1_conectado.presupuesto.estado == "conectado"
    assert out1_conectado.presupuesto.calculo_id == "pres-001"
    assert out1_conectado.modelo_predictivo.estado == "pendiente_integracion"

    r2 = clasificar_rapido("Fecha de cierre de 6-36-LP26")
    out2 = armar_salida_condicion_2(r2, resumen="Cierra el 31-12-2026.", fuentes_consultadas=["MP"])
    assert out2.tipo_salida == "output_2" and out2.fuentes_consultadas == ["MP"]


def test_router_respeta_tope_de_aclaraciones_con_llm():
    salida_llm = {
        "condicion": "condicion_2_dato_especifico",
        "necesita_aclaracion": True,
        "pregunta_usuario": "¿Qué obra?",
        "modo": None,
        "codigo_mp": None,
        "codigo_bip": None,
        "consulta_proyecto": None,
        "dato_solicitado": None,
        "fuentes": ["MP"],
        "motivo": "Ambiguo.",
    }
    cliente = ClienteFalso([paso([bloque_texto(json.dumps(salida_llm))], "end_turn")])
    r = enrutar_pedido("ayuda", cliente=cliente, aclaraciones=["a1", "a2"][:MAX_ACLARACIONES])
    assert r.necesita_aclaracion is False
    assert r.pregunta_usuario is None


def _ruta_y_pasos(pedido: str):
    r = clasificar_rapido(pedido)
    plan = plan_ejecucion(r)
    return r, plan, [p["herramienta"] for p in plan["pasos"]]


@pytest.mark.parametrize("pedido", [
    "Como constructora, ¿vale la pena ofertar en 6-36-LP26?",
    "Dame la matriz de riesgo y Monte Carlo de la licitación 1019-86-LE24",
    "¿Qué riesgo hay de que 6-36-LP26 quede desierta?",
    "Haz un diagnóstico completo de 6-36-LP26",
    "¿Cuánto debería ofertar en 6-36-LP26 para no perder plata?",
    "Actualiza el presupuesto de 6-36-LP26 a precios de hoy",
])
def test_riesgo_y_decision_de_ofertar_van_a_condicion_1_con_motor(pedido):
    r, plan, herramientas = _ruta_y_pasos(pedido)
    assert r.condicion == "condicion_1_vida_proyecto", r.motivo
    assert plan["accion"] == "output_1_vida_proyecto"
    # La licitación va primero; la historia sale de la ficha; el riesgo, después de abrirla
    assert herramientas[:3] == ["licitacion_descargar", "caso_abrir", "dato_validar"]
    assert herramientas.index("caso_abrir") < herramientas.index("presupuesto_actualizar") \
        < herramientas.index("riesgo_hibrido_evaluar")
    assert plan["pasos"][0]["argumentos"] == {"codigo": r.codigo_mp}


@pytest.mark.parametrize("pedido", [
    "¿Cuál es el monto de 6-36-LP26?",
    "¿Cuándo cierra la licitación 6-36-LP26?",
    "Solo el presupuesto oficial de 6-36-LP26",
    "Garantías de 6-36-LP26",
])
def test_datos_puntuales_siguen_en_fast_path(pedido):
    r, plan, herramientas = _ruta_y_pasos(pedido)
    assert r.condicion == "condicion_2_dato_especifico", r.motivo
    assert "riesgo_hibrido_evaluar" not in herramientas


def test_simulacion_directa_ofertante_con_monto_sin_licitacion():
    r, plan, herramientas = _ruta_y_pasos(
        "Como constructora quiero simular el riesgo de ofertar en una obra MOP de 800 millones")
    assert r.condicion == "condicion_1_vida_proyecto"
    assert r.modo == "ofertante" and r.institucion == "MOP"
    assert r.monto_clp == 800_000_000 and r.codigo_mp is None
    assert plan["accion"] == "output_1_simulacion_ofertante"
    assert plan["preguntar_antes"] == []
    assert herramientas[:2] == ["presupuesto_actualizar", "riesgo_hibrido_evaluar"]
    assert "licitacion_descargar" not in herramientas and "proyecto_historial" not in herramientas
    riesgo = plan["pasos"][1]["argumentos"]
    assert riesgo["monto_clp"] == 800_000_000 and riesgo["institucion"] == "MOP"


@pytest.mark.parametrize("texto,monto", [
    ("simular una obra de 800 millones", 800_000_000),
    ("simular una obra de 1,5 mil millones", 1_500_000_000),
    ("simular una obra de 1.200 millones", 1_200_000_000),
    ("simular una obra de $450.000.000", 450_000_000),
    ("simular una obra grande", None),
])
def test_monto_escrito_por_el_usuario(texto, monto):
    assert clasificar_rapido("Como constructora quiero " + texto).monto_clp == monto


@pytest.mark.parametrize("pedido", [
    "Como constructora, ¿qué riesgo tiene la licitación de la Municipalidad de Lota 6-36-LP26?",
    "¿Qué riesgo tiene la licitación del MOP 6-36-LP26?",
    "Quiero postular a la 6-36-LP26",
    "Revisa la 6-36-LP26",
])
def test_enfoque_privado_siempre_usa_ofertante_sin_preguntar_modo(pedido):
    r, plan, _ = _ruta_y_pasos(pedido)
    assert r.modo == "ofertante"
    assert plan.get("preguntar_antes", []) == []
    for p in plan["pasos"]:
        if p["herramienta"] == "caso_abrir":
            assert p["argumentos"]["modo"] == "ofertante"


def test_router_llm_conserva_monto_e_institucion_y_fija_ofertante():
    salida_llm = {
        "condicion": "condicion_1_vida_proyecto", "necesita_aclaracion": False,
        "pregunta_usuario": None, "modo": "ofertante", "codigo_mp": None, "codigo_bip": None,
        "consulta_proyecto": None, "dato_solicitado": None, "fuentes": [],
        "motivo": "Simulación directa para constructora.",
    }
    cliente = ClienteFalso([paso([bloque_texto(json.dumps(salida_llm))], "end_turn")])
    r = enrutar_pedido("Simula el riesgo de una obra SERVIU de 300 millones", cliente=cliente)
    assert r.modo == "ofertante"
    assert r.monto_clp == 300_000_000 and r.institucion == "SERVIU"
    assert plan_ejecucion(r)["accion"] == "output_1_simulacion_ofertante"


def test_plan_ruta_rapida_trae_seccion_y_admisibilidad():
    plan = plan_ejecucion(clasificar_rapido("¿Cuándo cierra la licitación 6-36-LP26?"))
    ver = next(p for p in plan["pasos"] if p["herramienta"] == "licitacion_ver")
    assert ver["argumentos"] == {"seccion": "fechas"}
    plan = plan_ejecucion(clasificar_rapido("Mi oferta para la 3296-30-LP26, ¿queda admisible?"))
    assert plan["ruta"]["modo"] == "ofertante" and plan["ruta"]["dato_solicitado"] == "admisibilidad"
    assert plan["pasos"][-1]["herramienta"] == "oferta_revisar_admisibilidad"
    abrir = next(p for p in plan["pasos"] if p["herramienta"] == "caso_abrir")
    assert abrir["argumentos"]["modo"] == "ofertante"


def test_plan_condicion_1_incluye_admisibilidad_y_diagnostico_armar():
    of = plan_ejecucion(clasificar_rapido("Como constructora, ¿vale la pena ofertar en 3296-30-LP26?"))
    herramientas = [p["herramienta"] for p in of["pasos"]]
    assert "oferta_revisar_admisibilidad" in herramientas
    assert "diagnostico_armar" in herramientas
    assert herramientas.index("riesgo_hibrido_evaluar") < herramientas.index("diagnostico_armar")


def test_plan_busqueda_abierta_parte_por_buscar_con_filtros():
    plan = plan_ejecucion(clasificar_rapido(
        "Busca obras de pavimentación publicadas en Los Lagos y dime si conviene ofertar"))
    primero = plan["pasos"][0]
    assert primero["herramienta"] == "licitaciones_buscar"
    assert primero["argumentos"]["region"] == "los lagos" and primero["argumentos"]["estado"] == "publicada"
    assert primero["argumentos"]["categoria"] == "obras"
    assert "pavimentacion" in primero["argumentos"]["palabras"]
    hist = next(p for p in plan["pasos"] if p["herramienta"] == "proyecto_historial")
    assert "elegida" in hist["argumentos"]["consulta"]
    plan = plan_ejecucion(clasificar_rapido("Quiero postular a una licitación de jardín infantil de JUNJI publicada"))
    assert plan["pasos"][0]["argumentos"]["comprador"] == "junji"


def test_plan_simulacion_sin_placeholders_en_fecha():
    plan = plan_ejecucion(clasificar_rapido(
        "Quiero simular el riesgo de ofertar en una obra vial MOP de 800 millones en Biobío"))
    for p in plan["pasos"]:
        if p["herramienta"] in ("presupuesto_actualizar", "riesgo_hibrido_evaluar"):
            assert p["argumentos"]["fecha_base"] is None
