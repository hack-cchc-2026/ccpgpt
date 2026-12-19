"""Búsqueda de licitaciones en el buscador público de Mercado Público.

Mismo buscador que usa www.mercadopublico.cl (sin sesión, sin ticket), 10 resultados por
página. Lo que se midió el 18-12-2026 y define cómo se arma cada consulta:

- Acentos y mayúsculas dan igual. No hay raíces ni plurales: «vereda» ≠ «veredas»,
  «pavimento» ≠ «pavimentación». Se agregan variantes de singular y plural.
- Varias palabras se unen con «o». Una frase entre comillas se busca junta. Palabras
  como «de» calzan con todo: «Curaco de Vélez» sin comillas trae la región entera.
- No hay filtro por comuna; sí por región, estado, tipo, rubro (código exacto, no
  familia), organismo comprador (id), garantías, presupuesto publicado, plazo de cierre
  y rango de fechas (en adjudicadas, la fecha de adjudicación).
- El texto busca en nombre, descripción y organismo.
- Las páginas cuentan desde 1: la 0 repite la 1 (antes se leía dos veces la primera).

Solo guarda datos de la licitación y del organismo comprador, no de personas.
"""
import html
import json
import re
import unicodedata
from datetime import date
from itertools import zip_longest

from agente.ingesta.pii import tapar_contactos
from extractor.normalizar import CODIGO
from extractor.red import ErrorRed, Respuesta, con_consulta, get, post_buscador

POR_PAGINA = 10
MAX_PAGINAS = 30
MAX_PAGINAS_POR_CONSULTA = 3
MAX_UNA_CONSULTA = 120     # si la región entera trae hasta esto, se filtra en local
URL_COMPRADOR = "https://www.mercadopublico.cl/BuscarLicitacion/Home/BuscarComprador?q="

# Zonas que no son región ni comuna: se buscan por sus comunas y por su propio nombre.
ZONAS = {
    "chiloe": ["Chiloé", "Castro", "Ancud", "Quellón", "Dalcahue", "Chonchi", "Quemchi",
               "Puqueldón", "Queilén", "Curaco de Vélez", "Quinchao"],
}
REGIONES = {
    "arica y parinacota": 15, "arica": 15, "tarapaca": 1, "antofagasta": 2, "atacama": 3,
    "coquimbo": 4, "valparaiso": 5, "metropolitana": 13, "santiago": 13, "rm": 13,
    "o'higgins": 6, "ohiggins": 6, "libertador": 6, "maule": 7, "nuble": 16, "biobio": 8,
    "araucania": 9, "los rios": 14, "los lagos": 10, "aysen": 11, "magallanes": 12,
}
ROMANOS = {"xv": 15, "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "xiii": 13, "vi": 6, "vii": 7,
           "xvi": 16, "viii": 8, "ix": 9, "xiv": 14, "x": 10, "xi": 11, "xii": 12}
ESTADOS = {"publicada": 5, "cerrada": 6, "desierta": 7, "adjudicada": 8, "revocada": 15,
           "suspendida": 16, "todas": -1}
TIPOS = {"L1": 1, "LE": 2, "LP": 3, "LQ": 24, "LR": 25, "LS": 23, "O1": 30, "E2": 13,
         "CO": 9, "B2": 10, "H2": 26, "I2": 27, "O2": 29}
ORDEN = {"relevancia": 1, "cierre": 2, "recientes": 3, "monto_mayor": 7, "monto_menor": 8}
CIERRE = {"este_mes": "1", "proximo_mes": "2", "tres_meses_o_mas": "3"}
GARANTIAS = {"sin_garantia": "0", "fiel_cumplimiento": "1", "seriedad": "2", "otras": "3"}
# Rubros (códigos exactos: el buscador no filtra por familia). Medido en Los Lagos el
# 18-12-2026: obras = 72 publicadas; el texto «construcción» trae 88 con calderas y fumigación.
CATEGORIAS = {
    "obras": {
        "72131700": "Construcción de obras civiles y infraestructuras",
        "72131500": "Construcción residencial",
        "72131600": "Construcción comercial o industrial",
        "101000000": "Obras", "101111000": "Obras Menores", "104000000": "Obras MINVU",
        "72101500": "Servicios de apoyo para la construcción",
        "72102800": "Servicios de restauración de edificios y estructuras",
        "72102700": "Servicios de revestimiento o pavimentación de suelos",
        "72103000": "Servicios de preparación de sitios",
        "72102200": "Servicios eléctricos",
        "72102900": "Servicios de mantenimiento de terrenos",
    },
    "consultoria": {
        "102000000": "Consultoría", "81101500": "Ingeniería civil",
        "102104000": "Ingeniería Civil", "102103000": "Estudios de Ingeniería Básica",
        "102104090": "Ingeniería Civil 4.9 Obras Viales",
        "102104080": "Ingeniería Civil 4.8 Obras Sanitarias",
        "102104030": "Ingeniería Civil 4.3 Obras Hidráulicas y de Riego",
    },
}
# Palabras que calzan con casi todo: se sacan de las palabras sueltas.
VACIAS = set("""a al ante con de del desde e el en entre la las lo los o para por que se sin
sobre su sus u un una y comuna region sector licitacion licitaciones obra""".split())


_COMUNAS: dict[str, int] | None = None


def region_de_comuna(comuna: str) -> int | None:
    """Región de una comuna según los datos abiertos de ChileCompra (extractor/comunas.json)."""
    global _COMUNAS
    if _COMUNAS is None:
        from pathlib import Path
        ruta = Path(__file__).with_name("comunas.json")
        _COMUNAS = json.loads(ruta.read_text(encoding="utf-8"))["comunas"]
    return _COMUNAS.get(_plano(comuna)) or _COMUNAS.get(_sin_signos(comuna)) or next(
        (r for c, r in _COMUNAS.items() if _sin_signos(c) == _sin_signos(comuna)), None)


def _sin_signos(s: str) -> str:
    """«O'Higgins», «O’Higgins» y «Llay-Llay» se comparan como «o higgins» y «llay llay»."""
    return re.sub(r"\s+", " ", re.sub(r"['’\-]+", " ", _plano(s))).strip()


class ErrorBusqueda(Exception):
    """Filtro inválido o respuesta que no se pudo leer; el mensaje dice qué hacer."""


def _plano(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).lower().strip()


def codigo_region(region: str | int | None) -> int:
    if region in (None, "", -1, "-1", "todas"):
        return -1
    if isinstance(region, int) or str(region).isdigit():
        if int(region) in REGIONES.values():
            return int(region)
        raise ErrorBusqueda(f"Región {region} no existe. Usa un número del 1 al 16.")
    plano = re.sub(r"^(region )?(de |del |de la )?", "", _plano(str(region))).strip(" .")
    if plano in ROMANOS:
        return ROMANOS[plano]
    for nombre, cod in REGIONES.items():
        if plano == nombre or (len(plano) >= 4 and (nombre in plano or plano in nombre)):
            return cod
    raise ErrorBusqueda(f"No reconozco la región «{region}». Usa el nombre (ej. Los Lagos), "
                        f"el número (1 a 16) o el romano (X). Para Chiloé usa zona='chiloe'; "
                        f"para una comuna, comunas=[...].")


def _variantes(palabra: str) -> list[str]:
    """Singular y plural simples: el buscador no los une solo."""
    p = palabra
    if " " in p or len(p) < 4 or not p.isalpha():
        return [p]
    bajo = _plano(p)
    if bajo.endswith("ciones"):
        otra = p[:-6] + "ción"
    elif bajo.endswith("cion"):
        otra = p[:-4] + "ciones"
    elif bajo.endswith("es") and bajo[-3] not in "aeiou":
        # «puentes»→«puente», «calles»→«calle»: el plural en -es de una palabra en -e solo
        # quita la s. Tras d, l, n, r, j, y el singular puede terminar en consonante
        # («redes»→«red», «hospitales»→«hospital») o en -e («sedes»→«sede»): van las dos.
        if bajo[-3] in "dlnrjy" and bajo[-4] in "aeiou":
            return [p, p[:-1], p[:-2]]
        otra = p[:-1]
    elif bajo.endswith("s"):
        otra = p[:-1]
    elif bajo[-1] in "aeiou":
        otra = p + "s"
    else:
        otra = p + "es"
    return [p, otra]


def armar_texto(palabras: list[str] | None, texto: str | None = None,
                ignoradas: list[str] | None = None) -> tuple[str, list[str]]:
    """Texto para el buscador y lista de términos (para filtrar y explicar).

    Cada elemento de palabras es una palabra o una frase. Las frases van entre comillas;
    las palabras sueltas sin las vacías y con su singular o plural.
    """
    terminos: list[str] = []
    for t in [*(palabras or []), *(_plano(texto).split() if texto and not palabras else [])]:
        t = re.sub(r'["“”«»]', "", str(t)).strip()
        if not t:
            continue
        partes = [w for w in t.split() if _plano(w) not in VACIAS]
        if len(t.split()) > 1 and len(partes) > 1:
            terminos.append(t)                     # frase: se busca junta
        elif partes and len(partes[0]) >= 3:
            terminos.extend(_variantes(partes[0]))
        elif ignoradas is not None:
            ignoradas.append(t)
    vistos, salida = set(), []
    for t in terminos:
        if _plano(t) not in vistos:
            vistos.add(_plano(t)); salida.append(t)
    consulta = " ".join(f'"{t}"' if " " in t else t for t in salida)
    return consulta, salida


def _filtros(texto: str, region: int, estado: int, tipo: int, orden: int, pagina: int,
             rubros=(), compradores=(), garantias=None, presupuesto=None, cierre=(),
             desde: str | None = None, hasta: str | None = None) -> dict:
    return {"textoBusqueda": texto, "idEstado": str(estado), "codigoRegion": str(region),
            "idTipoLicitacion": str(tipo),
            "fechaInicio": f"{desde}T03:00:00.000Z" if desde else None,
            "fechaFin": f"{hasta}T23:59:59.000Z" if hasta else None,
            "registrosPorPagina": str(POR_PAGINA), "idTipoFecha": list(cierre),
            "idOrden": str(orden), "compradores": list(compradores),
            "garantias": list(garantias) if garantias else None, "rubros": list(rubros),
            "proveedores": [], "montoEstimadoTipo": [0],
            "esPublicoMontoEstimado": presupuesto, "pagina": pagina}


def _texto(fragmento: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragmento))).strip()


def _fecha(dmy: str | None) -> str | None:
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", dmy or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def _monto_clp(monto: str | None) -> int | None:
    m = re.fullmatch(r"\$\s*([\d.]+)", (monto or "").strip())
    return int(m[1].replace(".", "")) if m else None


def _iso(d, nombre) -> str | None:
    if not d:
        return None
    try:
        return date.fromisoformat(str(d)[:10]).isoformat()
    except ValueError:
        raise ErrorBusqueda(f"{nombre} debe ser una fecha AAAA-MM-DD, no «{d}».") from None


def leer_resultados(pagina_html: str) -> tuple[int | None, list[dict]]:
    """(total de resultados, licitaciones de la página) desde el HTML del buscador."""
    plano = _texto(pagina_html)
    m = re.search(r"encontrando\s+(?:más de\s+)?([\d.]+)\s+resultados", plano)
    total = int(m[1].replace(".", "")) if m else (0 if "No se han encontrado" in plano else None)
    salida = []
    for bloque in re.split(r'<div class="lic-bloq-wrap', pagina_html)[1:]:
        cod = re.search(r"ID Licitación:</strong>\s*<span[^>]*>\s*([^<]+?)\s*</span>", bloque)
        if not cod or not CODIGO.match(cod[1].strip()):
            continue
        nombre = re.search(r"<h2[^>]*>(.*?)</h2>", bloque, re.S)
        desc = re.search(r'<div class="col-md-12 row margin-bottom-md">\s*<p[^>]*>(.*?)</p>',
                         bloque, re.S)
        estado = re.search(r'class="clearfix estado-texto">(.*?)</span>', bloque, re.S)
        tipo = re.search(r'<div class="estado-lic">\s*<strong><span>(.*?)</span>', bloque, re.S)
        monto = re.search(r"<p><strong>Monto[^<]*</strong></p>(.*?)</div>", bloque, re.S)
        pub = re.search(r"Fecha de publicación</strong></p>\s*<span[^>]*>([^<]+)", bloque)
        cierre = re.search(r"Fecha de cierre</strong></p>\s*<span[^>]*>([^<]+)", bloque)
        org = re.search(r'<div class="col-md-4"><strong>(.*?)</strong>', bloque, re.S)
        reclamos = re.search(r"reclamos\s*(?:<br\s*/?>)?\s*por pago no oportuno\*?</strong></p>"
                             r"\s*<span[^>]*>\s*([\d.]+)", bloque, re.I)
        compras = re.search(r"compras\s*(?:<br\s*/?>)?\s*efectuadas\*?</strong></p>"
                            r"\s*<span[^>]*>\s*([\d.]+)", bloque, re.I)
        codigo = cod[1].strip()
        salida.append({
            "codigo": codigo,
            "nombre": tapar_contactos(_texto(nombre[1])) if nombre else None,
            "descripcion": (tapar_contactos(_texto(desc[1]))[:400] if desc else None),
            "tipo": _texto(tipo[1]) if tipo else None,
            "estado": _texto(estado[1]) if estado else None,
            "monto": _texto(monto[1]) if monto else None,
            "monto_clp": _monto_clp(_texto(monto[1]) if monto else None),
            "fecha_publicacion": _fecha(pub[1] if pub else None),
            "fecha_cierre": _fecha(cierre[1] if cierre else None),
            "organismo": _texto(org[1]) if org else None,
            "compras_12m": int(compras[1].replace(".", "")) if compras else None,
            "reclamos_pago_12m": int(reclamos[1].replace(".", "")) if reclamos else None,
            "url_ficha": ("https://www.mercadopublico.cl/Procurement/Modules/RFB/"
                          f"DetailsAcquisition.aspx?idlicitacion={codigo}"),
        })
    return total, salida


def _menciona(fila: dict, lugar: str) -> bool:
    """El buscador une las palabras con «o»: se exige que el lugar aparezca de verdad."""
    campos = _plano(" ".join(fila.get(k) or "" for k in ("nombre", "descripcion", "organismo")))
    return re.search(rf"\b{re.escape(_plano(lugar))}\b", campos) is not None


def coincidencias(fila: dict, terminos: list[str]) -> dict[str, list[str]]:
    """En qué campo aparece cada término: deja ver si calzó por el nombre o de rebote."""
    salida = {}
    for campo in ("nombre", "descripcion", "organismo"):
        texto = _plano(fila.get(campo) or "")
        hits = [t for t in terminos if re.search(rf"\b{re.escape(_plano(t))}\b", texto)]
        if hits:
            salida[campo] = hits
    return salida


def resolver_comprador(nombre: str, obtener_get=get) -> list[dict]:
    """Organismos cuyo nombre calza (autocompletar del buscador). [{id, nombre}]"""
    if len(_plano(nombre)) < 3:
        raise ErrorBusqueda("comprador necesita al menos 3 letras.")
    r = obtener_get(con_consulta(URL_COMPRADOR, nombre.strip()) + "&page=1")
    try:
        datos = json.loads(r.cuerpo.decode("utf-8", errors="replace")) if r.estado == 200 else None
    except ValueError:
        datos = None
    if r.estado != 200:
        raise ErrorRed(f"El buscador de organismos de Mercado Público respondió HTTP {r.estado}")
    if not isinstance(datos, list):
        raise ErrorBusqueda("No pude consultar los organismos compradores. Intenta más tarde "
                            "o busca el nombre del organismo como palabra.")
    return [{"id": str(x["id"]), "nombre": x.get("text")} for x in datos if x.get("id")]


def buscar(palabras: list[str] | None = None, texto: str = "", region: str | int | None = None,
           comunas: list[str] | None = None, zona: str | None = None, estado: str = "publicada",
           tipo: str | None = None, categoria: str | None = None, rubros: list[str] | None = None,
           comprador: str | None = None, garantias: list[str] | None = None,
           presupuesto_publicado: bool | None = None, cierre: list[str] | None = None,
           desde: str | None = None, hasta: str | None = None,
           monto_min_clp: int | None = None, monto_max_clp: int | None = None,
           orden: str | None = None, max_resultados: int = 20,
           obtener=post_buscador, obtener_get=get) -> dict:
    """Busca licitaciones y explica qué consultó.

    palabras: términos unidos con «o» (cada uno palabra o frase). Con comunas o zona se
    queda solo con las licitaciones que nombran una comuna (nombre, descripción u
    organismo): si la región entera trae pocas, una consulta y filtro local; si trae
    muchas, una consulta por comuna, intercaladas para que ninguna acapare la lista.
    """
    avisos: list[str] = []
    if zona:
        if _plano(zona) not in ZONAS:
            raise ErrorBusqueda(f"Zona «{zona}» no definida. Zonas: {', '.join(ZONAS)}. "
                                f"Para otras, pasa la lista de comunas y la región.")
        comunas = [*ZONAS[_plano(zona)], *(comunas or [])]
        region = region or "los lagos"
    estado = _plano(estado or "publicada")
    estado = {"abierta": "publicada", "abiertas": "publicada", "publicadas": "publicada",
              "adjudicadas": "adjudicada", "cerradas": "cerrada"}.get(estado, estado)
    if estado not in ESTADOS:
        raise ErrorBusqueda(f"estado debe ser uno de: {', '.join(ESTADOS)}.")
    if tipo and tipo.upper() not in TIPOS:
        raise ErrorBusqueda(f"tipo debe ser uno de: {', '.join(TIPOS)}.")
    if not orden and monto_min_clp is not None:
        orden = "monto_mayor"          # permite cortar apenas los montos bajan del mínimo
    orden = orden or ("cierre" if estado == "publicada" else "recientes")
    if orden not in ORDEN:
        raise ErrorBusqueda(f"orden debe ser uno de: {', '.join(ORDEN)}.")
    if categoria and categoria not in CATEGORIAS:
        raise ErrorBusqueda(f"categoria debe ser una de: {', '.join(CATEGORIAS)}.")
    for nombre, valores, validos in (("cierre", cierre, CIERRE), ("garantias", garantias, GARANTIAS)):
        malos = [v for v in valores or [] if v not in validos]
        if malos:
            raise ErrorBusqueda(f"{nombre} acepta: {', '.join(validos)} (no {', '.join(malos)}).")
    malos = [r for r in rubros or [] if not str(r).isdigit()]
    if malos:
        raise ErrorBusqueda(f"rubros son códigos numéricos exactos (ej. 72131700), no {malos}. "
                            f"Para obras usa categoria='obras'.")
    if estado == "publicada" and (desde or hasta):
        avisos.append("desde/hasta no aplica a publicadas: para el plazo usa cierre.")
        desde = hasta = None
    desde, hasta = _iso(desde, "desde"), _iso(hasta, "hasta")
    if desde and not hasta:
        hasta = date.today().isoformat()
    max_resultados = max(1, min(int(max_resultados or 20), 100))
    reg = codigo_region(region)
    if comunas and reg == -1:
        regiones = {region_de_comuna(c) for c in comunas}
        if len(regiones) == 1 and None not in regiones:
            reg = regiones.pop()
            avisos.append(f"Sin región: usé la región {reg}, la de {', '.join(comunas)}.")
        else:
            avisos.append("Buscaste comunas de varias regiones o desconocidas sin región: el nombre "
                          "puede calzar con calles, apellidos u organismos de otras regiones. "
                          "Haz una búsqueda por región.")

    ignoradas: list[str] = []
    texto_q, terminos = armar_texto(palabras, texto, ignoradas)
    if ignoradas:
        avisos.append(f"Ignoré {ignoradas}: palabras de menos de 3 letras o que calzan con todo "
                      f"(de, la, obra, comuna…). Para obras usa categoria='obras'.")
    if texto and CODIGO.match(texto.strip().upper()):
        texto_q, terminos = texto.strip().upper(), [texto.strip().upper()]
    codigos_rubro = list(dict.fromkeys([*CATEGORIAS.get(categoria, {}), *map(str, rubros or [])]))
    compradores = resolver_comprador(comprador, obtener_get) if comprador else []
    if comprador and not compradores:
        raise ErrorBusqueda(f"No encontré un organismo comprador «{comprador}». Prueba otro "
                            f"nombre (ej. «Municipalidad de Castro» → «castro») o úsalo como palabra.")
    # «recientes» es un código distinto por estado (últimas publicadas, cerradas, adjudicadas…).
    cod_orden = {"publicada": 3, "cerrada": 4, "adjudicada": 5, "revocada": 6}.get(estado, 1) \
        if orden == "recientes" else ORDEN[orden]
    if orden == "cierre" and estado != "publicada":
        avisos.append("orden='cierre' (próximas a cerrar) solo sirve en publicadas; usé recientes.")
        cod_orden = {"cerrada": 4, "adjudicada": 5, "revocada": 6}.get(estado, 1)
    fijos = dict(region=reg, estado=ESTADOS[estado], tipo=TIPOS[tipo.upper()] if tipo else -1,
                 orden=cod_orden, rubros=codigos_rubro, compradores=[c["id"] for c in compradores],
                 garantias=[GARANTIAS[g] for g in garantias or []] or None,
                 presupuesto=None if presupuesto_publicado is None else ["1" if presupuesto_publicado else "0"],
                 cierre=[CIERRE[c] for c in cierre or []], desde=desde, hasta=hasta)
    paginas = 0

    def pedir(q: str, n: int) -> tuple[int | None, list[dict]]:
        nonlocal paginas
        f = fijos
        r: Respuesta = obtener(_filtros(q, f["region"], f["estado"], f["tipo"], f["orden"], n + 1,
                                        f["rubros"], f["compradores"], f["garantias"],
                                        f["presupuesto"], f["cierre"], f["desde"], f["hasta"]))
        paginas += 1
        if r.estado != 200:
            raise ErrorRed(f"El buscador de Mercado Público respondió HTTP {r.estado}")
        total, filas = leer_resultados(r.cuerpo.decode("utf-8", errors="replace"))
        if total is None and not filas:
            raise ErrorBusqueda("No pude leer la respuesta del buscador: Mercado Público "
                                "puede haber cambiado la página.")
        return total, filas

    def en_rango(f: dict) -> bool:
        m = f.get("monto_clp")
        if monto_min_clp is None and monto_max_clp is None:
            return True
        if m is None:
            return False
        return (monto_min_clp or 0) <= m <= (monto_max_clp if monto_max_clp is not None else m)

    comunas = list(dict.fromkeys(comunas or []))
    totales, descartadas, sin_monto, por_consulta, vistos = {}, 0, 0, [], set()
    sin_monto_cod: list[str] = []
    sin_monto_vistos: set[str] = set()

    def recorrer(q: str, lugares: list[str] | None, cupo: int, tope: int, primera=None):
        nonlocal descartadas, sin_monto
        salida = []
        por_consulta.append(salida)
        for n in range(tope):
            total, filas = primera if (n == 0 and primera) else pedir(q, n)
            totales.setdefault(q or "(sin texto)", total)
            for f in filas:
                donde = next((l for l in lugares if _menciona(f, l)), None) if lugares else None
                if lugares and not donde:
                    descartadas += 1
                    continue
                if not en_rango(f):
                    if f.get("monto_clp") is None and f["codigo"] not in sin_monto_vistos:
                        sin_monto_vistos.add(f["codigo"])
                        sin_monto += 1
                        sin_monto_cod.append(f"{f['codigo']} ({f.get('tipo')})")
                    continue
                if f["codigo"] not in vistos:
                    vistos.add(f["codigo"])
                    extra = {"calza_con": donde}
                    if terminos and not CODIGO.match(terminos[0]):
                        extra["coincidencias"] = coincidencias(f, terminos)
                    salida.append({**f, **extra})
            bajo_minimo = orden == "monto_mayor" and monto_min_clp is not None and any(
                f.get("monto_clp") is not None and f["monto_clp"] < monto_min_clp for f in filas)
            if bajo_minimo:
                return False
            if len(salida) >= cupo or len(filas) < POR_PAGINA or \
                    (total is not None and (n + 1) * POR_PAGINA >= total):
                return total is not None and (n + 1) * POR_PAGINA < total and len(salida) >= cupo
        avisos.append(f"Se leyeron {tope} páginas de «{q or 'sin texto'}» y quedan más: "
                      f"acota con más filtros.")
        return True

    hay_mas = False
    if not comunas:
        hay_mas = recorrer(texto_q, None, max_resultados, MAX_PAGINAS)
    else:
        primera = pedir(texto_q, 0)
        paginas_region = -(-(primera[0] or 0) // POR_PAGINA)
        if texto_q or (paginas_region <= len(comunas) and (primera[0] or 0) <= MAX_UNA_CONSULTA):
            # La región trae pocas (o hay palabras): una consulta y la comuna se filtra aquí.
            hay_mas = recorrer(texto_q, comunas, max_resultados, MAX_PAGINAS, primera)
        else:
            cupo = -(-max_resultados // len(comunas))
            for c in comunas:
                q = f'"{c}"' if " " in c else c
                hay_mas |= recorrer(q, [c], cupo, MAX_PAGINAS_POR_CONSULTA)
    intercalados = [r for fila in zip_longest(*por_consulta) for r in fila if r]
    if descartadas:
        avisos.append(f"{descartadas} resultados del buscador no nombraban ninguna comuna pedida "
                      f"y se descartaron. Obras de organismos regionales (MOP, SERVIU, GORE) que "
                      f"solo nombran el sector pueden quedar fuera: si importa, busca sin comunas.")
    if sin_monto:
        avisos.append(f"Al menos {sin_monto} licitaciones sin monto publicado quedaron fuera del "
                      f"filtro de monto; su tipo da el rango en UTM (L1 <100, LE 100-1000, LP "
                      f"1000-2000, LQ 2000-5000, LR >5000, O1 obras MOP sin tramo): "
                      f"{', '.join(sin_monto_cod[:10])}. Menciónalas si el tipo puede superar el mínimo.")
    # Primero las que nombran un término (orden estable: dentro de cada grupo se respeta el pedido).
    intercalados.sort(key=lambda r: "coincidencias" in r and "nombre" not in r["coincidencias"])
    debiles = [r["codigo"] for r in intercalados[:max_resultados]
               if "coincidencias" in r and "nombre" not in r["coincidencias"]]
    if debiles:
        avisos.append(f"{len(debiles)} resultados no tienen ningún término en el nombre (calzan por "
                      f"la descripción, el organismo o texto que no se ve aquí): revisa si de "
                      f"verdad son lo pedido antes de mostrarlos ({', '.join(debiles[:8])}). Van al final "
                      f"de la lista.")
    if not intercalados and not avisos:
        avisos.append("Sin resultados. Prueba sinónimos o variantes en palabras, quita filtros "
                      "o cambia el estado.")
    return {
        "resultados": intercalados[:max_resultados],
        "hay_mas": hay_mas or len(intercalados) > max_resultados,
        "total_por_consulta": totales,
        "consulta": {"texto_enviado": texto_q or None, "terminos": terminos,
                     "region": reg, "estado": estado, "tipo": tipo, "categoria": categoria,
                     "rubros": codigos_rubro, "compradores": compradores, "comunas": comunas,
                     "garantias": garantias, "presupuesto_publicado": presupuesto_publicado,
                     "cierre": cierre, "desde": desde, "hasta": hasta,
                     "monto_min_clp": monto_min_clp, "monto_max_clp": monto_max_clp},
        "paginas_leidas": paginas,
        "avisos": avisos,
    }
