"""Normalización común a las fuentes: fechas, montos, nombres y tipo de mandante."""
import re
import unicodedata

SIN_DATO = {"", "no hay información", "sin información", "no aplica", "-"}
CODIGO = re.compile(r"^\d{1,7}-\d{1,5}-[A-Z][A-Z0-9]\d{2}$")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def texto(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpio = re.sub(r"\s+", " ", valor).strip()
    return None if limpio.lower() in SIN_DATO else limpio


def fecha_iso(valor: str | None) -> str | None:
    """'31-12-2026 9:00:00' o '2026-12-31T09:00:00Z' -> '2026-12-31T09:00'.

    OCDS marca las horas con Z, pero coinciden con la hora local de la ficha: se tratan
    como hora de Chile, sin zona.
    """
    valor = texto(valor)
    if not valor:
        return None
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", valor)
    if m:
        d, mes, a, h, mi = m.groups()
        return f"{a}-{mes}-{d}" + (f"T{int(h):02d}:{mi}" if h else "")
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?", valor)
    if m:
        a, mes, d, h, mi = m.groups()
        return f"{a}-{mes}-{d}" + (f"T{h}:{mi}" if h else "")
    return None


def entero(valor: str | None) -> int | None:
    valor = texto(valor)
    if not valor:
        return None
    digitos = re.sub(r"[^\d]", "", valor.split(",")[0])
    return int(digitos) if digitos else None


def porcentaje(valor: str | None) -> float | None:
    valor = texto(valor)
    if not valor:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", valor)
    return float(m.group().replace(",", ".")) if m else None


def nombre_organismo(valor: str | None) -> str | None:
    """OCDS repite el nombre: 'X | X' -> 'X'."""
    valor = texto(valor)
    return valor.split(" | ")[0].strip() if valor else None


def _plano(valor: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", valor).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sin_tildes).upper()


def tipo_mandante(razon_social: str | None) -> str:
    """Mismos valores que Ficha.tipo_mandante: MOP, SERVIU, municipio u otro."""
    r = _plano(razon_social or "")
    if "OBRAS PUBLICAS" in r:
        return "MOP"
    if "VIVIENDA Y URBANIZACION" in r or "SERVIU" in r:
        return "SERVIU"
    if "MUNICIPALIDAD" in r:
        return "municipio"
    return "otro"


def tipo_licitacion(codigo: str) -> str | None:
    """Sufijo del código sin el año: 6-36-LP26 -> LP; 5048-94-O126 -> O1."""
    m = re.search(r"-([A-Z][A-Z0-9])\d{2}$", codigo)
    return m.group(1) if m else None


def comparable(valor) -> str:
    return _plano(str(valor)).strip(" .") if valor is not None else ""
