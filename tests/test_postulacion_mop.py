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


# ---------------------------------------------------------------- revisión del flujo MOP (dic. 2026)
def _perfil_fenix():
    return {
        "rut": "99579630-9",
        "estado": "inscrito",
        "inscripciones": [{
            "registro": "Obras Mayores",
            "especialidades": [
                {"codigo": "1.O.C.", "categoria": "2da"},
                {"codigo": "3.O.C.", "categoria": "2da"},
            ],
        }],
    }


def test_ds75_medidas_no_son_especialidades():
    """«MURO DE 5 M» o «categoría 1 de suelos» no deben crear una brecha falsa."""
    req = parse_ds75_from_text("CONSTRUCCIÓN DE MURO DE 5 M Y 2 E DE ESCALERA, SUELO CATEGORÍA 1 DE SUELOS")
    assert req == {"registro": None, "especialidades": [], "categoria": None}
    assert evaluar_ds75(_perfil_fenix(), req)["clasificacion"] == "revisar_bases"


def test_ds75_requisito_real_se_sigue_leyendo():
    req = parse_ds75_from_text(
        "Podrán participar contratistas inscritos en el Registro de Obras Mayores del MOP, "
        "especialidad 3 O.C. Pavimentos, en Segunda Categoría o superior."
    )
    assert req == {"registro": "Obras Mayores", "especialidades": ["3 O.C."], "categoria": "2da"}
    assert evaluar_ds75(_perfil_fenix(), req)["clasificacion"] == "elegible"
    # Especialidad M con contexto sí cuenta.
    assert parse_ds75_from_text("Especialidad 4 M del registro MOP")["especialidades"] == ["4 M"]


def test_ds75_categoria_lejos_del_registro_no_cuenta():
    texto = "Registro de Obras Mayores. " + "x " * 100 + "Hotel de primera categoría."
    assert parse_ds75_from_text(texto)["categoria"] is None


def test_ficha_no_disponible_no_queda_en_cache(tmp_path, monkeypatch):
    from agente.reglas import postulacion_mop as pm
    from extractor.red import ErrorRed

    monkeypatch.setenv("CCPGPT_MOP_DB", str(tmp_path / "mop.sqlite"))
    llamadas = []

    def caido(url):
        llamadas.append(url)
        raise ErrorRed("timed out")

    req, origen = pm._obtener_requisitos_ds75_ficha("1-1-LP26", "OBRA", obtener_get=caido)
    assert origen.startswith("nombre licitación")
    assert pm._ds75_cache_get("1-1-LP26") is None
    pm._obtener_requisitos_ds75_ficha("1-1-LP26", "OBRA", obtener_get=caido)
    assert len(llamadas) == 2  # se reintenta: no quedó guardado


def test_ficha_leida_si_queda_en_cache(tmp_path, monkeypatch):
    from agente.reglas import postulacion_mop as pm
    from extractor import ficha as ficha_mod

    monkeypatch.setenv("CCPGPT_MOP_DB", str(tmp_path / "mop.sqlite"))
    monkeypatch.setattr(ficha_mod, "leer", lambda html, codigo: {"nombre": "Obra", "descripcion": "especialidad 3 O.C."})
    llamadas = []
    pm._obtener_requisitos_ds75_ficha("2-2-LP26", "OBRA", obtener_get=lambda url: llamadas.append(url) or "<html>")
    req, origen = pm._obtener_requisitos_ds75_ficha("2-2-LP26", "OBRA", obtener_get=lambda url: llamadas.append(url) or "<html>")
    assert origen == "caché" and req["especialidades"] == ["3 O.C."]
    assert len(llamadas) == 1


def test_url_bases_igual_que_mop_vigencia():
    from agente.reglas.postulacion_mop import url_ficha_mercadopublico

    assert url_ficha_mercadopublico(" 5407-111-o126 ") == (
        "https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idLicitacion=5407-111-O126"
    )
    assert "%20" in url_ficha_mercadopublico("1 2")  # se codifica, no se pega tal cual


def test_sin_cerradas_quita_solo_las_vencidas():
    from datetime import date

    from agente.reglas.postulacion_mop import _sin_cerradas

    items = [
        {"codigo": "vencida", "fecha_cierre": "2026-12-17"},
        {"codigo": "hoy", "fecha_cierre": "2026-12-19"},
        {"codigo": "futura", "fechas": {"cierre": "2026-12-21T15:00:00"}},
        {"codigo": "sin_fecha", "fecha_cierre": None},
    ]
    vigentes, omitidas = _sin_cerradas(items, date(2026, 12, 19))
    assert [i["codigo"] for i in vigentes] == ["hoy", "futura", "sin_fecha"]
    assert omitidas == 1
