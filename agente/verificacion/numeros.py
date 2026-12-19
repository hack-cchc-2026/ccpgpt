"""Números huérfanos (§8): toda cifra del texto debe estar en la cita o en un cálculo."""
import re
from decimal import Decimal, InvalidOperation

# Un número con signo opcional. El signo es un guion (o "−") que no sigue a una letra o dígito
# ("ET-01", "2021-01" no son negativos) y va pegado a la cifra o a "$" ("-$13.413.149"); un
# guion de viñeta con espacio ("- 3 partidas") no es signo. La cifra no puede seguir a una
# letra ("m3", "G25"), a un guion de código, ni a "." o "," (así "-450.000.000" no deja
# fragmentos sueltos como "000.000").
TOKEN = re.compile(r"(?:(?<![\w$.,\-−])([-−])(?:\$\s?)?|(?<![\w.,\-−]))(\d[\d.,]*)")
MILES = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
COMA_DECIMAL = re.compile(r"\d+,\d+")
CODIGO = re.compile(r"\d+(?:\.\d+){2,}")       # 4.2.1: código de partida, no un número
# Enteros chicos ("2 o 3 oraciones", "en 2 documentos") no se exigen: no son cifras del caso.
MAXIMO_LIBRE = 10


def valores(texto: str) -> set[str]:
    """Forma canónica de cada número del texto, en formato chileno o con punto decimal."""
    salida = set()
    for signo, tok in TOKEN.findall(texto):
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
            numero = Decimal(v).normalize()
            salida.add(format(-numero if signo else numero, "f"))
        except InvalidOperation:
            salida.add(f"texto:{tok}")
    return salida


def huerfanos(texto: str, fuentes: list[str]) -> list[str]:
    """Números de texto que no aparecen en ninguna fuente permitida."""
    permitidos = set().union(*(valores(f) for f in fuentes)) if fuentes else set()
    # Un negativo del cálculo respalda su magnitud ("pérdida de $13.413.149"); al revés no:
    # un signo inventado sobre una cifra positiva queda huérfano.
    permitidos |= {v[1:] for v in permitidos if v.startswith("-")}
    sueltos = []
    for v in sorted(valores(texto) - permitidos):
        try:
            if 0 <= Decimal(v) <= MAXIMO_LIBRE and Decimal(v) == Decimal(v).to_integral_value():
                continue
        except InvalidOperation:
            pass
        sueltos.append(v.split(":", 1)[-1])
    return sueltos
