"""Verificador de citas (§5): la cita debe estar en el texto de la página guardado en F0."""
import re
import unicodedata

from rapidfuzz import fuzz

from agente.verificacion.numeros import valores

UMBRAL = 92
LARGO_MINIMO = 15


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"-\n", "", s)                 # guiones de corte de línea
    s = s.replace("«", "").replace("»", "")   # marcas del fragmento de docs_buscar
    return re.sub(r"\s+", " ", s).strip()


def cita_en_texto(texto_pagina: str, cita: str, umbral: int = UMBRAL) -> bool:
    """La cita está en la página: tal cual, o parecida (saltos de línea, guiones de corte)
    pero con todas sus cifras idénticas. Sin esto, "25 cm" pasaría por "20 cm"."""
    p, c = _norm(texto_pagina), _norm(cita)
    if len(c) < LARGO_MINIMO:                 # citas muy cortas no prueban nada
        return False
    if c in p:
        return True
    return fuzz.partial_ratio(c, p) >= umbral and valores(c) <= valores(p)


def verificar_cita(leer_pagina, n_paginas: int, pagina: int, cita: str) -> int | None:
    """Devuelve la página donde está la cita (la indicada, la anterior o la siguiente), o None.

    Se prueban también las páginas vecinas, porque los saltos de página cortan oraciones,
    y la unión de dos páginas seguidas para citas que cruzan el salto.
    """
    candidatas = [pagina, pagina - 1, pagina + 1]
    for p in candidatas:
        if 1 <= p <= n_paginas and cita_en_texto(leer_pagina(p) or "", cita):
            return p
    for a in (pagina - 1, pagina):
        if 1 <= a and a + 1 <= n_paginas:
            unidas = (leer_pagina(a) or "") + "\n" + (leer_pagina(a + 1) or "")
            if cita_en_texto(unidas, cita):
                return a
    return None
