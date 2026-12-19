"""Detección de datos personales (§8). El borrado en F0 llega en la iteración 1."""
import json
import re

# RUT chileno con o sin puntos: 12.345.678-9, 12345678-K, 9.876.543-2
RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# Solo con prefijo +56 para no confundir montos con teléfonos
TELEFONO = re.compile(r"\+56[\s-]?9?[\s-]?\d{4}[\s-]?\d{4}\b")

PATRONES = {"RUT": RUT, "EMAIL": EMAIL, "TELEFONO": TELEFONO}


# Prefijos que identifican un código BIP (proyecto de inversión pública, no RUT),
# tanto en texto plano ("BIP 40077951-0") como en JSON ('"codigo_bip": "40077951-0"').
PREFIJO_BIP = re.compile(
    r"(?:c[oó]d(?:igo)?[._\s]*)?(?:\b|_)bip(?:\s*(?:n[°º.]?|c[oó]d(?:igo)?\.?))?[\"' ]*[:#-]?[\"' ]*$",
    re.IGNORECASE,
)


def _es_bip(texto: str, inicio: int) -> bool:
    ventana = texto[max(0, inicio - 24):inicio]
    return bool(PREFIJO_BIP.search(ventana))


def encontrar_pii(texto: str) -> list[tuple[str, str]]:
    """Devuelve (tipo, coincidencia) para cada dato personal encontrado."""
    hallazgos = []
    for tipo, pat in PATRONES.items():
        for m in pat.finditer(texto):
            if tipo == "RUT" and _es_bip(texto, m.start()):
                continue
            hallazgos.append((tipo, m.group()))
    return hallazgos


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


# --- Borrado (F0) ---------------------------------------------------------------

# Nombres de personas en los campos típicos de bases y planos.
CAMPOS_PERSONA = re.compile(
    r"(?P<campo>(?:Profesional Residente|Inspector(?:a)? Fiscal|Jefe de Obra|Firma|"
    r"Responsable|Contacto|Proyectista|Revisor)\s*:\s*)"
    r"(?P<nombre>[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,3})")


class TablaPII:
    """Correspondencia marcador → dato original. Vive solo en local; nunca entra al contexto."""

    def __init__(self):
        self.mapa: dict[str, str] = {}
        self._inverso: dict[str, str] = {}
        self._contador: dict[str, int] = {}

    def marcador(self, tipo: str, valor: str) -> str:
        if valor in self._inverso:
            return self._inverso[valor]
        self._contador[tipo] = self._contador.get(tipo, 0) + 1
        m = f"[{tipo}_{self._contador[tipo]}]"
        self.mapa[m], self._inverso[valor] = valor, m
        return m


def borrar_pii(texto: str, tabla: TablaPII) -> str:
    texto = CAMPOS_PERSONA.sub(
        lambda m: m.group("campo") + tabla.marcador("PERSONA", m.group("nombre")), texto)
    for tipo, pat in PATRONES.items():
        if tipo == "RUT":
            texto = pat.sub(
                lambda m: m.group() if _es_bip(texto, m.start()) else tabla.marcador(tipo, m.group()),
                texto,
            )
        else:
            texto = pat.sub(lambda m: tabla.marcador(tipo, m.group()), texto)
    return texto
