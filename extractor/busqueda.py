"""Búsqueda de licitaciones en el buscador público de Mercado Público.

Mismo buscador que usa www.mercadopublico.cl (sin sesión, sin ticket). Filtra por estado,
región, tipo y texto; devuelve 10 resultados por página. Las comunas se buscan como texto
(el buscador no filtra por comuna): calzan con el nombre, la descripción o el organismo.

Solo guarda datos de la licitación y del organismo comprador, no de personas.
"""
import html
from itertools import zip_longest
import re
import unicodedata

from extractor.normalizar import CODIGO
from extractor.red import Respuesta, post_buscador

POR_PAGINA = 10
MAX_PAGINAS = 30
MAX_PAGINAS_POR_CONSULTA = 3
# Zonas que no son región ni comuna: se buscan por sus comunas y por su propio nombre.
ZONAS = {
    "chiloe": ["Chiloé", "Castro", "Ancud", "Quellón", "Dalcahue", "Chonchi", "Quemchi",
               "Puqueldón", "Queilén", "Curaco de Vélez", "Quinchao"],
}
REGIONES = {
    "arica y parinacota": 15, "tarapaca": 1, "antofagasta": 2, "atacama": 3, "coquimbo": 4,
    "valparaiso": 5, "metropolitana": 13, "santiago": 13, "o'higgins": 6, "ohiggins": 6,
    "libertador": 6, "maule": 7, "nuble": 16, "biobio": 8, "araucania": 9, "los rios": 14,
    "los lagos": 10, "aysen": 11, "magallanes": 12,
}
ESTADOS = {"publicada": 5, "cerrada": 6, "desierta": 7, "adjudicada": 8, "revocada": 15,
           "suspendida": 16, "todas": -1}
TIPOS = {"L1": 1, "LE": 2, "LP": 3, "LQ": 24, "LR": 25, "LS": 23, "O1": 30, "E2": 13,
         "CO": 9, "B2": 10, "H2": 26, "I2": 27, "O2": 29}
ORDEN = {"relevancia": 1, "cierre": 2, "monto_mayor": 7, "monto_menor": 8}


class ErrorBusqueda(Exception):
    """Filtro inválido o respuesta que no se pudo leer; el mensaje dice qué hacer."""


def _plano(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).lower().strip()


def codigo_region(region: str | int | None) -> int:
    if region in (None, "", -1):
        return -1
    if isinstance(region, int) or str(region).isdigit():
        if int(region) in REGIONES.values():
            return int(region)
        raise ErrorBusqueda(f"Región {region} no existe. Usa un número del 1 al 16.")
    plano = _plano(str(region)).replace("region de ", "").replace("region del ", "")
    for nombre, cod in REGIONES.items():
        if nombre in plano or plano in nombre:
            return cod
    raise ErrorBusqueda(f"No reconozco la región «{region}». Opciones: "
                        f"{', '.join(sorted(set(REGIONES)))}.")


def _filtros(texto: str, region: int, estado: int, tipo: int, orden: int, pagina: int) -> dict:
    return {"textoBusqueda": texto, "idEstado": str(estado), "codigoRegion": str(region),
            "idTipoLicitacion": str(tipo), "fechaInicio": None, "fechaFin": None,
            "registrosPorPagina": str(POR_PAGINA), "idTipoFecha": [], "idOrden": str(orden),
            "compradores": [], "garantias": None, "rubros": [], "proveedores": [],
            "montoEstimadoTipo": [0], "esPublicoMontoEstimado": None, "pagina": pagina}


def _texto(fragmento: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragmento))).strip()


def _fecha(dmy: str | None) -> str | None:
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", dmy or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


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
            "nombre": _texto(nombre[1]) if nombre else None,
            "descripcion": (_texto(desc[1])[:400] if desc else None),
            "tipo": _texto(tipo[1]) if tipo else None,
            "estado": _texto(estado[1]) if estado else None,
            "monto": _texto(monto[1]) if monto else None,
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


def buscar(texto: str = "", region: str | int | None = None, comunas: list[str] | None = None,
           estado: str = "publicada", tipo: str | None = None, orden: str = "cierre",
           max_resultados: int = 20, zona: str | None = None, obtener=post_buscador) -> dict:
    """Busca y devuelve {total_por_consulta, resultados, consultas, paginas_leidas}.

    Con comunas (o una zona, como Chiloé), hace una consulta por comuna y se queda solo con
    las licitaciones que la nombran en el nombre, la descripción o el organismo. Une los
    resultados sin repetir y los intercala para que ninguna comuna acapare la lista.
    """
    if zona:
        if _plano(zona) not in ZONAS:
            raise ErrorBusqueda(f"Zona «{zona}» no definida. Zonas: {', '.join(ZONAS)}. "
                                f"Para otras, pasa la lista de comunas.")
        comunas = [*ZONAS[_plano(zona)], *(comunas or [])]
        region = region or "los lagos"
    if estado not in ESTADOS:
        raise ErrorBusqueda(f"estado debe ser uno de: {', '.join(ESTADOS)}.")
    if tipo and tipo.upper() not in TIPOS:
        raise ErrorBusqueda(f"tipo debe ser uno de: {', '.join(TIPOS)}.")
    if orden not in ORDEN:
        raise ErrorBusqueda(f"orden debe ser uno de: {', '.join(ORDEN)}.")
    max_resultados = max(1, min(int(max_resultados), 100))
    reg = codigo_region(region)
    texto = (texto or "").strip()
    comunas = list(dict.fromkeys(comunas or []))
    if comunas and texto:
        # Con texto, una sola consulta por el texto en la región y el lugar se filtra aquí:
        # «Castro construcción» en el buscador trae todo lo que diga Castro o construcción.
        lugares, consultas, cupo, tope = [comunas], [texto], max_resultados, MAX_PAGINAS
    elif comunas:
        lugares, consultas = [[c] for c in comunas], comunas
        cupo, tope = -(-max_resultados // len(comunas)), MAX_PAGINAS_POR_CONSULTA
    else:
        lugares, consultas, cupo, tope = [None], [texto], max_resultados, MAX_PAGINAS
    vistos, por_consulta, totales, paginas, descartadas = set(), [], {}, 0, 0
    for lugar, q in zip(lugares, consultas):
        resultados = []
        por_consulta.append(resultados)
        for n in range(tope):
            if len(resultados) >= cupo:
                break
            r: Respuesta = obtener(_filtros(q, reg, ESTADOS[estado],
                                            TIPOS[tipo.upper()] if tipo else -1, ORDEN[orden], n))
            paginas += 1
            if r.estado != 200:
                raise ErrorBusqueda(f"El buscador respondió HTTP {r.estado}. Intenta más tarde.")
            total, filas = leer_resultados(r.cuerpo.decode("utf-8", errors="replace"))
            if total is None and not filas:
                raise ErrorBusqueda("No pude leer la respuesta del buscador: Mercado Público "
                                    "puede haber cambiado la página.")
            totales.setdefault(q or "(sin texto)", total)
            for f in filas:
                donde = next((l for l in lugar if _menciona(f, l)), None) if lugar else None
                if lugar and not donde:
                    descartadas += 1
                    continue
                if f["codigo"] not in vistos:
                    vistos.add(f["codigo"])
                    resultados.append({**f, "calza_con": donde or q or None})
            if len(filas) < POR_PAGINA or (total is not None and (n + 1) * POR_PAGINA >= total):
                break
    intercalados = [r for fila in zip_longest(*por_consulta) for r in fila if r]
    return {"total_por_consulta": totales, "resultados": intercalados[:max_resultados],
            "consultas": consultas, "paginas_leidas": paginas,
            "descartadas_por_no_nombrar_el_lugar": descartadas}
