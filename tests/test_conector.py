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
