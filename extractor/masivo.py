"""Base local de licitaciones de obras de todo el país, desde los archivos masivos públicos.

Reemplaza, para lo ya publicado, la descarga una por una del análisis de cliente
(`historial.py`, ~1,7 s por licitación). Diseño, mediciones y límites: docs/datos-masivos.md.

Tres fuentes que se complementan en la tabla `licitacion_historica` (una fila por licitación):
- **csv**: descarga mensual de ChileCompra (un zip por mes; una fila por licitación × ítem × oferta).
  Trae organismo, unidad, región, fechas (también la adjudicación estimada) y la oferta elegida.
  Le faltan las licitaciones sin ofertas, y su «MontoEstimado» no es fiable como presupuesto.
- **ocds**: publicación OCDS por año (Open Contracting). Trae el presupuesto si el organismo lo publicó
  y, hasta junio de 2025, también las licitaciones sin ofertas.
- **buscador**: un barrido del buscador público, solo en los meses en que OCDS dejó de traer las sin
  ofertas. Es lento (~2 min por mes, a 1 consulta por segundo) pero se hace una vez.

No guarda RUT ni nombres de proveedores o contactos: solo cuenta cuántos son. Los archivos crudos,
que sí los traen, quedan en la caché local (estado/masivo/, fuera del repo).

    python -m extractor.masivo actualizar              # últimos 5 años; retoma donde quedó
    python -m extractor.masivo estado
"""
import argparse
import calendar
import csv
import gzip
import io
import json
import os
import re
import sqlite3
import sys
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from extractor.busqueda import CATEGORIAS, POR_PAGINA, _filtros, leer_resultados
from extractor.cliente import ANIOS_UNIVERSO
from extractor.historial import VERSION, _dias, es_final
from extractor.normalizar import codigo_moneda, fecha_iso, nombre_organismo, texto, tipo_licitacion
from extractor.red import ErrorRed, descargar_archivo

RAIZ = Path(__file__).resolve().parent.parent
URL_MES = "https://transparenciachc.blob.core.windows.net/lic-da/{}.zip"
URL_OCDS = "https://data.open-contracting.org/en/publication/{}/download?name={}.jsonl.gz"
PUBLICACION_API, PUBLICACION_HISTORICA = 144, 10      # la 144 parte en 2022; la 10 cubre hasta 2022
# Margen antes del corte de cada fuente: lo publicado en ese tramo puede no estar todavía.
MARGEN_DIAS = 7
COMPLETITUD_MINIMA = 0.95
MONTO_MAXIMO = 1e13      # 10 billones de pesos: ninguna licitación de obras se acerca
SIN_OFERTAS_MINIMO = 0.05       # en un mes completo, las sin oferentes son 10–20% de las del CSV
RESOLUCION_DIAS, REBARRER_DIAS = 90, 7      # un mes barrido se relee mientras sus licitaciones se resuelven
CERRADA_DIAS = 180
FUENTE_CSV, FUENTE_OCDS, FUENTE_BUSCADOR = "csv", "ocds", "buscador"
ESQUEMA = 1

CAMPOS = ("codigo", "nombre", "cod_organismo", "organismo", "cod_unidad", "unidad", "region", "comuna",
          "sector", "tipo", "tipo_texto", "estado", "final", "moneda", "presupuesto", "monto_csv",
          "monto_visible", "monto_adjudicado", "n_oferentes", "n_adjudicados", "publicacion",
          "cierre", "cierre_programado", "adjudicacion_programada", "resolucion", "firma_contrato",
          "prorrogada", "criterios", "productos", "fuentes")
_DDL = f"""
CREATE TABLE IF NOT EXISTS licitacion_historica (
  codigo TEXT PRIMARY KEY, {", ".join(c for c in CAMPOS[1:])});
CREATE INDEX IF NOT EXISTS ix_organismo ON licitacion_historica (cod_organismo, publicacion);
CREATE TABLE IF NOT EXISTS cruda (
  codigo TEXT, fuente TEXT, periodo TEXT, datos TEXT, PRIMARY KEY (codigo, fuente));
CREATE TABLE IF NOT EXISTS unidad_compra (
  cod_unidad TEXT PRIMARY KEY, cod_organismo TEXT, organismo TEXT, unidad TEXT, region TEXT,
  comuna TEXT, sector TEXT);
CREATE TABLE IF NOT EXISTS prefijo (
  prefijo TEXT, cod_unidad TEXT, PRIMARY KEY (prefijo, cod_unidad));
CREATE TABLE IF NOT EXISTS origen (
  archivo TEXT PRIMARY KEY, fuente TEXT, periodo TEXT, modificado TEXT, importado TEXT,
  licitaciones INTEGER, hasta TEXT);
CREATE TABLE IF NOT EXISTS uf (fecha TEXT PRIMARY KEY, valor REAL);
"""


def ruta_base() -> Path:
    return Path(os.environ.get("CCPGPT_MASIVO") or RAIZ / "estado" / "masivo")


# --- Lectura de campos --------------------------------------------------------------------------
def _num(x: str | None) -> float | None:
    """Número del CSV: «2e+07», «1,54e+08», «398,65». Vacío, NA o ilegible -> None."""
    try:
        return float((x or "").replace(",", "."))
    except ValueError:
        return None


def _monto(x) -> float | None:
    """Monto creíble o None. Hay digitaciones imposibles (más de 20 cifras) que ni caben en la base."""
    return float(x) if isinstance(x, (int, float)) and 0 < x <= MONTO_MAXIMO else None


def _limpio(x: str | None) -> str | None:
    x = texto((x or "").replace("\x00", ""))
    return None if x in (None, "NA") else x


def _dia(x: str | None) -> str | None:
    """Fecha ISO, sin los 1900-01-01 con que el CSV marca «sin fecha»."""
    f = fecha_iso(_limpio(x))
    return f if f and f[:4] >= "2000" else None


def es_obra(producto: str | None) -> bool:
    """¿El producto cae en los 12 rubros de obras que usa el universo del cliente?

    Los códigos ONU tienen 8 dígitos y los rubros propios de Mercado Público (Obras, Obras MINVU),
    9. El largo importa: «101» de Obras calzaría con 10101500, animales vivos."""
    p = (producto or "").strip()
    return any(len(p) == len(r) and p.startswith(r.rstrip("0")) for r in CATEGORIAS["obras"])


_ESTADOS_CSV = (("desierta", "Desierta"), ("adjudicada", "Adjudicada"), ("revocada", "Revocada"),
                ("suspendida", "Suspendida"), ("cerrada", "Cerrada"), ("publicada", "Publicada"))


def _estado_csv(x: str | None) -> str | None:
    e = (x or "").lower()
    return next((v for k, v in _ESTADOS_CSV if e.startswith(k)), _limpio(x))


# --- CSV mensual ---------------------------------------------------------------------------------
def leer_mes(ruta_zip: Path) -> tuple[list[dict], list[tuple], str | None, set[tuple]]:
    """(licitaciones de obras, unidades de compra, última publicación, prefijos) de un zip mensual.

    prefijos: {(«2730», unidad)}: la unidad que compra con los códigos «2730-…», que no es su número."""
    lics: dict[str, dict] = {}
    unidades: dict[str, tuple] = {}
    hasta, prefijos = None, set()
    with zipfile.ZipFile(ruta_zip) as z:
        with io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="") as f:
            lector = csv.reader((linea.replace("\x00", "") for linea in f), delimiter=";")
            cab = next(lector)
            i = {c: n for n, c in enumerate(cab)}
            faltan = [c for c in ("CodigoExterno", "CodigoOrganismo", "CodigoProductoONU", "Estado",
                                  "FechaPublicacion", "FechaEstimadaAdjudicacion") if c not in i]
            if faltan:
                raise ValueError(f"{ruta_zip.name}: el archivo mensual cambió, faltan {faltan}")
            for fila in lector:
                if len(fila) != len(cab):
                    continue                       # fila cortada por un separador dentro de un texto
                x = lambda c: fila[i[c]]           # noqa: E731
                if (u := x("CodigoUnidad")) not in unidades:
                    unidades[u] = (u, x("CodigoOrganismo"), _limpio(x("NombreOrganismo")), _limpio(x("NombreUnidad")),
                                   _limpio(x("RegionUnidad")), _limpio(x("ComunaUnidad")), _limpio(x("sector")))
                pub = _dia(x("FechaPublicacion"))
                if pub and (hasta is None or pub > hasta):
                    hasta = pub
                codigo = x("CodigoExterno")
                prefijos.add((codigo.split("-")[0], u))
                d = lics.get(codigo)
                if d is None:
                    d = lics[codigo] = {"fila": fila, "obra": False, "productos": set(), "elegidas": {}, "ofertas": set()}
                prod = x("CodigoProductoONU")
                d["productos"].add(prod)
                d["obra"] = d["obra"] or es_obra(prod)
                d["ofertas"].add(x("CodigoProveedor"))
                if x("Oferta seleccionada") == "Seleccionada":
                    # Una oferta por ítem y proveedor; el CSV repite filas, por eso la clave.
                    monto = _num(x("MontoLineaAdjudica")) or 0
                    cant = _num(x("CantidadAdjudicada")) or 0
                    d["elegidas"][(x("Codigoitem"), x("CodigoProveedor"), x("Nombre de la Oferta"))] = (monto, cant)
    salida = []
    for codigo, d in lics.items():
        if not d["obra"]:
            continue
        fila = d["fila"]
        x = lambda c: fila[i[c]]                   # noqa: E731
        estado = _estado_csv(x("Estado"))
        final = es_final(estado)
        n = _num(x("NumeroOferentes"))
        total = sum(m * c for m, c in d["elegidas"].values())
        salida.append({
            "codigo": codigo, "nombre": _limpio(x("Nombre")), "cod_organismo": x("CodigoOrganismo"),
            "organismo": _limpio(x("NombreOrganismo")), "cod_unidad": x("CodigoUnidad"),
            "unidad": _limpio(x("NombreUnidad")), "region": _limpio(x("RegionUnidad")),
            "comuna": _limpio(x("ComunaUnidad")), "sector": _limpio(x("sector")),
            "tipo": tipo_licitacion(codigo), "tipo_texto": _limpio(x("Tipo de Adquisicion")),
            "estado": estado, "final": int(final), "moneda": codigo_moneda(_limpio(x("CodigoMoneda"))),
            "presupuesto": None, "monto_csv": _monto(_num(x("MontoEstimado"))),
            "monto_visible": int(x("VisibilidadMonto") == "1"),
            "monto_adjudicado": _monto(total) if estado == "Adjudicada" else None,
            "n_oferentes": int(n) if n is not None else len(d["ofertas"]),
            "n_adjudicados": len({k[1] for k in d["elegidas"]}),
            "publicacion": _dia(x("FechaPublicacion")), "cierre": _dia(x("FechaCierre")),
            "cierre_programado": None, "adjudicacion_programada": _dia(x("FechaEstimadaAdjudicacion")),
            # Antes de resolverse, «FechaAdjudicacion» repite la estimada: no es una resolución.
            "resolucion": _dia(x("FechaAdjudicacion")) if final else None,
            "firma_contrato": _dia(x("FechaEstimadaFirma")),
            "prorrogada": int(x("ExtensionPlazo") == "1"),
            "criterios": json.dumps([c.strip() for c in (_limpio(x("CriteriosEvaluacion")) or "").split(";")
                                     if c.strip()], ensure_ascii=False),
            "productos": " ".join(sorted(p for p in d["productos"] if p)), "fuentes": FUENTE_CSV})
    return salida, list(unidades.values()), hasta, prefijos


# --- OCDS anual ----------------------------------------------------------------------------------
# Filtro barato antes de leer el JSON: la mayoría de las líneas son compras ágiles y convenios marco.
_PRODUCTO_OBRA = re.compile(rb'"id":\s*"(?:' + b"|".join(
    r.rstrip("0").encode() + rb"\d{%d}" % (len(r) - len(r.rstrip("0"))) for r in CATEGORIAS["obras"]) + rb')"')
_ESTADOS_OCDS = {"complete": "Adjudicada", "unsuccessful": "Desierta", "cancelled": "Revocada",
                 "withdrawn": "Revocada"}


def _lineas(ruta: Path):
    try:
        with gzip.open(ruta, "rb") as f:
            yield from f
    except (EOFError, zlib.error) as e:
        raise ValueError(f"{ruta.name}: archivo incompleto ({e})") from e


def licitacion_ocds(rel: dict) -> dict | None:
    """Fila de un release OCDS compilado, o None si no es una licitación de obras."""
    t = rel.get("tender") or {}
    codigo = t.get("id") or ""
    if "tenderPeriod" not in t or not tipo_licitacion(codigo):
        return None
    productos = {str((x.get("classification") or {}).get("id") or "") for x in t.get("items") or []}
    if not any(es_obra(p) for p in productos):
        return None
    valor, entidad = t.get("value") or {}, t.get("procuringEntity") or {}
    activas = [a for a in rel.get("awards") or [] if a.get("status") == "active"]
    fechas = [f for a in activas if (f := fecha_iso(a.get("date")))]
    estado = _ESTADOS_OCDS.get(t.get("status"))
    if estado is None:
        estado = "Adjudicada" if activas else "Cerrada"
    montos = [(a.get("value") or {}).get("amount") or 0 for a in activas]
    periodo = lambda k: fecha_iso((t.get(k) or {}).get("endDate"))      # noqa: E731
    n = len(t.get("tenderers") or []) or sum("tenderer" in (p.get("roles") or []) for p in rel.get("parties") or [])
    direccion = next((p.get("address") or {} for p in rel.get("parties") or [] if p.get("id") == entidad.get("id")), {})
    return {
        "codigo": codigo, "nombre": texto(t.get("title")), "cod_organismo": None,
        "organismo": nombre_organismo(entidad.get("name")),
        "cod_unidad": str(entidad.get("id") or "").removeprefix("CL-MP-") or None, "unidad": None,
        "region": texto(direccion.get("region")), "comuna": None, "sector": None,
        "tipo": tipo_licitacion(codigo), "tipo_texto": texto(t.get("procurementMethodDetails")),
        "estado": estado, "final": int(es_final(estado)),
        "moneda": codigo_moneda(valor.get("currency")), "presupuesto": _monto(valor.get("amount")),
        "monto_csv": None, "monto_visible": None, "monto_adjudicado": _monto(sum(montos)),
        # Sin oferentes en el release: es 0 solo si quedó desierta; en el resto no se sabe.
        "n_oferentes": n or (0 if estado == "Desierta" else None),
        "n_adjudicados": sum(len(a.get("suppliers") or []) for a in activas),
        "publicacion": fecha_iso((t.get("tenderPeriod") or {}).get("startDate")),
        "cierre": periodo("tenderPeriod"), "cierre_programado": periodo("tenderPeriod"),
        "adjudicacion_programada": periodo("awardPeriod"),
        # Desierta o revocada: OCDS no trae cuándo se resolvió. La fecha del release no sirve (en Castro
        # no calza con la ficha), así que queda sin dato y fuera del cálculo del atraso.
        "resolucion": min(fechas, default=None),
        "firma_contrato": None, "prorrogada": None, "criterios": "[]",
        "productos": " ".join(sorted(p for p in productos if p)), "fuentes": FUENTE_OCDS}


def leer_ocds(ruta_gz: Path) -> tuple[list[dict], str | None]:
    filas: dict[str, tuple[str, dict]] = {}
    hasta = None
    for linea in _lineas(ruta_gz):
        if not _PRODUCTO_OBRA.search(linea):
            continue
        rel = json.loads(linea)
        f = licitacion_ocds(rel)
        if f is None:
            continue
        fecha = rel.get("date") or ""
        if f["codigo"] not in filas or fecha >= filas[f["codigo"]][0]:
            filas[f["codigo"]] = (fecha, f)
        if f["publicacion"] and (hasta is None or f["publicacion"] > hasta):
            hasta = f["publicacion"]
    return [f for _, f in filas.values()], hasta


# --- Buscador: lo que no está en los archivos ------------------------------------------------------
def barrer_mes(periodo: str, obtener, hasta: date | None = None) -> list[dict]:
    """Todas las licitaciones de obras del país publicadas en un mes, según el buscador público (~90 páginas).

    Se usa solo en los meses en que OCDS no trae las sin ofertas. El filtro por estado del buscador no
    sirve para licitaciones pasadas (pedir «desierta» devuelve adjudicadas), así que se leen todas."""
    desde, fin = date.fromisoformat(f"{periodo}-01"), min(_fin_de_mes(periodo), hasta or date.max)
    filas: dict[str, dict] = {}
    pagina, total = 0, None
    while total is None or pagina * POR_PAGINA < total:
        pagina += 1
        r = obtener(_filtros("", -1, -1, -1, 1, pagina, list(CATEGORIAS["obras"]), (), None, None, (),
                             desde.isoformat(), fin.isoformat()))
        if r.estado != 200:
            raise ErrorRed(f"El buscador de Mercado Público respondió HTTP {r.estado}")
        t, hs = leer_resultados(r.cuerpo.decode("utf-8", errors="replace"))
        if pagina == 1:
            total = t or 0
        if not hs:
            break
        for x in hs:
            filas[x["codigo"]] = x
    if not total or len(filas) < COMPLETITUD_MINIMA * total:
        raise ErrorRed(f"El buscador entregó {len(filas)} de {total} licitaciones de {periodo}: se reintenta después.")
    return [_fila_de_buscador(x) for x in filas.values()]


_ESTADOS_BUSCADOR = (("sin ofertas", "Desierta"), ("desierta", "Desierta"), ("adjudicada", "Adjudicada"),
                     ("cancelada", "Revocada"), ("revocada", "Revocada"), ("suspendida", "Suspendida"),
                     ("cerrada", "Cerrada"), ("publicada", "Publicada"))


def _fila_de_buscador(x: dict) -> dict:
    e = (x.get("estado") or "").lower()
    estado = next((v for k, v in _ESTADOS_BUSCADOR if e.startswith(k)), x.get("estado"))
    return {**dict.fromkeys(CAMPOS), "codigo": x["codigo"], "nombre": x.get("nombre"), "organismo": x.get("organismo"),
            "tipo": tipo_licitacion(x["codigo"]), "tipo_texto": x.get("tipo"), "estado": estado,
            "final": int(es_final(estado)), "moneda": "CLP" if x.get("monto_clp") else None,
            "presupuesto": _monto(x.get("monto_clp")), "publicacion": x.get("fecha_publicacion"),
            # Si el CSV (que trae las que tuvieron ofertas) no la tiene y quedó desierta, nadie ofertó.
            "cierre": x.get("fecha_cierre"), "n_oferentes": 0 if estado == "Desierta" else None,
            "n_adjudicados": 0, "criterios": "[]", "productos": "", "fuentes": FUENTE_BUSCADOR}


# --- Guardar --------------------------------------------------------------------------------------
def abrir(ruta: Path | None = None) -> sqlite3.Connection:
    ruta = Path(ruta or ruta_base() / "licitacion_historica.sqlite")
    if str(ruta) != ":memory:":
        ruta.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(ruta))
    db.row_factory = sqlite3.Row
    if db.execute("PRAGMA user_version").fetchone()[0] not in (0, ESQUEMA):
        raise ValueError(f"{ruta} es de otra versión: bórrala y vuelve a correr «actualizar» (los "
                         "archivos bajados se reutilizan).")
    db.executescript(_DDL)
    db.execute(f"PRAGMA user_version = {ESQUEMA}")
    return db


def _completar(f: dict, c: dict | None) -> dict:
    """Lo que solo sabe el buscador: si una abierta ya se resolvió."""
    if c is None:
        return f
    if f is None:
        return dict(c)
    if c["final"] and not f["final"]:
        f.update(estado=c["estado"], final=c["final"])
    return f


def mezclar(a: dict | None, b: dict | None) -> dict:
    """Una fila desde la del CSV (a) y la de OCDS (b).

    Manda el CSV, que se actualiza a diario; OCDS manda en lo que el CSV no tiene (presupuesto
    publicado) y en el monto adjudicado, para que sea el mismo que lee historial.py. Un estado
    final le gana a uno que no lo es: alguna de las dos fuentes quedó atrasada."""
    if not a or not b:
        f = dict(a or b)
    else:
        f = {**a, "fuentes": f"{FUENTE_CSV}+{FUENTE_OCDS}", "cierre_programado": b["cierre_programado"]}
        if b["final"] and not a["final"]:
            f.update({k: b[k] for k in ("estado", "final", "resolucion")})
        for k in ("nombre", "region", "publicacion", "cierre", "adjudicacion_programada", "resolucion", "n_oferentes"):
            if f[k] is None:
                f[k] = b[k]
        # Misma fecha en ambas: la de OCDS trae además la hora.
        for k in ("publicacion", "cierre", "adjudicacion_programada", "resolucion"):
            if f[k] and b[k] and f[k][:10] == b[k][:10]:
                f[k] = b[k]
        f["monto_adjudicado"] = b["monto_adjudicado"] or a["monto_adjudicado"]
        if b["presupuesto"]:
            f.update(presupuesto=b["presupuesto"], moneda=b["moneda"] or a["moneda"])
    if f["presupuesto"] is None and f["monto_visible"]:
        f["presupuesto"] = f["monto_csv"]       # visible en la ficha: es el presupuesto publicado
    return f


def _plano_org(x: str | None) -> str:
    from extractor.cliente import _plano
    return _plano(x or "")


def _guardar_crudas(db: sqlite3.Connection, filas: list[dict], fuente: str, periodo: str) -> None:
    db.executemany(
        "INSERT INTO cruda (codigo, fuente, periodo, datos) VALUES (?, ?, ?, ?) ON CONFLICT (codigo, fuente) "
        "DO UPDATE SET periodo = excluded.periodo, datos = excluded.datos WHERE excluded.periodo >= periodo",
        [(f["codigo"], fuente, periodo, json.dumps(f, ensure_ascii=False)) for f in filas])


def reconstruir(db: sqlite3.Connection) -> int:
    """Arma licitacion_historica desde las filas de cada fuente. Se rehace entera: es barato (segundos)
    y así volver a importar un mes no deja restos de la mezcla anterior."""
    por_unidad = {r["cod_unidad"]: r for r in db.execute("SELECT * FROM unidad_compra")}
    ids_nombre: dict[str, set] = {}
    for r in por_unidad.values():
        ids_nombre.setdefault(_plano_org(r["organismo"]), set()).add(r["cod_organismo"])
    de_prefijo: dict[str, set] = {}
    for r in db.execute("SELECT * FROM prefijo"):
        de_prefijo.setdefault(r["prefijo"], set()).add(r["cod_unidad"])
    crudas: dict[str, dict] = {}
    for r in db.execute("SELECT codigo, fuente, datos FROM cruda"):
        crudas.setdefault(r["codigo"], {})[r["fuente"]] = r["datos"]

    def filas():
        for d in crudas.values():
            a, b, c = (json.loads(d[k]) if k in d else None for k in (FUENTE_CSV, FUENTE_OCDS, FUENTE_BUSCADOR))
            f = _completar(mezclar(a, b) if a or b else None, c)
            if not f["cod_unidad"]:
                us = de_prefijo.get(f["codigo"].split("-")[0], set())
                f["cod_unidad"] = next(iter(us)) if len(us) == 1 else None
            if not f["cod_organismo"]:           # sin CSV: el organismo sale de su unidad de compra
                u = por_unidad.get(f["cod_unidad"])
                if u:
                    f.update({k: u[k] for k in ("cod_organismo", "organismo", "unidad", "comuna", "sector")},
                             region=u["region"] or f["region"])
                else:
                    # Varias unidades con el mismo prefijo, o una que nunca salió en el CSV.
                    ids = ids_nombre.get(_plano_org(f["organismo"]), set())
                    del_prefijo = {por_unidad[x]["cod_organismo"] for x in
                                   de_prefijo.get(f["codigo"].split("-")[0], ()) if x in por_unidad}
                    ids = (ids & del_prefijo) or (del_prefijo if len(del_prefijo) == 1 else ids)
                    f["cod_organismo"] = next(iter(ids)) if len(ids) == 1 else None
            yield tuple(f[c] for c in CAMPOS)
    with db:
        db.execute("DELETE FROM licitacion_historica")
        db.executemany(f"INSERT INTO licitacion_historica ({', '.join(CAMPOS)}) "
                       f"VALUES ({', '.join('?' * len(CAMPOS))})", filas())
    return len(crudas)


# --- Actualizar: bajar e importar -----------------------------------------------------------------
def meses(desde: str, hoy: date) -> list[str]:
    a, m = map(int, desde.split("-")[:2])
    salida = []
    while (a, m) <= (hoy.year, hoy.month):
        salida.append(f"{a}-{m}")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return salida


def archivos_para(desde: str, hoy: date) -> list[dict]:
    salida = [{"archivo": f"{m}.zip", "fuente": FUENTE_CSV, "url": URL_MES.format(m),
               "periodo": f"{m.split('-')[0]}-{int(m.split('-')[1]):02d}"} for m in meses(desde, hoy)]
    for a in range(int(desde[:4]), hoy.year + 1):
        pub = PUBLICACION_API if a >= 2022 else PUBLICACION_HISTORICA
        salida.append({"archivo": f"ocds-{pub}-{a}.jsonl.gz", "fuente": FUENTE_OCDS,
                       "url": URL_OCDS.format(pub, a), "periodo": str(a)})
    return salida


def _leer(fuente: str, ruta: str):
    """Corre en otro proceso (leer un archivo es puro CPU)."""
    if fuente == FUENTE_CSV:
        return leer_mes(Path(ruta))
    filas, hasta = leer_ocds(Path(ruta))
    return filas, [], hasta, set()


def actualizar(desde: str | None = None, hoy: date | None = None, dir_base: Path | None = None,
               descargar=descargar_archivo, obtener=None, refrescar: bool = True, procesos: int | None = None,
               avisar=print, buscar=None, barrer: bool = True) -> dict:
    """Baja lo que falta o cambió e importa. Retoma: lo importado no se repite si no cambió.

    refrescar: pregunta por los archivos ya importados (petición condicional: si no cambiaron,
    ChileCompra responde 304 sin cuerpo). Un archivo que falla no bloquea al resto: se informa."""
    hoy = hoy or date.today()
    desde = desde or f"{hoy.year - ANIOS_UNIVERSO}-{hoy.month:02d}"
    if not re.fullmatch(r"20\d\d-(0?[1-9]|1[0-2])", desde):
        raise ValueError("«desde» va como AAAA-MM (ej. 2021-12).")
    dir_base = Path(dir_base or ruta_base())
    dir_crudos = dir_base / "crudos"
    dir_crudos.mkdir(parents=True, exist_ok=True)
    db = abrir(dir_base / "licitacion_historica.sqlite")
    previos = {r["archivo"]: dict(r) for r in db.execute("SELECT * FROM origen")}
    errores, importados = {}, []

    def bajar(x: dict) -> dict:
        destino, previo = dir_crudos / x["archivo"], previos.get(x["archivo"])
        if previo and not refrescar:
            return {**x, "estado": 304}
        marca = destino.with_name(destino.name + ".modificado")
        if not previo and destino.exists() and marca.exists():     # bajado, pero faltó importarlo
            return {**x, "estado": 200, "modificado": marca.read_text(encoding="utf-8") or None}
        r = descargar(x["url"], destino, modificado_desde=previo["modificado"] if previo else None)
        if r["estado"] == 200:
            marca.write_text(r.get("modificado") or "", encoding="utf-8")
        return {**x, **r}

    if procesos is None:
        procesos = max(1, min(4, (os.cpu_count() or 2) - 1))
    # procesos=0: se lee en este mismo proceso (los tests, que bloquean todo socket).
    with ThreadPoolExecutor(3) as red, (ProcessPoolExecutor(procesos) if procesos else ThreadPoolExecutor(1)) as cpu:
        bajadas = {red.submit(bajar, x): x for x in archivos_para(desde, hoy)}
        lecturas = {}
        for fut in as_completed(bajadas):
            x = bajadas[fut]
            try:
                r = fut.result()
            except (ErrorRed, OSError) as e:
                errores[x["archivo"]] = str(e)
                avisar(f"{x['archivo']}: {e}")
                continue
            if r["estado"] == 200:
                lecturas[cpu.submit(_leer, x["fuente"], str(dir_crudos / x["archivo"]))] = r
            elif r["estado"] == 404:
                errores[x["archivo"]] = "aún no publicado (404)"
        for fut in as_completed(lecturas):
            x = lecturas[fut]
            try:
                filas, unidades, hasta, prefijos = fut.result()
            except (ValueError, KeyError, zipfile.BadZipFile, OSError) as e:
                errores[x["archivo"]] = f"{type(e).__name__}: {e}"
                avisar(f"{x['archivo']}: {errores[x['archivo']]}")
                (dir_crudos / (x["archivo"] + ".modificado")).unlink(missing_ok=True)   # se vuelve a bajar
                continue
            with db:
                _guardar_crudas(db, filas, x["fuente"], x["periodo"])
                db.executemany("INSERT OR REPLACE INTO unidad_compra VALUES (?, ?, ?, ?, ?, ?, ?)", unidades)
                db.executemany("INSERT OR IGNORE INTO prefijo VALUES (?, ?)", prefijos)
                db.execute("INSERT OR REPLACE INTO origen VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (x["archivo"], x["fuente"], x["periodo"], x.get("modificado"), hoy.isoformat(),
                            len(filas), hasta))
            importados.append(x["archivo"])
            avisar(f"{x['archivo']}: {len(filas)} licitaciones de obras")
    n = lambda t: db.execute(f"SELECT COUNT(DISTINCT codigo) FROM {t}").fetchone()[0]      # noqa: E731
    if importados or n("cruda") != n("licitacion_historica"):          # o quedó a medias la vez anterior
        reconstruir(db)
    if barrer:
        barridos, fallas = _barrer_lo_que_falta(db, hoy, buscar, avisar)
        importados += barridos
        errores.update(fallas)
    _completar_uf(db, int(desde[:4]), hoy.year, obtener, avisar)
    r = {"importados": len(importados), "errores": errores, **estado(db)}
    db.close()
    return r


def meses_por_barrer(db: sqlite3.Connection, hoy: date) -> list[str]:
    """Meses ya cerrados con CSV en que OCDS no trae las sin ofertas, del más reciente al más antiguo."""
    hechos = {r["periodo"]: date.fromisoformat(r["importado"]) for r in
              db.execute("SELECT periodo, importado FROM origen WHERE fuente = ?", (FUENTE_BUSCADOR,))}
    por_mes = completitud(db)
    salida = []
    for (p,) in db.execute("SELECT periodo FROM origen WHERE fuente = ? ORDER BY periodo DESC", (FUENTE_CSV,)):
        fin = _fin_de_mes(p)
        if fin >= hoy or ocds_completo(por_mes.get(p)):
            continue
        if p not in hechos or (hechos[p] < fin + timedelta(days=RESOLUCION_DIAS)
                               and hoy >= hechos[p] + timedelta(days=REBARRER_DIAS)):
            salida.append(p)
    return salida


def _barrer_lo_que_falta(db: sqlite3.Connection, hoy: date, buscar, avisar) -> tuple[list[str], dict[str, str]]:
    from extractor.red import post_buscador
    hechos: list[str] = []
    errores: dict[str, str] = {}
    # 2 meses a la vez, como el Descargador del historial: comparten el turno de red.py, así que el
    # buscador sigue recibiendo a lo más una consulta por segundo.
    with ThreadPoolExecutor(2) as ex:
        pedidos = {ex.submit(barrer_mes, p, buscar or post_buscador): p for p in meses_por_barrer(db, hoy)}
        for fut in as_completed(pedidos):
            p = pedidos[fut]
            if fut.cancelled():
                continue
            try:
                filas = fut.result()
            except ErrorRed as e:
                errores[f"buscador-{p}"] = str(e)
                avisar(f"buscador {p}: {e}")
                if len(errores) >= 3:          # Mercado Público caído: se retoma en la próxima corrida
                    for x in pedidos:
                        x.cancel()
                continue
            with db:                           # cada mes queda guardado: si se corta, se retoma ahí
                _guardar_crudas(db, filas, FUENTE_BUSCADOR, p)
                db.execute("INSERT OR REPLACE INTO origen VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (f"buscador-{p}", FUENTE_BUSCADOR, p, None, hoy.isoformat(), len(filas),
                            _fin_de_mes(p).isoformat()))
            hechos.append(f"buscador-{p}")
            avisar(f"buscador {p}: {len(filas)} licitaciones de obras")
    if hechos:
        reconstruir(db)
    return hechos, errores


def _completar_uf(db: sqlite3.Connection, desde: int, hasta: int, obtener, avisar) -> None:
    """Serie diaria de la UF, un GET por año, para pasar a pesos los montos en UF."""
    from extractor.moneda import URL_UF
    from extractor.red import get
    obtener = obtener or get
    for anio in range(desde, hasta + 1):
        n = db.execute("SELECT COUNT(*) FROM uf WHERE fecha LIKE ?", (f"{anio}-%",)).fetchone()[0]
        if n >= 365:
            continue
        try:
            r = obtener(f"{URL_UF}/{anio}")
            serie = json.loads(r.cuerpo).get("serie") if r.estado == 200 else None
        except (ErrorRed, ValueError) as e:
            avisar(f"UF {anio}: {e}")
            continue
        with db:
            db.executemany("INSERT OR REPLACE INTO uf VALUES (?, ?)",
                           [(str(x["fecha"])[:10], float(x["valor"])) for x in serie or []])


def completitud(db: sqlite3.Connection) -> dict[str, dict]:
    """{AAAA-MM de publicación: {csv, en_ocds, sin_ofertas}}: licitaciones del CSV, cuántas de ellas trae
    también OCDS y cuántas sin oferentes agrega OCDS."""
    return {r["mes"]: dict(r) for r in db.execute(
        "SELECT substr(publicacion, 1, 7) mes, SUM(fuentes LIKE 'csv%') csv, SUM(fuentes LIKE 'csv+ocds%') en_ocds, "
        "SUM(fuentes LIKE 'ocds%' AND n_oferentes = 0) sin_ofertas FROM licitacion_historica "
        "WHERE publicacion IS NOT NULL GROUP BY mes")}


def ocds_completo(x: dict | None) -> bool:
    """¿OCDS trae el mes entero? Medido el 19-12-2026: las sin oferentes dejaron de publicarse en julio de
    2025, y agosto y septiembre de 2025 vienen casi vacíos."""
    return bool(x and x["csv"] and x["en_ocds"] >= COMPLETITUD_MINIMA * x["csv"]
                and x["sin_ofertas"] >= SIN_OFERTAS_MINIMO * x["csv"])


def cobertura(db: sqlite3.Connection) -> list[tuple[str, str]]:
    """Tramos [(desde, hasta)] de publicación en que la base sirve como universo completo.

    Entra un mes si su CSV está importado y además están las que no tuvieron ofertas: porque se barrió
    el buscador, o porque OCDS lo trae entero (ver ocds_completo)."""
    csvs = {r["periodo"]: r["hasta"] for r in db.execute("SELECT * FROM origen WHERE fuente = ?", (FUENTE_CSV,))}
    if not csvs:
        return []
    barridos = {r["periodo"] for r in db.execute("SELECT periodo FROM origen WHERE fuente = ?", (FUENTE_BUSCADOR,))}
    por_mes = completitud(db)
    corte = date.fromisoformat(max(h or "0001-01-08" for h in csvs.values())[:10]) - timedelta(days=MARGEN_DIAS)
    tramos: list[tuple[str, str]] = []
    for p in sorted(csvs):
        if p not in barridos and not ocds_completo(por_mes.get(p)):
            continue
        desde, hasta = date.fromisoformat(f"{p}-01"), min(_fin_de_mes(p), corte)
        if hasta < desde:
            continue
        if tramos and date.fromisoformat(tramos[-1][1]) + timedelta(days=1) == desde:
            tramos[-1] = (tramos[-1][0], hasta.isoformat())
        else:
            tramos.append((desde.isoformat(), hasta.isoformat()))
    return tramos


def _fin_de_mes(p: str) -> date:
    a, m = map(int, p.split("-"))
    return date(a, m, calendar.monthrange(a, m)[1])


def estado(db: sqlite3.Connection) -> dict:
    c = cobertura(db)
    q = lambda s: db.execute(s).fetchone()[0]           # noqa: E731
    return {"licitaciones": q("SELECT COUNT(*) FROM licitacion_historica"),
            "organismos": q("SELECT COUNT(DISTINCT cod_organismo) FROM licitacion_historica"),
            "solo_ocds": q("SELECT COUNT(*) FROM licitacion_historica WHERE fuentes = 'ocds'"),
            "archivos": q("SELECT COUNT(*) FROM origen"),
            "cobertura": [{"desde": d, "hasta": h} for d, h in c]}


# --- Consultar (lo que usa el análisis de cliente) --------------------------------------------------
class BaseMasiva:
    """Lectura de la base local. Sin red. Una conexión por consulta: la piden hilos distintos."""

    def __init__(self, ruta: Path | None = None):
        self.ruta = Path(ruta or ruta_base() / "licitacion_historica.sqlite")

    def _db(self) -> sqlite3.Connection | None:
        if not self.ruta.exists():
            return None
        db = sqlite3.connect(f"{self.ruta.resolve().as_uri()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA user_version").fetchone()[0] != ESQUEMA:
            db.close()
            return None
        return db

    def _leer(self, f, defecto):
        """Si falta la base o está dañada, el análisis sigue en vivo como antes."""
        try:
            db = self._db()
            if db is None:
                return defecto
            try:
                return f(db)
            finally:
                db.close()
        except sqlite3.Error:
            return defecto

    def unidad(self, codigo: str) -> dict | None:
        """Organismo, unidad y región que licita un código (por lo que va antes del primer guion)."""
        def f(db):
            r = db.execute("SELECT u.organismo, u.unidad, u.region FROM prefijo p JOIN unidad_compra u USING (cod_unidad) "
                           "WHERE p.prefijo = ?", (codigo.split("-")[0],)).fetchall()
            return dict(r[0]) if len(r) == 1 else None
        return self._leer(f, None)

    def cobertura(self) -> list[tuple[str, str]]:
        return self._leer(cobertura, [])

    def universo(self, ids: list[str], desde: str, hasta: str) -> list[dict]:
        """Filas con la forma del buscador (cliente.CAMPOS_FILA) de los organismos, por publicación."""
        def f(db):
            uf = _uf(db)
            return [_fila_buscador(r, uf) for r in db.execute(
                f"SELECT * FROM licitacion_historica WHERE cod_organismo IN ({', '.join('?' * len(ids))}) "
                "AND publicacion >= ? AND publicacion < ? ORDER BY publicacion, codigo",
                [*map(str, ids), desde, (date.fromisoformat(hasta) + timedelta(days=1)).isoformat()])]
        return self._leer(f, [])

    def registros(self, codigos: list[str], hoy: date | None = None) -> dict[str, dict]:
        """{código: registro} con la forma de historial.registro_de_foto.

        Solo los ya resueltos (uno abierto pudo cambiar y se mira en vivo) y los que el CSV da por
        «Cerrada» hace más de CERRADA_DIAS: el MOP deja así casi 2.000 obras O1 sin registrar la
        resolución. En una muestra, 35 de 36 seguían sin resolver en vivo (solo con OCDS, 15 de 18)."""
        viejas = ((hoy or date.today()) - timedelta(days=CERRADA_DIAS)).isoformat()

        def f(db):
            uf, salida = _uf(db), {}
            hechos = {r["fuente"]: r["i"] for r in db.execute("SELECT fuente, MAX(importado) i FROM origen GROUP BY fuente")}
            for n in range(0, len(codigos), 500):
                tanda = codigos[n:n + 500]
                for r in db.execute("SELECT * FROM licitacion_historica WHERE (final = 1 OR (estado = 'Cerrada' AND "
                                    "fuentes LIKE 'csv%' AND cierre < ?)) AND codigo IN "
                                    f"({', '.join('?' * len(tanda))})", [viejas, *tanda]):
                    salida[r["codigo"]] = registro(r, uf, max(hechos.values(), default=None))
            return salida
        return self._leer(f, {})


def _uf(db: sqlite3.Connection) -> dict[str, float]:
    return {r["fecha"]: r["valor"] for r in db.execute("SELECT * FROM uf")}


def _clp(monto: float | None, moneda: str | None, fecha: str | None, uf: dict[str, float]) -> int | None:
    """Pesos. En UF, con el valor de ese día; en otra moneda, None (como foto.extraer)."""
    if monto is None:
        return None
    if moneda in (None, "CLP"):
        return round(monto)
    valor = uf.get((fecha or "")[:10]) if moneda == "CLF" else None
    return round(monto * valor) if valor else None


def _fila_buscador(r: sqlite3.Row, uf: dict) -> dict:
    return {"codigo": r["codigo"], "nombre": r["nombre"], "tipo": r["tipo_texto"], "estado": r["estado"],
            "monto_clp": _clp(r["presupuesto"], r["moneda"], r["publicacion"], uf),
            "fecha_publicacion": (r["publicacion"] or "")[:10] or None, "fecha_cierre": (r["cierre"] or "")[:10] or None,
            "organismo": r["organismo"], "compras_12m": None, "reclamos_pago_12m": None,
            "url_ficha": ("https://www.mercadopublico.cl/Procurement/Modules/RFB/"
                          f"DetailsAcquisition.aspx?idlicitacion={r['codigo']}")}


def registro(r: sqlite3.Row, uf: dict, importado: str | None) -> dict:
    adjudicado = _clp(r["monto_adjudicado"], r["moneda"], r["resolucion"], uf)
    adjudicada = r["estado"] == "Adjudicada"
    f = {"publicacion": r["publicacion"], "cierre_programado": r["cierre_programado"], "cierre_real": r["cierre"],
         "adjudicacion_programada": r["adjudicacion_programada"], "resolucion_real": r["resolucion"],
         "firma_contrato_estimada": r["firma_contrato"]}
    presupuesto = _clp(r["presupuesto"], r["moneda"], r["publicacion"], uf)
    return {
        "codigo": r["codigo"], "nombre": r["nombre"], "estado": r["estado"], "final": bool(r["final"]),
        "tipo_licitacion": r["tipo"], "tipo_texto": r["tipo_texto"], "mandante": r["organismo"],
        "region": r["region"], "comuna": r["comuna"], "monto_estimado_clp": presupuesto,
        "monto_publicado": r["presupuesto"] is not None, "fechas": f,
        "dias": {"publicacion_a_cierre": _dias(f["publicacion"], f["cierre_real"]),
                 "prorroga_cierre": None,
                 "cierre_a_resolucion": _dias(f["cierre_real"], f["resolucion_real"]),
                 "atraso_resolucion": _dias(f["adjudicacion_programada"], f["resolucion_real"])},
        "adjudicaciones": ([{"estado": "Adjudicada", "fecha": r["resolucion"], "monto_clp": adjudicado,
                             "n_proveedores": r["n_adjudicados"]}] if adjudicada else []),
        "monto_adjudicado_clp": adjudicado if adjudicada else None,
        "n_oferentes": r["n_oferentes"],
        "n_oferentes_origen": "base_masiva" if r["n_oferentes"] is not None else None,
        "reclamos_pago_12m": None,
        "criterios": [{"nombre": c, "ponderacion_pct": None} for c in json.loads(r["criterios"] or "[]")],
        "garantias": [], "fuentes": {f"masivo_{x}": "ok" for x in r["fuentes"].split("+")}, "omitidas": {},
        "origen_foto": "base_masiva", "fecha_descarga": importado, "version": VERSION}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m extractor.masivo", description="Base local de licitaciones de obras")
    sub = ap.add_subparsers(dest="orden", required=True)
    ac = sub.add_parser("actualizar", help="baja lo que falta o cambió (~3 GB la primera vez) e importa")
    ac.add_argument("--desde", help="AAAA-MM; por defecto, hace 5 años")
    ac.add_argument("--sin-buscador", action="store_true",
                    help="no barre el buscador en los meses que OCDS no cubre (~2 min por mes)")
    ac.add_argument("--sin-refrescar", action="store_true", help="solo lo que nunca se importó")
    sub.add_parser("estado", help="qué hay en la base")
    a = ap.parse_args(argv)
    if a.orden == "estado":
        db = abrir()
        r = estado(db)
        db.close()
    else:
        r = actualizar(a.desde, refrescar=not a.sin_refrescar, barrer=not a.sin_buscador, avisar=lambda t: print(t, file=sys.stderr, flush=True))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 1 if r.get("errores") else 0


if __name__ == "__main__":
    sys.exit(main())
