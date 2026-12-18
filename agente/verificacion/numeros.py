"""Números huérfanos (§8): toda cifra del texto debe estar en la cita o en un cálculo."""
import re
from decimal import Decimal, InvalidOperation

TOKEN = re.compile(r"(?<![A-Za-zÁÉÍÓÚáéíóúñÑ\d-])\d[\d.,]*")  # no "m3", "G25" ni "ET-01"
MILES = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
COMA_DECIMAL = re.compile(r"\d+,\d+")
CODIGO = re.compile(r"\d+(?:\.\d+){2,}")       # 4.2.1: código de partida, no un número
# Enteros chicos ("2 o 3 oraciones", "en 2 documentos") no se exigen: no son cifras del caso.
MAXIMO_LIBRE = 10


def valores(texto: str) -> set[str]:
    """Forma canónica de cada número del texto, en formato chileno o con punto decimal."""
    salida = set()
    for tok in TOKEN.findall(texto):
        tok = tok.rstrip(".,")
        if MILES.fullmatch(tok):
            v = tok.replace(".", "").replace(",", ".")
        elif COMA_DECIMAL.fullmatch(tok):
            v = tok.replace(",", ".")
        elif CODIGO.fullmatch(tok):
            salida.add(f"codigo:{tok}")
            continue
        else:
            v = tok.replace(",", "")
        try:
            salida.add(format(Decimal(v).normalize(), "f"))
        except InvalidOperation:
            salida.add(f"texto:{tok}")
    return salida


def huerfanos(texto: str, fuentes: list[str]) -> list[str]:
    """Números de texto que no aparecen en ninguna fuente permitida."""
    permitidos = set().union(*(valores(f) for f in fuentes)) if fuentes else set()
    sueltos = []
    for v in sorted(valores(texto) - permitidos):
        try:
            if Decimal(v) <= MAXIMO_LIBRE and Decimal(v) == Decimal(v).to_integral_value():
                continue
        except InvalidOperation:
            pass
        sueltos.append(v.split(":", 1)[-1])
    return sueltos
