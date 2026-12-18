"""Itemizado oficial: filas estructuradas y su versión en texto por capítulo.

Cada capítulo es una "página" del documento IT-01, para que el agente pueda citarlo
con docs_leer_pagina igual que un PDF.
"""
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path


def _decimal(texto: str) -> Decimal | None:
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def leer_itemizado(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    partidas = []
    for orden, f in enumerate(filas):
        partidas.append({
            "orden": orden,
            "codigo": f["codigo"].strip(),
            "capitulo": f["codigo"].strip().split(".")[0],
            "descripcion": f["descripcion"].strip(),
            "unidad": f["unidad"].strip() or None,
            "cantidad": _decimal(f["cantidad"]),
            "precio_unitario": _decimal(f["precio_unitario"]),
            "es_titulo": not f["unidad"].strip(),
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
