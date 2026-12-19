"""Dónde están las fotos de licitación en disco, sin depender del conector.

Misma regla que ``conector.sesion``: CCPGPT_FOTOS (si existe), luego fotos/ del repo y los
casos de ejemplo de evals/. La usan las CLI de agente/reglas, que no deben subir de capa.
"""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent


def carpetas_fotos() -> list[Path]:
    extra = [Path(p) for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    return extra + [RAIZ / "fotos", RAIZ / "evals" / "casos"]


def ubicar_fotos() -> dict[str, Path]:
    """código → carpeta con licitacion.json. La primera carpeta que tiene el código gana."""
    salida: dict[str, Path] = {}
    for base in carpetas_fotos():
        if not base.is_dir():
            continue
        for lic in sorted(base.glob("*/licitacion.json")) + sorted(base.glob("*/foto/licitacion.json")):
            codigo = lic.parent.name if lic.parent.name != "foto" else lic.parent.parent.name
            salida.setdefault(codigo, lic.parent)
    return salida


def indice_de_caso(codigo: str):
    """Índice en memoria con la foto del caso ya ingerida (sin OCR). SystemExit si no existe."""
    import sqlite3

    from agente.ingesta.indice import Indice

    fotos = ubicar_fotos()
    if codigo not in fotos:
        raise SystemExit(f"Caso {codigo} no encontrado. Disponibles: {', '.join(sorted(fotos))}")
    indice = Indice(sqlite3.connect(":memory:"), ocr=(None, None))
    indice.ingerir_foto(codigo, fotos[codigo])
    return indice
