"""Análisis de cliente, etapa 2: identificar al organismo comprador. Sin red.

Las respuestas del autocompletar de organismos imitan las medidas el 19-12-2026.
"""
import asyncio
import json
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from mcp import Client

from agente.router import clasificar_rapido, enrutar_pedido, plan_ejecucion
from bip.instituciones import claves_bip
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
def _llamar(pasos, get=None, post=None):
    import tempfile
    sesion = Sesion(":memory:", ocr=(None, None), get=get or red_falsa(),
                    post=post or buscador_falso({2023: 12, 2026: 3}), dir_historial=tempfile.mkdtemp())

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            salida = []
            for nombre, args in pasos:
                r = await c.call_tool(nombre, args)
                salida.append((r.content[0].text, bool(r.is_error)))
            return nombres, salida
    return asyncio.run(correr())


def test_conector_de_pedido_a_organismo_identificado(monkeypatch, tmp_path):
    from bip import bip_tool
    monkeypatch.setattr(bip_tool, "DATOS", tmp_path)        # sin base local y sin red: no baja nada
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
    # Sin conexión con el CKAN el BIP queda como aviso y la identificación en Mercado Público sigue.
    assert ok["bip"]["estado"] == "sin_conexion" and "Error de conexión con el BIP" in ok["bip"]["nota"]
    # La red falsa no sirve fichas: el historial queda con error y no se inventan métricas.
    assert "no las inventes" in ok["siguiente_paso"] and "metricas" not in ok
    # Identificado, la misma llamada reúne el universo (aquí cabe completo en una tanda).
    assert ok["etapa"] == "historial" and ok["universo"]["avance"]["completo"]
    assert ok["historial"]["avance"]["total"] == 15
    assert ok["universo"]["por_anio"] == {"2023": 12, "2026": 3}
    assert any("BIP no disponible" in a for a in ok["universo"]["avisos"])


def test_conector_guarda_el_universo_entre_sesiones(monkeypatch, tmp_path):
    from bip import bip_tool
    monkeypatch.setattr(bip_tool, "DATOS", tmp_path / "bip")
    db = tmp_path / "c.sqlite"
    pedidos = []
    identidad = {"nombre": "I MUNICIPALIDAD DE CASTRO", "ids": ["100127"], "region": 10}
    s1 = Sesion(db, ocr=(None, None), get=red_falsa(), post=buscador_falso({2024: 15}, pedidos),
                dir_historial=tmp_path / "h")
    r, bip = s1._universo_cliente(identidad, hoy=HOY)
    assert r["avance"]["completo"] and r["avance"]["licitaciones"] == 15 and bip["estado"] == "sin_conexion"
    n = len(pedidos)
    s2 = Sesion(db, ocr=(None, None), get=red_falsa(), post=buscador_falso({2024: 15}, pedidos),
                dir_historial=tmp_path / "h")
    r2, _ = s2._universo_cliente(identidad, hoy=HOY)
    assert len(pedidos) == n and r2["avance"]["licitaciones"] == 15      # mismo día: no relee MP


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


# --- etapa 2: universo de licitaciones ------------------------------------------------------
from datetime import date  # noqa: E402

from extractor.cliente import (avance_universo, avanzar_universo, resumen_universo,  # noqa: E402
                               sumar_bip, universo_nuevo, ventanas_anuales)

HOY = date(2026, 12, 19)


def _bloque(codigo, anio, estado="Adjudicada a uno o varios proveedores"):
    return (f'<div class="lic-bloq-wrap"><h2>Obra {codigo}</h2>'
            f'<strong>ID Licitación:</strong> <span>{codigo}</span>'
            f'<span class="clearfix estado-texto">{estado}</span>'
            f'<p><strong>Fecha de publicación</strong></p> <span>15/03/{anio}</span></div>')


def buscador_falso(por_anio, pedidos=None, falla_en=None):
    """POST del buscador: devuelve por_anio[año del filtro] licitaciones, de a 10 por página."""
    def post(filtros):
        if pedidos is not None:
            pedidos.append(filtros)
        if falla_en is not None and len(pedidos) == falla_en:
            from extractor.red import ErrorRed
            raise ErrorRed("se cortó")
        anio = int(filtros["fechaInicio"][:4])
        n, pag = por_anio.get(anio, 0), filtros["pagina"]
        codigos = [f"{anio % 100}{i:04d}-1-LP{anio % 100}" for i in range(n)][(pag - 1) * 10: pag * 10]
        html = (f"<p>Se están encontrando {n} resultados</p>" if n else "<p>No se han encontrado</p>")
        html += "".join(_bloque(c, anio) for c in codigos)
        return Respuesta("u", "u", 200, html.encode(), 5)
    return post


def test_ventanas_anuales_cubren_cinco_anios_por_anio_calendario():
    v = ventanas_anuales(HOY)
    assert v[0] == ("2021-12-19", "2021-12-31") and v[-1] == ("2026-01-01", "2026-12-19")
    assert len(v) == 6


def test_universo_completo_lee_cada_anio_hasta_el_final():
    u = universo_nuevo(["100127"], HOY)
    pedidos = []
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2022: 23, 2025: 10, 2026: 4}, pedidos))
    av = avance_universo(u)
    assert av["completo"] and av["licitaciones"] == 37 and av["total_declarado"] == 37
    # 2022: 3 páginas; 2025: 1 (10 justas); 2026: 1; años vacíos: 1 cada uno.
    assert len(pedidos) == 3 + 1 + 1 + 3
    assert all(p["compradores"] == ["100127"] for p in pedidos)
    r = resumen_universo(u)
    assert r["por_anio"] == {"2022": 23, "2025": 10, "2026": 4} and r["por_origen"]["MP"] == 37
    assert len(r["muestra_recientes"]) == 10 and r["muestra_recientes"][0]["fecha_publicacion"].startswith("2026")


def test_universo_por_tandas_sigue_donde_quedo():
    reloj = iter(range(0, 1000, 10))        # cada lectura del reloj avanza 10 s
    u = universo_nuevo(["1"], HOY)
    post = buscador_falso({2022: 50})
    avanzar_universo(u, HOY, presupuesto_s=25, obtener=post, reloj=lambda: next(reloj))
    assert not avance_universo(u)["completo"]
    leidas = avance_universo(u)["paginas_leidas"]
    pedidos = []
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2022: 50}, pedidos))
    assert avance_universo(u)["completo"] and avance_universo(u)["licitaciones"] == 50
    assert sum(1 for p in pedidos) == avance_universo(u)["paginas_leidas"] - leidas  # sin releer


def test_universo_error_de_red_no_pierde_lo_avanzado():
    u = universo_nuevo(["1"], HOY)
    pedidos = []
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2022: 30}, pedidos, falla_en=3))
    assert u["error"] == "se cortó" and avance_universo(u)["licitaciones"] == 10
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2022: 30}))
    assert "error" not in u and avance_universo(u)["completo"] and avance_universo(u)["licitaciones"] == 30


def test_universo_de_otro_dia_relee_lo_reciente():
    u = universo_nuevo(["1"], HOY)
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2022: 5, 2026: 5}))
    pedidos = []
    avanzar_universo(u, date(2026, 12, 20), presupuesto_s=999, obtener=buscador_falso({2022: 5, 2026: 6}, pedidos))
    assert len(pedidos) == 1 and avance_universo(u)["licitaciones"] == 11


def test_sumar_bip_marca_ambos_y_las_de_otro_comprador():
    u = universo_nuevo(["1"], HOY)
    avanzar_universo(u, HOY, presupuesto_s=999, obtener=buscador_falso({2023: 2}))
    propia = next(iter(u["licitaciones"]))
    sumar_bip(u, {"30123456": [{"codigo": propia}, {"codigo": "999-1-LP24", "nombre": "x",
                                                     "fecha_publicacion": "2024-01-02"}]})
    assert u["licitaciones"][propia]["origen"] == ["MP", "BIP"]
    ajena = u["licitaciones"]["999-1-LP24"]
    assert ajena["origen"] == ["BIP"] and ajena["otro_comprador"] and ajena["codigos_bip"] == ["30123456"]
    assert resumen_universo(u)["por_origen"] == {"MP": 1, "BIP": 1, "ambos": 1}
