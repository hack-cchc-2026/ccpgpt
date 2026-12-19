"""Detección de datos personales (§8). El borrado en F0 llega en la iteración 1."""
import json
import re

# RUT chileno con o sin puntos y espacios opcionales alrededor del guión:
# 12.345.678-9, 12345678-K, 9.876.543-2, 12.345.678 - 9.
# Lookahead negativo evita cortar códigos de Mercado Público (1388974-1-LP26).
RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}\s*-\s*[\dkK]\b(?!-[A-Za-z0-9])")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# Solo con prefijo +56 para no confundir montos con teléfonos (móviles y fijos chilenos de 8-9 dígitos).
TELEFONO = re.compile(
    r"\+56[\s-]?(?:"
    r"\(\d\)[\s-]?\d(?:[\s-]?\d){7}"
    r"|\(\d{2}\)[\s-]?\d(?:[\s-]?\d){6}"
    r"|\d(?:[\s-]?\d){7,8}"
    r")\b"
)

PATRONES = {"RUT": RUT, "EMAIL": EMAIL, "TELEFONO": TELEFONO}


# Prefijos que identifican un código BIP (proyecto de inversión pública, no RUT),
# tanto en texto plano ("BIP 40077951-0", "Códigos BIP: 30123456-0 y 40077951-0")
# como en JSON ('"codigo_bip": "40077951-0"').
PREFIJO_BIP = re.compile(
    r"(?:c[oó]d(?:igos?)?[._\s]*)?(?:\b|_)bip(?:\s*(?:n[°º.]?|c[oó]d(?:igos?)?\.?))?[\"' ]*[:#-]?[\"' ]*"
    r"(?:\d{7,8}\s*-\s*[\dkK]\s*(?:[,;/]|\by\b|\be\b|\bo\b)\s*)*$",
    re.IGNORECASE,
)
_PREFIJO_RUT = re.compile(r"\b(?:rut|run)\s*[:.#-]?\s*$", re.IGNORECASE)
_PREFIJO_PESO = re.compile(r"\$\s*$")
# Códigos BIP estándar de 8 dígitos sin puntos en rango 30M-49M (rango no asignado a RUTs en Chile)
# con dígito de etapa -0 (ej. 30123456-0, 40077951-0).
_BIP_RANGO_SIN_PUNTOS = re.compile(r"^[34]\d{7}-0$")


def _es_bip(texto: str, inicio: int, coincidencia: str = "") -> bool:
    ventana = texto[max(0, inicio - 120):inicio]
    if _PREFIJO_RUT.search(ventana[-24:]):
        return False
    if PREFIJO_BIP.search(ventana):
        return True
    if coincidencia:
        limpio = re.sub(r"\s+", "", coincidencia)
        if _BIP_RANGO_SIN_PUNTOS.fullmatch(limpio):
            return True
    return False


def _ignorar_rut(texto: str, inicio: int, coincidencia: str) -> bool:
    if _PREFIJO_PESO.search(texto[max(0, inicio - 4):inicio]):
        return True
    return _es_bip(texto, inicio, coincidencia)


def encontrar_pii(texto: str) -> list[tuple[str, str]]:
    """Devuelve (tipo, coincidencia) para cada dato personal encontrado."""
    hallazgos = []
    for tipo, pat in PATRONES.items():
        for m in pat.finditer(texto):
            if tipo == "RUT" and _ignorar_rut(texto, m.start(), m.group()):
                continue
            hallazgos.append((tipo, m.group()))
    return hallazgos


def encontrar_pii_en(obj) -> list[tuple[str, str]]:
    """Busca datos personales en cualquier estructura serializable a JSON."""
    texto = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return encontrar_pii(texto)


def tapar_contactos(texto: str) -> str:
    """Reemplaza correos, teléfonos y RUT (no BIP ni códigos MP) por etiquetas genéricas.

    Para textos que salen de la ficha o del buscador de Mercado Público, sin tabla de
    marcadores: no hace falta poder volver al dato original."""
    texto = EMAIL.sub("[correo]", texto)
    texto = TELEFONO.sub("[teléfono]", texto)
    return RUT.sub(lambda m: m.group() if _ignorar_rut(texto, m.start(), m.group()) else "[rut]", texto)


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
    # Nombre en tipo título ("Juan Pérez") o en mayúsculas ("JUAN PÉREZ GONZÁLEZ").
    r"(?P<nombre>[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:[ \t]+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+){1,3})")


class TablaPII:
    """Correspondencia marcador → dato original. Vive solo en local; nunca entra al contexto."""

    def __init__(self):
        self.mapa: dict[str, str] = {}
        self._inverso: dict[str, str] = {}
        self._contador: dict[str, int] = {}

    @classmethod
    def desde(cls, pares) -> "TablaPII":
        """Tabla hidratada con pares (marcador, original) ya guardados; sigue su numeración."""
        tabla = cls()
        for m, original in pares:
            tabla.mapa[m], tabla._inverso[original] = original, m
            tipo, _, n = m.strip("[]").rpartition("_")
            if n.isdigit():
                tabla._contador[tipo] = max(tabla._contador.get(tipo, 0), int(n))
        return tabla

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
                lambda m: (m.group() if _ignorar_rut(texto, m.start(), m.group())
                           else tabla.marcador(tipo, m.group())),
                texto,
            )
        else:
            texto = pat.sub(lambda m: tabla.marcador(tipo, m.group()), texto)
    return texto
