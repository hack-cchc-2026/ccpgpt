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
# Salvo que lleven unidad de dinero o porcentaje ("10%", "8 UF", "$5"): esas sí son cifras.
MAXIMO_LIBRE = 10
UNIDAD_CIFRA = re.compile(r"\s?(?:%|uf\b|utm\b|clp\b|usd\b|pesos\b)", re.I)
# Códigos de licitación MP (1388974-34-LQ26) y BIP (30123456-0): identificadores, no cifras.
CODIGO_MP = re.compile(r"\b\d+-\d+-[A-Z][A-Z0-9]?\d{2}\b")
CODIGO_BIP = re.compile(r"\b\d{7,8}-[\dkK]\b")
# Fechas: ISO (2026-12-18, con hora opcional) y chilenas (18/12/2026, 18-12-2026).
FECHA_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ][\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?\b")
FECHA_CL = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")


def _fechas(texto: str) -> tuple[str, set[str]]:
    """Saca las fechas y códigos del texto; devuelve el resto y las fechas en forma canónica."""
    fechas: set[str] = set()

    def iso(m):
        fechas.add(f"fecha:{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}")
        return " "

    def cl(m):
        fechas.add(f"fecha:{int(m[3]):04d}-{int(m[2]):02d}-{int(m[1]):02d}")
        return " "
    texto = CODIGO_MP.sub(" ", texto)
    texto = CODIGO_BIP.sub(" ", texto)
    texto = FECHA_ISO.sub(iso, texto)
    texto = FECHA_CL.sub(cl, texto)
    return texto, fechas


def _lecturas(texto: str, con_unidad: list[bool] | None = None) -> list[tuple[str, ...]]:
    """Por cada número del texto, sus lecturas canónicas posibles (la principal primero).
    Si se pasa ``con_unidad``, anota por número si lleva unidad de dinero o porcentaje."""
    salida = []
    for m in TOKEN.finditer(texto):
        signo, tok = m.group(1), m.group(2)
        tok = tok.rstrip(".,")
        if con_unidad is not None:
            antes = texto[max(0, m.start() - 2):m.start()]
            con_unidad.append(bool(UNIDAD_CIFRA.match(texto, m.start() + len(tok))) or "$" in antes)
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


def _valores_texto(texto: str) -> set[str]:
    """Números y fechas canónicas de un texto de fuente."""
    resto, fechas = _fechas(texto)
    return valores(resto) | fechas


def _valores_fuente(fuente: str) -> set[str]:
    """Números de una fuente. Si es JSON (un cálculo), los números se leen como números: el
    1.411 de json.dumps es un decimal, no 1.411 miles."""
    try:
        datos = json.loads(fuente)
    except (ValueError, TypeError):
        return _valores_texto(fuente)
    salida: set[str] = set()

    def recorrer(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            if math.isfinite(x):
                salida.add(format(Decimal(str(x)).normalize(), "f"))
        elif isinstance(x, str):
            salida.update(_valores_texto(x))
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
    # Redondeo a un decimal de una cifra del cálculo ("8,1%" por 8.06): se acepta ese redondeo
    # exacto, no una banda libre.
    redondeos = set()
    for v in permitidos:
        try:
            d = Decimal(v)
        except InvalidOperation:
            continue
        if d != d.to_integral_value():
            redondeos.add(format(d.quantize(Decimal("0.1"), rounding="ROUND_HALF_UP").normalize(), "f"))
    resto, fechas = _fechas(texto)
    sueltos = [f.split(":", 1)[1] for f in sorted(fechas - permitidos)]
    unidades: list[bool] = []
    lecturas_texto = _lecturas(resto, unidades)
    pendientes: dict[str, bool] = {}
    for lecturas, con_unidad in zip(lecturas_texto, unidades):
        if any(v in permitidos or v in redondeos for v in lecturas):
            continue
        pendientes[lecturas[0]] = pendientes.get(lecturas[0], False) or con_unidad
    for v in sorted(pendientes):
        try:
            if (not pendientes[v] and 0 <= Decimal(v) <= MAXIMO_LIBRE
                    and Decimal(v) == Decimal(v).to_integral_value()):
                continue
        except InvalidOperation:
            pass
        sueltos.append(v.split(":", 1)[-1])
    return sueltos
