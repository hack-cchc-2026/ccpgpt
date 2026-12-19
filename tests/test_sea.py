"""SEIA con páginas reales guardadas (Puente Chacao, expediente 5157; nombre de la persona encargada reemplazado)."""
import json
import re
from pathlib import Path

import pytest

from conector.sesion import ErrorConector, Sesion
from sea import almacen, red
from sea.expediente import clasificar, leer_documentos, leer_ficha
from sea.vinculos import buscar_expedientes, vincular

FX = Path(__file__).parent / "fixtures" / "seia"
FICHA, DOCS = FX / "5157_ficha.html", FX / "5157_documentos.html"
BLOQUEO = "<html><h1>Web Page Blocked!</h1>Please contact the administrator</html>"


def test_hitos_y_documentos_reales():
    d = leer_documentos(DOCS.read_text(encoding="latin-1"))
    assert [(h["etapa"], h["fecha"], h["resolucion"]) for h in d["hitos"]] == [
        ("Presentación", "2002-02-25", None), ("Admisión", "2002-02-28", "420/2002"),
        ("Suspensión", "2002-06-07", "881/2002"), ("Adenda", "2002-08-22", None), ("Resuelto", "2002-12-06", "1633/2002")]
    assert "Favorable" in d["hitos"][-1]["detalle"]
    rca = [x for x in d["documentos"] if x["tipo"] == "rca"]
    assert len(d["documentos"]) == 13 and len(rca) == 1 and rca[0]["url"].endswith("EIA_5157_DOC_7671412.pdf")


def test_ficha_sin_datos_de_personas():
    f = leer_ficha(FICHA.read_text(encoding="latin-1"))
    assert (f["id_expediente"], f["estado"], f["forma"]) == ("5157", "Aprobado", "Estudio de Impacto Ambiental")
    assert f["nombre"].startswith("Puente Sobre el Canal del Chacao") and f["inversion"].startswith("308")
    assert "Nombre Apellido" in FICHA.read_text(encoding="latin-1") and "Nombre Apellido" not in json.dumps(f)


def test_pagina_guardada_por_el_navegador_en_utf8(tmp_path):
    t = DOCS.read_text(encoding="latin-1").replace("<tr>", "<TR>").replace("='", '="').replace("' ", '" ').replace("'>", '">')
    (tmp_path / "d.html").write_text("<!-- saved from url=(0070)https://seia.sea.gob.cl/ -->" + t, encoding="utf-8")
    e = almacen.importar("https://seia.sea.gob.cl/expediente/expediente.php?id_expediente=5157", [tmp_path / "d.html"], tmp_path)
    assert len(e["hitos"]) == 5 and e["hitos"][0]["etapa"] == "Presentación"


def test_importar_en_dos_pasos_no_pierde_nada(tmp_path):
    almacen.importar("5157", [FICHA], tmp_path)
    e = almacen.importar("5157", [DOCS], tmp_path)
    assert e["estado"] == "Aprobado" and len(e["hitos"]) == 5 and almacen.leer("5157", tmp_path) == e


@pytest.mark.parametrize("ide,contenido,dice", [
    ("5157", BLOQUEO, "bloqueo"), ("5157", "<html>otra cosa</html>", "no parece"),
    ("999", None, "5157"), ("../../etc", None, "no es un expediente")])
def test_importar_rechaza_lo_que_no_corresponde(tmp_path, ide, contenido, dice):
    for real in (FICHA, DOCS):
        a = tmp_path / "x.html"
        a.write_bytes(contenido.encode() if contenido else real.read_bytes())
        with pytest.raises(red.ErrorSeia, match=dice):
            almacen.importar(ide, [a], tmp_path / "s")
    assert not (tmp_path / "s").exists()


@pytest.mark.parametrize("nombre,tipo", [
    ("Resolución de Calificación Ambiental (RCA)", "rca"), ("Oficio envío RCA", "oficio"), ("Adenda Complementaria", "adenda"),
    ("Informe consolidado de solicitud de aclaraciones (ICSARA)", "icsara"), ("Resolución de suspensión de plazos", "suspension"),
    ("Declaración de Impacto Ambiental", "estudio"), ("Plano", "otro")])
def test_clasificar(nombre, tipo):
    assert clasificar(nombre) == tipo


def test_en_linea_apagado_por_defecto(tmp_path, monkeypatch):
    monkeypatch.delenv("SEIA_EN_LINEA", raising=False)
    with pytest.raises(red.Bloqueado, match="modo asistido"):
        almacen.descargar("5157", tmp_path)


def test_ante_un_bloqueo_se_detiene_y_no_insiste(tmp_path, monkeypatch):
    monkeypatch.setenv("SEIA_EN_LINEA", "1")
    monkeypatch.setattr(red, "PAUSA_S", 0)
    llamadas = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return BLOQUEO.encode()

    monkeypatch.setattr(red._abridor, "open", lambda req, timeout: llamadas.append(req) or Resp())
    for _ in range(3):
        with pytest.raises(red.Bloqueado):
            almacen.descargar("5157", tmp_path)
    assert len(llamadas) == 1 and "Mozilla" not in llamadas[0].get_header("User-agent")


def test_en_linea_con_respuestas_simuladas(tmp_path):
    paginas = {"ficha": FICHA, "xhr": DOCS}
    pedir = lambda ruta, datos, d: next(p for k, p in paginas.items() if k in ruta).read_text(encoding="latin-1")
    assert len(almacen.descargar("5157", tmp_path, pedir)["documentos"]) == 13
    fila = {"EXPEDIENTE_ID": "5157", "EXPEDIENTE_NOMBRE": "Puente", "ESTADO_PROYECTO": "Aprobado", "ENCARGADO": "Alguien"}
    r = almacen.buscar_en_linea("puente", tmp_path, lambda *a: json.dumps({"status": True, "data": [fila]}))
    assert r[0]["id_expediente"] == "5157" and "Alguien" not in json.dumps(r)


def test_union_con_el_bip(tmp_path):
    almacen.importar("5157", [FICHA, DOCS], tmp_path)
    q = dict(codigo_bip="30125021", nombres=["PUENTE CHACAO"], dir_=tmp_path)
    conf = lambda calza, **k: [x["confianza"] for x in buscar_expedientes(calce=lambda n, t: calza, **{**q, **k})["expedientes"]]
    assert conf(1.0, desde=2001, hasta=2003) == ["probable"]
    assert conf(1.0, desde=2015, hasta=2020) == ["posible"]          # mismo nombre, otra época
    assert conf(0.7, desde=2001, hasta=2003) == ["posible"] and conf(0.2) == []
    nada = buscar_expedientes(calce=lambda n, t: 0, **q)
    assert nada["estado"] == "sin_consultar" and "no significa que no existan" in nada["aviso"]
    vincular("30125021-0", "5157", tmp_path)
    assert conf(0.0) == ["confirmada"]


def test_chat_lee_el_expediente_y_explica_si_falta(tmp_path, monkeypatch):
    monkeypatch.setenv("RASTREADOR_DATOS", str(tmp_path))
    s = Sesion(":memory:", ocr=(None, None))
    with pytest.raises(ErrorConector, match="sea abrir 5157"):
        s.expediente_seia("5157")
    almacen.importar("5157", [FICHA, DOCS])
    e = s.expediente_seia("5157")
    assert e["estado"] == "Aprobado" and re.search(r"DOC_7671412\.pdf", json.dumps(e))
    with pytest.raises(ErrorConector):
        s.expediente_seia("hola")


def test_linea_de_tiempo_con_las_tres_fuentes(tmp_path):
    pytest.importorskip("polars")
    from bip.licitaciones import linea_de_tiempo
    e = {**almacen.importar("5157", [FICHA, DOCS], tmp_path), "confianza": "confirmada"}
    p = {"codigo_bip": "30125021", "historial": [{"anio": 2003, "postula_a": "EJECUCION", "rate": "RS"}]}
    lic = {"codigo": "1-1-LR03", "nombre": "Puente", "estado": "Adjudicada", "fecha_publicacion": "2003-05-01", "confianza": "probable"}
    t = linea_de_tiempo(p, [lic], [e])
    assert [h["fuente"] for h in t] == ["SEIA"] * 5 + ["BIP", "Mercado Público"]
    assert len(linea_de_tiempo(p, [lic], [{**e, "confianza": "posible"}])) == 2


# --- Regresiones de la auditoría 10×10 (A09-02, A09-04) ------------------------------------------
@pytest.mark.parametrize("ruta", ["@127.0.0.1/secret", ".evil.com/phish", "//evil.com/x", "/x\r\nY: 1"])
def test_pedir_rechaza_rutas_que_cambian_el_host(ruta, tmp_path, monkeypatch):
    from sea import red
    monkeypatch.setenv("SEIA_EN_LINEA", "1")
    monkeypatch.setattr(red, "en_linea", lambda: True)
    monkeypatch.setattr(red._abridor, "open", lambda *a, **k: (_ for _ in ()).throw(AssertionError("salió a la red")))
    with pytest.raises(red.ErrorSeia):
        red.pedir(ruta, None, tmp_path)


def test_bloqueo_corrupto_no_rompe(tmp_path, monkeypatch):
    from sea import red
    (tmp_path / "bloqueo.json").write_text("{corrupto")
    monkeypatch.setattr(red, "en_linea", lambda: True)
    monkeypatch.setattr(red.time, "sleep", lambda s: None)

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b"ok"

        headers = {}

    monkeypatch.setattr(red._abridor, "open", lambda *a, **k: R())
    try:
        red.pedir("/x", None, tmp_path)
    except red.ErrorSeia:
        pass                                  # cualquier ErrorSeia vale; JSONDecodeError no


def test_expediente_corrupto_no_tumba_listados(tmp_path):
    from sea import almacen, vinculos
    from sea.red import ErrorSeia
    (tmp_path / "8888.json").write_text("{corrupto")
    (tmp_path / "vinculos.json").write_text("{corrupto")
    assert almacen.guardados(tmp_path) == []
    assert vinculos._leer(tmp_path) == {}
    with pytest.raises(ErrorSeia):
        almacen.leer("8888", tmp_path)


# --- Regresiones de hallazgos medios (auditoría 10×10) -------------------------------------
def test_ficha_y_documentos_en_un_solo_html(tmp_path):
    """A09-06: un HTML con ficha y documentos guarda los dos."""
    from pathlib import Path as _P

    from sea import almacen as _alm
    fx = _P(__file__).parent / "fixtures" / "seia"
    combinado = tmp_path / "combinado.html"
    combinado.write_bytes((fx / "5157_ficha.html").read_bytes() + (fx / "5157_documentos.html").read_bytes())
    r = _alm.importar("5157", [combinado], dir_=tmp_path / "d")
    assert r["nombre"] and r["hitos"]


def test_parser_seia_tablas_anidadas_fechas_cortas_y_entidades():
    """A09-09."""
    from sea.expediente import leer_documentos, leer_ficha
    d = leer_documentos('<table id="documentos_publicados"><tr><td>Ingreso</td><td><table><tr><td>sub</td></tr>'
                        '</table></td><td>01/02/2024</td><td>Res 1</td></tr><tr><td>Calificacion</td>'
                        '<td>Aprobado</td><td>02/03/2024</td><td>RCA 2</td></tr></table>')
    assert [h["fecha"] for h in d["hitos"]] == ["2024-02-01", "2024-03-02"]
    d = leer_documentos('<table id="documentos_publicados"><tr><td>Ingreso</td><td>DIA</td><td>23/5/2002</td>'
                        '<td>Res 1</td></tr></table>')
    assert d["hitos"][0]["fecha"] == "2002-05-23"
    assert leer_ficha("<h2>Forma de Presentaci&oacute;n: Declaraci&oacute;n de Impacto Ambiental</h2>")["forma"] \
        == "Declaración de Impacto Ambiental"


@pytest.mark.parametrize("codigo", ["1000087", "900062", "20090165-0", "20.090.165-0"])
def test_vincular_acepta_bip_de_6_a_8_digitos_y_busca_con_dv(tmp_path, codigo):
    """A09-07."""
    from pathlib import Path as _P

    from sea import almacen as _alm
    from sea import vinculos
    fx = _P(__file__).parent / "fixtures" / "seia"
    _alm.importar("5157", [fx / "5157_ficha.html", fx / "5157_documentos.html"], dir_=tmp_path)
    vinculos.vincular(codigo, "5157", dir_=tmp_path)
    r = vinculos.buscar_expedientes(codigo, lambda n, t: 0.0, dir_=tmp_path)
    assert [e["id_expediente"] for e in r["expedientes"]] == ["5157"]
    assert r["expedientes"][0]["confianza"] == "confirmada"
