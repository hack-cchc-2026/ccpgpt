"""Pruebas sin red de la integración de postulación MOP + DS 75 en el harness MCP."""
from agente.reglas.postulacion_mop import (
    evaluar_ds75,
    normalizar_y_validar_rut,
    parse_certificado_mop,
    parse_ds75_from_text,
)
from conector.servidor import catalogo


def test_normalizar_y_validar_rut():
    assert normalizar_y_validar_rut("11.111.111-1") == "11111111-1"
    assert normalizar_y_validar_rut("11111111-2") is None
    assert normalizar_y_validar_rut("abc") is None


def test_parse_certificado_mop_y_cruce_ds75():
    pdf_texto = """
    CERTIFICADO N° 123.456
    EMITIDO 19-12-2026
    La empresa mantiene una inscripción VIGENTE como CONTRATISTA OBRA MAYOR en el Registro.
    ESPECIALIDADES Y CATEGORÍAS VIGENTES 2 especialidades informadas
    ESPECIALIDAD DESCRIPCIÓN CATEGORÍA
    1.O.C. Obras de Movimiento de Tierra Segunda
    3.O.C. Pavimentos Primera
    CAPACIDAD ECONÓMICA REGISTRADA 148.218 U.T.M.
    VÁLIDO HASTA 18-01-2027
    """
    datos = parse_certificado_mop(pdf_texto)
    assert datos["registro"] == "Obras Mayores"
    assert datos["estado"] == "Vigente"
    assert datos["capacidad_economica"] == "148.218 U.T.M."
    assert len(datos["especialidades"]) == 2

    perfil = {"rut": "11111111-1", "estado": "inscrito", "inscripciones": [datos]}

    req_ok = parse_ds75_from_text("Registro Obras Mayores, especialidad 3 O.C., segunda categoría")
    ev_ok = evaluar_ds75(perfil, req_ok)
    assert ev_ok["clasificacion"] == "elegible"

    req_cat = parse_ds75_from_text("Registro Obras Mayores, especialidad 1 O.C., 1ra categoría")
    ev_cat = evaluar_ds75(perfil, req_cat)
    assert ev_cat["clasificacion"] == "brecha_categoria"

    req_esp = parse_ds75_from_text("Registro Obras Mayores, especialidad 6 O.C., tercera categoría")
    ev_esp = evaluar_ds75(perfil, req_esp)
    assert ev_esp["clasificacion"] == "brecha_especialidad"

    ev_sin_mop = evaluar_ds75({"rut": "11111111-1", "estado": "sin_inscripcion", "inscripciones": []}, req_ok)
    assert ev_sin_mop["clasificacion"] == "sin_inscripcion"


def test_catalogo_mcp_incluye_tools_postulacion():
    nombres = {t.name for t in catalogo()}
    assert "mop_vigencia_verificar" in nombres
    assert "postulacion_evaluar_ofertante" in nombres
    assert "postulacion_preparar" in nombres
