"""Análisis de cliente, etapa 2: identificar al organismo comprador. Sin red.

Las respuestas del autocompletar de organismos imitan las medidas el 19-12-2026.
"""
import asyncio
import json
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from mcp import Client

from agente.router import clasificar_rapido, enrutar_pedido, plan_ejecucion
from bip.instituciones import alias_en_bip, claves_bip
from conector.servidor import crear_servidor
from conector.sesion import Sesion
from extractor.cliente import (ErrorCliente, agrupar, consultas_para, identificar_cliente,
                               region_de_organismo, region_en_texto)
from extractor.red import ErrorRed, Respuesta

DCYF = "MINISTERIO DE OBRAS PUBLICAS DIREC CION GRAL DE OO PP DCYF"
ORGANISMOS = [
    {"id": "100127", "text": "I MUNICIPALIDAD DE CASTRO"},
    {"id": "1088974", "text": "CORP MUNICIPAL DE CASTRO PARA LA EDUCACION SALUD Y ATENCION AL MENOR"},
    {"id": "1286160", "text": "HOSPITAL DE CASTRO DR. AUGUSTO RIFFART"},
    {"id": "86568", "text": "I MUNICIPALIDAD DE SANTIAGO"},
    {"id": "6981", "text": "SERVICIO DE VIVIENDA Y URBANIZACION X REGION"},
    {"id": "6923", "text": "SERVICIO DE VIVIENDA Y URBANIZACION I REGION"},
    {"id": "6980", "text": "SERVICIO DE VIVIENDA Y URBANIZACION IX REGION"},
    {"id": "7207", "text": "GOBIERNO REGIONAL DECIMA REGION LOS LAGOS"},
    {"id": "7077", "text": "GOBIERNO REGIONAL DE ATACAMA"},
    {"id": "7248", "text": DCYF}, {"id": "7249", "text": DCYF}, {"id": "7242", "text": DCYF},
    {"id": "6955", "text": "Ministerio de Obras Públicas"},
    {"id": "6928", "text": "JUNTA NACIONAL DE JARDINES         INFANTILES"},
]
# Qué devuelve el autocompletar por consulta (busca por subcadena del nombre; «serviu» y «obras
# publicas» van por alias del propio buscador).
ALIAS_MP = {"serviu": "SERVICIO DE VIVIENDA", "obras publicas": "OBRAS P", "junji": "JARDINES",
            "gobierno regional": "GOBIERNO REGIONAL", "gore": "GOBIERNO REGIONAL"}


def _plano(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s)
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).lower().split())


def red_falsa(llamadas=None, ocds_mandante="SERVICIO DE VIVIENDA Y URBANIZACION I REGION"):
    def get(url):
        if llamadas is not None:
            llamadas.append(url)
        if "BuscarComprador" in url:
            q = _plano(unquote(parse_qs(urlsplit(url).query)["q"][0]))
            clave = _plano(ALIAS_MP.get(q, q))
            filas = [o for o in ORGANISMOS if clave in _plano(o["text"])]
            return Respuesta(url, url, 200, json.dumps(filas).encode(), 5)
        if "/APISOCDS/OCDS/tender/" in url:
            if ocds_mandante is None:
                return Respuesta(url, url, 200, b'{"status": 404}', 5)
            rel = {"releases": [{"tender": {"id": "6-36-LP26", "title": "x", "procuringEntity": {
                "id": "CL-MP-1005", "name": f"{ocds_mandante} | {ocds_mandante}"}}}]}
            return Respuesta(url, url, 200, json.dumps(rel).encode(), 5)
        raise AssertionError(f"URL inesperada: {url}")
    return get


# --- extractor/cliente.py -----------------------------------------------------------------
@pytest.mark.parametrize("texto, region", [
    ("SERVICIO DE VIVIENDA Y URBANIZACION X REGION", 10),
    ("GOBIERNO REGIONAL DECIMA REGION LOS LAGOS", 10),
    ("SERVICIO DE VIVIENDA Y URBANIZACION AREA METROPOLITANA", 13),
    ("GOBIERNO REGIONAL DE LA REGION DEL BIO BIO", 8),
    ("serviu los lagos", 10),
    ("JUNTA NACIONAL DE JARDINES INFANTILES", None),
    ("I MUNICIPALIDAD DE CASTRO", None),        # sin palabra de región (la comuna va aparte)
])
def test_region_en_texto(texto, region):
    assert region_en_texto(texto) == region


def test_region_de_municipalidad_sale_de_su_comuna():
    assert region_de_organismo("I MUNICIPALIDAD DE CASTRO") == 10
    assert region_de_organismo("I MUNICIPALIDAD DE SANTIAGO") == 13
    assert region_de_organismo("I MUNICIPALIDAD DE LOS LAGOS") == 14     # comuna de Los Ríos


def test_consultas_prueban_alias_y_sacan_la_region():
    assert consultas_para("la muni de castro")[:2] == ["la muni de castro", "municipalidad de castro"]
    assert "serviu" in consultas_para("SERVIU Los Lagos")
    assert "obras publicas" in consultas_para("MOP")
    # En una municipalidad, «Santiago» y «Los Lagos» son comunas: no se borran.
    assert "municipalidad de santiago" in consultas_para("Municipalidad de Santiago")


def test_mismo_nombre_varios_ids_es_un_organismo():
    g = agrupar([{"id": "7248", "nombre": DCYF}, {"id": "7249", "nombre": DCYF + "  "},
                 {"id": "6955", "nombre": "Ministerio de Obras Públicas"}])
    assert [x["ids"] for x in g] == [["7248", "7249"], ["6955"]]


@pytest.mark.parametrize("args, nombre, ids", [
    ({"nombre": "Municipalidad de Castro"}, "I MUNICIPALIDAD DE CASTRO", ["100127"]),
    ({"nombre": "la muni de castro"}, "I MUNICIPALIDAD DE CASTRO", ["100127"]),
    ({"nombre": "SERVIU Los Lagos"}, "SERVICIO DE VIVIENDA Y URBANIZACION X REGION", ["6981"]),
    ({"nombre": "serviu", "region": "X"}, "SERVICIO DE VIVIENDA Y URBANIZACION X REGION", ["6981"]),
    ({"nombre": "gore los lagos"}, "GOBIERNO REGIONAL DECIMA REGION LOS LAGOS", ["7207"]),
    ({"nombre": "JUNJI"}, "JUNTA NACIONAL DE JARDINES INFANTILES", ["6928"]),
    ({"nombre": "Municipalidad de Santiago"}, "I MUNICIPALIDAD DE SANTIAGO", ["86568"]),
    ({"nombre": "castro", "comprador_id": "100127"}, "I MUNICIPALIDAD DE CASTRO", ["100127"]),
])
def test_identifica_al_organismo(args, nombre, ids):
    r = identificar_cliente(**args, obtener_get=red_falsa())
    assert r["estado"] == "identificado", r
    assert r["identidad"]["nombre"] == nombre and r["identidad"]["ids"] == ids


def test_desde_codigo_de_licitacion_usa_el_mandante_de_ocds():
    r = identificar_cliente(codigo_mp="6-36-lp26", obtener_get=red_falsa())
    assert r["estado"] == "identificado" and r["origen"] == "mandante de 6-36-LP26"
    assert r["identidad"]["ids"] == ["6923"]


def test_mop_por_codigo_trae_todos_sus_ids():
    r = identificar_cliente(codigo_mp="5048-94-O126", obtener_get=red_falsa(ocds_mandante=DCYF))
    assert r["estado"] == "identificado" and r["identidad"]["ids"] == ["7248", "7249", "7242"]


def test_codigo_y_nombre_distintos_avisa_que_manda_la_licitacion():
    r = identificar_cliente(nombre="muni de castro", codigo_mp="6-36-LP26", obtener_get=red_falsa())
    assert r["identidad"]["ids"] == ["6923"] and "se usó ese organismo" in r["avisos"][0]


def test_ocds_sin_mandante_vuelve_al_nombre():
    r = identificar_cliente(nombre="junji", codigo_mp="6-36-LP26", obtener_get=red_falsa(ocds_mandante=None))
    assert r["identidad"]["ids"] == ["6928"] and "OCDS no trae el mandante" in r["avisos"][0]


def test_nombre_corto_es_ambiguo_y_no_elige():
    r = identificar_cliente(nombre="castro", obtener_get=red_falsa())
    assert r["estado"] == "ambiguo" and "identidad" not in r
    assert {c["ids"][0] for c in r["candidatos"]} == {"100127", "1088974", "1286160"}


def test_mop_por_nombre_es_ambiguo_entre_sus_formas():
    r = identificar_cliente(nombre="MOP", obtener_get=red_falsa())
    assert r["estado"] == "ambiguo"
    assert {c["nombre"] for c in r["candidatos"]} == {DCYF, "Ministerio de Obras Públicas"}


def test_region_descarta_otras_y_lo_avisa():
    r = identificar_cliente(nombre="serviu", region="los lagos", obtener_get=red_falsa())
    assert r["identidad"]["region"] == 10 and "otras regiones" in r["avisos"][0]


def test_id_elegido_que_no_calza_se_ignora():
    r = identificar_cliente(nombre="castro", comprador_id="999", obtener_get=red_falsa())
    assert r["estado"] == "ambiguo" and "999" in r["avisos"][-1]


def test_no_encontrado():
    r = identificar_cliente(nombre="municipalidad de xyzabc", obtener_get=red_falsa())
    assert r["estado"] == "no_encontrado" and "xyzabc" in r["mensaje"]


def test_pocas_consultas_al_autocompletar():
    llamadas = []
    identificar_cliente(nombre="Municipalidad de Castro", obtener_get=red_falsa(llamadas))
    assert len(llamadas) == 1                 # lo literal ya acotó a uno: no se amplía


@pytest.mark.parametrize("args", [{}, {"nombre": "  "}, {"codigo_mp": "no-es-codigo"},
                                  {"nombre": "castro", "region": "Narnia"}])
def test_pedido_sin_con_que_identificar(args):
    with pytest.raises(ErrorCliente):
        identificar_cliente(**args, obtener_get=red_falsa())


def test_sin_conexion_es_error_de_red():
    def caida(url):
        return Respuesta(url, url, 503, b"", 5)
    with pytest.raises(ErrorRed):
        identificar_cliente(nombre="castro", obtener_get=caida)


# --- bip/instituciones.py -----------------------------------------------------------------
INSTITUCIONES = [("MUNICIPALIDAD DE CASTRO", "EBI_INS_RESPONSABLE", 178, 40),
                 ("MUNICIPALIDAD DE CASTRO", "EBI_INS_TECNICA", 178, 12),
                 ("SERVICIO DE SALUD CHILOE", "EBI_INS_RESPONSABLE", 178, 5),
                 ("MUNICIPALIDAD DE CASTRO", "EBI_INS_RESPONSABLE", 170, 1)]


def test_alias_en_bip_por_palabras_propias_y_region():
    r = alias_en_bip("I MUNICIPALIDAD DE CASTRO", 10, INSTITUCIONES)
    assert r["estado"] == "ok"
    assert r["alias"] == [{"nombre": "MUNICIPALIDAD DE CASTRO", "proyectos": 40,
                           "columnas": ["EBI_INS_RESPONSABLE", "EBI_INS_TECNICA"]}]


def test_alias_no_confunde_tipo_de_organismo():
    assert alias_en_bip("HOSPITAL DE CASTRO DR. AUGUSTO RIFFART", 10, INSTITUCIONES)["estado"] == "sin_alias"


def test_alias_sin_base_local_no_descarga(monkeypatch, tmp_path):
    from bip import bip_tool
    monkeypatch.setattr(bip_tool, "DATOS", tmp_path)
    assert alias_en_bip("I MUNICIPALIDAD DE CASTRO", 10)["estado"] == "sin_base"


def test_alias_lee_la_base_local(monkeypatch, tmp_path):
    pl = pytest.importorskip("polars")
    from bip import bip_tool
    (tmp_path / "bip").mkdir()
    pl.DataFrame({"EBI_CODIGO": ["1", "2", "3"], "REG_CLAVE": [178.0, 178.0, 176.0],
                  "EBI_INS_RESPONSABLE": ["MUNICIPALIDAD DE CASTRO", "MUNICIPALIDAD DE CASTRO", "OTRA"],
                  "EBI_INS_TECNICA": [None, "MUNICIPALIDAD DE CASTRO", None],
                  "EBI_INS_FINANCIERAS": ["GORE", None, None]}).write_parquet(tmp_path / "bip" / "bip.parquet")
    monkeypatch.setattr(bip_tool, "DATOS", tmp_path)
    r = alias_en_bip("I MUNICIPALIDAD DE CASTRO", 10)
    assert r["alias"][0]["nombre"] == "MUNICIPALIDAD DE CASTRO" and r["alias"][0]["proyectos"] == 2


def test_claves_bip_incluyen_la_region_de_origen():
    assert claves_bip(10) == {178} and claves_bip(16) == {186, 176} and claves_bip(None) == set()


# --- agente/router.py -----------------------------------------------------------------------
@pytest.mark.parametrize("consulta, cliente", [
    ("Analiza a la Municipalidad de Castro como cliente", "municipalidad de castro"),
    ("¿Es confiable la muni de Castro? ¿paga a tiempo?", "muni de castro"),
    ("¿El SERVIU de Los Lagos suele aplazar las adjudicaciones?", "serviu de los lagos"),
    ("¿Cómo es el MOP como mandante?", "mop"),
    ("evalúa al gore los lagos", "gore los lagos"),
    ("el cliente es la municipalidad de puerto montt, ¿suele pagar tarde?", "municipalidad de puerto montt"),
    ("¿la dirección de vialidad paga a tiempo?", "direccion de vialidad"),
])
def test_router_detecta_analisis_de_cliente(consulta, cliente):
    r = clasificar_rapido(consulta)
    assert r.intenciones == ["cliente"] and r.cliente == cliente and not r.necesita_aclaracion
    plan = plan_ejecucion(r)
    assert plan["accion"] == "analisis_cliente"
    assert plan["pasos"][0]["herramienta"] == "cliente_analizar"
    assert plan["pasos"][0]["argumentos"]["nombre"] == cliente


def test_router_cliente_por_codigo_de_licitacion():
    r = clasificar_rapido("Quiero el historial del mandante de la 3768-26-LP26")
    assert r.intenciones == ["cliente"] and r.cliente is None and r.codigo_mp == "3768-26-LP26"
    assert plan_ejecucion(r)["pasos"][0]["argumentos"]["codigo_mp"] == "3768-26-LP26"


def test_router_bucle_de_aclaracion():
    r0 = clasificar_rapido("analiza al cliente")
    assert r0.necesita_aclaracion and "organismo comprador" in r0.pregunta_usuario
    assert plan_ejecucion(r0)["accion"] == "preguntar_usuario"
    r1 = clasificar_rapido("analiza al cliente", ["Castro, en Chiloé"])
    assert r1.cliente == "castro" and plan_ejecucion(r1)["accion"] == "analisis_cliente"
    r1b = clasificar_rapido("analiza al cliente", ["no sé"])
    assert r1b.necesita_aclaracion and "municipalidad" in r1b.pregunta_usuario.lower()
    r2 = clasificar_rapido("analiza al cliente", ["no sé", "nada"])
    assert not r2.necesita_aclaracion and plan_ejecucion(r2)["accion"] == "sin_entender"


@pytest.mark.parametrize("consulta", [
    "Como mandante, ¿qué riesgo hay de que nuestra licitación quede desierta?",   # rol, no cliente
    "soy de la municipalidad de castro y vamos a licitar",
    "licitaciones abiertas de la municipalidad de castro",
    "¿cuándo cierra la 3768-26-LP26?",
    "¿qué pasó con el cesfam de pan de azúcar?",
])
def test_router_no_confunde_otros_pedidos_con_cliente(consulta):
    assert "cliente" not in clasificar_rapido(consulta).intenciones


def test_con_llm_el_cliente_lo_decide_la_regla():
    class LlmQueNoDebeLlamarse:
        class messages:
            @staticmethod
            def create(**_):
                raise AssertionError("el análisis de cliente no pasa por el LLM")
    r = enrutar_pedido("¿Es confiable la muni de Castro?", cliente=LlmQueNoDebeLlamarse())
    assert r.intenciones == ["cliente"]


# --- conector MCP ---------------------------------------------------------------------------
def _llamar(pasos, get=None):
    sesion = Sesion(":memory:", ocr=(None, None), get=get or red_falsa(), post=get or red_falsa())

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            salida = []
            for nombre, args in pasos:
                r = await c.call_tool(nombre, args)
                salida.append((r.content[0].text, bool(r.is_error)))
            return nombres, salida
    return asyncio.run(correr())


def test_conector_de_pedido_a_organismo_identificado():
    nombres, [(plan, e0), (amb, e1), (ok, e2)] = _llamar([
        ("pedido_enrutar", {"consulta": "¿La muni de Castro suele aplazar las adjudicaciones?"}),
        ("cliente_analizar", {"nombre": "castro"}),
        ("cliente_analizar", {"nombre": "castro", "comprador_id": "100127"}),
    ])
    assert "cliente_analizar" in nombres and not (e0 or e1 or e2)
    assert json.loads(plan)["accion"] == "analisis_cliente"
    amb = json.loads(amb)
    assert amb["estado"] == "ambiguo" and "No elijas por él" in amb["siguiente_paso"]
    ok = json.loads(ok)
    assert ok["estado"] == "identificado" and ok["identidad"]["ids"] == ["100127"]
    assert ok["bip"]["estado"] in ("sin_base", "ok", "sin_alias")
    assert "no inventes" in ok["siguiente_paso"]


@pytest.mark.parametrize("args, mensaje", [
    ({}, "Falta el nombre del organismo"),
    ({"nombre": 5}, "debe ser texto"),
    ({"nombre": "castro", "comprador_id": ["1"]}, "comprador_id"),
])
def test_conector_errores_legibles(args, mensaje):
    _, [(texto, error)] = _llamar([("cliente_analizar", args)])
    assert error and mensaje in texto


def test_conector_sin_conexion_dice_que_es_de_mercado_publico():
    def caida(url):
        return Respuesta(url, url, 503, b"", 5)
    _, [(texto, error)] = _llamar([("cliente_analizar", {"nombre": "castro"})], get=caida)
    assert error and "Error de conexión con Mercado Público" in texto
