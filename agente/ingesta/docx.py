"""Extracción de texto desde archivos .docx (solo stdlib: zipfile + ElementTree).

Respeta saltos de página explícitos cuando existen y agrupa en páginas lógicas de
tamaño acotado para que docs_leer_pagina y F4 (verificación de citas) funcionen igual
que en un PDF.
"""
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_CHARS_PAGINA = 3500


def _segmentos_parrafo(p: ET.Element) -> list[str]:
    """Texto del párrafo partido en cada salto de página: [antes, después, ...]."""
    segmentos: list[list[str]] = [[]]
    for elem in p.iter():
        if elem.tag == f"{W_NS}t" and elem.text:
            segmentos[-1].append(elem.text)
        elif elem.tag == f"{W_NS}tab":
            segmentos[-1].append("\t")
        elif elem.tag == f"{W_NS}br":
            if elem.attrib.get(f"{W_NS}type") == "page":
                segmentos.append([])
            else:
                segmentos[-1].append("\n")
        elif elem.tag == f"{W_NS}lastRenderedPageBreak":
            segmentos.append([])
    return ["".join(s).strip() for s in segmentos]


def _texto_parrafo(p: ET.Element) -> tuple[str, bool]:
    segs = _segmentos_parrafo(p)
    return " ".join(s for s in segs if s), len(segs) > 1


def _texto_bloques(contenedor: ET.Element) -> list[str]:
    """Texto de párrafos, tablas (también anidadas) y controles de contenido de un contenedor."""
    textos = []
    for hijo in contenedor:
        if hijo.tag == f"{W_NS}p":
            textos.append(_texto_parrafo(hijo)[0])
        elif hijo.tag == f"{W_NS}tbl":
            textos.append(_texto_tabla(hijo))
        elif hijo.tag in (f"{W_NS}sdt", f"{W_NS}sdtContent", f"{W_NS}customXml"):
            textos.extend(_texto_bloques(hijo))
    return [t for t in textos if t]


def _texto_tabla(tbl: ET.Element) -> str:
    filas = []
    for tr in tbl.findall("w:tr", NS):
        celdas = []
        for tc in tr.findall("w:tc", NS):
            celdas.append(" ".join(_texto_bloques(tc)))
        if any(celdas):
            filas.append(" | ".join(celdas))
    return "\n".join(filas)


def _bloques_cuerpo(contenedor: ET.Element):
    """Recorre el cuerpo: ('p', segmentos) o ('tbl', texto); entra en los controles w:sdt."""
    for hijo in contenedor:
        if hijo.tag == f"{W_NS}p":
            yield "p", _segmentos_parrafo(hijo)
        elif hijo.tag == f"{W_NS}tbl":
            yield "tbl", _texto_tabla(hijo)
        elif hijo.tag in (f"{W_NS}sdt", f"{W_NS}sdtContent", f"{W_NS}customXml"):
            yield from _bloques_cuerpo(hijo)


def _encabezados_y_pies(zf: zipfile.ZipFile) -> list[str]:
    """Texto único de word/header*.xml y word/footer*.xml (membretes, códigos, folios)."""
    vistos: list[str] = []
    for nombre in sorted(zf.namelist()):
        if not re.fullmatch(r"word/(?:header|footer)\d*\.xml", nombre):
            continue
        try:
            raiz = ET.fromstring(zf.read(nombre))
        except ET.ParseError:
            continue
        for t in _texto_bloques(raiz):
            if t not in vistos:
                vistos.append(t)
    return vistos


def paginas_docx(ruta: Path) -> list[dict]:
    """Devuelve [{pagina, texto, requiere_ocr, lectura}] con páginas contadas desde 1."""
    with zipfile.ZipFile(ruta) as zf:
        xml_bytes = zf.read("word/document.xml")
        margenes = _encabezados_y_pies(zf)
    raiz = ET.fromstring(xml_bytes)
    cuerpo = raiz.find("w:body", NS)
    if cuerpo is None:
        cuerpo = ET.Element(f"{W_NS}body")

    paginas: list[str] = []
    actual: list[str] = list(margenes)     # encabezados y pies van al inicio de la página 1
    largo = sum(len(t) + 1 for t in actual)

    def volcar():
        nonlocal actual, largo
        if actual:
            paginas.append("\n".join(actual))
            actual = []
            largo = 0

    def agregar(txt: str):
        nonlocal largo
        if txt:
            if actual and largo + len(txt) + 1 > MAX_CHARS_PAGINA:
                volcar()
            actual.append(txt)
            largo += len(txt) + 1

    for tipo, contenido in _bloques_cuerpo(cuerpo):
        if tipo == "p":
            for k, seg in enumerate(contenido):
                if k > 0 and actual:
                    volcar()
                agregar(seg)
        else:
            agregar(contenido)
    volcar()

    if not paginas:
        return [{"pagina": 1, "texto": "", "requiere_ocr": False, "lectura": "texto"}]
    return [{"pagina": i, "texto": t, "requiere_ocr": False, "lectura": "texto"}
            for i, t in enumerate(paginas, start=1)]
