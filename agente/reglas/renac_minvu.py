"""Consulta en vivo del RENAC: Registro Nacional de Contratistas del MINVU (DS 127).

Lee el portal público `appregistrostecnicos.minvu.cl` con Playwright (mismo flujo que
`renac-minvu/server.py`) y devuelve el perfil estructurado del RUT: razón social, rol,
región, estado y cada inscripción (registro A1…C3, categoría 1ª–4ª, resolución, fecha y
estado). Las inscripciones vigentes de contratista se entregan también como
`declaracion`, la misma forma que usa `postulacion_minvu.evaluar_ds127`, para que la
plataforma cruce las obras SERVIU/MINVU sin que la empresa las escriba a mano.

Caché diaria en SQLite (`estado/renac_minvu.sqlite`, o `CCPGPT_RENAC_DB`): una misma
consulta en el día no vuelve a abrir Chromium. Los errores no se cachean.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from agente.reglas.postulacion_minvu import CATEGORIAS, REGISTROS
from agente.reglas.postulacion_mop import abrir_navegador, normalizar_y_validar_rut

RAIZ = Path(__file__).resolve().parents[2]
CACHE_DB_DEFECTO = RAIZ / "estado" / "renac_minvu.sqlite"
BASE_URL = "https://appregistrostecnicos.minvu.cl/"
RENAC_RUT_URL = BASE_URL + "INFORMACIONLINEAd.ASPX?CONSULTA=RUT"
REGISTRO_RENAC = "REGISTRO NACIONAL DE CONTRATISTAS"

# Filas del listado #Listable (DataTables): Rol | Región | Nombre | Registro | Estado.
# Mismo script que renac-minvu/server.py: se fuerza "Todos" para no perder filas.
JS_FILAS_LISTADO = """
() => {
  if (window.jQuery && jQuery.fn.DataTable && jQuery.fn.DataTable.isDataTable('#Listable')) {
    jQuery('#Listable').DataTable().page.len(-1).draw();
  }
  return Array.from(document.querySelectorAll('#Listable tbody tr'))
    .filter(tr => tr.cells.length === 5)
    .map(tr => {
      const a = tr.querySelector('a[onclick*="muestra_registros"]');
      const m = a ? (a.getAttribute('onclick') || '').match(/'([^']*muestra_registros[^']*)'/) : null;
      return {
        celdas: Array.from(tr.cells).map(td => td.innerText.trim()),
        detalle: m ? m[1] : null,
      };
    });
}
"""

# Tabla "II. Inscripción" de la ficha: Inscripción | Ctg. | Resol. | Fecha | Estado.
JS_RUBROS_DETALLE = """
() => {
  const tabla = Array.from(document.querySelectorAll('table')).find(t =>
    t.rows.length > 0 && /Ctg\\./.test(t.rows[0].innerText) && /Resol/.test(t.rows[0].innerText));
  if (!tabla) return [];
  return Array.from(tabla.rows).slice(1)
    .filter(tr => tr.cells.length === 5)
    .map(tr => Array.from(tr.cells).map(td => td.innerText.replace(/\\s+/g, ' ').trim()));
}
"""

# "A-1 VIVIENDAS", "B.2 OBRAS SANITARIAS", "C-3 a) TRANSPORTACION MECANICA"…
_RE_REGISTRO = re.compile(r"^\s*([ABC])\s*[-.]?\s*([123])\b(.*)$", re.I)
_RE_LETRA_C3 = re.compile(r"^\s*[-.]?\s*([a-rñ])\)", re.I)


# --------------------------------------------------------------------- caché
def _cache_conn() -> sqlite3.Connection:
    env = os.environ.get("CCPGPT_RENAC_DB")
    ruta = Path(env) if env else CACHE_DB_DEFECTO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ruta)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS perfiles_renac (rut TEXT, fecha TEXT, perfil TEXT, PRIMARY KEY (rut, fecha))"
    )
    return conn


def _cache_get(rut: str) -> dict | None:
    conn = _cache_conn()
    try:
        fila = conn.execute(
            "SELECT perfil FROM perfiles_renac WHERE rut = ? AND fecha = ?", (rut, date.today().isoformat())
        ).fetchone()
        return json.loads(fila[0]) if fila else None
    finally:
        conn.close()


def _cache_put(rut: str, perfil: dict) -> None:
    conn = _cache_conn()
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO perfiles_renac VALUES (?, ?, ?)",
                (rut, date.today().isoformat(), json.dumps(perfil, ensure_ascii=False)),
            )
    finally:
        conn.close()


# ------------------------------------------------------------------- parsing
def _es_vigente(estado: str | None) -> bool:
    # Exacto: "NO VIGENTE" no cuenta como vigente.
    return (estado or "").strip().upper() == "VIGENTE"


def _categoria(ctg: str | None) -> str | None:
    m = re.search(r"[1-4]", ctg or "")
    return f"{m.group(0)}ª" if m else None


def parse_inscripcion(fila: list[str]) -> dict:
    """Una fila de la ficha (Inscripción | Ctg. | Resol. | Fecha | Estado) a forma estructurada."""
    texto, ctg, resol, fecha, estado = (list(fila) + [""] * 5)[:5]
    registro, especialidades = None, []
    m = _RE_REGISTRO.match(texto or "")
    if m:
        codigo = f"{m.group(1).upper()}{m.group(2)}"
        if codigo in REGISTROS:
            registro = codigo
            if codigo == "C3":
                letra = _RE_LETRA_C3.match(m.group(3))
                especialidades = [letra.group(1).lower()] if letra else []
    return {
        "texto": texto,
        "registro": registro,
        "categoria": _categoria(ctg),
        "especialidades": especialidades,
        "resolucion": resol or None,
        "fecha": fecha or None,
        "estado": estado or None,
        "vigente": _es_vigente(estado),
    }


def declaracion_desde_inscripciones(inscripciones: list[dict], razon_social: str | None, hoy: date | None = None) -> dict | None:
    """Junta las inscripciones vigentes A1…C3 (una por registro, la mejor categoría) en una declaración DS 127."""
    mejores: dict[str, dict] = {}
    for ins in inscripciones:
        reg, cat = ins.get("registro"), ins.get("categoria")
        if not ins.get("vigente") or reg not in REGISTROS or cat not in CATEGORIAS:
            continue
        previa = mejores.get(reg)
        if previa is None or CATEGORIAS.index(cat) < CATEGORIAS.index(previa["categoria"]):
            mejores[reg] = {"registro": reg, "categoria": cat, "especialidades": list(ins.get("especialidades") or [])}
        elif reg == "C3":
            for e in ins.get("especialidades") or []:
                if e not in previa["especialidades"]:
                    previa["especialidades"].append(e)
    if not mejores:
        return None
    orden = list(REGISTROS)
    return {
        "razon_social": razon_social or "",
        "inscripciones": sorted(mejores.values(), key=lambda x: orden.index(x["registro"])),
        "certificado_n": "",
        # La consulta al RENAC hace las veces de certificado: vale 60 días desde hoy.
        "emitido": (hoy or date.today()).isoformat(),
        "fuente": "renac",
    }


def armar_perfil(rut: str, filas: list[dict], detalles: dict[int, list[list[str]]]) -> dict:
    """Arma el perfil desde las filas del listado y las fichas de rubros leídas (índice de fila → filas)."""
    perfil: dict[str, Any] = {
        "rut": rut,
        "nombre": None,
        "estado": "sin_inscripcion",
        "registros": [],
        "inscripciones": [],
        "declaracion": None,
        "fuente": RENAC_RUT_URL,
    }
    if not filas:
        perfil["mensaje"] = f"El RUT {rut} no registra inscripciones en el RENAC (MINVU)."
        return perfil

    perfil["nombre"] = (filas[0].get("celdas") or [None] * 3)[2] or None
    renac = []
    for i, f in enumerate(filas):
        rol, region, nombre, registro, estado = (list(f.get("celdas") or []) + [""] * 5)[:5]
        perfil["registros"].append({"rol": rol, "region": region, "registro": registro, "estado": estado})
        if REGISTRO_RENAC in (registro or "").upper():
            renac.append((i, f))
            perfil["nombre"] = nombre or perfil["nombre"]

    vigentes = [(i, f) for i, f in renac if _es_vigente((f.get("celdas") or [""] * 5)[4])]
    for i, _f in renac:
        perfil["inscripciones"].extend(parse_inscripcion(fila) for fila in detalles.get(i, []))

    if not renac:
        perfil["mensaje"] = f"El RUT {rut} figura en el portal del MINVU, pero no en el Registro Nacional de Contratistas."
    elif not vigentes:
        perfil["estado"] = "no_vigente"
        estados = ", ".join(sorted({(f.get("celdas") or [""] * 5)[4] for _i, f in renac}))
        perfil["mensaje"] = f"El RUT {rut} figura en el RENAC, pero su inscripción no está vigente ({estados})."
    else:
        perfil["estado"] = "vigente"
        rol, region = (vigentes[0][1].get("celdas") or [""] * 2)[:2]
        perfil["rol"], perfil["region"] = rol, region
        perfil["declaracion"] = declaracion_desde_inscripciones(perfil["inscripciones"], perfil["nombre"])
        if perfil["declaracion"] is None:
            perfil["mensaje"] = (
                f"El RUT {rut} tiene inscripción vigente en el RENAC, pero no se leyeron rubros A1…C3 vigentes: "
                "revísala en el portal y decláralos a mano."
            )
        else:
            regs = ", ".join(f"{x['registro']} {x['categoria']}" for x in perfil["declaracion"]["inscripciones"])
            perfil["mensaje"] = f"Inscripción vigente en el RENAC (rol {rol}, región {region}): {regs}."
    return perfil


# ------------------------------------------------------------------ scraping
async def _consultar_portal_async(rut_sin_dv: str) -> tuple[list[dict], dict[int, list[list[str]]]]:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await abrir_navegador(p)
        try:
            page = await browser.new_page()
            await page.goto(RENAC_RUT_URL, wait_until="networkidle", timeout=30000)
            await page.locator("#rut").fill(rut_sin_dv)
            async with page.expect_navigation(wait_until="networkidle", timeout=30000):
                await page.locator("input[value='Buscar']").click()
            await page.wait_for_selector("#Listable tbody", timeout=15000)
            filas = await page.evaluate(JS_FILAS_LISTADO)
            detalles: dict[int, list[list[str]]] = {}
            for i, f in enumerate(filas):
                if REGISTRO_RENAC not in ((f.get("celdas") or [""] * 4)[3] or "").upper() or not f.get("detalle"):
                    continue
                try:
                    await page.goto(BASE_URL + f["detalle"].lstrip("/"), wait_until="networkidle", timeout=30000)
                    detalles[i] = await page.evaluate(JS_RUBROS_DETALLE)
                except Exception:
                    detalles[i] = []  # la ficha es opcional: el listado ya dice si está vigente
            return filas, detalles
        finally:
            await browser.close()


def verificar_renac(rut: str, forzar_recarga: bool = False, consultar: Any = None) -> dict:
    """Consulta (con caché diaria) el RENAC para un RUT con dígito verificador y devuelve el perfil."""
    rut_norm = normalizar_y_validar_rut(rut)
    if not rut_norm:
        raise ValueError(f"RUT inválido: «{rut}». Usa formato chileno con dígito verificador (ej. 76.123.456-K).")
    if not forzar_recarga:
        cacheado = _cache_get(rut_norm)
        if cacheado is not None:
            return {**cacheado, "desde_cache": True}

    cuerpo = rut_norm.split("-")[0]  # el portal pide el RUT sin puntos ni dígito verificador
    try:
        filas, detalles = (consultar or (lambda r: asyncio.run(_consultar_portal_async(r))))(cuerpo)
    except Exception as exc:
        return {
            "rut": rut_norm,
            "nombre": None,
            "estado": "error",
            "registros": [],
            "inscripciones": [],
            "declaracion": None,
            "fuente": RENAC_RUT_URL,
            "mensaje": f"No se pudo consultar el RENAC para {rut_norm}: {exc}",
            "desde_cache": False,
        }
    perfil = armar_perfil(rut_norm, filas, detalles)
    # Una ficha de rubros que no cargó llega vacía: ese perfil está incompleto y no se guarda para el resto del día.
    if not any(f.get("detalle") and detalles.get(i) == [] for i, f in enumerate(filas)):
        _cache_put(rut_norm, perfil)
    return {**perfil, "desde_cache": False}
