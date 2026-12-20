"""Regresiones de la revisión general: una prueba por error corregido."""
import http.client
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conector.servidor import ejecutar
from conector.sesion import Sesion
from extractor import mercado, red
from extractor.red import ErrorRed, Respuesta

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def sesion():
    s = Sesion(":memory:", ocr=(None, None))
    ejecutar(s, "caso_abrir", {"codigo": "C01"})
    return s


@pytest.mark.parametrize("nombre, args, palabra", [
    ("carpeta_licitaciones", {"accion": 5}, "accion"),
    ("licitacion_descargar", {"codigo": ["x"]}, "codigo"),
    ("oportunidad_guardar", {"codigo": {"a": 1}}, "codigo"),
    ("oportunidad_guardar", {"codigo": "C01", "decision": []}, "decision"),
    ("foro_respuestas", {"codigo": 7}, "codigo"),
    ("docs_leer_pagina", {"doc_id": ["BA-01"], "pagina": 1}, "doc_id"),
    ("licitacion_ver", {"seccion": {"a": 1}}, "seccion"),
    ("itemizado_ver", {"codigo": [1]}, "codigo"),
])
def test_un_tipo_equivocado_dice_que_argumento_corregir(sesion, nombre, args, palabra):
    texto, es_error = ejecutar(sesion, nombre, args)
    assert es_error and "error interno" not in texto and f"«{palabra}»" in texto, texto


@pytest.mark.parametrize("nombre, clave", [
    ("presupuesto_actualizar", "monto_clp"), ("riesgo_hibrido_evaluar", "oferta_clp"),
    ("riesgo_informe_generar", "monto_clp"), ("diagnostico_armar", "costo_estimado_clp"),
])
def test_un_monto_imposible_no_desborda_los_calculos(sesion, nombre, clave):
    texto, es_error = ejecutar(sesion, nombre, {clave: 1e308})
    assert es_error and "demasiado grande" in texto, texto


def test_mercado_sin_red_entrega_lo_que_esta_en_el_equipo():
    def sin_red(*_a, **_k):
        raise ErrorRed("Sin respuesta")
    r = mercado.extraer_comparables_mercado(region="Los Lagos", obtener=sin_red, obtener_post=sin_red)
    assert r["estado"] == "error" and r["comparables"] == []
    con_comprador = mercado.extraer_comparables_mercado(comprador="castro", obtener=sin_red, obtener_post=sin_red)
    assert con_comprador["estado"] == "error"


@pytest.mark.parametrize("falla", [http.client.IncompleteRead(b"abc", 900), OSError("conexión cortada")])
def test_una_respuesta_cortada_es_un_error_de_red(monkeypatch, falla):
    class Cortada:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def geturl(self): return "x"
        def read(self, _n): raise falla
    monkeypatch.setattr(red, "_abridor", type("A", (), {"open": lambda self, *_a, **_k: Cortada()})())
    monkeypatch.setattr(red.time, "sleep", lambda _s: None)
    with pytest.raises(ErrorRed):
        red.get("https://www.mercadopublico.cl/x")


def test_los_requisitos_ds75_no_se_guardan_si_la_ficha_no_respondio(tmp_path, monkeypatch):
    from conector import postulacion
    monkeypatch.setenv("CCPGPT_MOP_DB", str(tmp_path / "mop.sqlite"))

    def sin_red(_url):
        raise ErrorRed("Sin respuesta")
    postulacion._obtener_requisitos_ds75_ficha("1-2-LP26", "Pavimentación", sin_red)
    monkeypatch.setattr(postulacion.ficha_mod, "leer", lambda _r, _c: {"descripcion": "Registro de Obras Mayores, 4 O.C."})
    req, origen = postulacion._obtener_requisitos_ds75_ficha("1-2-LP26", "Pavimentación", lambda u: Respuesta(u, u, 200, b"", 1))
    assert origen == "ficha pública MP" and req["registro"] == "Obras Mayores"


def test_un_perfil_renac_incompleto_no_queda_en_cache(tmp_path, monkeypatch):
    from agente.reglas.renac_minvu import verificar_renac
    monkeypatch.setenv("CCPGPT_RENAC_DB", str(tmp_path / "renac.sqlite"))
    fila = {"celdas": ["1", "X", "EMPRESA DE PRUEBA", "REGISTRO NACIONAL DE CONTRATISTAS", "VIGENTE"], "detalle": "muestra_registros?1"}
    verificar_renac("11.111.111-1", consultar=lambda _r: ([fila], {0: []}))       # la ficha de rubros no cargó
    bien = verificar_renac("11.111.111-1", consultar=lambda _r: ([fila], {0: [["A-1 VIVIENDAS", "2", "1", "01-01-2026", "VIGENTE"]]}))
    assert not bien["desde_cache"] and bien["declaracion"]["inscripciones"][0]["registro"] == "A1"


def test_la_memoria_lee_la_misma_base_que_el_conector(tmp_path):
    db = tmp_path / "otra.sqlite"
    codigo = "import memoria; print(memoria.CONECTOR)"
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ / "frontend" / "servidor", capture_output=True, text=True,
                       env={**os.environ, "CCPGPT_DB": str(db), "PYTHONPATH": str(RAIZ)})
    assert r.stdout.strip() == str(db), r.stderr


def test_playwright_y_pypdf_estan_declarados():
    import tomllib
    deps = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    assert {"playwright", "pypdf"} <= {d.split(">")[0].strip() for d in deps}
    assert importlib.util.find_spec("agente.reglas.postulacion_mop")


def test_el_monto_adjudicado_no_se_multiplica_dos_veces_por_la_cantidad(tmp_path):
    """MontoLineaAdjudica ya es unitario × cantidad (comprobado en los CSV de ChileCompra)."""
    from extractor import masivo
    from test_masivo import escribir_zip, fila
    ruta = tmp_path / "mes.zip"
    escribir_zip(ruta, [fila("966131-1-LP24", CantidadAdjudicada="10", MontoLineaAdjudica="5000"),
                        fila("966131-1-LP24", Codigoitem="2", CantidadAdjudicada="2", MontoLineaAdjudica="300")])
    licitaciones, *_ = masivo.leer_mes(ruta)
    assert licitaciones[0]["monto_adjudicado"] == 5300


def test_toda_herramienta_del_conector_tiene_nombre_para_personas():
    """Sin etiqueta, la charla muestra «Trabajando en tu consulta» en vez de lo que está haciendo."""
    from conector.servidor import catalogo
    etiquetas = (RAIZ / "frontend" / "src" / "ui" / "herramientas.ts").read_text(encoding="utf-8")
    nombres = [h.name for h in catalogo()]
    assert len(nombres) >= 34 and [n for n in nombres if f"{n}:" not in etiquetas] == []


def test_la_documentacion_nombra_todas_las_herramientas():
    from conector.servidor import catalogo
    doc = (RAIZ / "docs" / "conector.md").read_text(encoding="utf-8")
    assert [h.name for h in catalogo() if f"`{h.name}`" not in doc] == []


def test_si_la_ficha_falla_al_actualizar_se_conservan_sus_datos(tmp_path):
    """Volver a descargar con la ficha caída borraba garantías, criterios y requisitos ya guardados."""
    from extractor import ficha, foto
    from extractor.red import ErrorRed, Respuesta
    codigo = "1-2-LP26"
    html = f"""<span id="lblNumLicitacion">{codigo}</span><span id="lblNombreLicitacion">Vereda norte</span>
      <span id="grvGarantias_ctl02_lblFicha8TituloTipoGarantia">Garantía de Seriedad de la Oferta</span>
      <span id="grvGarantias_ctl02_lblFicha8Monto">100000</span>"""
    cae = False

    def obtener(url):
        if url == ficha.URL.format(codigo):
            if cae:
                raise ErrorRed("sin respuesta")
            cuerpo = html.encode()
            return Respuesta(url, url, 200, cuerpo, 1)
        if "award" in url:
            return Respuesta(url, url, 404, b"", 1)
        return Respuesta(url, url, 200, json.dumps({"releases": [{"tender": {"title": "Vereda norte", "status": "active"}}]}).encode(), 1)

    assert foto.extraer(codigo, tmp_path, obtener)["garantias"]
    cae = True
    otra = foto.extraer(codigo, tmp_path, obtener)
    assert otra["garantias"][0]["monto"] == "100000"
    assert otra["fuentes"][0]["estado"] == "error" and otra["fuentes"][0]["reutilizada"]


def test_el_candado_del_bip_no_depende_de_fcntl(tmp_path, monkeypatch):
    """fcntl no existe en Windows: la primera consulta de historia fallaba ahí."""
    pytest.importorskip("polars")
    import types
    from bip import bip_tool
    tomados = []
    monkeypatch.setitem(sys.modules, "fcntl", None)
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(LK_NBLCK=2, locking=lambda fd, modo, n: tomados.append(n)))
    clase = next(c for c in vars(bip_tool).values() if isinstance(c, type) and "Candado de archivo" in (c.__doc__ or ""))
    with clase(tmp_path / "x.lock"):
        assert tomados == [1]


@pytest.mark.parametrize("nombre, descripcion", [
    ("Pavimentación sector El Triángulo", "obras de pavimentación urbana"),
    ("Alumbrado público sector norte", "recambio de luminarias"),
    ("Reposición escuela básica", "construcción de la escuela"),
])
def test_el_panel_y_el_chat_dan_el_mismo_presupuesto_y_riesgo(tmp_path, monkeypatch, nombre, descripcion):
    """El panel contaba el rezago desde la publicación y el chat desde el último mes del INE: cifras distintas."""
    import datetime as dt
    codigo = "7777-7-LP26"
    ficha = {"codigo": codigo, "nombre": nombre, "descripcion": descripcion, "mandante": "I Municipalidad de Prueba",
             "tipo_mandante": "municipio", "tipo_licitacion": "LP", "monto_estimado_clp": 904_844_472, "moneda": "CLP",
             "moneda_codigo": "CLP", "monto_publicado": True, "documentos": [],
             "fechas": {"publicacion": dt.date.today().isoformat()}}
    (tmp_path / codigo).mkdir()
    (tmp_path / codigo / "licitacion.json").write_text(json.dumps(ficha), encoding="utf-8")
    monkeypatch.setenv("CCPGPT_FOTOS", str(tmp_path))
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path / "memoria.sqlite"))
    monkeypatch.syspath_prepend(str(RAIZ / "frontend" / "servidor"))
    s = Sesion(":memory:", ocr=(None, None))
    texto, error = ejecutar(s, "caso_abrir", {"codigo": codigo, "modo": "ofertante"})
    assert not error, texto
    chat = json.loads(ejecutar(s, "riesgo_hibrido_evaluar", {})[0])
    pedido = {"accion": "evaluar", "codigo": codigo, "monto": ficha["monto_estimado_clp"], "nombre": nombre,
              "organismo": ficha["mandante"], "publicacion": ficha["fechas"]["publicacion"]}
    r = subprocess.run([sys.executable, str(RAIZ / "frontend" / "servidor" / "puente_motor.py")], input=json.dumps(pedido),
                       capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONPATH": str(RAIZ), "PYTHONUTF8": "1"})
    panel = json.loads(r.stdout)
    for grupo in ("parametros_simulacion", "monte_carlo_oferta", "probabilidad_ganar", "recomendaciones_precio", "semaforo_integrado"):
        assert panel[grupo] == chat[grupo], grupo


def test_la_app_de_mac_se_sella_con_firma_local():
    """Sin ninguna firma, macOS en Apple Silicon puede rechazar la app por «dañada»."""
    mac = json.loads((RAIZ / "frontend" / "package.json").read_text(encoding="utf-8"))["build"]["mac"]
    assert mac["identity"] == "-"
    assert mac["hardenedRuntime"] is False  # con firma local, el modo estricto impide cargar Electron
