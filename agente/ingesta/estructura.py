"""Estructura de un documento sin formato estándar: títulos, índice, encabezados y tipo (sin LLM).

Las bases reales no comparten plantilla. Lo visto en documentos públicos de distintos mandantes:
- el número del título puede venir en otra línea («15.» / «MULTAS»), con letra («A.19. MULTAS») o no venir;
- el índice repite todos los títulos, con puntos de relleno o sin ellos;
- el encabezado de cada página parece un título y se repite decenas de veces;
- el nombre del archivo no dice qué es («documento1.pdf»).
Todo lo que sale de aquí es una guía para ubicar páginas: la cita siempre se lee de la página.
"""
import re
import unicodedata
from collections import Counter

MAX_TITULO = 110
_NUM = r"(?:[A-Z]\.)?\d{1,2}(?:\.\d{1,3}){0,4}"
_SOLO_NUMERO = re.compile(rf"^(?:{_NUM}|[IVX]{{1,5}})\s*[.\-)º°]+\s*$|^{_NUM}$")
_NUMERADO = re.compile(rf"^(?P<num>{_NUM})\s*[.\-)º°]*\s+(?P<titulo>[A-ZÁÉÍÓÚÑ¿«\"].*)$")
_ROMANO = re.compile(r"^(?P<num>[IVX]{1,5})\s*[.\-)]+\s*(?P<titulo>[A-ZÁÉÍÓÚÑ].*)$")
_LETRA = re.compile(r"^(?P<num>[A-Z])\s*[.)]\s+(?P<titulo>[A-ZÁÉÍÓÚÑ].*)$")
_ARTICULO = re.compile(r"^(?P<titulo>(?:ART[IÍ]CULO|CAP[IÍ]TULO|T[IÍ]TULO|ANEXO)\s+(?:N[°º.]*\s*)?(?:\d+|[IVX]+|[A-Z]\b|"
                       r"PRIMERO|SEGUNDO|TERCERO|CUARTO|QUINTO).*)$", re.I)
_RELLENO_INDICE = re.compile(r"\.{4,}|…{2,}|(?:\. ){4,}")
_UNIDADES = re.compile(r"^(?:UTM|UF|M2|M3|ML|KG|GL|UN|MM|CM|PUNTOS?|D[IÍ]AS?|MESES|A[NÑ]OS|HRS?|HORAS)\b", re.I)


def plano(texto: str) -> str:
    """Minúsculas sin tildes, del mismo largo que el original (las posiciones se conservan)."""
    salida = []
    for c in texto:
        base = unicodedata.normalize("NFKD", c)[0].lower()
        salida.append(base if len(base) == 1 else c)
    return "".join(salida)


def _mayusculas(s: str) -> float:
    letras = [c for c in s if c.isalpha()]
    return sum(c.isupper() for c in letras) / len(letras) if letras else 0.0


def _clave(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", plano(titulo)).strip()


def _candidatos(texto: str) -> list[dict]:
    """Líneas de la página que parecen título: [{num, titulo, pos, fuerte}]."""
    lineas, pos = [], 0
    for l in texto.split("\n"):
        lineas.append((pos, l.strip()))
        pos += len(l) + 1
    lineas = [(p, l) for p, l in lineas if l]
    salida, saltar = [], False
    for i, (pos, l) in enumerate(lineas):
        if saltar:
            saltar = False
            continue
        if _RELLENO_INDICE.search(l) or "|" in l:      # índice o fila de tabla
            continue
        if i == 0 and l.isdigit():                     # número de página
            continue
        if _SOLO_NUMERO.match(l) and i + 1 < len(lineas):
            sig = lineas[i + 1][1]
            if (3 < len(sig) <= MAX_TITULO and sig[0].isupper() and not _UNIDADES.match(sig)
                    and (_mayusculas(sig) > 0.7 or sig.endswith((".", ":")) or len(sig.split()) <= 8)
                    and not _RELLENO_INDICE.search(sig) and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{4}", sig)):
                salida.append({"num": l.rstrip(" .-)º°"), "titulo": sig, "pos": pos, "fuerte": True})
                saltar = True
            continue
        m = _ARTICULO.match(l)
        if m and (l[:3].isupper() or re.search(r"[:.\-–]", l)) and len(l) <= MAX_TITULO:
            salida.append({"num": None, "titulo": l, "pos": pos, "fuerte": True})
            continue
        m = _NUMERADO.match(l) or _ROMANO.match(l) or _LETRA.match(l)
        if m:
            titulo = m["titulo"]
            corte = re.match(r"(.{4,80}?)(?::|\.\s)\s*\S", titulo)     # «4.1 Antecedentes: Dentro de…»
            if corte:
                titulo = corte[1]
            niveles = m["num"].count(".") + 1
            corto = len(titulo.split()) <= (12 if niveles > 1 else 7)
            if (len(titulo) <= MAX_TITULO and not _UNIDADES.match(titulo) and not titulo.endswith(",")
                    and (_mayusculas(titulo) > 0.7 or corto) and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{4}", titulo)):
                salida.append({"num": m["num"], "titulo": titulo, "pos": pos,
                               "fuerte": niveles > 1 or _mayusculas(titulo) > 0.7})
            continue
        if (_mayusculas(l) > 0.9 and 5 <= len(l) <= MAX_TITULO and (l[0].isalpha() or l[0] in "¿«\"“")
                and sum(c.isalpha() for c in l) >= 0.7 * len(l.replace(" ", ""))):
            salida.append({"num": None, "titulo": l, "pos": pos, "fuerte": len(l.split()) > 1})
    return salida


def secciones(paginas: list[tuple[int, str]]) -> list[dict]:
    """Títulos del documento en orden: [{num, titulo, pagina, pos, nivel, fuerte}], sin índice ni encabezados."""
    por_pagina = {n: _candidatos(t) for n, t in paginas}
    paginas_de: dict[str, set[int]] = {}
    for n, cs in por_pagina.items():
        for c in cs:
            paginas_de.setdefault(_clave(c["titulo"]), set()).add(n)
    # Encabezado o pie: el mismo texto en muchas páginas.
    tope = max(3, len(paginas) // 8)
    repetidos = {k for k, v in paginas_de.items() if len(v) > tope}
    texto_de = dict(paginas)
    indices = set()
    for n in sorted(por_pagina)[:8]:           # el índice está al principio
        if len(_RELLENO_INDICE.findall(texto_de[n])) >= 4:
            indices.add(n)
            continue
        claves = [k for k in (_clave(c["titulo"]) for c in por_pagina[n]) if k not in repetidos]
        despues = sum(max(paginas_de[k]) > n for k in claves)
        if len(claves) >= 8 and despues >= 0.6 * len(claves):
            indices.add(n)
    salida = []
    for n in sorted(por_pagina):
        if n in indices:
            continue
        for c in por_pagina[n]:
            if _clave(c["titulo"]) in repetidos or not _clave(c["titulo"]):
                continue
            nivel = c["num"].count(".") + 1 if c["num"] else 1
            salida.append({**c, "titulo": re.sub(r"\s+", " ", c["titulo"]).rstrip(" .:-"), "pagina": n, "nivel": nivel})
    return salida


def principales(secs: list[dict], maximo: int) -> tuple[list[dict], int]:
    """Las que sirven para orientarse, en orden, y cuántas quedaron fuera.

    Si el documento numera sus títulos, las mayúsculas sueltas son celdas o rótulos; si no los
    numera, son los títulos. Si aun así son muchas, se muestran solo los niveles de más arriba."""
    buenas = [s for s in secs if s["fuerte"]]
    ordenadas = [s for s in buenas if s["num"] or _ARTICULO.match(s["titulo"])]
    buenas = ordenadas if len(ordenadas) >= 8 else buenas
    nivel = max((s["nivel"] for s in buenas), default=1)
    while len(buenas) > maximo and nivel > 1:
        nivel -= 1
        buenas = [s for s in buenas if s["nivel"] <= nivel]
    return buenas[:maximo], len(secs) - len(buenas[:maximo])


def paginas_indice(paginas: list[tuple[int, str]]) -> set[int]:
    """Páginas que son el índice del documento: nombran todo y no dicen nada."""
    con_titulo = {s["pagina"] for s in secciones(paginas)}
    return {n for n, t in paginas[:8] if n not in con_titulo
            and (len(_RELLENO_INDICE.findall(t)) >= 4 or len(_candidatos(t)) >= 8)}


# --- Tipo por contenido ------------------------------------------------------------------
# Cada pista cuenta una vez por documento y otra si aparece al principio (portada o primer título).
_PISTAS = {
    "bases_administrativas": [r"bases administrativas", r"seriedad de la oferta", r"fiel (y oportuno )?cumplimiento",
                              r"apertura de (las )?(ofertas|propuestas)", r"adjudicaci[oó]n", r"multas?\b",
                              r"criterios? de evaluaci[oó]n|pauta de evaluaci[oó]n", r"inadmisib|fuera de bases"],
    "eett": [r"especificaciones t[eé]cnicas|bases t[eé]cnicas|t[eé]rminos de referencia", r"hormig[oó]n", r"\bnch\s*\d",
             r"obra gruesa|instalaci[oó]n de faenas", r"espesor|dosificaci[oó]n|compactaci[oó]n", r"pavimento|revestimiento|techumbre|cubierta",
             r"se consulta|se ejecutar[aá]n?|se instalar[aá]n?|suministro e instalaci[oó]n"],
    "informe_evaluacion": [r"informe (de )?(la )?comisi[oó]n evaluadora|acta de (evaluaci[oó]n|adjudicaci[oó]n|apertura)",
                           r"se propone adjudicar|proponer? la adjudicaci[oó]n|propuesta de adjudicaci[oó]n", r"puntaje (final|total|t[eé]cnico|obtenido)"],
    "aclaraciones": [r"respuestas? a (las )?consultas|consultas y respuestas|preguntas y respuestas|serie de preguntas|aclaraci[oó]n(es)? n"],
}
_PORTADA = {
    "bases_administrativas": r"bases administrativas",
    "eett": r"especificaciones t[eé]cnicas|bases t[eé]cnicas|t[eé]rminos de referencia",
    "informe_evaluacion": r"informe (de )?(la )?comisi[oó]n evaluadora|acta de (evaluaci[oó]n|adjudicaci[oó]n|apertura)",
    "aclaraciones": r"respuestas? a (las )?consultas|consultas y respuestas|preguntas y respuestas|^\s*aclaraci[oó]n",
}


def tipo_por_contenido(paginas: list[tuple[int, str]]) -> str | None:
    """Qué es el documento según lo que dice; None si no está claro. No mira el nombre del archivo."""
    todo = " ".join(re.sub(r"\s+", " ", t) for _, t in paginas).lower()
    if len(todo) < 200:
        return None
    portada = re.sub(r"(?<=\b\w) (?=\w\b)", "", todo[:700])       # «E S P E C I F I C…»
    puntos = {}
    portadas = {t for t, p in _PORTADA.items() if re.search(p, portada)}
    if portadas - {"aclaraciones"}:            # toda base habla de «consultas y respuestas»
        portadas.discard("aclaraciones")
    for tipo, pistas in _PISTAS.items():
        hay = sum(bool(re.search(p, todo)) for p in pistas) / len(pistas)
        puntos[tipo] = hay + (0.6 if tipo in portadas else 0)
    if "aclaraciones" not in portadas:
        puntos.pop("aclaraciones")
    (mejor, p), (_, segundo) = Counter(puntos).most_common(2)
    return mejor if p >= 0.6 and p - segundo >= 0.1 else None
