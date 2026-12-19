"""Verificador de citas (§5): la cita debe estar en el texto de la página guardado en F0."""
import re
import unicodedata

from rapidfuzz import fuzz

from agente.verificacion.numeros import valores

UMBRAL = 92
LARGO_MINIMO = 15


_EQUIVALENTES = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'",
                               "—": "-", "–": "-", "‒": "-", "−": "-"})


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("\u00ad", "")                # guion blando invisible
    s = re.sub(r"-[ \t]*\r?\n", "", s)          # guiones de corte de línea (también \r\n)
    s = s.translate(_EQUIVALENTES)            # comillas tipográficas y rayas
    s = s.replace("«", "").replace("»", "")   # marcas del fragmento de docs_buscar
    return re.sub(r"\s+", " ", s).strip()


# Códigos técnicos con letras y dígitos (G25, A630-420H, NCh170, ET-01, m3) y unidades o
# monedas: un cambio de uno o dos caracteres pasa el parecido difuso pero cambia el sentido.
TECNICO = re.compile(r"\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)[a-z0-9]+(?:-[a-z0-9]+)*\b")
UNIDADES = re.compile(r"\b(?:d[ií]as?|meses|mes|a[ñn]os?|semanas?|horas?|usd|us\$|uf|utm|clp|eur|"
                      r"ml|kg|ton|km|cm|mm|gl|m)\b|\$|%")


def _tecnicos(s: str) -> set[str]:
    return set(TECNICO.findall(s)) | set(UNIDADES.findall(s))


def cita_en_texto(texto_pagina: str, cita: str, umbral: int = UMBRAL) -> bool:
    """La cita está en la página: tal cual, o parecida (saltos de línea, guiones de corte)
    pero con todas sus cifras idénticas. Sin esto, "25 cm" pasaría por "20 cm"."""
    p, c = _norm(texto_pagina), _norm(cita)
    if len(c) < LARGO_MINIMO:                 # citas muy cortas no prueban nada
        return False
    if c in p:
        return True
    return (fuzz.partial_ratio(c, p) >= umbral and valores(c) <= valores(p)
            and _tecnicos(c) <= _tecnicos(p))


def verificar_cita(leer_pagina, n_paginas: int, pagina: int, cita: str) -> int | None:
    """Devuelve la página donde está la cita (la indicada, la anterior o la siguiente), o None.

    Se prueban también las páginas vecinas, porque los saltos de página cortan oraciones,
    y la unión de dos páginas seguidas para citas que cruzan el salto. Memoiza las lecturas
    para no pedir la misma página varias veces.
    """
    cache: dict[int, str] = {}

    def obtener(p: int) -> str:
        if p not in cache:
            cache[p] = leer_pagina(p) or ""
        return cache[p]

    candidatas = [pagina, pagina - 1, pagina + 1]
    for p in candidatas:
        if 1 <= p <= n_paginas and cita_en_texto(obtener(p), cita):
            return p
    for a in (pagina - 1, pagina):
        if 1 <= a and a + 1 <= n_paginas:
            unidas = obtener(a) + "\n" + obtener(a + 1)
            if cita_en_texto(unidas, cita):
                return a
    return None
