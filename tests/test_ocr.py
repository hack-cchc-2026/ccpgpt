"""OCR de páginas escaneadas en F0, con un motor falso (rápido y sin depender de macOS)."""
import hashlib
import json
import os
import sqlite3
import sys

import pymupdf
import pytest

from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.ingesta.ocr import CacheOCR, motor
from agente.ingesta.pdf import paginas_pdf

ESCANEADO = ("Garantía de seriedad de la oferta por $1.500.000. "
             "Contacto: Pedro Pablo Rojas, RUT 9.876.543-2")


def _png():
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    pix.clear_with(200)
    return pix.tobytes("png")


def _pdf(ruta):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Bases administrativas con capa de texto normal.")
    doc.new_page().insert_image(pymupdf.Rect(0, 0, 400, 200), stream=_png())  # escaneada
    doc.save(ruta)
    return ruta


class MotorFalso:
    def __init__(self):
        self.llamadas = 0

    def __call__(self, pagina):
        self.llamadas += 1
        return ESCANEADO


def test_pagina_escaneada_se_lee_con_ocr_y_la_normal_no(tmp_path):
    falso = MotorFalso()
    pags = paginas_pdf(_pdf(tmp_path / "x.pdf"), ("falso", falso))
    assert [p["lectura"] for p in pags] == ["texto", "ocr"]
    assert pags[1]["texto"] == ESCANEADO and not pags[1]["requiere_ocr"]
    assert falso.llamadas == 1


def test_sin_motor_queda_marcada_para_ocr(tmp_path):
    pags = paginas_pdf(_pdf(tmp_path / "x.pdf"), (None, None))
    assert pags[1]["lectura"] == "sin_texto" and pags[1]["requiere_ocr"]


def test_cache_evita_repetir_el_ocr(tmp_path):
    ruta, cache, falso = _pdf(tmp_path / "x.pdf"), CacheOCR(tmp_path / "cache"), MotorFalso()
    paginas_pdf(ruta, ("falso", falso), cache)
    otra = paginas_pdf(ruta, ("falso", falso), cache)
    assert falso.llamadas == 1 and otra[1]["texto"] == ESCANEADO


def test_ocr_se_apaga_con_variable():
    assert os.environ["CCPGPT_OCR"] == "0" and motor() == (None, None)


def _foto(tmp_path):
    foto = tmp_path / "foto"
    foto.mkdir()
    _pdf(foto / "BA-01.pdf")
    sha = hashlib.sha256((foto / "BA-01.pdf").read_bytes()).hexdigest()
    (foto / "licitacion.json").write_text(json.dumps({"codigo": "X", "documentos": [
        {"doc_id": "BA-01", "tipo": "bases_administrativas", "archivo": "BA-01.pdf",
         "sha256": sha}]}))
    return foto


def test_f0_borra_datos_personales_del_texto_ocr_y_el_agente_ve_el_aviso(tmp_path):
    db = sqlite3.connect(":memory:")
    ix = Indice(db, ocr=("falso", MotorFalso()), cache_ocr=tmp_path / "cache")
    resumen = ix.ingerir_foto("X", _foto(tmp_path))
    assert resumen["BA-01"] == {"paginas": 2, "leidas_con_ocr": 1, "requieren_ocr": 0}
    texto = ix.pagina("X", "BA-01", 2)
    assert "1.500.000" in texto and "9.876.543-2" not in texto and "Pedro" not in texto
    assert ix.buscar("X", "garantía de seriedad", None, 5)[0]["pagina"] == 2

    h = Herramientas("X", "mandante", ix, Registro(db))
    p1, p2 = json.loads(h("docs_leer_pagina", {"doc_id": "BA-01", "paginas": [1, 2]}))
    assert "lectura" not in p1 and p2["lectura"] == "ocr" and "cifras" in p2["aviso"]


def test_base_antigua_sin_columna_lectura_se_migra():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE paginas (caso_id TEXT, doc_id TEXT, pagina INTEGER, texto TEXT, "
               "sha256 TEXT, requiere_ocr INTEGER, PRIMARY KEY (caso_id, doc_id, pagina))")
    db.execute("INSERT INTO paginas VALUES ('X','BA-01',1,'t','h',0)")
    assert Indice(db, ocr=(None, None)).lectura("X", "BA-01", 1) == "texto"


@pytest.mark.skipif(sys.platform != "darwin" or not os.environ.get("CCPGPT_TEST_OCR_REAL"),
                    reason="OCR real: solo macOS y con CCPGPT_TEST_OCR_REAL=1 (tarda ~20 s)")
def test_vision_real_lee_una_pagina_escaneada(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Garantia de seriedad 1.500.000", fontsize=20)
    img = doc[0].get_pixmap(dpi=150).tobytes("png")
    escaneado = pymupdf.open()
    escaneado.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=img)
    escaneado.save(tmp_path / "e.pdf")
    pags = paginas_pdf(tmp_path / "e.pdf", motor("vision"))
    assert pags[0]["lectura"] == "ocr" and "1.500.000" in pags[0]["texto"]
