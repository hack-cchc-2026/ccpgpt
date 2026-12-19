"""Pruebas del router único (Condición 1 vs Condición 2) y puertos desconectados."""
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
    assert plan["modulos_desconectados"] == ["presupuesto", "modelo_predictivo", "matriz_riesgo"]
    assert all(v["estado"] == "pendiente_integracion" for v in plan["puertos_pendientes"].values())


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
