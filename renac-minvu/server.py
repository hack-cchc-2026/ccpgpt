"""MCP: verificación de inscripción en el RENAC (MINVU, DS 127/1977).

Consulta directamente el portal público del MINVU con Chromium (Playwright).
No usa tickets, .env ni APIs externas. Cachea las respuestas por RUT y día
en un SQLite local (renac_cache.db, tabla perfiles_minvu).

También lista y evalúa las últimas licitaciones publicadas en
proveedores-tecnicos.minvu.gob.cl; las fichas se cachean por ID de licitación
en la misma base (tabla requisitos_ds127).
"""

import asyncio
import html
import json
import re
import sqlite3
import unicodedata
import urllib.request
from datetime import date
from pathlib import Path
from typing import Annotated
from urllib.parse import urljoin

from mcp.server.fastmcp import FastMCP
from playwright.async_api import async_playwright
from pydantic import Field

mcp = FastMCP("renac-minvu")

BASE_URL = "https://appregistrostecnicos.minvu.cl/"
MINVU_RUT_URL = urljoin(BASE_URL, "INFORMACIONLINEAd.ASPX?CONSULTA=RUT")
REGISTRO_RENAC = "REGISTRO NACIONAL DE CONTRATISTAS"

MENSAJE_RUT = "Escribe tu RUT sin puntos ni dígito verificador (ejemplo: 99579630)."

DB_PATH = Path(__file__).resolve().parent / "renac_cache.db"

# Filas del listado #Listable (DataTables). Se fuerza "Todos" para no perder
# filas por la paginación. Cada fila: Rol | Región | Nombre | Registro | Estado.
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


# ---------------------------------------------------------------- caché SQLite
def _db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS perfiles_minvu ("
        " rut TEXT NOT NULL,"
        " fecha TEXT NOT NULL,"
        " respuesta TEXT NOT NULL,"
        " PRIMARY KEY (rut, fecha))"
    )
    return con


def leer_cache(rut: str) -> str | None:
    with _db() as con:
        fila = con.execute(
            "SELECT respuesta FROM perfiles_minvu WHERE rut = ? AND fecha = ?",
            (rut, date.today().isoformat()),
        ).fetchone()
    return fila[0] if fila else None


def guardar_cache(rut: str, respuesta: str) -> None:
    with _db() as con:
        con.execute(
            "INSERT OR REPLACE INTO perfiles_minvu (rut, fecha, respuesta) VALUES (?, ?, ?)",
            (rut, date.today().isoformat(), respuesta),
        )


# ------------------------------------------------------------------- utilidades
def validar_rut_sin_dv(raw_rut: str) -> str | None:
    """Devuelve el RUT si son solo números (6 a 8 dígitos, como exige el portal)."""
    rut = raw_rut.strip()
    return rut if re.fullmatch(r"\d{6,8}", rut) else None


def _es_vigente(estado: str) -> bool:
    # Comparación exacta: "NO VIGENTE" no debe contar como vigente.
    return estado.strip().upper() == "VIGENTE"


def _describir_rubros(rubros: list[list[str]]) -> str:
    partes = []
    for inscripcion, ctg, _resol, _fecha, estado in rubros:
        texto = f"{inscripcion} (cat. {ctg})" if ctg else inscripcion
        if not _es_vigente(estado):
            texto += f" [{estado or 'sin estado'}]"
        partes.append(texto)
    return "; ".join(partes)


# ------------------------------------------------------------------ scraping
async def consultar_portal(rut: str) -> str:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.goto(MINVU_RUT_URL, wait_until="networkidle", timeout=30000)
            await page.locator("#rut").fill(rut)
            async with page.expect_navigation(wait_until="networkidle", timeout=30000):
                await page.locator("input[value='Buscar']").click()
            await page.wait_for_selector("#Listable tbody", timeout=15000)

            filas = await page.evaluate(JS_FILAS_LISTADO)

            # Caso 3: el portal responde "Ningún dato disponible…".
            if not filas:
                return f"El RUT {rut} NO registra inscripciones en el RENAC (MINVU)."

            razon_social = filas[0]["celdas"][2]
            renac = [f for f in filas if REGISTRO_RENAC in f["celdas"][3].upper()]
            vigentes = [f for f in renac if _es_vigente(f["celdas"][4])]

            # Caso 2: aparece en el portal, pero sin RENAC vigente.
            if not vigentes:
                return (
                    f"El RUT {rut} ({razon_social}) figura en el portal del MINVU, "
                    "pero NO se encuentra vigente en el RENAC."
                )

            # Caso 1: inscrito y vigente → se agregan rol, región y rubros.
            detalles = []
            for fila in vigentes:
                rol, region, nombre, _registro, estado = fila["celdas"]
                razon_social = nombre or razon_social
                texto = f"{estado.upper()}, rol {rol}, región {region}"
                if fila["detalle"]:
                    try:
                        await page.goto(
                            urljoin(BASE_URL, fila["detalle"]),
                            wait_until="networkidle",
                            timeout=30000,
                        )
                        rubros = await page.evaluate(JS_RUBROS_DETALLE)
                        if rubros:
                            texto += f"; rubros: {_describir_rubros(rubros)}"
                    except Exception:
                        pass  # la ficha es opcional; el listado ya confirma la vigencia
                detalles.append(texto)

            return (
                f"El RUT {rut} ({razon_social}) SÍ registra inscripción en el RENAC "
                f"(MINVU): {' | '.join(detalles)}."
            )
        finally:
            await browser.close()


# ----------------------------------------------------------------------- tool
@mcp.tool(description=MENSAJE_RUT)
async def verificar_renac_minvu(
    rut: Annotated[str, Field(description=MENSAJE_RUT)],
) -> str:
    rut_valido = validar_rut_sin_dv(rut)
    if rut_valido is None:
        return MENSAJE_RUT

    cacheada = leer_cache(rut_valido)
    if cacheada:
        return cacheada

    try:
        respuesta = await consultar_portal(rut_valido)
    except Exception as exc:
        # Los errores no se guardan en caché, para reintentar en la próxima consulta.
        return f"No se pudo consultar el portal MINVU para el RUT {rut_valido}: {exc}"

    guardar_cache(rut_valido, respuesta)
    return respuesta


# ============================================================================
# Licitaciones MINVU (portal público proveedores-tecnicos.minvu.gob.cl)
# ============================================================================
# Estructura verificada en vivo:
#   Listado  → <article id="post-N"> con <h2 class="entry-title"><a href=LINK>NOMBRE</a>
#              y un extracto en .post-content-inner (suele venir truncado).
#   Ficha    → dentro de .entry-content: "Licitación ID: X", "Responsable de esta
#              licitación: ORG", "Fecha de Cierre: dd-mm-aaaa hh:mm:ss", "Descripción: …"
#              y el botón "Ver oferta en Mercado Público". El marcado del ID varía
#              entre fichas, por eso se extrae por texto y no por selector.
LICITACIONES_URL = "https://proveedores-tecnicos.minvu.gob.cl/ultimas-licitaciones-2/"
LICITACIONES_PAGINA = LICITACIONES_URL + "page/{n}/?et_blog"
MAX_PAGINAS = 3
MAX_LIMITE = 20
USER_AGENT = "Mozilla/5.0 (renac-minvu-tool)"

RE_ARTICULO = re.compile(r'<article id="post-\d+".*?</article>', re.S)
RE_TITULO = re.compile(r'<h2 class="entry-title">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)
RE_EXTRACTO = re.compile(r'class="post-content-inner">(.*?)</div>', re.S)
RE_ID = re.compile(r"Licitaci[oó]n ID:\s*([0-9A-Za-z]+(?:-[0-9A-Za-z]+)+)")
RE_RESPONSABLE = re.compile(
    r"Responsable de esta licitaci[oó]n\s*:\s*(.+?)\s*(?=Fecha de Cierre|Caracter[ií]sticas|$)"
)
RE_CIERRE = re.compile(r"Fecha de Cierre:\s*(\d{1,2}-\d{1,2}-\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)")
RE_DESCRIPCION = re.compile(
    r"Descripci[oó]n:\s*(.+?)\s*(?=Tipo de licitaci[oó]n|Organismo demandante|$)"
)
RE_MERCADO = re.compile(r'href="(https://www\.mercadopublico\.cl/[^"]+)"')

# Requisitos DS 127 / RENAC (solo regex, sin LLM).
RE_RENAC = re.compile(
    r"\bRENAC\b|Registro Nacional de Contratistas|\bD\.?\s*S\.?\s*(?:N[°º.]?\s*)?127\b",
    re.I,
)
RE_RUBRO = re.compile(r"\b([ABC])\s?[-.]?\s?([1-9])\b")
RE_CONTEXTO_RUBRO = re.compile(r"rubro|registro|especialidad|categor[ií]a", re.I)
ORDINALES = {"primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4}
RE_CATEGORIA = re.compile(
    r"\b([1-4])\s*(?:ra|da|ta|a|ª|°|º)?\.?\s*categor[ií]a"
    r"|categor[ií]a\s*(?:N[°º.]?\s*)?([1-4])\b"
    r"|\b(primera|segunda|tercera|cuarta)\s+categor[ií]a"
    r"|categor[ií]a\s+(primera|segunda|tercera|cuarta)\b",
    re.I,
)
# Rubros vigentes del ofertante en la respuesta de verificar_renac_minvu,
# p. ej. "A-1 VIVIENDAS (cat. 4)" o "B-2 OBRAS SANITARIAS (cat. 3) [NO VIGENTE]".
RE_RUBRO_OFERTANTE = re.compile(r"\b([ABC])-?(\d)\b[^;(]*\(cat\.\s*(\d)\)([^;.]*)")


def _texto_plano(fragmento: str) -> str:
    sin_tags = re.sub(r"<(script|style)\b.*?</\1>", " ", fragmento, flags=re.S | re.I)
    sin_tags = re.sub(r"<[^>]+>", " ", sin_tags)
    return re.sub(r"\s+", " ", html.unescape(sin_tags)).strip()


def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para filtrar por palabra clave."""
    base = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).lower()


def _descargar(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode(resp.headers.get_content_charset() or "utf-8", "replace")


# ------------------------------------------------- caché de fichas (SQLite)
def _db_licitaciones() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS requisitos_ds127 ("
        " id TEXT PRIMARY KEY,"
        " url TEXT NOT NULL,"
        " ficha TEXT NOT NULL,"  # JSON con los campos extraídos de la ficha
        " descargada TEXT NOT NULL)"
    )
    return con


def _leer_ficha_cache(id_licitacion: str) -> dict | None:
    with _db_licitaciones() as con:
        fila = con.execute(
            "SELECT ficha FROM requisitos_ds127 WHERE id = ?", (id_licitacion,)
        ).fetchone()
    return json.loads(fila[0]) if fila else None


def _guardar_ficha_cache(id_licitacion: str, url: str, ficha: dict) -> None:
    with _db_licitaciones() as con:
        con.execute(
            "INSERT OR REPLACE INTO requisitos_ds127 (id, url, ficha, descargada)"
            " VALUES (?, ?, ?, ?)",
            (id_licitacion, url, json.dumps(ficha, ensure_ascii=False), date.today().isoformat()),
        )


# ------------------------------------------------------- extracción
def _extraer_requisitos(texto: str) -> dict:
    """Busca menciones a RENAC/DS 127, rubros y categorías en el texto de la ficha."""
    rubros: list[str] = []
    if RE_RENAC.search(texto) or RE_CONTEXTO_RUBRO.search(texto):
        for letra, num in RE_RUBRO.findall(texto):
            rubro = f"{letra.upper()}{num}"
            if rubro not in rubros:
                rubros.append(rubro)
    categorias: list[int] = []
    for m in RE_CATEGORIA.finditer(texto):
        valor = next(g for g in m.groups() if g)
        cat = int(valor) if valor.isdigit() else ORDINALES[valor.lower()]
        if cat not in categorias:
            categorias.append(cat)
    return {
        "menciona_renac": bool(RE_RENAC.search(texto)),
        "rubros": rubros,
        "categorias": sorted(categorias),
    }


def _parsear_ficha(pagina: str, url: str) -> dict:
    inicio = pagina.find('class="entry-content"')
    fin = pagina.find("<!-- .entry-content -->", inicio)
    zona = pagina[inicio:fin] if inicio != -1 and fin != -1 else pagina
    texto = _texto_plano(zona)

    def campo(regex: re.Pattern) -> str:
        m = regex.search(texto)
        return m.group(1).strip().rstrip(".") if m else ""

    mercado = RE_MERCADO.search(zona)
    return {
        "id": campo(RE_ID),
        "organismo": campo(RE_RESPONSABLE),
        "cierre": campo(RE_CIERRE),
        "descripcion": campo(RE_DESCRIPCION),
        "mercado_publico": html.unescape(mercado.group(1)) if mercado else "",
        "url": url,
        "requisitos": _extraer_requisitos(texto),
    }


async def _obtener_ficha(item: dict) -> dict:
    """Ficha desde caché SQLite por ID; si no está, se descarga una sola vez."""
    if item["id"]:
        cacheada = _leer_ficha_cache(item["id"])
        if cacheada:
            return cacheada
    pagina = await asyncio.to_thread(_descargar, item["url"])
    ficha = _parsear_ficha(pagina, item["url"])
    ficha["id"] = ficha["id"] or item["id"]
    if ficha["id"]:
        _guardar_ficha_cache(ficha["id"], item["url"], ficha)
    return ficha


def _parsear_listado(pagina: str) -> list[dict]:
    items = []
    for articulo in RE_ARTICULO.findall(pagina):
        titulo = RE_TITULO.search(articulo)
        if not titulo:
            continue
        extracto = RE_EXTRACTO.search(articulo)
        texto_extracto = _texto_plano(extracto.group(1)) if extracto else ""
        m_id = RE_ID.search(texto_extracto)
        items.append({
            "url": titulo.group(1),
            "nombre": _texto_plano(titulo.group(2)),
            "id": m_id.group(1) if m_id else "",
            "extracto": texto_extracto,
        })
    return items


async def _obtener_licitaciones(palabra_clave: str, limite: int) -> list[dict]:
    """Últimas licitaciones (en el orden del portal), filtradas solo por palabra clave."""
    limite = max(1, min(int(limite), MAX_LIMITE))
    clave = _normalizar(palabra_clave.strip())
    resultado: list[dict] = []
    vistos: set[str] = set()

    for n in range(1, MAX_PAGINAS + 1):
        url = LICITACIONES_URL if n == 1 else LICITACIONES_PAGINA.format(n=n)
        try:
            pagina = await asyncio.to_thread(_descargar, url)
        except Exception:
            if n == 1:
                raise
            break
        items = [i for i in _parsear_listado(pagina) if i["url"] not in vistos]
        if not items:
            break
        vistos.update(i["url"] for i in items)

        coincide = [True] * len(items)
        if clave:
            # Si no aparece en el listado, puede estar en la descripción u organismo
            # de la ficha: se revisan en paralelo (y quedan en caché).
            async def en_ficha(item: dict) -> bool:
                async with semaforo:
                    try:
                        ficha = await _obtener_ficha(item)
                    except Exception:
                        return False
                return clave in _normalizar(f"{ficha['organismo']} {ficha['descripcion']}")

            semaforo = asyncio.Semaphore(6)
            en_listado = [
                clave in _normalizar(f"{i['nombre']} {i['id']} {i['extracto']}") for i in items
            ]
            revisadas = await asyncio.gather(
                *(en_ficha(i) for i, ok in zip(items, en_listado) if not ok)
            )
            it = iter(revisadas)
            coincide = [ok or next(it) for ok in en_listado]

        for item, ok in zip(items, coincide):
            if not ok:
                continue
            resultado.append(item)
            if len(resultado) >= limite:
                break
        if len(resultado) >= limite or not clave:
            break

    async def completar(item: dict) -> dict:
        try:
            ficha = await _obtener_ficha(item)
        except Exception:
            ficha = {"id": item["id"], "organismo": "", "cierre": "", "descripcion": "",
                     "mercado_publico": "", "url": item["url"], "requisitos": None}
        return {**ficha, "nombre": item["nombre"], "id": ficha["id"] or item["id"]}

    return list(await asyncio.gather(*(completar(i) for i in resultado)))


def _linea_licitacion(lic: dict) -> str:
    partes = [f"{lic['id'] or 's/ID'} · {lic['nombre']}"]
    if lic["organismo"]:
        partes.append(lic["organismo"])
    partes.append(f"cierre: {lic['cierre'] or 'no informado'}")
    partes.append(lic["url"])
    return " — ".join(partes)


@mcp.tool(
    description=(
        "Lista las últimas licitaciones publicadas por el MINVU (ID, nombre, organismo, "
        "fecha de cierre y link). Filtra solo por palabra clave, nunca por rubro ni categoría."
    )
)
async def buscar_licitaciones_minvu(
    palabra_clave: Annotated[str, Field(description="Texto a buscar (opcional).")] = "",
    limite: Annotated[int, Field(description="Cantidad máxima de licitaciones (1-20).")] = 5,
) -> str:
    try:
        licitaciones = await _obtener_licitaciones(palabra_clave, limite)
    except Exception as exc:
        return f"No se pudo consultar el portal de licitaciones del MINVU: {exc}"

    filtro = f" con «{palabra_clave.strip()}»" if palabra_clave.strip() else ""
    if not licitaciones:
        return f"No se encontraron licitaciones recientes del MINVU{filtro}."
    lineas = [f"{n}. {_linea_licitacion(l)}" for n, l in enumerate(licitaciones, 1)]
    return f"Últimas licitaciones MINVU{filtro}:\n" + "\n".join(lineas)


# ------------------------------------------------------------- evaluación
def _rubros_ofertante(respuesta_renac: str) -> dict[str, int]:
    """Rubros vigentes del ofertante → categoría (1 = la más alta)."""
    rubros = {}
    for letra, num, cat, resto in RE_RUBRO_OFERTANTE.findall(respuesta_renac):
        if "[" in resto:  # marcado como no vigente por _describir_rubros
            continue
        rubros[f"{letra}{num}"] = int(cat)
    return rubros


def _etiquetar(lic: dict, estado: str, rubros_ofertante: dict[str, int]) -> str:
    if estado == "no_inscrito":
        return "[No inscrito en RENAC]"
    if estado == "no_vigente":
        return "[RENAC no vigente]"
    if estado == "error":
        return "[Estado RENAC no disponible]"

    req = lic.get("requisitos")
    if not req:
        return "[Revisar bases] (ficha no disponible)"
    exigidos = req["rubros"]
    if not exigidos:
        motivo = "menciona RENAC/DS 127 sin rubro" if req["menciona_renac"] else "la ficha no indica rubro"
        return f"[Revisar bases] ({motivo})"

    comunes = [r for r in exigidos if r in rubros_ofertante]
    if not comunes:
        return f"[Brecha de rubro] (pide {', '.join(exigidos)})"
    etiqueta = f"[Rubro coincide] ({', '.join(comunes)})"
    if req["categorias"]:
        # 1ª es la categoría más alta: el ofertante cumple si su cat. ≤ la exigida.
        exigida = max(req["categorias"])
        mejor = min(rubros_ofertante[r] for r in comunes)
        if mejor > exigida:
            etiqueta += f" — categoría exigida {exigida}ª, ofertante {mejor}ª: revisar bases"
    return etiqueta


@mcp.tool(
    description=(
        "Evalúa las últimas licitaciones del MINVU para un RUT (sin puntos ni dígito "
        "verificador): verifica su RENAC y etiqueta cada licitación sin ocultar ninguna."
    )
)
async def evaluar_licitaciones_minvu(
    rut: Annotated[str, Field(description=MENSAJE_RUT)],
    palabra_clave: Annotated[str, Field(description="Texto a buscar (opcional).")] = "",
    limite: Annotated[int, Field(description="Cantidad máxima de licitaciones (1-20).")] = 5,
) -> str:
    # Paso 1: estado real del ofertante en el RENAC.
    if validar_rut_sin_dv(rut) is None:
        return MENSAJE_RUT
    estado_renac = await verificar_renac_minvu(rut)
    if "SÍ registra inscripción" in estado_renac:
        estado = "vigente"
    elif "NO se encuentra vigente" in estado_renac:
        estado = "no_vigente"
    elif "NO registra inscripciones" in estado_renac:
        estado = "no_inscrito"
    else:
        estado = "error"
    rubros = _rubros_ofertante(estado_renac) if estado == "vigente" else {}

    # Paso 2 y 3: mismas licitaciones que buscar_licitaciones_minvu, con ficha (caché).
    try:
        licitaciones = await _obtener_licitaciones(palabra_clave, limite)
    except Exception as exc:
        return (
            f"Estado RENAC:\n{estado_renac}\n\nLicitaciones evaluadas:\n"
            f"No se pudo consultar el portal de licitaciones del MINVU: {exc}"
        )

    # Paso 4: etiquetar todas, sin excluir ninguna.
    if licitaciones:
        lineas = [
            f"{n}. {_etiquetar(l, estado, rubros)} {_linea_licitacion(l)}"
            for n, l in enumerate(licitaciones, 1)
        ]
        bloque = "\n".join(lineas)
    else:
        filtro = f" con «{palabra_clave.strip()}»" if palabra_clave.strip() else ""
        bloque = f"No se encontraron licitaciones recientes del MINVU{filtro}."

    return f"Estado RENAC:\n{estado_renac}\n\nLicitaciones evaluadas:\n{bloque}"


if __name__ == "__main__":
    mcp.run()
