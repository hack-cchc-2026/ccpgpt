"""Itemizado oficial: filas estructuradas y su versión en texto por capítulo.

Cada capítulo es una "página" del documento IT-01, para que el agente pueda citarlo
con docs_leer_pagina igual que un PDF.
"""
import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

_MILES_CHILENO = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d+)?$")
_COMA_DECIMAL = re.compile(r"^\d+,\d+$")


def _decimal(texto: str) -> Decimal | None:
    texto = (texto or "").strip().replace("$", "").replace(" ", "")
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


def _delimitador(muestra: str) -> str:
    primera = muestra.splitlines()[0] if muestra else ""
    conteos = {"\t": primera.count("\t"), ";": primera.count(";"), ",": primera.count(",")}
    mejor = max(conteos, key=conteos.get)
    return mejor if conteos[mejor] > 0 else ","


def leer_itemizado(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        muestra = f.read(4096)
        f.seek(0)
        lector = csv.DictReader(f, delimiter=_delimitador(muestra))
        filas = [{(k or "").strip().lower(): (v or "") for k, v in fila.items()}
                 for fila in lector]
    partidas = []
    for orden, f in enumerate(filas):
        codigo = f.get("codigo", "").strip()
        if not codigo:
            continue
        unidad = f.get("unidad", "").strip()
        partidas.append({
            "orden": orden,
            "codigo": codigo,
            "capitulo": codigo.split(".")[0],
            "descripcion": f.get("descripcion", "").strip(),
            "unidad": unidad or None,
            "cantidad": _decimal(f.get("cantidad", "")),
            "precio_unitario": _decimal(f.get("precio_unitario", "")),
            "es_titulo": not unidad,
        })
    return partidas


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
