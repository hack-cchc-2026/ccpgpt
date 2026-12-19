"""Cómo se llama en el BIP un organismo comprador de Mercado Público. Sin LLM y sin red.

Los dos sistemas no comparten identificador: Mercado Público dice «I MUNICIPALIDAD DE CASTRO» y
el BIP, en EBI_INS_RESPONSABLE / EBI_INS_TECNICA / EBI_INS_FINANCIERAS, «MUNICIPALIDAD DE
CASTRO». Se comparan las palabras propias del nombre (sin «ilustre», «municipalidad», «región»…)
y la región.

Solo lee la base local (datos/bip/bip.parquet): identificar al cliente no debe disparar la
descarga de ~336 MB del corte. Sin base, lo dice en «estado» y no lanza.
"""
import re
import unicodedata

COLUMNAS = ("EBI_INS_RESPONSABLE", "EBI_INS_TECNICA", "EBI_INS_FINANCIERAS")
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


def alias_en_bip(nombre_mp: str, region_mp: int | None = None, instituciones=None) -> dict:
    """-> {estado, alias: [{nombre, columnas, proyectos}], nota}.

    estado: «ok», «sin_alias» (la base no tiene un nombre que calce) o «sin_base» (no se ha
    traído el corte). region_mp: número de región de Mercado Público (1 a 16); en el BIP se
    acepta también la región de la que salió (Ñuble era Biobío). instituciones: [(nombre, columna, region_clave, n_proyectos)] para pruebas;
    por defecto se leen de la base local."""
    if instituciones is None:
        instituciones = _instituciones_locales()
        if instituciones is None:
            return {"estado": "sin_base", "alias": [],
                    "nota": "La base del BIP no está en este equipo; el alias se busca cuando "
                            "proyecto_historial la traiga (python -m bip --actualizar)."}
    propias, tipo = _tokens(nombre_mp), _tipo(nombre_mp)
    regiones = claves_bip(region_mp)
    if not propias:
        return {"estado": "sin_alias", "alias": [],
                "nota": f"«{nombre_mp}» no tiene palabras propias con que buscarlo en el BIP."}
    hallados: dict[str, dict] = {}
    for nombre, columna, region, n in instituciones:
        if not nombre or not propias <= _tokens(nombre):
            continue
        if tipo and _tipo(nombre) not in (None, tipo):
            continue                  # «HOSPITAL DE CASTRO» no es la «MUNICIPALIDAD DE CASTRO»
        if regiones and region is not None and region not in regiones:
            continue
        a = hallados.setdefault(nombre, {"nombre": nombre, "columnas": [], "proyectos": 0})
        if columna not in a["columnas"]:
            a["columnas"].append(columna)
        a["proyectos"] = max(a["proyectos"], int(n or 0))   # el mismo código sale en varias columnas
    alias = sorted(hallados.values(), key=lambda a: (-a["proyectos"], a["nombre"]))[:MAX_ALIAS]
    return {"estado": "ok" if alias else "sin_alias", "alias": alias,
            "nota": None if alias else f"Ninguna institución del BIP calza con «{nombre_mp}»."}


def claves_bip(region_mp: int | None) -> set[int]:
    """Región de Mercado Público (1 a 16) -> claves REG_CLAVE del BIP (con la región de origen)."""
    if not region_mp or not 1 <= int(region_mp) <= 16:
        return set()
    from bip import bip_tool as b
    clave = b._NUM_REGION[int(region_mp) - 1]
    return {clave, *([b._REGION_ORIGEN[clave]] if clave in b._REGION_ORIGEN else [])}


def _instituciones_locales():
    """[(nombre, columna, region, n_codigos)] desde la base local, o None si no está."""
    from bip import bip_tool as b
    ruta = b.DATOS / "bip" / "bip.parquet"
    if not ruta.exists():
        return None
    import polars as pl
    lf = pl.scan_parquet(ruta)
    filas = []
    for col in COLUMNAS:
        if col not in lf.collect_schema().names():
            continue
        df = (lf.select(pl.col(col).alias("nombre"), "REG_CLAVE", "EBI_CODIGO")
              .filter(pl.col("nombre").is_not_null())
              .group_by("nombre", "REG_CLAVE").agg(pl.col("EBI_CODIGO").n_unique().alias("n")).collect())
        filas += [(r["nombre"], col, None if r["REG_CLAVE"] is None else int(r["REG_CLAVE"]), r["n"])
                  for r in df.to_dicts()]
    return filas
