"""PDF a texto por página con PyMuPDF. Una página sin texto queda marcada para OCR."""
from pathlib import Path

import pymupdf


def paginas_pdf(ruta: Path) -> list[dict]:
    """Devuelve [{pagina, texto, requiere_ocr}] con páginas contadas desde 1."""
    salida = []
    with pymupdf.open(ruta) as doc:
        for i, pag in enumerate(doc, start=1):
            texto = pag.get_text("text")
            salida.append({"pagina": i, "texto": texto, "requiere_ocr": not texto.strip()})
    return salida
