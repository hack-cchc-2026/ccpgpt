"""Identificar al cliente (organismo comprador) desde lo que escribió la persona. Sin LLM.

Etapa 2 del análisis de cliente (docs/analisis-cliente.md): antes de reunir licitaciones hay
que saber exactamente qué organismo es. Usa el autocompletar público de organismos de Mercado
Público (el mismo de `busqueda.resolver_comprador`) y, si viene un código de licitación, el
mandante que declara OCDS. Medido el 19-12-2026:

- El autocompletar no pagina: «municipalidad» trae las 413 de una vez. Busca por subcadena del
  nombre oficial: «municipalidad de castro» trae una; «serviu los lagos», ninguna (el SERVIU de
  Los Lagos se llama «SERVICIO DE VIVIENDA Y URBANIZACION X REGION»). Por eso se prueban
  consultas alternativas y la región se filtra aquí.
- Un mismo organismo puede tener varios ids con el mismo nombre: el MOP compra con 12 unidades
  «MINISTERIO DE OBRAS PUBLICAS DIREC CION GRAL DE OO PP DCYF». Se agrupan por nombre: el
  cliente identificado es un nombre con uno o más ids (el buscador acepta varios compradores).
- El id de OCDS (procuringEntity, «CL-MP-5961») no es el id del autocompletar: desde un código
  de licitación se resuelve por el nombre del mandante.

Solo guarda nombres e ids de organismos públicos, nunca de personas.
"""
import re
import unicodedata

from extractor import ocds
from extractor.busqueda import (REGIONES, ROMANOS, ErrorBusqueda, region_de_comuna,
                                resolver_comprador)
from extractor.normalizar import CODIGO
from extractor.red import ErrorRed, get

MAX_CONSULTAS = 4          # llamadas al autocompletar por identificación (~1 s cada una)
MAX_CANDIDATOS = 10

ORDINALES = {"primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4, "quinta": 5, "sexta": 6,
             "septima": 7, "octava": 8, "novena": 9, "decima": 10, "undecima": 11,
             "duodecima": 12, "decimotercera": 13, "decimocuarta": 14, "decimoquinta": 15,
             "decimosexta": 16}
# Sigla o forma corta -> texto que sí está en el nombre oficial.
ALIAS = (
    (r"\bserviu\b", "serviu"),
    (r"\b(?:gore|gobierno regional)\b", "gobierno regional"),
    (r"\b(?:mop|ministerio de obras publicas|obras publicas|vialidad|direccion de arquitectura|"
     r"obras hidraulicas|obras portuarias|dcyf)\b", "obras publicas"),
    (r"\bminvu\b", "minvu"),
    (r"\bjunji\b", "junji"),
)
_MUNI = re.compile(r"\b(?:i\.? )?(?:ilustre )?(?:municipalidad|municipio|muni|comuna)\s+(?:de\s+)?(.+)")
# Palabras que no distinguen un organismo de otro (se ignoran al comparar nombres).
GENERICAS = set("""de del la las los el y e en a al i ilustre municipalidad municipio muni comuna region
regional servicio gobierno gore serviu mop minvu junji ministerio direccion obras publicas vivienda
urbanizacion organismo comprador cliente mandante vialidad arquitectura hidraulicas portuarias dcyf""".split())


class ErrorCliente(Exception):
    """Pedido sin con qué identificar al organismo; el mensaje dice qué falta."""


def _plano(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]+", " ", s)).strip()


def _clave(nombre: str) -> str:
    """Nombre para agrupar: «JUNTA NACIONAL DE JARDINES         INFANTILES» = «junta nacional…»."""
    return _plano(nombre)


def region_en_texto(texto: str) -> int | None:
    """Región que nombra un texto: «X REGION», «REGION DE LOS LAGOS», «DECIMA REGION», «AREA
    METROPOLITANA». None si no nombra ninguna (o nombra varias)."""
    p = _plano(texto)
    halladas = set()
    for nombre, cod in REGIONES.items():
        if len(nombre) > 3 and re.search(rf"\b{re.escape(_plano(nombre))}\b", p):
            halladas.add(cod)
    for m in re.finditer(r"\b([ivx]{1,5})\b(?= region)|\bregion (?:de |del )?([ivx]{1,5})\b|"
                         r"\b(?:de|del) ([ivx]{1,5})$", p):
        rom = next(g for g in m.groups() if g)
        if rom in ROMANOS:
            halladas.add(ROMANOS[rom])
    for ordinal, cod in ORDINALES.items():
        if re.search(rf"\b{ordinal}\b(?= region)", p):
            halladas.add(cod)
    if re.search(r"\b(?:area )?metropolitana\b|\brm\b", p):
        halladas.add(13)
    if re.search(r"\bbio bio\b", p):
        halladas.add(8)
    return halladas.pop() if len(halladas) == 1 else None


def _sin_region(texto_plano: str) -> str:
    """Quita del texto la región («serviu de los lagos» -> «serviu»), que no está en el nombre.

    En una municipalidad solo se quita lo que viene tras «región»: «municipalidad de santiago»
    y «municipalidad de los lagos» nombran comunas."""
    t = f" {texto_plano} "
    region = r"region\s" if _MUNI.search(texto_plano) else r"(?:region\s)?"
    for nombre in sorted(REGIONES, key=len, reverse=True):
        t = re.sub(rf"\s{region}(?:de\s|del\s|de la\s|de los\s)?{re.escape(_plano(nombre))}(?=\s)", " ", t)
    t = re.sub(r"\s(?:region\s)(?:de\s|del\s)?[ivx]{1,5}(?=\s)|\s[ivx]{1,5}\sregion(?=\s)", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def region_de_organismo(nombre: str) -> int | None:
    """Región de un organismo por su nombre; una municipalidad, por su comuna (comunas.json)."""
    m = re.match(r"(?:i |ilustre )?municipalidad de (.+)", _plano(nombre))
    if m:
        return region_de_comuna(m.group(1))
    return region_en_texto(nombre)


def consultas_para(nombre: str) -> list[str]:
    """Textos a probar en el autocompletar, del más literal al más amplio."""
    p = _plano(nombre)
    salida = [p]
    base = _sin_region(p)
    if base and base != p:
        salida.append(base)
    for patron, alias in ALIAS:
        if re.search(patron, p):
            salida.append(alias)
    m = _MUNI.search(base or p)
    if m:
        lugar = m.group(1).strip()
        salida += [f"municipalidad de {lugar}", lugar]
    propias = [w for w in (base or p).split() if w not in GENERICAS and len(w) >= 4]
    if propias:
        salida.append(" ".join(propias))
    vistos, limpias = set(), []
    for c in salida:
        if len(c) >= 3 and c not in vistos:
            vistos.add(c)
            limpias.append(c)
    return limpias[:MAX_CONSULTAS]


def _puntaje(cand: str, propias: list[str], quiere_muni: bool) -> float:
    """Parte de las palabras propias del pedido que aparecen en el nombre del organismo."""
    p = _plano(cand)
    if not propias:
        cubre = 1.0
    else:
        cubre = sum(bool(re.search(rf"\b{re.escape(w)}\b", p)) for w in propias) / len(propias)
    if quiere_muni:
        cubre += 0.1 if re.search(r"\bmunicipalidad\b", p) and not re.search(r"\bcorp", p) else -0.1
    return round(cubre, 3)


def agrupar(candidatos: list[dict]) -> list[dict]:
    """[{id, nombre}] -> [{nombre, ids}]: mismos nombres son el mismo organismo."""
    grupos: dict[str, dict] = {}
    for c in candidatos:
        g = grupos.setdefault(_clave(c["nombre"]), {"nombre": re.sub(r"\s+", " ", c["nombre"]).strip(),
                                                     "ids": []})
        if c["id"] not in g["ids"]:
            g["ids"].append(c["id"])
    return list(grupos.values())


def _mandante_de_licitacion(codigo: str, obtener_get) -> str | None:
    r = obtener_get(ocds.url_tender(codigo))
    if r.estado >= 500:
        raise ErrorRed(f"La API OCDS de Mercado Público respondió HTTP {r.estado}")
    ten = ocds.leer_tender(r.cuerpo) if r.estado == 200 else None
    nombre = (ten or {}).get("mandante")
    # OCDS repite el nombre: «X | X».
    return nombre.split(" | ")[0].strip() if nombre else None


def identificar_cliente(nombre: str | None = None, codigo_mp: str | None = None,
                        region: str | int | None = None, comprador_id: str | None = None,
                        obtener_get=get) -> dict:
    """-> {estado, identidad?, candidatos, consultas, avisos}.

    estado: «identificado» (identidad = {nombre, ids, region}), «ambiguo» (elegir entre
    candidatos), «no_encontrado». Con comprador_id (el que eligió la persona de una lista
    anterior) se confirma ese id contra el nombre."""
    avisos: list[str] = []
    origen = "nombre"
    if codigo_mp:
        codigo_mp = codigo_mp.strip().upper()
        if not CODIGO.match(codigo_mp):
            raise ErrorCliente(f"«{codigo_mp}» no es un código de licitación (ej. 6-36-LP26).")
        mandante = _mandante_de_licitacion(codigo_mp, obtener_get)
        if mandante:
            if nombre and _clave(nombre) != _clave(mandante):
                avisos.append(f"La licitación {codigo_mp} es de «{mandante}»; se usó ese organismo "
                              f"y no «{nombre}».")
            nombre, origen = mandante, f"mandante de {codigo_mp}"
        else:
            avisos.append(f"OCDS no trae el mandante de {codigo_mp}: se identificó por el nombre.")
    if not (nombre or "").strip():
        raise ErrorCliente("Falta el nombre del organismo comprador (ej. «Municipalidad de Castro», "
                           "«SERVIU Los Lagos») o el código de una de sus licitaciones.")
    try:
        reg = None if region in (None, "") else _codigo_region(region)
    except ErrorBusqueda as e:
        raise ErrorCliente(str(e)) from e
    reg = reg or region_en_texto(nombre)

    exacto = origen != "nombre"           # el nombre viene de OCDS: debe calzar tal cual
    consultas = [nombre.strip()] if exacto else consultas_para(nombre)
    vistos: dict[str, dict] = {}
    hechas = []
    for q in consultas:
        try:
            filas = resolver_comprador(q, obtener_get)
        except ErrorBusqueda:
            continue                      # menos de 3 letras: se prueba la siguiente
        hechas.append({"consulta": q, "encontrados": len(filas)})
        for f in filas:
            vistos.setdefault(f["id"], f)
        if exacto and filas:
            break
        if not exacto and len(vistos) >= 1 and q == consultas[0] and len(filas) <= 3:
            break                         # lo literal ya acotó: no se amplía

    base = _sin_region(_plano(nombre))
    propias = [w for w in base.split() if w not in GENERICAS and len(w) >= 3]
    quiere_muni = bool(_MUNI.search(base)) and not exacto
    grupos = agrupar(list(vistos.values()))
    for g in grupos:
        g["region"] = region_de_organismo(g["nombre"])
        g["puntaje"] = 1.0 if exacto and _clave(g["nombre"]) == _clave(nombre) else \
            (0.0 if exacto else _puntaje(g["nombre"], propias, quiere_muni))
    if reg:
        fuera = [g for g in grupos if g["region"] not in (None, reg)]
        grupos = [g for g in grupos if g["region"] in (None, reg)]
        if fuera:
            avisos.append(f"Se descartaron {len(fuera)} organismos de otras regiones.")
        # Con región pedida, los que la nombran ganan a los que no dicen región.
        for g in grupos:
            g["puntaje"] = round(g["puntaje"] + (0.05 if g["region"] == reg else 0), 3)
    grupos = [g for g in grupos if g["puntaje"] > 0.5]
    grupos.sort(key=lambda g: (-g["puntaje"], g["nombre"]))
    base_resp = {"consultas": hechas, "origen": origen, "region_pedida": reg, "avisos": avisos}

    if comprador_id:
        elegido = next((g for g in grupos if str(comprador_id) in g["ids"]), None)
        if elegido:
            return {**base_resp, "estado": "identificado", "identidad": _identidad(elegido),
                    "candidatos": []}
        avisos.append(f"El id {comprador_id} no calza con «{nombre}»: se ignoró.")

    if not grupos:
        return {**base_resp, "estado": "no_encontrado", "candidatos": [],
                "mensaje": f"Mercado Público no tiene un organismo comprador que calce con «{nombre}»."}
    mejor = grupos[0]["puntaje"]
    empatados = [g for g in grupos if g["puntaje"] >= mejor - 0.01]
    if len(empatados) == 1 and mejor >= 1.0:
        return {**base_resp, "estado": "identificado", "identidad": _identidad(empatados[0]),
                "candidatos": [_identidad(g) for g in grupos[1:MAX_CANDIDATOS]]}
    return {**base_resp, "estado": "ambiguo",
            "candidatos": [_identidad(g) for g in grupos[:MAX_CANDIDATOS]],
            "mensaje": (f"{len(empatados)} organismos calzan igual de bien con «{nombre}»"
                        if len(empatados) > 1 else f"Ningún organismo calza del todo con «{nombre}»")
                       + ": elige uno de la lista."}


def _codigo_region(region) -> int | None:
    from extractor.busqueda import codigo_region
    cod = codigo_region(region)
    return None if cod == -1 else cod


def _identidad(g: dict) -> dict:
    return {"nombre": g["nombre"], "ids": g["ids"], "region": g["region"]}
