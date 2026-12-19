"""PDF a texto por página con PyMuPDF. Las páginas escaneadas pasan por OCR local si hay motor.

Cada página dice cómo se leyó: lectura="texto" (capa de texto del PDF), "ocr" (reconocida
de la imagen), "en_blanco" (sin texto ni imágenes) o "sin_texto" (escaneada y sin motor de
OCR: requiere_ocr=True).
"""
import hashlib
from pathlib import Path

import pymupdf

from agente.ingesta.ocr import CacheOCR, motor, necesita_ocr


def paginas_pdf(ruta: Path, ocr=None, cache: CacheOCR | None = None) -> list[dict]:
    """Devuelve [{pagina, texto, requiere_ocr, lectura}] con páginas contadas desde 1.

    ocr: (nombre, función página→texto) de agente.ingesta.ocr.motor(); None la busca sola.
    """
    nombre, reconocer = ocr if ocr is not None else motor()
    cache = cache or CacheOCR(None)
    sha = hashlib.sha256(Path(ruta).read_bytes()).hexdigest()
    previos = cache.leer(sha, nombre) if nombre else {}
    nuevos, salida = {}, []
    with pymupdf.open(ruta) as doc:
        if doc.needs_pass:
            raise ValueError(f"{Path(ruta).name} está protegido con contraseña")
        if len(doc) == 0:
            raise ValueError(f"{Path(ruta).name} no tiene páginas legibles (¿archivo truncado?)")
        for i, pag in enumerate(doc, start=1):
            texto = pag.get_text("text")
            lectura = "texto"
            if not texto.strip() and not pag.get_images():
                lectura = "en_blanco"            # página sin texto ni imágenes: nada que leer
            elif necesita_ocr(pag, texto) or not texto.strip():
                if reconocer:
                    if i not in previos:
                        try:
                            nuevos[i] = reconocer(pag)
                        except Exception:        # el motor falló en esta página: queda sin_texto
                            nuevos[i] = ""
                    reconocido = previos.get(i, nuevos.get(i, ""))
                    texto, lectura = (reconocido, "ocr") if reconocido.strip() else (texto, "sin_texto")
                else:
                    lectura = "sin_texto"
            salida.append({"pagina": i, "texto": texto, "lectura": lectura,
                           "requiere_ocr": lectura == "sin_texto"})
    nuevos = {i: t for i, t in nuevos.items() if t.strip()}   # un fallo se reintenta otro día
    if nuevos:
        cache.guardar(sha, nombre, {**previos, **nuevos})
    return salida
