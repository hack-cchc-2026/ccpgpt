"""Cómo se llama en el BIP un organismo comprador de Mercado Público, y sus proyectos. Sin LLM.

Los dos sistemas no comparten identificador: Mercado Público dice «I MUNICIPALIDAD DE CASTRO» y
el BIP, en EBI_INS_RESPONSABLE / EBI_INS_TECNICA / EBI_INS_FINANCIERAS, «MUNICIPALIDAD DE
CASTRO». Se comparan las palabras propias del nombre (sin «ilustre», «municipalidad», «región»…),
el tipo de organismo y la región.

Los datos vienen de la base del BIP que ya maneja bip_tool (Bip.instituciones, mismo corte del
CKAN que usa proyecto_historial): se entra por `bip_tool.cargar().por_institucion(...)`.
"""
import re
import unicodedata

MAX_ALIAS = 5
# No distinguen un organismo de otro.
GENERICAS = set("""DE DEL LA LAS LOS EL Y E EN A AL I ILUSTRE MUNICIPALIDAD MUNICIPIO REGION REGIONAL SERVICIO
GOBIERNO GORE SERVIU MINISTERIO DIRECCION GENERAL NACIONAL SUBSECRETARIA""".split())


def _tokens(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return {t for t in re.sub(r"[^A-Z0-9]+", " ", s).split() if t not in GENERICAS and len(t) > 1}


def _tipo(s: str) -> str | None:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    for tipo in ("MUNICIPALIDAD", "SERVIU", "VIVIENDA", "GOBIERNO REGIONAL", "OBRAS PUBLICAS",
                 "SALUD", "JARDINES"):
        if tipo in s:
            return "SERVIU" if tipo == "VIVIENDA" else tipo
    return None


def alias_en_bip(nombre_mp: str, region_mp: int | None, instituciones) -> dict:
    """-> {estado, alias: [{nombre, columnas, proyectos, codigos_bip}], nota}.

    estado: «ok» o «sin_alias». region_mp: región de Mercado Público (1 a 16); en el BIP se acepta
    también la región de la que salió (Ñuble era Biobío). instituciones: Bip.instituciones."""
    propias, tipo = _tokens(nombre_mp), _tipo(nombre_mp)
    regiones = claves_bip(region_mp)
    if not propias:
        return {"estado": "sin_alias", "alias": [],
                "nota": f"«{nombre_mp}» no tiene palabras propias con que buscarlo en el BIP."}
    hallados: dict[str, dict] = {}
    for nombre, columna, region, codigos in instituciones:
        if not nombre or not propias <= _tokens(nombre):
            continue
        if tipo and _tipo(nombre) not in (None, tipo):
            continue                  # «HOSPITAL DE CASTRO» no es la «MUNICIPALIDAD DE CASTRO»
        if regiones and region is not None and region not in regiones:
            continue
        a = hallados.setdefault(nombre, {"nombre": nombre, "columnas": [], "codigos": set()})
        if columna not in a["columnas"]:
            a["columnas"].append(columna)
        a["codigos"].update(codigos or ())     # el mismo proyecto sale en varias columnas
    alias = [{"nombre": a["nombre"], "columnas": a["columnas"], "proyectos": len(a["codigos"]),
              "codigos_bip": sorted(a["codigos"])} for a in hallados.values()]
    alias = sorted(alias, key=lambda a: (-a["proyectos"], a["nombre"]))[:MAX_ALIAS]
    return {"estado": "ok" if alias else "sin_alias", "alias": alias,
            "nota": None if alias else f"Ninguna institución del BIP calza con «{nombre_mp}»."}


def claves_bip(region_mp: int | None) -> set[int]:
    """Región de Mercado Público (1 a 16) -> claves REG_CLAVE del BIP (con la región de origen)."""
    if not region_mp or not 1 <= int(region_mp) <= 16:
        return set()
    from bip import bip_tool as b
    clave = b._NUM_REGION[int(region_mp) - 1]
    return {clave, *([b._REGION_ORIGEN[clave]] if clave in b._REGION_ORIGEN else [])}
