"""Extracción de texto desde archivos .docx (solo stdlib: zipfile + ElementTree).

Respeta saltos de página explícitos cuando existen y agrupa en páginas lógicas de
tamaño acotado para que docs_leer_pagina y F4 (verificación de citas) funcionen igual
que en un PDF.
"""
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_CHARS_PAGINA = 3500


def _texto_parrafo(p: ET.Element) -> tuple[str, bool]:
    partes: list[str] = []
    salto = False
    for elem in p.iter():
        if elem.tag == f"{W_NS}t" and elem.text:
            partes.append(elem.text)
        elif elem.tag == f"{W_NS}tab":
            partes.append("\t")
        elif elem.tag == f"{W_NS}br":
            if elem.attrib.get(f"{W_NS}type") == "page":
                salto = True
            else:
                partes.append("\n")
        elif elem.tag == f"{W_NS}lastRenderedPageBreak":
            salto = True
    return "".join(partes).strip(), salto


def _texto_tabla(tbl: ET.Element) -> str:
    filas = []
    for tr in tbl.findall("w:tr", NS):
        celdas = []
        for tc in tr.findall("w:tc", NS):
            textos = [_texto_parrafo(p)[0] for p in tc.findall("w:p", NS)]
            celdas.append(" ".join(t for t in textos if t))
        if any(celdas):
            filas.append(" | ".join(celdas))
    return "\n".join(filas)


def paginas_docx(ruta: Path) -> list[dict]:
    """Devuelve [{pagina, texto, requiere_ocr, lectura}] con páginas contadas desde 1."""
    with zipfile.ZipFile(ruta) as zf:
        xml_bytes = zf.read("word/document.xml")
    raiz = ET.fromstring(xml_bytes)
    cuerpo = raiz.find("w:body", NS)
    if cuerpo is None:
        return [{"pagina": 1, "texto": "", "requiere_ocr": False, "lectura": "texto"}]

    paginas: list[str] = []
    actual: list[str] = []
    largo = 0

    def volcar():
        nonlocal actual, largo
        if actual:
            paginas.append("\n".join(actual))
            actual = []
            largo = 0

    for hijo in cuerpo:
        if hijo.tag == f"{W_NS}p":
            txt, salto = _texto_parrafo(hijo)
            if salto and actual:
                volcar()
            if txt:
                if actual and largo + len(txt) + 1 > MAX_CHARS_PAGINA:
                    volcar()
                actual.append(txt)
                largo += len(txt) + 1
        elif hijo.tag == f"{W_NS}tbl":
            txt = _texto_tabla(hijo)
            if txt:
                if actual and largo + len(txt) + 1 > MAX_CHARS_PAGINA:
                    volcar()
                actual.append(txt)
                largo += len(txt) + 1
    volcar()

    if not paginas:
        return [{"pagina": 1, "texto": "", "requiere_ocr": False, "lectura": "texto"}]
    return [{"pagina": i, "texto": t, "requiere_ocr": False, "lectura": "texto"}
            for i, t in enumerate(paginas, start=1)]
