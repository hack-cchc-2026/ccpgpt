"""Regresiones de los hallazgos altos de la auditoría 10×10 (ingesta, registro y apertura)."""
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pymupdf
import pytest

from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.ingesta.ocr import CacheOCR
from agente.ingesta.pdf import paginas_pdf
from conector import servidor
from conector.sesion import RAIZ, Sesion

C01 = RAIZ / "evals" / "casos" / "C01" / "foto"
FICHA_SIN_DESCARGA = RAIZ / "tests" / "datos" / "ficha_admisibilidad"


def _foto(carpeta: Path, docs: dict[str, tuple[str, bytes | str]], **extra) -> Path:
    """Escribe archivos y un licitacion.json con sus hashes. docs: doc_id → (tipo, contenido)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    manifiesto = []
    for doc_id, (tipo, nombre, contenido) in docs.items():
        ruta = carpeta / nombre
        ruta.write_bytes(contenido.encode() if isinstance(contenido, str) else contenido)
        manifiesto.append({"doc_id": doc_id, "archivo": nombre, "tipo": tipo,
                           "sha256": hashlib.sha256(ruta.read_bytes()).hexdigest()})
    (carpeta / "licitacion.json").write_text(json.dumps({"codigo": "T", "documentos": manifiesto,
                                                          **extra}))
    return carpeta


def _indice():
    return Indice(sqlite3.connect(":memory:"), ocr=(None, None), cache_ocr=None)


def _pdf(texto: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), texto)
    datos = doc.tobytes()
    doc.close()
    return datos


# --- A01-01: ficha sin metadatos de descarga ----------------------------------------------
def test_caso_abrir_tolera_ficha_sin_fecha_descarga(tmp_path, monkeypatch):
    shutil.copytree(FICHA_SIN_DESCARGA, tmp_path / "9999-7-LP26")
    monkeypatch.setenv("CCPGPT_FOTOS", str(tmp_path))
    s = Sesion(tmp_path / "db.sqlite", ocr=(None, None), dir_descargas=tmp_path / "desc")
    texto, error = servidor.ejecutar(s, "caso_abrir", {"codigo": "9999-7-LP26"})
    assert not error, texto
    texto, error = servidor.ejecutar(s, "licitacion_ver", {"seccion": "todo"})
    assert not error, texto


# --- A05-08 / A07-05: códigos de partida duplicados ----------------------------------------
def test_itemizado_con_codigos_duplicados_no_tumba_la_ingesta(tmp_path):
    csv = ("codigo,descripcion,unidad,cantidad,precio_unitario\n"
           "1.1,Excavacion,m3,100,15000\n1.1,Excavacion dup,m3,50,15000\n")
    idx = _indice()
    idx.ingerir_foto("T", _foto(tmp_path, {"IT-01": ("itemizado", "IT-01.csv", csv)}))
    assert len(idx.partidas("T", None, None)) == 2


# --- A07-12 / A01-03: documentos quitados del manifiesto -----------------------------------
def test_documento_quitado_del_manifiesto_sale_del_indice(tmp_path):
    idx = _indice()
    docs = {"ET-01": ("eett", "ET-01.pdf", _pdf("hormigon especial uno")),
            "LA-01": ("lamina", "LA-01.pdf", _pdf("lamina fantasma dos"))}
    idx.ingerir_foto("T", _foto(tmp_path, docs))
    del docs["LA-01"]
    idx.ingerir_foto("T", _foto(tmp_path, docs))
    assert [d["doc_id"] for d in idx.documentos("T")] == ["ET-01"]
    assert idx.buscar("T", "fantasma", None, 5) == []


# --- A07-13: PII en ingesta incremental -------------------------------------------------------
def test_pii_incremental_no_reusa_marcadores(tmp_path):
    idx = _indice()
    docs = {"BA-01": ("bases", "BA-01.pdf", _pdf("Contacto RUT 12.345.678-9 de la obra"))}
    idx.ingerir_foto("T", _foto(tmp_path, docs))
    docs["ET-01"] = ("eett", "ET-01.pdf", _pdf("Inspector RUT 9.876.543-2 en terreno"))
    idx.ingerir_foto("T", _foto(tmp_path, docs))
    mapa = dict(idx.db.execute("SELECT marcador, original FROM pii_mapa WHERE caso_id='T'"))
    assert sorted(mapa.values()) == ["12.345.678-9", "9.876.543-2"]
    assert "[RUT_1]" in idx.pagina("T", "BA-01", 1) and "[RUT_2]" in idx.pagina("T", "ET-01", 1)


# --- A07-15: itemizado en PDF y capítulos sin fila título -----------------------------------
def test_itemizado_en_pdf_se_indexa_por_paginas(tmp_path):
    idx = _indice()
    idx.ingerir_foto("T", _foto(tmp_path, {"IT-01": ("itemizado", "IT-01.pdf", _pdf("1.1 Excavacion m3"))}))
    assert "Excavacion" in idx.pagina("T", "IT-01", 1)


def test_itemizado_ver_lista_capitulos_sin_filas_titulo(tmp_path):
    csv = ("codigo,descripcion,unidad,cantidad,precio_unitario\n"
           "1.1,Excavacion,m3,100,150000\n2.1,Hormigon,m3,10,2000000\n")
    db = sqlite3.connect(":memory:")
    idx = Indice(db, ocr=(None, None), cache_ocr=None)
    idx.ingerir_foto("T", _foto(tmp_path, {"IT-01": ("itemizado", "IT-01.csv", csv)}))
    h = Herramientas("T", "ofertante", idx, Registro(db))
    res = json.loads(h("itemizado_ver", {"codigo": None, "capitulo": None}))
    assert [c["codigo"] for c in res["capitulos"]] == ["1", "2"]
    assert res["capitulos"][0]["subtotal"] == "15000000"


# --- A07-10: archivos y OCR que fallan ---------------------------------------------------------
def test_ocr_que_falla_en_una_pagina_degrada_a_sin_texto(tmp_path):
    doc = pymupdf.open()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    doc.new_page().insert_image(pymupdf.Rect(10, 10, 60, 60), pixmap=pix)
    f = tmp_path / "s.pdf"
    doc.save(f)
    doc.close()

    def roto(pag):
        raise RuntimeError("failed loading language spa")

    paginas = paginas_pdf(f, ocr=("tesseract", roto), cache=CacheOCR(tmp_path / "c"))
    assert paginas[0]["lectura"] == "sin_texto" and paginas[0]["requiere_ocr"] is True


def test_cache_ocr_corrupto_se_ignora(tmp_path):
    cache = CacheOCR(tmp_path)
    (tmp_path / "abc.vision.json").write_text("{no es json")
    assert cache.leer("abc", "vision") == {}


def test_un_pdf_corrupto_no_tumba_el_resto_del_caso(tmp_path):
    idx = _indice()
    res = idx.ingerir_foto("T", _foto(tmp_path, {
        "ET-01": ("eett", "ET-01.pdf", _pdf("hormigon especial uno")),
        "BA-01": ("bases", "BA-01.pdf", b"%PDF-1.4 truncado"),
    }))
    assert "error" in res["BA-01"]
    assert [d["doc_id"] for d in idx.documentos("T")] == ["ET-01"]


# --- A01-03 / A06-05: reabrir conserva descartes y cierres --------------------------------
def test_reabrir_tras_cambio_de_foto_conserva_candidatos_cerrados(tmp_path, monkeypatch):
    shutil.copytree(C01, tmp_path / "C01")
    monkeypatch.setenv("CCPGPT_FOTOS", str(tmp_path))
    s = Sesion(tmp_path / "db.sqlite", ocr=(None, None), dir_descargas=tmp_path / "desc")
    s.abrir("C01")
    abiertos = [c for c, in s.db.execute("SELECT candidato_id FROM candidatos WHERE caso_id='C01'")]
    s.registro.cerrar_candidato("C01", abiertos[0], "descartado", "unidad equivalente")
    lic = json.loads((tmp_path / "C01" / "licitacion.json").read_text())
    lic["fecha_descarga"] = "2027-01-01"
    (tmp_path / "C01" / "licitacion.json").write_text(json.dumps(lic))
    s.abrir("C01")
    c = s.registro.candidato("C01", abiertos[0])
    assert c["estado"] == "descartado"
    motivo = s.db.execute("SELECT motivo FROM candidatos WHERE candidato_id=?", (abiertos[0],)).fetchone()
    assert motivo == ("unidad equivalente",)


# --- A06-06: hallazgo_id sin colisiones y atómico ---------------------------------------------
def _h(**kw):
    return {"modulo": "F2", "tipo": "t", "severidad": "media", "doc_id": "ET-01", "pagina": 1,
            "pagina_indicada": 1, "cita_textual": "c", "explicacion": "e", "calculo_ids": [],
            "candidato_id": None, **kw}


def test_hallazgo_id_con_huecos_no_colisiona():
    r = Registro(sqlite3.connect(":memory:"))
    assert r.nuevo_hallazgo("T", _h()) == "H-001"
    assert r.nuevo_hallazgo("T", _h()) == "H-002"
    r.db.execute("DELETE FROM hallazgos WHERE hallazgo_id='H-001'")
    assert r.nuevo_hallazgo("T", _h()) == "H-003"


def test_registrar_hallazgo_es_atomico():
    r = Registro(sqlite3.connect(":memory:"))
    r.guardar_candidatos("T", [{"id": "K1", "modulo": "F2", "tipo": "t"}])
    with pytest.raises(TypeError):             # el intento no se puede guardar a mitad de camino
        r.registrar_hallazgo("T", _h(candidato_id="K1"), entrada={"x": object()})
    assert r.hallazgos("T") == []
    assert r.candidato("T", "K1")["estado"] == "abierto"


# --- A07-01 / A07-02 / A06-07(c): PII que corrompía códigos o se escapaba -------------------
def test_pii_no_corrompe_codigos_mp_ni_bip_y_borra_rut_real():
    from agente.ingesta.pii import TablaPII, borrar_pii
    from conector.sesion import _sin_pii
    t = TablaPII()
    assert borrar_pii("ID 1388974-1-LP26 y 1234567-9-O126", t) == "ID 1388974-1-LP26 y 1234567-9-O126"
    assert borrar_pii("Códigos BIP: 30123456-0 y 40077951-0", t) == "Códigos BIP: 30123456-0 y 40077951-0"
    assert _sin_pii({"proyecto": {"codigo_bip": "40077951-0"}}) == {"proyecto": {"codigo_bip": "40077951-0"}}
    assert "[RUT_" in borrar_pii("RUT 12.345.678-5", TablaPII())
    assert "[RUT_" in borrar_pii("rut 12345678-5 del inspector", TablaPII())
    assert borrar_pii("Inspector Fiscal: JUAN PÉREZ GONZÁLEZ", TablaPII()) == "Inspector Fiscal: [PERSONA_1]"


# --- A03-01 / A07-06 / A07-04 / A07-05: planillas ----------------------------------------------
def _xlsx(tmp_path, filas, formatos=None):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for f in filas:
        ws.append(f)
    for celda, fmt in (formatos or {}).items():
        ws[celda].number_format = fmt
    ruta = tmp_path / "IT.xlsx"
    wb.save(ruta)
    return ruta


def test_subtotales_numerados_no_son_partidas(tmp_path):
    from agente.ingesta.planillas import leer_itemizado
    ruta = _xlsx(tmp_path, [["Item", "Descripción", "Unidad", "Cantidad", "Precio Unitario"],
                            ["1.1", "Hormigón", "m3", 100, 200000],
                            ["1.9", "SUBTOTAL CAPÍTULO 1", "gl", 1, 20000000],
                            ["2", "GASTOS GENERALES", "gl", 1, 3000000],
                            ["3", "TOTAL PRESUPUESTO NETO", "gl", 1, 23000000]])
    assert [p["codigo"] for p in leer_itemizado(ruta)] == ["1.1"]
    csv = tmp_path / "IT.csv"
    csv.write_text("codigo,descripcion,unidad,cantidad,precio_unitario\n1.1,Excavacion,m3,10,1000\n"
                   "1.3,Subtotal Obra Gruesa,gl,1,10000\n6.2,Total Neto,gl,1,10000\n")
    assert [p["codigo"] for p in leer_itemizado(csv)] == ["1.1"]


@pytest.mark.parametrize("encabezado", ["N°", "Nº"])
def test_encabezado_numero_se_lee_como_codigo(tmp_path, encabezado):
    from agente.ingesta.planillas import leer_itemizado
    ruta = _xlsx(tmp_path, [[encabezado, "Glosa", "U.", "Cubicación", "Valor Unitario ($)", "Valor Total ($)"],
                            ["1.1", "Hormigón G25", "m3", 100, 150000, 15000000]])
    assert [p["codigo"] for p in leer_itemizado(ruta)] == ["1.1"]


def test_codigo_1_10_guardado_como_numero_conserva_sus_decimales(tmp_path):
    from agente.ingesta.planillas import leer_itemizado
    ruta = _xlsx(tmp_path, [["Item", "Descripcion", "Unidad", "Cantidad", "Precio Unitario"],
                            [1.1, "Partida 1.1", "m2", 10, 1000], [1.10, "Partida 1.10", "m2", 20, 2000]],
                 formatos={"A2": "0.0", "A3": "0.00"})
    assert [p["codigo"] for p in leer_itemizado(ruta)] == ["1.1", "1.10"]


# --- A05-09: cruce itemizado–EETT ------------------------------------------------------------------
class _IndiceCruce:
    def __init__(self, docs, pags, parts):
        self.d, self.p, self.pa = docs, pags, parts

    def documentos(self, c):
        return self.d

    def n_paginas(self, c, d):
        return len(self.p.get(d, []))

    def pagina(self, c, d, n):
        return self.p[d][n - 1]

    def partidas(self, c, a, b):
        return self.pa


def test_cruce_eett_unidades_en_mayusculas_y_sin_eett():
    from agente.reglas.consistencia import candidatos_itemizado_eett
    may = _IndiceCruce([{"doc_id": "IT-01", "tipo": "itemizado"}, {"doc_id": "ET-01", "tipo": "eett"}],
                       {"ET-01": ["1.4 Trazado\nSuperficie 500 M2."]},
                       [{"doc_id": "IT-01", "codigo": "1.4", "unidad": "M2", "cantidad": "200", "es_titulo": 0}])
    assert [c["regla"] for c in candidatos_itemizado_eett(may, "T")] == ["cantidad_o_unidad"]
    sin = _IndiceCruce([{"doc_id": "IT-01", "tipo": "itemizado"}], {},
                       [{"doc_id": "IT-01", "codigo": "1.1", "unidad": "m3", "cantidad": "100", "es_titulo": 0}])
    assert candidatos_itemizado_eett(sin, "T") == []
