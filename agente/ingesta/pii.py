"""Detección de datos personales (§8). El borrado en F0 llega en la iteración 1."""
import json
import re

# RUT chileno con o sin puntos: 12.345.678-9, 12345678-K, 9.876.543-2
RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# Solo con prefijo +56 para no confundir montos con teléfonos
TELEFONO = re.compile(r"\+56[\s-]?9?[\s-]?\d{4}[\s-]?\d{4}\b")

PATRONES = {"RUT": RUT, "EMAIL": EMAIL, "TELEFONO": TELEFONO}


def encontrar_pii(texto: str) -> list[tuple[str, str]]:
    """Devuelve (tipo, coincidencia) para cada dato personal encontrado."""
    return [(tipo, m.group()) for tipo, pat in PATRONES.items() for m in pat.finditer(texto)]


def encontrar_pii_en(obj) -> list[tuple[str, str]]:
    """Busca datos personales en cualquier estructura serializable a JSON."""
    texto = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return encontrar_pii(texto)


class ErrorPII(Exception):
    """Un request o una grabación contiene datos personales. Nunca se envía ni se guarda."""

    def __init__(self, hallazgos: list[tuple[str, str]]):
        tipos = sorted({t for t, _ in hallazgos})
        # El mensaje no repite el dato encontrado, para no llevarlo a los logs.
        super().__init__(f"Datos personales detectados ({', '.join(tipos)}); request bloqueado.")
        self.tipos = tipos
