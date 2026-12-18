import json
import shutil
import sqlite3
from pathlib import Path

import pymupdf
import pytest

from agente.ingesta.indice import Indice
from agente.ingesta.pdf import paginas_pdf
from agente.ingesta.pii import TablaPII, borrar_pii, encontrar_pii

FOTO_C01 = Path(__file__).resolve().parent.parent / "evals" / "casos" / "C01" / "foto"


@pytest.fixture
def indice():
    ix = Indice(sqlite3.connect(":memory:"))
    ix.ingerir_foto("C01", FOTO_C01)
    return ix


def test_ingesta_c01(indice):
    docs = {d["doc_id"]: d["paginas"] for d in indice.documentos("C01")}
    assert docs == {"BA-01": 4, "ET-01": 8, "IT-01": 6, "LA-01": 2}
    assert "150 m3" in indice.pagina("C01", "ET-01", 6)
    assert "4.2.1 | Hormigón G25" in indice.pagina("C01", "IT-01", 4)


def test_busqueda(indice):
    r = indice.buscar("C01", "espesor de losa", None, 5)
    assert {(x["doc_id"], x["pagina"]) for x in r} >= {("LA-01", 2), ("ET-01", 5)}
    assert all(len(x["fragmento"]) <= 300 for x in r)
    assert [x["doc_id"] for x in indice.buscar("C01", "malla ACMA", "ET-01", 5)] == ["ET-01"]


@pytest.mark.parametrize("consulta", ['AND OR "', "NEAR(", "*", "", "hormigón) OR (x"])
def test_busqueda_no_falla_con_sintaxis_rara(indice, consulta):
    indice.buscar("C01", consulta, None, 5)


def test_partidas(indice):
    assert [p["codigo"] for p in indice.partidas("C01", "4.2", None)] == ["4.2.1", "4.2.2"]
    assert indice.partidas("C01", "4.2.1", None)[0]["cantidad"] == "120"
    assert len(indice.partidas("C01", None, "4")) == 4


def test_hash_distinto_rechaza_la_foto(tmp_path):
    foto = tmp_path / "foto"
    shutil.copytree(FOTO_C01, foto)
    (foto / "IT-01.csv").write_text("codigo,descripcion,unidad,cantidad,precio_unitario\n")
    with pytest.raises(ValueError, match="hash"):
        Indice(sqlite3.connect(":memory:")).ingerir_foto("C01", foto)


def test_borrar_pii_reemplaza_y_guarda_tabla():
    tabla = TablaPII()
    texto = ("Inspector Fiscal: Ana María Soto. RUT 12.345.678-9, correo a@b.cl, "
             "fono +56 9 1234 5678. Otra vez 12.345.678-9.")
    limpio = borrar_pii(texto, tabla)
    assert encontrar_pii(limpio) == []
    assert "Ana" not in limpio and "[PERSONA_1]" in limpio
    assert limpio.count("[RUT_1]") == 2                 # mismo dato, mismo marcador
    assert tabla.mapa["[RUT_1]"] == "12.345.678-9"


def test_rut_sembrado_en_pdf_no_llega_al_indice(tmp_path):
    foto = tmp_path / "foto"
    shutil.copytree(FOTO_C01, foto)
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Profesional Residente: Pedro Pablo Rojas, RUT 9.876.543-2")
    doc.new_page()                                       # página escaneada: sin texto
    doc.save(foto / "BA-01.pdf")
    lic = json.loads((foto / "licitacion.json").read_text())
    import hashlib
    for d in lic["documentos"]:
        d["sha256"] = hashlib.sha256((foto / d["archivo"]).read_bytes()).hexdigest()
    (foto / "licitacion.json").write_text(json.dumps(lic))

    ix = Indice(sqlite3.connect(":memory:"))
    resumen = ix.ingerir_foto("C01", foto)
    assert resumen["BA-01"]["requieren_ocr"] == 1
    texto = ix.pagina("C01", "BA-01", 1)
    assert "9.876.543-2" not in texto and "Pedro" not in texto
    mapa = ix.db.execute("SELECT COUNT(*) FROM pii_mapa").fetchone()[0]
    assert mapa == 2


def test_pagina_vacia_marca_ocr(tmp_path):
    doc = pymupdf.open()
    doc.new_page()
    doc.save(tmp_path / "x.pdf")
    assert paginas_pdf(tmp_path / "x.pdf")[0]["requiere_ocr"] is True
