"""Números huérfanos (§8): toda cifra del texto debe estar en la cita o en un cálculo."""
import json
import math
import re
from decimal import Decimal, InvalidOperation

# Un número con signo opcional. El signo es un guion (o "−") que no sigue a una letra o dígito
# ("ET-01", "2021-01" no son negativos) y va pegado a la cifra o a "$" ("-$13.413.149"); un
# guion de viñeta con espacio ("- 3 partidas") no es signo. La cifra no puede seguir a una
# letra ("m3", "G25"), a un guion de código, ni a "." o "," (así "-450.000.000" no deja
# fragmentos sueltos como "000.000").
TOKEN = re.compile(r"(?:(?<![\w$.,\-−])([-−])(?:\$\s?)?|(?<![\w.,\-−]))(\d[\d.,]*)")
# Miles chilenos: nunca con cero inicial ("0.705" es un decimal, no 705).
MILES = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?")
# "1.411" sin coma ni más grupos: puede ser 1.411 (decimal) o 1411 (miles). Se aceptan ambas.
MILES_AMBIGUO = re.compile(r"[1-9]\d{0,2}\.\d{3}")
COMA_DECIMAL = re.compile(r"\d+,\d+")
CODIGO = re.compile(r"\d+(?:\.\d+){2,}")       # 4.2.1: código de partida, no un número
# Enteros chicos ("2 o 3 oraciones", "en 2 documentos") no se exigen: no son cifras del caso.
MAXIMO_LIBRE = 10


def _lecturas(texto: str) -> list[tuple[str, ...]]:
    """Por cada número del texto, sus lecturas canónicas posibles (la principal primero)."""
    salida = []
    for signo, tok in TOKEN.findall(texto):
        tok = tok.rstrip(".,")
        if CODIGO.fullmatch(tok) and not MILES.fullmatch(tok):
            salida.append((f"codigo:{tok}",))
            continue
        if MILES.fullmatch(tok):
            candidatos = [tok.replace(".", "").replace(",", ".")]
            if MILES_AMBIGUO.fullmatch(tok):
                candidatos.append(tok)
        elif COMA_DECIMAL.fullmatch(tok):
            candidatos = [tok.replace(",", ".")]
        elif CODIGO.fullmatch(tok):
            salida.append((f"codigo:{tok}",))
            continue
        else:
            candidatos = [tok.replace(",", "")]
        lecturas = []
        for v in candidatos:
            try:
                numero = Decimal(v).normalize()
                lecturas.append(format(-numero if signo else numero, "f"))
            except InvalidOperation:
                lecturas.append(f"texto:{tok}")
        salida.append(tuple(dict.fromkeys(lecturas)))
    return salida


def valores(texto: str) -> set[str]:
    """Forma canónica de cada número del texto, en formato chileno o con punto decimal."""
    return {lecturas[0] for lecturas in _lecturas(texto)}


def _valores_fuente(fuente: str) -> set[str]:
    """Números de una fuente. Si es JSON (un cálculo), los números se leen como números: el
    1.411 de json.dumps es un decimal, no 1.411 miles."""
    try:
        datos = json.loads(fuente)
    except (ValueError, TypeError):
        return valores(fuente)
    salida: set[str] = set()

    def recorrer(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            if math.isfinite(x):
                salida.add(format(Decimal(str(x)).normalize(), "f"))
        elif isinstance(x, str):
            salida.update(valores(x))
        elif isinstance(x, dict):
            for v in x.values():
                recorrer(v)
        elif isinstance(x, list):
            for v in x:
                recorrer(v)

    recorrer(datos)
    return salida


def huerfanos(texto: str, fuentes: list[str]) -> list[str]:
    """Números de texto que no aparecen en ninguna fuente permitida."""
    permitidos = set().union(*(_valores_fuente(f) for f in fuentes)) if fuentes else set()
    # Un negativo del cálculo respalda su magnitud ("pérdida de $13.413.149"); al revés no:
    # un signo inventado sobre una cifra positiva queda huérfano.
    permitidos |= {v[1:] for v in permitidos if v.startswith("-")}
    sueltos = []
    pendientes = {lecturas[0] for lecturas in _lecturas(texto)
                  if not any(v in permitidos for v in lecturas)}
    for v in sorted(pendientes):
        try:
            if 0 <= Decimal(v) <= MAXIMO_LIBRE and Decimal(v) == Decimal(v).to_integral_value():
                continue
        except InvalidOperation:
            pass
        sueltos.append(v.split(":", 1)[-1])
    return sueltos
