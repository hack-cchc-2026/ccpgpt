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
    _pagina_escaneada(doc)                               # página escaneada: imagen sin texto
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


def _pagina_escaneada(doc):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    pix.clear_with(200)
    doc.new_page().insert_image(pymupdf.Rect(50, 50, 300, 300), pixmap=pix)


def test_pagina_escaneada_marca_ocr(tmp_path):
    doc = pymupdf.open()
    _pagina_escaneada(doc)
    doc.save(tmp_path / "x.pdf")
    assert paginas_pdf(tmp_path / "x.pdf", ocr=(None, None))[0]["requiere_ocr"] is True


def test_pagina_en_blanco_no_pide_ocr_y_deja_usar_cache(tmp_path):
    """A07-09: una página sin texto ni imágenes no va al OCR ni invalida el caché."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Texto ok de la bases")
    doc.new_page()
    f = tmp_path / "BA-01.pdf"
    doc.save(f)
    import hashlib
    (tmp_path / "licitacion.json").write_text(json.dumps({"codigo": "B", "documentos": [
        {"doc_id": "BA-01", "archivo": "BA-01.pdf", "tipo": "bases_administrativas",
         "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}]}))
    llamadas = []
    ind = Indice(sqlite3.connect(":memory:"), ocr=("mock", lambda pg: llamadas.append(1) or ""),
                 cache_ocr=tmp_path / "c")
    primera = ind.ingerir_foto("B", tmp_path)
    assert primera["BA-01"]["requieren_ocr"] == 0 and not llamadas
    assert ind.lectura("B", "BA-01", 2) == "en_blanco"
    assert ind.ingerir_foto("B", tmp_path)["BA-01"].get("cache") is True


def test_bip_no_se_confunde_con_rut():
    tabla = TablaPII()
    texto = "Proyecto Código BIP 40077951-0, BIP: 30123456-K. Inspector Fiscal: Ana Soto, RUT 12.345.678-9."
    assert encontrar_pii(texto) == [("RUT", "12.345.678-9")]
    limpio = borrar_pii(texto, tabla)
    assert "40077951-0" in limpio and "30123456-K" in limpio
    assert "12.345.678-9" not in limpio and "[RUT_1]" in limpio


def test_itemizado_csv_chileno_bom_y_punto_y_coma(tmp_path):
    from decimal import Decimal
    from agente.ingesta.planillas import leer_itemizado
    ruta = tmp_path / "it.csv"
    ruta.write_text(
        "\ufeffCODIGO;DESCRIPCION;UNIDAD;CANTIDAD;PRECIO_UNITARIO\n"
        "1;MOVIMIENTO;;;\n"
        "1.1;Relleno;m3;85,50;$ 18.000\n"
        "1.2;Hormigon;m3;1.234,5;310.000\n",
        encoding="utf-8",
    )
    partidas = leer_itemizado(ruta)
    assert len(partidas) == 3
    assert partidas[1]["cantidad"] == Decimal("85.50")
    assert partidas[1]["precio_unitario"] == Decimal("18000")
    assert partidas[2]["cantidad"] == Decimal("1234.5")
    assert partidas[2]["precio_unitario"] == Decimal("310000")


def test_ingesta_salta_documentos_sin_cambio_por_hash():
    ix = Indice(sqlite3.connect(":memory:"))
    r1 = ix.ingerir_foto("C01", FOTO_C01)
    assert "cache" not in r1["ET-01"]
    r2 = ix.ingerir_foto("C01", FOTO_C01)
    assert all(r2[doc].get("cache") is True for doc in ("BA-01", "ET-01", "IT-01", "LA-01"))


def test_busqueda_conserva_exponente_m3(tmp_path):
    ix = Indice(sqlite3.connect(":memory:"))
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "Volumen de hormigón: 150 m³ en losa.")
    doc.save(tmp_path / "m.pdf")
    sha = __import__("hashlib").sha256((tmp_path / "m.pdf").read_bytes()).hexdigest()
    (tmp_path / "licitacion.json").write_text(json.dumps({
        "codigo": "T-1", "fuente": "test", "fecha_descarga": "2026-12-18",
        "documentos": [{"doc_id": "ET-01", "archivo": "m.pdf", "tipo": "eett", "sha256": sha}],
    }))
    ix.ingerir_foto("T1", tmp_path)
    r = ix.buscar("T1", "150 m³", "ET-01", 5)
    assert len(r) == 1 and "«m³»" in r[0]["fragmento"]
    assert r[0]["coincidencia"] == "todas"
    parcial = ix.buscar("T1", "150 inexistente", "ET-01", 5)
    assert len(parcial) == 1 and parcial[0]["coincidencia"] == "parcial"


def test_ingesta_docx_nativo_con_tabla_y_salto(tmp_path):
    import hashlib
    import zipfile
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        '<w:p><w:r><w:t>ANEXO 1: Bases</w:t></w:r></w:p>'
        '<w:tbl><w:tr>'
        '<w:tc><w:p><w:r><w:t>Plazo</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:p><w:r><w:t>240 días</w:t></w:r></w:p></w:tc>'
        '</w:tr></w:tbl>'
        '<w:p><w:r><w:br w:type="page"/><w:t>Segunda página</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    ruta = tmp_path / "anexos.docx"
    with zipfile.ZipFile(ruta, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
    (tmp_path / "licitacion.json").write_text(json.dumps({
        "codigo": "D-1", "fuente": "test", "fecha_descarga": "2026-12-18",
        "documentos": [{"doc_id": "AN-01", "archivo": "anexos.docx", "tipo": "anexos",
                        "sha256": sha}],
    }))
    ix = Indice(sqlite3.connect(":memory:"))
    r = ix.ingerir_foto("D1", tmp_path)
    assert r["AN-01"] == {"paginas": 2, "leidas_con_ocr": 0, "requieren_ocr": 0}
    assert "Plazo | 240 días" in ix.pagina("D1", "AN-01", 1)
    assert "Segunda página" in ix.pagina("D1", "AN-01", 2)


def test_itemizado_tsv(tmp_path):
    from decimal import Decimal
    from agente.ingesta.planillas import leer_itemizado
    ruta = tmp_path / "it.tsv"
    ruta.write_text(
        "codigo\tdescripcion\tunidad\tcantidad\tprecio_unitario\n"
        "1.1\tMoldajes\tm2\t380\t18.500\n",
        encoding="utf-8",
    )
    partidas = leer_itemizado(ruta)
    assert len(partidas) == 1
    assert partidas[0]["cantidad"] == Decimal("380")
    assert partidas[0]["precio_unitario"] == Decimal("18500")


def test_itemizado_xlsx_encabezados_sucios_y_flujo_f0_f2_itemizado_ver(tmp_path):
    import hashlib
    import openpyxl
    from agente.herramientas.ejecutor import Herramientas
    from agente.herramientas.registro import Registro
    from agente.reglas.consistencia import candidatos_itemizado_eett

    wb = openpyxl.Workbook()
    # Hoja 1: carátula sin tabla (el lector debe saltar a la hoja 2)
    ws0 = wb.active
    ws0.title = "Carátula"
    ws0.append(["MINISTERIO DE OBRAS PÚBLICAS"])
    ws0.append(["PRESUPUESTO OFICIAL - VER HOJA ITEMIZADO"])

    ws = wb.create_sheet("Itemizado")
    ws.append(["", "LOGO MOP", "", "", "", ""])
    ws.append(["PROYECTO:", "Mejoramiento Puente S-10", "", "", "", ""])
    ws.append(["Nota: precios en CLP sin IVA", "", "", "", "", ""])
    ws.append([])
    ws.append(["ÍTEM", "DESCRIPCIÓN PARTIDA", "UNID.", "CANT.", "PRECIO UNITARIO", "TOTAL"])
    ws.append([1, "OBRAS PREVIAS", None, None, None, None])
    ws.append(["1.1", "Instalación de faenas", "gl", 1, 12000000, 12000000])
    ws.append([4, "ESTRUCTURA", None, None, None, None])
    ws.append(["4.2.1", "Hormigón G25 losa", "m3", 120, "$ 310.000", 37200000])
    ws.append(["", "SUBTOTAL COSTO DIRECTO", "", "", "", 49200000])
    ws.append(["", "IVA 19%", "", "", "", 9348000])
    ws.append(["", "TOTAL GENERAL", "", "", "", 58548000])

    xlsx_ruta = tmp_path / "IT-01.xlsx"
    wb.save(xlsx_ruta)

    # EETT con cantidad distinta (150 m3 vs 120 m3) para probar F2
    et_ruta = tmp_path / "ET-01.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text(
        (50, 72),
        "1.1 Instalación de faenas. 1 gl.\n"
        "4.2.1 Hormigón G25 losa. Volumen total 150 m3.\n",
    )
    doc.save(et_ruta)

    (tmp_path / "licitacion.json").write_text(json.dumps({
        "codigo": "9999-2-LP26", "fuente": "test", "fecha_descarga": "2026-12-19",
        "documentos": [
            {"doc_id": "IT-01", "archivo": "IT-01.xlsx", "tipo": "itemizado",
             "sha256": hashlib.sha256(xlsx_ruta.read_bytes()).hexdigest()},
            {"doc_id": "ET-01", "archivo": "ET-01.pdf", "tipo": "eett",
             "sha256": hashlib.sha256(et_ruta.read_bytes()).hexdigest()},
        ],
    }))

    db = sqlite3.connect(":memory:")
    ix, reg = Indice(db), Registro(db)
    ix.ingerir_foto("X1", tmp_path)

    # itemizado_ver calcula subtotales ignorando filas de resumen
    h = Herramientas("X1", "mandante", ix, reg)
    resumen = json.loads(h("itemizado_ver", {"codigo": None, "capitulo": None}))
    assert resumen["total_general"] == "49200000"
    assert [c["codigo"] for c in resumen["capitulos"]] == ["1", "4"]

    # F2 genera candidato contra EETT
    cands = candidatos_itemizado_eett(ix, "X1")
    assert any(c["codigo"] == "4.2.1" and c["regla"] == "cantidad_o_unidad" for c in cands)


def test_itemizado_xls_antiguo_avisa_claro(tmp_path):
    from agente.ingesta.planillas import leer_itemizado
    xls = tmp_path / "viejo.xls"
    xls.write_bytes(b"old-xls")
    with pytest.raises(ValueError, match=r"\.xls.*\.xlsx"):
        leer_itemizado(xls)
