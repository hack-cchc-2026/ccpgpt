"""Itemizado oficial: filas estructuradas y su versión en texto por capítulo.

Soporta CSV/TSV (UTF-8 con o sin BOM, separador ",", ";" o tab) y Excel (.xlsx) con
detección automática de la fila de encabezados (salta logos, títulos y notas previas).
Cada capítulo es una "página" del documento IT-01, para que el agente pueda citarlo
con docs_leer_pagina igual que un PDF.
"""
import csv
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

_MILES_CHILENO = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d+)?$")
_COMA_DECIMAL = re.compile(r"^\d+,\d+$")
_MAX_FILAS_ENCABEZADO = 40

# Sinónimos de columnas frecuentes en itemizados y presupuestos oficiales en Chile.
_SINONIMOS = {
    "codigo": ("codigo", "item", "nro", "n°", "no", "num", "numero", "partida", "cod", "id"),
    "descripcion": ("descripcion", "designacion", "glosa", "detalle", "partida", "especificacion",
                    "denominacion", "obra", "concepto", "nombre"),
    "unidad": ("unidad", "unid", "un", "ud", "u"),
    "cantidad": ("cantidad", "cant", "cubicacion", "volumen", "metrado"),
    "precio_unitario": ("precio unitario", "p unitario", "pu", "p u", "valor unitario",
                        "precio u", "valor u", "precio"),
}

_FILAS_RESUMEN = re.compile(
    r"^(?:sub\s*-?\s*total|total(?:\s+neto|\s+general|\s+presupuesto|\s+costo|\s+obra|\s+iva)?|"
    r"costo\s+directo|gastos?\s+generales?|utilidad(?:es)?|neto|i\.?\s*v\.?\s*a\.?|"
    r"presupuesto\s+total)\b",
    re.IGNORECASE,
)


def _norm_col(valor) -> str:
    if valor is None:
        return ""
    s = unicodedata.normalize("NFKD", str(valor)).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    return s


# Los sinónimos pasan por la misma normalización que los encabezados ("N°" queda "n").
_SINONIMOS = {campo: tuple(dict.fromkeys(_norm_col(x) for x in sinonimos))
              for campo, sinonimos in _SINONIMOS.items()}


def _decimal(valor) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        # Evita artefactos binarios como 85.50000000000001
        return Decimal(f"{valor:.6f}").normalize() if valor % 1 else Decimal(int(valor))
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if not texto:
        return None
    if _MILES_CHILENO.fullmatch(texto):
        texto = texto.replace(".", "").replace(",", ".")
    elif _COMA_DECIMAL.fullmatch(texto):
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def _codigo_str(valor) -> str:
    if valor is None or isinstance(valor, bool):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if valor.is_integer():
            return str(int(valor))
        return format(Decimal(f"{valor:.6f}").normalize(), "f")
    return str(valor).strip()


def _delimitador(muestra: str) -> str:
    primera = muestra.splitlines()[0] if muestra else ""
    conteos = {"\t": primera.count("\t"), ";": primera.count(";"), ",": primera.count(",")}
    mejor = max(conteos, key=conteos.get)
    return mejor if conteos[mejor] > 0 else ","


def _mapear_columnas(celdas: list[str]) -> dict[str, int]:
    """Asocia índices de columna a los campos estándar si la fila parece un encabezado."""
    mapa: dict[str, int] = {}
    usados: set[int] = set()
    # Orden: precio_unitario antes que descripcion/codigo para no confundir "precio" o "partida"
    orden_campos = ("precio_unitario", "cantidad", "unidad", "codigo", "descripcion")
    for campo in orden_campos:
        for idx, raw in enumerate(celdas):
            if idx in usados:
                continue
            col = _norm_col(raw)
            if not col:
                continue
            if any(col == sin or col.startswith(sin + " ") or col.endswith(" " + sin)
                   for sin in _SINONIMOS[campo]):
                if campo == "precio_unitario" and "total" in col:
                    continue
                if campo == "codigo" and "total" in col:
                    continue
                mapa[campo] = idx
                usados.add(idx)
                break
    return mapa


def _es_fila_resumen(codigo: str, descripcion: str) -> bool:
    """Subtotales, totales, GG, utilidades e IVA: suman partidas y no son partidas, aunque
    lleven número correlativo en la columna del ítem (1.9 SUBTOTAL CAPÍTULO 1)."""
    c, d = (codigo or "").strip(), (descripcion or "").strip()
    return bool((c and _FILAS_RESUMEN.match(c)) or (d and _FILAS_RESUMEN.match(d)))


def _detectar_encabezado(filas: list[tuple]) -> tuple[int, dict[str, int]] | None:
    tope = min(len(filas), _MAX_FILAS_ENCABEZADO)
    mejor: tuple[int, int, dict[str, int]] | None = None
    for idx in range(tope):
        celdas = [c if c is not None else "" for c in filas[idx]]
        mapa = _mapear_columnas(celdas)
        # También intenta combinar con la fila siguiente si el encabezado está partido en 2 filas
        if idx + 1 < tope and len(mapa) < 4:
            sig = [c if c is not None else "" for c in filas[idx + 1]]
            ancho = max(len(celdas), len(sig))
            comb = [f"{celdas[j] if j < len(celdas) else ''} {sig[j] if j < len(sig) else ''}".strip()
                    for j in range(ancho)]
            mapa2 = _mapear_columnas(comb)
            if len(mapa2) > len(mapa):
                mapa, idx_fin = mapa2, idx + 1
            else:
                idx_fin = idx
        else:
            idx_fin = idx
        # Exige al menos (codigo o descripcion) y (unidad o cantidad) — mínimo 3 columnas
        if len(mapa) >= 3 and ("codigo" in mapa or "descripcion" in mapa) and (
                "unidad" in mapa or "cantidad" in mapa):
            if mejor is None or len(mapa) > mejor[0]:
                mejor = (len(mapa), idx_fin, mapa)
                if len(mapa) == 5:
                    break
    return (mejor[1], mejor[2]) if mejor else None


_HOJA_NO_ITEMIZADO = re.compile(r"\b(?:apu|analisis|resumen|consolidado)\b")


def _leer_xlsx(ruta: Path) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    # Un itemizado puede venir partido en hojas (por capítulo): se leen todas. Las hojas de
    # análisis de precios o de resumen repiten partidas y se saltan.
    partidas: list[dict] = []
    try:
        for nombre_hoja in wb.sheetnames:
            if _HOJA_NO_ITEMIZADO.search(_norm_col(nombre_hoja)):
                continue
            ws = wb[nombre_hoja]
            celdas = [list(f) for f in ws.iter_rows()]
            filas = [tuple(getattr(c, "value", None) for c in f) for f in celdas]
            enc = _detectar_encabezado(filas)
            if not enc:
                continue
            fila_enc, mapa = enc
            # Un código "1.10" guardado como número llega como 1.1: el formato de la celda
            # (0.00) dice cuántos decimales mostraba la planilla.
            i_cod = mapa.get("codigo")
            if i_cod is not None:
                for f_celdas, n in zip(celdas[fila_enc + 1:], range(fila_enc + 1, len(filas))):
                    c = f_celdas[i_cod] if i_cod < len(f_celdas) else None
                    formato = re.fullmatch(r"0\.(0+)", str(getattr(c, "number_format", "") or ""))
                    if formato and isinstance(getattr(c, "value", None), float):
                        fila = list(filas[n])
                        fila[i_cod] = f"{c.value:.{len(formato.group(1))}f}"
                        filas[n] = tuple(fila)
            for fila in filas[fila_enc + 1:]:
                def val(campo):
                    i = mapa.get(campo)
                    return fila[i] if i is not None and i < len(fila) else None

                codigo = _codigo_str(val("codigo"))
                descripcion = str(val("descripcion") or "").strip()
                unidad = str(val("unidad") or "").strip()
                cantidad = _decimal(val("cantidad"))
                pu = _decimal(val("precio_unitario"))

                if not codigo and not descripcion:
                    continue
                if _es_fila_resumen(codigo, descripcion):
                    continue
                if not codigo:
                    continue
                es_titulo = not unidad and cantidad is None and pu is None
                partidas.append({
                    "orden": len(partidas),
                    "codigo": codigo,
                    "capitulo": codigo.split(".")[0],
                    "descripcion": descripcion,
                    "unidad": unidad or None,
                    "cantidad": cantidad,
                    "precio_unitario": pu,
                    "es_titulo": es_titulo,
                })
    finally:
        wb.close()
    if partidas:
        return partidas
    raise ValueError(f"No se encontró una tabla de itemizado con encabezados reconocibles en {ruta.name}.")


def _leer_csv(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        muestra = f.read(4096)
        f.seek(0)
        filas = list(csv.reader(f, delimiter=_delimitador(muestra)))
    if not filas:
        return []
    enc = _detectar_encabezado([tuple(r) for r in filas])
    if enc:
        fila_enc, mapa = enc
    else:
        fila_enc = 0
        mapa = {_norm_col(c).replace(" ", "_"): i for i, c in enumerate(filas[0])}
    partidas = []
    for fila in filas[fila_enc + 1:]:
        def val(campo):
            i = mapa.get(campo)
            return fila[i] if i is not None and i < len(fila) else ""

        codigo = str(val("codigo")).strip()
        descripcion = str(val("descripcion")).strip()
        if not codigo or _es_fila_resumen(codigo, descripcion):
            continue
        unidad = str(val("unidad")).strip()
        partidas.append({
            "orden": len(partidas),
            "codigo": codigo,
            "capitulo": codigo.split(".")[0],
            "descripcion": descripcion,
            "unidad": unidad or None,
            "cantidad": _decimal(val("cantidad")),
            "precio_unitario": _decimal(val("precio_unitario")),
            "es_titulo": not unidad,
        })
    return partidas


def leer_itemizado(ruta: Path) -> list[dict]:
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    if ext == ".xls":
        raise ValueError(f"{ruta.name} está en formato Excel antiguo (.xls), que no se puede leer "
                         "directamente. Guárdalo como .xlsx o .csv y vuelve a registrarlo.")
    if ext == ".xlsx":
        return _leer_xlsx(ruta)
    return _leer_csv(ruta)


def paginas_itemizado(partidas: list[dict], doc_id: str) -> list[dict]:
    capitulos: list[str] = []
    for p in partidas:
        if p["capitulo"] not in capitulos:
            capitulos.append(p["capitulo"])
    paginas = []
    for n, cap in enumerate(capitulos, start=1):
        lineas = [f"ITEMIZADO OFICIAL {doc_id} - CAPÍTULO {cap}",
                  "código | descripción | unidad | cantidad | precio unitario"]
        for p in partidas:
            if p["capitulo"] != cap:
                continue
            if p["es_titulo"]:
                lineas.append(f"{p['codigo']} {p['descripcion']}")
            else:
                lineas.append(f"{p['codigo']} | {p['descripcion']} | {p['unidad']} | "
                              f"{p['cantidad']} | {p['precio_unitario']}")
        paginas.append({"pagina": n, "texto": "\n".join(lineas), "requiere_ocr": False})
    return paginas
