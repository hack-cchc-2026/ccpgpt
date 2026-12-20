"""Conector MCP: un cliente MCP real conectado al servidor dentro del mismo proceso."""
import asyncio
import json

import pytest
from mcp import Client

from conector import servidor
from conector.servidor import crear_servidor
from conector.sesion import Sesion

LAMINA = {"modulo": "C", "tipo": "inconsistencia_laminas", "severidad": "alta",
          "doc_id": "LA-01", "pagina": 2, "cita_textual": "Espesor de losa: 15 cm. Hormigón G25.",
          "calculo_ids": [], "candidato_id": None}


def _eett(cifra):
    return [{"doc_id": "ET-01", "pagina": 5,
             "cita_textual": f"La losa tendrá un espesor de {cifra} cm en toda su"}]


def conversar(pasos, sesion=None):
    """Corre pasos [(herramienta, argumentos)] y devuelve [(texto, es_error)]."""
    sesion = sesion or Sesion(":memory:", ocr=(None, None))

    async def correr():
        async with Client(crear_servidor(sesion)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            salidas = []
            for nombre, args in pasos:
                r = await c.call_tool(nombre, args)
                salidas.append((r.content[0].text, bool(r.is_error)))
            return nombres, salidas
    return asyncio.run(correr())


def test_expone_las_herramientas_del_harness_y_las_del_conector():
    nombres, _ = conversar([])
    assert nombres[:4] == ["casos_listar", "caso_abrir", "licitaciones_buscar",
                           "licitacion_descargar"]
    assert {"proyecto_historial", "seia_expediente", "hallazgos_ver", "pedido_enrutar"} <= set(nombres)
    assert {"docs_buscar", "hallazgo_registrar", "candidato_descartar"} <= set(nombres)
    assert "dato_validar" in nombres
    assert "riesgo_predecir" not in nombres                    # sin implementar en catálogo del harness
    assert {"presupuesto_actualizar", "riesgo_hibrido_evaluar"} <= set(nombres)


def test_revision_completa_por_mcp_con_f4():
    _, s = conversar([
        ("docs_buscar", {"consulta": "losa", "doc_id": None, "max_resultados": 2}),
        ("casos_listar", {}),
        ("caso_abrir", {"codigo": "C01", "modo": "mandante"}),
        ("docs_leer_pagina", {"doc_id": "ET-01", "paginas": [5]}),
        ("hallazgo_registrar", {**LAMINA, "explicacion": "La lámina dice 15 cm y las EETT 25 cm.",
                                "citas_adicionales": _eett(25)}),
        ("hallazgo_registrar", {**LAMINA, "explicacion": "La lámina dice 15 cm y las EETT 20 cm.",
                                "citas_adicionales": _eett(20)}),
        ("hallazgos_ver", {}),
    ])
    (sin_caso, e0), (lista, _), (abierto, e2), (pagina, _), (falsa, e4), (ok, e5), (rev, _) = s
    assert e0 and "caso_abrir" in sin_caso
    assert "C01" in [c["codigo"] for c in json.loads(lista)]
    a = json.loads(abierto)
    assert not e2 and a["modo"] == "mandante" and len(a["candidatos"]) == 5
    assert "20 cm" in json.loads(pagina)[0]["texto"]
    assert e4 and "cita adicional 1" in falsa                 # F4 rechaza la cifra cambiada
    assert not e5 and json.loads(ok)["hallazgo_id"] == "H-001"
    assert json.loads(rev)["hallazgos"][0]["estado"] == "pendiente"


def test_sin_foto_caso_abrir_no_usa_la_red_y_dice_que_descargar():
    _, [(texto, error)] = conversar([("caso_abrir", {"codigo": "9-9-XX26", "modo": "mandante"})])
    assert error and "licitacion_descargar" in texto


def _sesion_con_red_falsa(tmp_path):
    from extractor.red import ErrorRed
    from tests.test_busqueda import FalsoBuscador
    from tests.test_extractor import falso_get
    return Sesion(":memory:", ocr=(None, None), get=falso_get, post=FalsoBuscador(),
                  dir_descargas=tmp_path / "fotos")


def test_buscar_descargar_y_abrir_por_mcp(tmp_path):
    """De «licitaciones en Chiloé» a una licitación abierta y lista para revisar."""
    _, salidas = conversar([
        ("licitaciones_buscar", {"zona": "chiloe", "texto": "obra"}),
        ("licitacion_descargar", {"codigo": "6-36-LP26"}),
        ("caso_abrir", {"codigo": "6-36-LP26", "modo": "ofertante"}),
        ("licitacion_ver", {"seccion": "resumen"}),
        ("casos_listar", {}),
    ], _sesion_con_red_falsa(tmp_path))
    assert not any(e for _, e in salidas), salidas
    busqueda = json.loads(salidas[0][0])
    assert [x["calza_con"] for x in busqueda["resultados"]] == ["Castro", "Ancud"]
    assert busqueda["resultados"][0]["ya_descargada"] is False
    bajada = json.loads(salidas[1][0])
    assert bajada["codigo"] == "6-36-LP26" and "CAPTCHA" in bajada["siguiente_paso"]
    assert (tmp_path / "fotos" / "6-36-LP26" / "licitacion.json").exists()
    assert json.loads(salidas[2][0])["caso"] == "6-36-LP26"
    assert "6-36-LP26" in salidas[4][0]


@pytest.mark.parametrize("args, mensaje", [
    ({"codigo": "no es codigo"}, "no es un código"),
    ({"codigo": "9-9-XX26"}, "No se pudo descargar 9-9-XX26"),
])
def test_descarga_fallida_vuelve_como_error_legible(tmp_path, args, mensaje):
    _, [(texto, error)] = conversar([("licitacion_descargar", args)], _sesion_con_red_falsa(tmp_path))
    assert error and mensaje in texto


def test_busqueda_invalida_vuelve_como_error_legible(tmp_path):
    _, [(texto, error)] = conversar([("licitaciones_buscar", {"region": "Narnia"})],
                                    _sesion_con_red_falsa(tmp_path))
    assert error and "No reconozco la región" in texto


def test_modo_invalido():
    _, [(texto, error)] = conversar([("caso_abrir", {"codigo": "C01", "modo": "jefe"})])
    assert error and "ofertante" in texto


def test_caso_abrir_usa_ofertante_por_defecto_y_diagnostico_armar_consolida_output_1():
    sesion = Sesion(":memory:", ocr=(None, None))
    _, s = conversar([
        ("caso_abrir", {"codigo": "C01"}),
        ("diagnostico_armar", {"fecha_base": "2023-06", "n_iteraciones": 800}),
    ], sesion)
    assert not any(e for _, e in s), s
    abierto = json.loads(s[0][0])
    diag = json.loads(s[1][0])
    assert abierto["modo"] == "ofertante"
    assert diag["calculo_id"].startswith("diag-")
    s1 = diag["salida_condicion_1"]
    assert s1["tipo_salida"] == "output_1"
    assert s1["presupuesto"]["estado"] == "conectado"
    assert s1["modelo_predictivo"]["estado"] == "conectado"
    assert s1["matriz_riesgo"]["estado"] == "conectado"
    assert diag["supuestos_activos"]["freno_cuadratura_aplicado"] is True
    assert diag["supuestos_activos"]["costo_base_es_supuesto"] is True
    assert len(diag["sensibilidad_rezago"]) == 4
    assert diag["preguntas_foro_sugeridas"]

    # Inmutabilidad de calculo_id (D14): mismo input con resultado distinto no sobrescribe
    cid1 = sesion.registro.guardar_calculo("C01", "mercado_consultar", {"a": 1}, {"uf": 41000}, "mkt")
    cid2 = sesion.registro.guardar_calculo("C01", "mercado_consultar", {"a": 1}, {"uf": 42000}, "mkt")
    assert cid1 != cid2
    guardados = sesion.registro.calculos("C01", [cid1, cid2])
    assert json.loads(guardados[cid1])["uf"] == 41000
    assert json.loads(guardados[cid2])["uf"] == 42000


def test_error_interno_no_tumba_el_servidor(monkeypatch):
    def roto(self):
        raise RuntimeError("bug")
    monkeypatch.setattr(Sesion, "listar", roto)
    _, s = conversar([("casos_listar", {}), ("caso_abrir", {"codigo": "C01", "modo": "ofertante"})])
    assert s[0][1] and "error interno" in s[0][0] and "bug" not in s[0][0]
    assert not s[1][1]                                       # el servidor sigue atendiendo


def test_el_caso_abierto_sobrevive_a_reiniciar_el_servidor(tmp_path):
    db = tmp_path / "conector.sqlite"
    conversar([("caso_abrir", {"codigo": "C01", "modo": "mandante"})], Sesion(db, ocr=(None, None)))
    _, [(texto, error)] = conversar([("itemizado_ver", {"codigo": "4.2.1", "capitulo": None})],
                                    Sesion(db, ocr=(None, None)))
    assert not error and "4.2.1" in texto


def test_las_instrucciones_llevan_las_reglas_del_harness():
    assert "Toda afirmación sobre un documento lleva una cita textual" in servidor.INSTRUCCIONES
    assert "caso_abrir" in servidor.INSTRUCCIONES


def test_la_carpeta_explicita_gana_y_coincide_con_la_del_extractor(tmp_path, monkeypatch):
    """Si el mismo código está en dos carpetas, gana CCPGPT_FOTOS: ahí registra los adjuntos
    «python -m extractor», y el conector no debe abrir una copia vieja sin documentos."""
    import importlib
    import shutil
    propia = tmp_path / "mis_fotos"
    from conector.sesion import RAIZ
    shutil.copytree(RAIZ / "evals" / "casos" / "C01" / "foto", propia / "C01")
    monkeypatch.setenv("CCPGPT_FOTOS", str(propia))
    sesion = Sesion(":memory:", ocr=(None, None))
    assert sesion.fotos()["C01"] == propia / "C01"
    assert sesion.dir_descargas == propia
    import extractor.__main__ as cli
    assert importlib.reload(cli).DIR_FOTOS == propia


def test_pedido_enrutar_por_mcp_clasifica_condiciones_y_conecta_presupuesto_y_riesgo():
    _, s = conversar([
        ("pedido_enrutar", {"consulta": "¿Cuál es la fecha de cierre de 6-36-LP26?"}),
        ("pedido_enrutar", {"consulta": "Toda la vida del proyecto BIP 40077951-0"}),
        ("pedido_enrutar", {"consulta": "ayúdame a revisar esto"}),
    ])
    assert not any(e for _, e in s), s
    c2 = json.loads(s[0][0])
    c1 = json.loads(s[1][0])
    amb = json.loads(s[2][0])
    assert c2["accion"] == "output_2_fast_path"
    assert c2["ruta"]["codigo_mp"] == "6-36-LP26"
    assert c1["accion"] == "output_1_vida_proyecto"
    assert c1["modulos_conectados"] == ["presupuesto", "modelo_predictivo", "matriz_riesgo"]
    assert c1["modulos_desconectados"] == []
    pasos = [p["herramienta"] for p in c1["pasos"]]
    assert {"presupuesto_actualizar", "riesgo_hibrido_evaluar"} <= set(pasos)
    assert amb["accion"] == "preguntar_usuario" and amb["pregunta"]


def test_instrucciones_del_conector_no_declaran_modulos_desconectados():
    from conector.servidor import INSTRUCCIONES, catalogo
    assert "desconectad" not in INSTRUCCIONES
    enrutar = next(h for h in catalogo() if h.name == "pedido_enrutar")
    assert "desconectad" not in enrutar.description
    assert "riesgo_hibrido_evaluar" in INSTRUCCIONES


def test_llamadas_mcp_en_paralelo_no_cruzan_cursores_sqlite():
    """Regresión A06-02 / A10-08: el cliente MCP manda varias herramientas en el mismo turno
    y el servidor las corre en hilos sobre una sola conexión SQLite."""
    from concurrent.futures import ThreadPoolExecutor

    sesion = Sesion(":memory:", ocr=(None, None))
    _, error = servidor.ejecutar(sesion, "caso_abrir", {"codigo": "C01"})
    assert not error
    llamadas = [("itemizado_ver", {"codigo": None, "capitulo": None}),
                ("dato_validar", {"campo": "todo"}),
                ("docs_buscar", {"consulta": "hormigon", "doc_id": None,
                                  "max_resultados": 5})] * 40

    def correr(par):
        return servidor.ejecutar(sesion, *par)

    with ThreadPoolExecutor(max_workers=8) as pool:
        resultados = list(pool.map(correr, llamadas))
    errores = [texto for texto, error in resultados if error]
    assert errores == []


def test_diagnostico_armar_acepta_oferta_y_reutiliza_la_ultima_admisibilidad():
    """Regresión A05-02: el esquema MCP no declaraba «oferta» y el diagnóstico ocultaba las
    fallas de admisibilidad detrás de un semáforo «cautela»."""
    esquema = next(h for h in servidor.PROPIAS if h["name"] == "diagnostico_armar")["inputSchema"]
    assert "oferta" in esquema["properties"]

    oferta = {"garantia_seriedad": {"monto_clp": 100_000}, "oferta_total_clp": 600_000_000,
              "itemizado_total_clp": 500_000_000, "fecha_entrega": "2027-02-01",
              "garantia_fiel_disponible": False}
    sesion = Sesion(":memory:", ocr=(None, None))
    _, s = conversar([
        ("caso_abrir", {"codigo": "C01", "modo": "ofertante"}),
        ("oferta_revisar_admisibilidad", {"oferta": oferta}),
        ("diagnostico_armar", {"oferta_clp": 600_000_000, "n_iteraciones": 300}),
        ("diagnostico_armar", {"oferta": oferta, "oferta_clp": 600_000_000, "n_iteraciones": 300}),
    ], sesion)
    assert not any(e for _, e in s), s
    adm = json.loads(s[1][0])
    for texto, _ in s[2:]:
        diag = json.loads(texto)
        assert diag["admisibilidad_resumen"]["n_falla"] == adm["resumen"]["n_falla"] > 0
        assert diag["admisibilidad_resumen"]["lista_para_enviar"] is False
        assert any(c["estado"] == "falla" for c in diag["chequeos_oferta"])
        assert diag["semaforo_integrado"] == "alto_riesgo"
        assert diag["motivos_semaforo"][0].startswith("oferta inadmisible")
        assert any(a.startswith("ADMISIBILIDAD:") for a in diag["salida_condicion_1"]["avisos"])
        assert "Admisibilidad:" in diag["salida_condicion_1"]["resumen"]


def test_todo_argumento_que_lee_la_sesion_esta_en_el_esquema_mcp():
    """Regresión A02-05 / A04-10: additionalProperties=False y la sesión leía claves no declaradas."""
    import ast
    import inspect

    from conector import sesion as mod

    metodos = {"presupuesto_actualizar": "actualizar_presupuesto",
               "riesgo_hibrido_evaluar": "evaluar_riesgo_hibrido", "mercado_consultar": "mercado",
               "oferta_revisar_admisibilidad": "revisar_admisibilidad",
               "diagnostico_armar": "diagnostico_armar"}
    esquemas = {h["name"]: h["inputSchema"]["properties"] for h in servidor.PROPIAS}
    for herramienta, metodo in metodos.items():
        import textwrap
        arbol = ast.parse(textwrap.dedent(inspect.getsource(getattr(mod.Sesion, metodo))))
        leidas = {n.args[0].value for n in ast.walk(arbol)
                  if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "get"
                  and getattr(n.func.value, "id", None) == "args" and n.args
                  and isinstance(n.args[0], ast.Constant)}
        leidas |= {n.slice.value for n in ast.walk(arbol)
                   if isinstance(n, ast.Subscript) and getattr(n.value, "id", None) == "args"
                   and isinstance(n.slice, ast.Constant)}
        assert leidas <= set(esquemas[herramienta]), (herramienta, leidas - set(esquemas[herramienta]))


@pytest.mark.parametrize("destino", ["marzo 2026", "15-03-2026", "2026", "2028-06"])
def test_presupuesto_directo_tolera_fecha_destino_en_otros_formatos(destino):
    """Regresión A03-03: antes era error interno (int('marz')) o una base futura con delta 0%."""
    texto, error = servidor.ejecutar(Sesion(":memory:", ocr=(None, None)), "presupuesto_actualizar",
                                     {"monto_clp": 100_000_000, "fecha_destino": destino})
    assert not error, texto
    supuesto = json.loads(texto)["supuesto_fecha_base"]
    from agente.reglas.presupuesto import cargar_ipmic
    assert supuesto and supuesto.split("se asumió ")[1][:7] < cargar_ipmic()["metadata"]["ultimo_mes"]


def test_presupuesto_directo_con_fecha_destino_invalida_es_error_legible():
    texto, error = servidor.ejecutar(Sesion(":memory:", ocr=(None, None)), "presupuesto_actualizar",
                                     {"monto_clp": 100_000_000, "fecha_destino": "invalid"})
    assert error and "Formato de fecha no reconocido" in texto


def test_diagnostico_armar_corre_el_hibrido_una_sola_vez(monkeypatch):
    """Regresión A04-10 / A03-11: el Monte Carlo corría dos veces y el presupuesto tres."""
    from agente.reglas import presupuesto as pres_mod
    from agente.reglas import riesgo_hibrido as rh
    from conector import sesion as ses

    cuenta = {"pres": 0, "hib": 0}
    orig_pres, orig_hib = rh.actualizar_presupuesto_caso, rh.evaluar_riesgo_hibrido

    def pres(*a, **k):
        cuenta["pres"] += 1
        return orig_pres(*a, **k)

    def hib(*a, **k):
        cuenta["hib"] += 1
        return orig_hib(*a, **k)

    for mod in (rh, ses, pres_mod):
        if hasattr(mod, "actualizar_presupuesto_caso"):
            monkeypatch.setattr(mod, "actualizar_presupuesto_caso", pres)
    monkeypatch.setattr(rh, "evaluar_riesgo_hibrido", hib)
    s = Sesion(":memory:", ocr=(None, None))
    s.abrir("C01")
    diag = s.diagnostico_armar({"fecha_base": "2023-06", "n_iteraciones": 300})
    assert cuenta == {"pres": 1, "hib": 1}
    assert diag["salida_condicion_1"]["modelo_predictivo"]["resumen"].count("O1") >= 1
    hibs = s.db.execute("SELECT COUNT(*) FROM calculos WHERE herramienta='riesgo_hibrido_evaluar'").fetchone()
    assert hibs == (1,)


def test_diagnostico_armar_incorpora_antecedentes_bip_y_seia():
    """Regresión A09-01: fuentes_consultadas quedaba fijo en ['MP'] y se ignoraban BIP y SEIA."""
    s = Sesion(":memory:", ocr=(None, None))
    s.abrir("C01")
    s.registro.guardar_calculo("C01", "proyecto_historial", {"consulta": "20064586"}, {
        "estado": "ok", "proyecto": {"codigo_bip": "20064586-0"},
        "mercado_publico": {"licitaciones": [
            {"nombre": "Construcción puente", "estado": "Desierta"},
            {"nombre": "Terminación obras puente", "estado": "Adjudicada"}]},
        "base_bip": {"aviso": "La base local es del corte 202501; hay uno más nuevo."}}, "bip")
    s.registro.guardar_calculo("C01", "seia_expediente", {"expediente": "99901"},
                               {"id": "99901", "ficha": {"estado": "Rechazado"}}, "seia")
    diag = s.diagnostico_armar({"fecha_base": "2023-06", "n_iteraciones": 200})
    s1 = diag["salida_condicion_1"]
    assert s1["fuentes_consultadas"] == ["MP", "BIP", "SEIA"]
    avisos = " ".join(s1["avisos"])
    assert "desierta" in avisos and "Rechazado" in avisos and "202501" in avisos
    assert diag["antecedentes_bip_seia"]["bip"]["terminacion_de_obra"] == 1


def test_proyecto_historial_usa_el_transporte_inyectado(monkeypatch):
    """Regresión A09-05: rastrear() llamaba al buscador real de Mercado Público."""
    from bip import bip_tool
    if not (bip_tool.DATOS / "bip" / "bip.parquet").exists():
        pytest.skip("falta la base del BIP")
    from extractor.red import ErrorRed
    from tests.test_busqueda import FalsoBuscador
    buscador = FalsoBuscador()
    monkeypatch.setattr(bip_tool, "revisar_corte", lambda **k: {
        "corte_local": None, "corte_publicado": None, "al_dia": None, "edad_dias": None, "aviso": None})
    monkeypatch.setattr(bip_tool, "asegurar_corte", lambda **k: {
        "url": None, "corte_publicado": None, "actualizado_ahora": False, "avisos": []})
    s = Sesion(":memory:", ocr=(None, None), get=lambda u: (_ for _ in ()).throw(ErrorRed(u)),
               post=buscador)
    s.proyecto("20064586")
    assert buscador.pedidos


# --- Regresiones de hallazgos medios (auditoría 10×10) -------------------------------------
@pytest.fixture
def s_c01():
    s = Sesion(":memory:", ocr=(None, None))
    s.abrir("C01", "ofertante")
    return s


@pytest.mark.parametrize("nombre,args,palabra", [
    ("licitacion_ver", {"seccion": "invalida"}, "Sección"),
    ("caso_abrir", {"codigo": "C01", "modo": 123}, "modo"),
    ("presupuesto_actualizar", {"plazo_meses": "abc"}, "plazo_meses"),
    ("presupuesto_actualizar", {"monto_clp": 1e8, "rezago_meses": -5}, "rezago_meses"),
    ("presupuesto_actualizar", {"monto_clp": 1e8, "plazo_meses": -5}, "plazo_meses"),
    ("presupuesto_actualizar", {"monto_clp": 1e8, "division": "99"}, "division"),
    ("riesgo_hibrido_evaluar", {"monto_clp": 1e8, "rezago_meses": -6, "n_iteraciones": 200}, "rezago_meses"),
    ("riesgo_hibrido_evaluar", {"monto_clp": 1e8, "n_competidores": "muchos"}, "n_competidores"),
    ("oferta_revisar_admisibilidad", {"oferta": {"garantia_seriedad": "bad"}}, "garantia_seriedad"),
    ("herramienta_inventada", {}, "no existe"),
])
def test_argumentos_invalidos_dan_error_accionable(s_c01, nombre, args, palabra):
    """A01-10 / A02-13 / A03-08 / A04-06 / A06-12 / A10-10: nunca «error interno» por un argumento."""
    texto, es_error = servidor.ejecutar(s_c01, nombre, args)
    assert es_error and palabra in texto and "error interno" not in texto


def test_herramienta_inexistente_sin_caso_abierto():
    """A01-10: sin caso abierto, una herramienta inventada dice que no existe."""
    texto, es_error = servidor.ejecutar(Sesion(":memory:", ocr=(None, None)), "borrar_todo", {})
    assert es_error and "no existe" in texto


def test_monto_directo_con_caso_abierto_deja_calculo_id(s_c01):
    """A03-14 / A06-12: con licitación abierta, el monto directo también es citable."""
    p = json.loads(servidor.ejecutar(s_c01, "presupuesto_actualizar",
                                     {"monto_clp": 500_000_000, "fecha_base": "2023-06"})[0])
    h = json.loads(servidor.ejecutar(s_c01, "riesgo_hibrido_evaluar",
                                     {"monto_clp": 500_000_000, "fecha_base": "2023-06", "n_iteraciones": 200})[0])
    assert p["calculo_id"].startswith("pres-") and h["calculo_id"].startswith("hib-")
    assert s_c01.registro.calculos("C01", [p["calculo_id"], h["calculo_id"]]).keys() == {p["calculo_id"], h["calculo_id"]}
    sin_caso = Sesion(":memory:", ocr=(None, None))
    assert "calculo_id" not in json.loads(servidor.ejecutar(sin_caso, "presupuesto_actualizar",
                                                            {"monto_clp": 500_000_000})[0])


def test_estres_con_pesos_que_no_suman_uno_y_monto_invalido():
    """A03-08."""
    from agente.reglas.presupuesto import prueba_estres_costos
    a = prueba_estres_costos(500_000_000, pesos_canasta={"grupo:95": 0.6, "grupo:99": 0.6})
    b = prueba_estres_costos(500_000_000, pesos_canasta={"grupo:95": 0.5, "grupo:99": 0.5})
    assert a == b
    for malo in (float("nan"), float("inf"), None, True):
        with pytest.raises(ValueError):
            prueba_estres_costos(malo)


def test_triangular_degenerada_o_invertida():
    """A04-06."""
    from agente.reglas.riesgo_hibrido import _inv_triangular
    assert _inv_triangular(0.5, 0.05, 0.05, 0.05) == 0.05
    for lo, mo, hi in ((0.1, 0.05, 0.2), (0.2, 0.1, 0.0)):
        with pytest.raises(ValueError):
            _inv_triangular(0.5, lo, mo, hi)


def test_instrucciones_no_piden_campos_que_la_herramienta_no_trae():
    """A02-13."""
    from pathlib import Path as _P

    import agente.router as _router
    assert "riesgo_ponderar" not in _P(_router.__file__).read_text(encoding="utf-8")
    assert "supuestos_activos, en diagnostico_armar" in servidor.INSTRUCCIONES.replace("\n  ", " ")


def test_esquemas_declaran_lo_que_lee_la_sesion():
    """A01-07 / A10-09: oferta en diagnostico_armar; comprador y codigo en riesgo_hibrido_evaluar."""
    props = {p["name"]: set(p["inputSchema"]["properties"]) for p in servidor.PROPIAS}
    assert "oferta" in props["diagnostico_armar"]
    assert {"comprador", "codigo"} <= props["riesgo_hibrido_evaluar"]


def test_diagnostico_un_solo_monte_carlo_y_salida_completa(s_c01, monkeypatch):
    """A01-08 / A02-11: un Monte Carlo y un hib-*, definiciones_desierta y codigo_mp de la ficha."""
    import conector.sesion as cs
    llamadas = []
    original = cs.actualizar_presupuesto_caso
    monkeypatch.setattr(cs, "actualizar_presupuesto_caso", lambda *a, **k: llamadas.append(1) or original(*a, **k))
    import agente.reglas.riesgo_hibrido as rh
    mc = []
    sim = rh.evaluar_riesgo_hibrido
    monkeypatch.setattr(rh, "evaluar_riesgo_hibrido", lambda *a, **k: mc.append(1) or sim(*a, **k))
    texto, es_error = servidor.ejecutar(s_c01, "diagnostico_armar", {"n_iteraciones": 200})
    d = json.loads(texto)
    assert not es_error and len(llamadas) == 1 and len(mc) == 1
    hib = [r[0] for r in s_c01.registro.db.execute(
        "SELECT calculo_id FROM calculos WHERE calculo_id LIKE 'hib-%'")]
    assert len(hib) == 1
    assert d["definiciones_desierta"] and d["salida_condicion_1"]["ruta"]["codigo_mp"] == "9999-1-LP26"
    texto, es_error = servidor.ejecutar(s_c01, "diagnostico_armar", {"plazo_meses": 0})
    assert es_error and "plazo_meses" in texto


# --- Sin conexión con Mercado Público o el BIP: error de la fuente, no del usuario ----------
def _sin_red(*_a, **_k):
    from extractor.red import ErrorRed
    raise ErrorRed("Sin respuesta de www.mercadopublico.cl tras 3 intentos: timed out")


def _http(estado):
    from extractor.red import Respuesta
    return lambda *_a, **_k: Respuesta("u", "u", estado, b"", 5)


def _es_aviso_de_conexion(texto, fuente="Mercado Público"):
    return (f"Error de conexión con {fuente}" in texto and "No es un problema del usuario" in texto
            and "vuelva a intentar" in texto and "error interno" not in texto)


@pytest.mark.parametrize("red", [_sin_red, _http(503)])
def test_buscar_sin_conexion_dice_que_es_de_mercado_publico(tmp_path, red):
    sesion = Sesion(":memory:", ocr=(None, None), get=red, post=red, dir_descargas=tmp_path)
    _, s = conversar([("licitaciones_buscar", {"zona": "chiloe", "categoria": "obras"}),
                      ("licitaciones_buscar", {"comprador": "castro"})], sesion)
    for texto, error in s:
        assert error and _es_aviso_de_conexion(texto), texto


@pytest.mark.parametrize("red", [_sin_red, _http(502)])
def test_descargar_sin_conexion_dice_que_es_de_mercado_publico(tmp_path, red):
    sesion = Sesion(":memory:", ocr=(None, None), get=red, post=red, dir_descargas=tmp_path)
    _, [(texto, error)] = conversar([("licitacion_descargar", {"codigo": "6-36-LP26"})], sesion)
    assert error and _es_aviso_de_conexion(texto), texto


def test_licitacion_inexistente_no_se_confunde_con_falta_de_conexion(tmp_path):
    _, [(texto, error)] = conversar([("licitacion_descargar", {"codigo": "9-9-XX26"})],
                                    _sesion_con_red_falsa(tmp_path))
    assert error and "Error de conexión" not in texto


def test_red_sin_manejo_propio_tambien_avisa_conexion(monkeypatch):
    monkeypatch.setattr(Sesion, "listar", lambda self: _sin_red())
    _, [(texto, error)] = conversar([("casos_listar", {})])
    assert error and _es_aviso_de_conexion(texto), texto


def test_bip_sin_conexion_dice_que_es_del_bip(monkeypatch):
    requests = pytest.importorskip("requests")

    def caido(self, consulta):
        raise requests.ConnectionError("bid-ckan.ministeriodesarrollosocial.gob.cl no responde")
    monkeypatch.setattr(Sesion, "proyecto", caido)
    _, [(texto, error)] = conversar([("proyecto_historial", {"consulta": "hospital de castro"})])
    assert error and _es_aviso_de_conexion(texto, "el BIP"), texto


@pytest.mark.parametrize("nombre", ["licitacion_descargar", "oportunidad_guardar", "foro_respuestas"])
def test_codigo_que_no_es_texto_es_error_de_la_llamada_no_interno(tmp_path, nombre):
    # Antes un «codigo» numérico caía como «error interno» y la IA no sabía qué corregir.
    texto, error = servidor.ejecutar(Sesion(tmp_path / "c.sqlite", ocr=(None, None)), nombre, {"codigo": 123})
    assert error and texto == "«codigo» debe ser texto."
