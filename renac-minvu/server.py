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
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urljoin, urlparse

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
    # closing(): el "with" de sqlite3 solo confirma la transacción, no cierra el archivo.
    with closing(_db()) as con, con:
        fila = con.execute(
            "SELECT respuesta FROM perfiles_minvu WHERE rut = ? AND fecha = ?",
            (rut, date.today().isoformat()),
        ).fetchone()
    return fila[0] if fila else None


def guardar_cache(rut: str, respuesta: str) -> None:
    with closing(_db()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO perfiles_minvu (rut, fecha, respuesta) VALUES (?, ?, ?)",
            (rut, date.today().isoformat(), respuesta),
        )


# ------------------------------------------------------------------- utilidades
def validar_rut_sin_dv(raw_rut: str) -> str | None:
    """Devuelve el RUT si son solo números (6 a 8 dígitos, como exige el portal).
    [0-9] y no \\d: \\d también acepta dígitos Unicode como "７７５４４８２７"."""
    rut = raw_rut.strip()
    return rut if re.fullmatch(r"[0-9]{6,8}", rut) else None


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
async def consultar_portal(rut: str) -> tuple[str, bool]:
    """(respuesta, completa). completa=False si no se pudieron leer los rubros de
    algún registro vigente: la respuesta sirve, pero no se guarda en caché."""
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
                return f"El RUT {rut} NO registra inscripciones en el RENAC (MINVU).", True

            razon_social = filas[0]["celdas"][2]
            renac = [f for f in filas if REGISTRO_RENAC in f["celdas"][3].upper()]
            vigentes = [f for f in renac if _es_vigente(f["celdas"][4])]

            # Caso 2: aparece en el portal, pero sin RENAC vigente.
            if not vigentes:
                return (
                    f"El RUT {rut} ({razon_social}) figura en el portal del MINVU, "
                    "pero NO se encuentra vigente en el RENAC.",
                    True,
                )

            # Caso 1: inscrito y vigente → se agregan rol, región y rubros.
            detalles = []
            completa = True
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
                        else:
                            completa = False  # ficha sin tabla de rubros: ¿cambió el HTML?
                    except Exception:
                        # La ficha es opcional (el listado ya confirma la vigencia),
                        # pero sin rubros la respuesta no se cachea.
                        completa = False
                detalles.append(texto)

            return (
                f"El RUT {rut} ({razon_social}) SÍ registra inscripción en el RENAC "
                f"(MINVU): {' | '.join(detalles)}.",
                completa,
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
        respuesta, completa = await consultar_portal(rut_valido)
    except Exception as exc:
        # Los errores no se guardan en caché, para reintentar en la próxima consulta.
        return f"No se pudo consultar el portal MINVU para el RUT {rut_valido}: {exc}"

    # Tampoco una respuesta sin rubros por falla de la ficha: dejaría todo el día
    # al ofertante sin rubros en evaluar_licitaciones_minvu.
    if completa:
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
HOST_LICITACIONES = "proveedores-tecnicos.minvu.gob.cl"
MAX_PAGINAS = 3
MAX_LIMITE = 20
MAX_DESCARGAS_PARALELAS = 3  # fichas descargadas a la vez, para no saturar el portal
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
# Un código como "B 2" solo cuenta como rubro si una de estas palabras está cerca
# (VENTANA_RUBRO caracteres antes o después). Así no se confunde con "pasaje B 2"
# o "Lote C-1". La palabra suelta "registro" no basta: aparece en nombres de villas.
RE_CONTEXTO_RUBRO = re.compile(
    r"\brubros?\b|\bespecialidad|\bcategor[ií]a|Registro Nacional de Contratistas"
    r"|\bRENAC\b|\bD\.?\s*S\.?\s*(?:N[°º.]?\s*)?127\b",
    re.I,
)
VENTANA_RUBRO = 60
ORDINALES = {"primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4}
RE_CATEGORIA = re.compile(
    r"\b([1-4])\s*(?:ra|da|ta|a|ª|°|º)?\.?\s*categor[ií]a"
    r"|categor[ií]a\s*(?:N[°º.]?\s*)?([1-4])\b"
    r"|\b(primera|segunda|tercera|cuarta)\s+categor[ií]a"
    r"|categor[ií]a\s+(primera|segunda|tercera|cuarta)\b",
    re.I,
)
# Rubros del ofertante en la respuesta de verificar_renac_minvu, p. ej.
# "rubros: A-1 VIVIENDAS (cat. 4); B-2 OBRAS SANITARIAS (cat. 3) [NO VIGENTE]".
# Varios registros vigentes se separan con " | ".
RE_BLOQUE_RUBROS = re.compile(r"rubros:\s*(.*?)(?=\s\|\s|\.$|$)", re.S)
RE_CODIGO_RUBRO = re.compile(r"^([ABC])-?(\d)\b")
RE_CAT_RUBRO = re.compile(r"\(cat\.\s*(\d)\)")


def _texto_plano(fragmento: str) -> str:
    sin_tags = re.sub(r"<(script|style)\b.*?</\1>", " ", fragmento, flags=re.S | re.I)
    sin_tags = re.sub(r"<[^>]+>", " ", sin_tags)
    return re.sub(r"\s+", " ", html.unescape(sin_tags)).strip()


def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para filtrar por palabra clave."""
    base = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).lower()


def _url_permitida(url: str) -> bool:
    """Solo páginas https del portal de licitaciones del MINVU (nada de file://, ni otros sitios)."""
    partes = urlparse(url)
    return partes.scheme == "https" and partes.hostname == HOST_LICITACIONES


def _descargar(url: str) -> str:
    if not _url_permitida(url):
        raise ValueError(f"URL fuera del portal de licitaciones del MINVU: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode(resp.headers.get_content_charset() or "utf-8", "replace")


def _ajustar_limite(limite: int) -> int:
    return max(1, min(int(limite), MAX_LIMITE))


def _nota_limite(limite: int) -> str:
    ajustado = _ajustar_limite(limite)
    if ajustado == limite:
        return ""
    return f"\n(Nota: limite={limite} está fuera del rango 1-{MAX_LIMITE}; se usó {ajustado}.)"


def _fecha_cierre(cierre: str) -> datetime | None:
    """'dd-mm-aaaa [hh:mm[:ss]]' → datetime (hora local del equipo). Sin hora: fin del día."""
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", cierre.strip())
    if not m:
        return None
    d, mes, a, h, mi, s = m.groups()
    try:
        if h is None:
            return datetime(int(a), int(mes), int(d), 23, 59, 59)
        return datetime(int(a), int(mes), int(d), int(h), int(mi), int(s or 0))
    except ValueError:
        return None


def _esta_cerrada(cierre: str, ahora: datetime | None = None) -> bool:
    fecha = _fecha_cierre(cierre or "")
    return fecha is not None and fecha < (ahora or datetime.now())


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


def _leer_ficha_cache(id_licitacion: str) -> tuple[dict, str] | None:
    """(ficha, fecha de descarga ISO) o None."""
    with closing(_db_licitaciones()) as con, con:
        fila = con.execute(
            "SELECT ficha, descargada FROM requisitos_ds127 WHERE id = ?", (id_licitacion,)
        ).fetchone()
    return (json.loads(fila[0]), fila[1]) if fila else None


def _guardar_ficha_cache(id_licitacion: str, url: str, ficha: dict) -> None:
    with closing(_db_licitaciones()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO requisitos_ds127 (id, url, ficha, descargada)"
            " VALUES (?, ?, ?, ?)",
            (id_licitacion, url, json.dumps(ficha, ensure_ascii=False), date.today().isoformat()),
        )


def _ficha_util(ficha: dict) -> bool:
    """Una página de error o con otro formato deja los tres campos vacíos: no se cachea."""
    return any(ficha.get(c) for c in ("organismo", "cierre", "descripcion"))


def _ficha_cache_vigente(ficha: dict, descargada: str, hoy: date | None = None) -> bool:
    """Se reutiliza si se bajó hoy, o si ya estaba cerrada cuando se bajó (no cambiará).
    Las abiertas se vuelven a bajar una vez al día para ver prórrogas del cierre."""
    hoy = hoy or date.today()
    try:
        dia = date.fromisoformat(descargada)
    except ValueError:
        return False
    if dia >= hoy:
        return True
    cierre = _fecha_cierre(ficha.get("cierre") or "")
    return cierre is not None and cierre.date() < dia


# ------------------------------------------------------- extracción
def _extraer_requisitos(texto: str) -> dict:
    """Busca menciones a RENAC/DS 127, rubros y categorías en el texto de la ficha."""
    rubros: list[str] = []
    for m in RE_RUBRO.finditer(texto):
        ventana = texto[max(0, m.start() - VENTANA_RUBRO): m.end() + VENTANA_RUBRO]
        if not RE_CONTEXTO_RUBRO.search(ventana):
            continue
        rubro = f"{m.group(1).upper()}{m.group(2)}"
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


async def _obtener_ficha(item: dict, semaforo: asyncio.Semaphore | None = None) -> dict:
    """Ficha desde caché SQLite por ID; si no está (o está desactualizada), se descarga."""
    cacheada = _leer_ficha_cache(item["id"]) if item["id"] else None
    if cacheada and _ficha_cache_vigente(*cacheada):
        return cacheada[0]
    try:
        if semaforo is None:
            pagina = await asyncio.to_thread(_descargar, item["url"])
        else:
            async with semaforo:
                pagina = await asyncio.to_thread(_descargar, item["url"])
    except Exception:
        if cacheada:
            return cacheada[0]  # mejor la ficha anterior que nada
        raise
    ficha = _parsear_ficha(pagina, item["url"])
    ficha["id"] = ficha["id"] or item["id"]
    if not _ficha_util(ficha):
        if cacheada:
            return cacheada[0]
        return ficha  # se usa esta vez, pero no se guarda: se reintenta en la próxima consulta
    if ficha["id"]:
        _guardar_ficha_cache(ficha["id"], item["url"], ficha)
    return ficha


def _parsear_listado(pagina: str) -> list[dict]:
    items = []
    for articulo in RE_ARTICULO.findall(pagina):
        titulo = RE_TITULO.search(articulo)
        if not titulo:
            continue
        url = urljoin(LICITACIONES_URL, html.unescape(titulo.group(1)))
        if not _url_permitida(url):
            continue  # link fuera del portal: no se descarga ni se muestra
        extracto = RE_EXTRACTO.search(articulo)
        texto_extracto = _texto_plano(extracto.group(1)) if extracto else ""
        m_id = RE_ID.search(texto_extracto)
        items.append({
            "url": url,
            "nombre": _texto_plano(titulo.group(2)),
            "id": m_id.group(1) if m_id else "",
            "extracto": texto_extracto,
        })
    return items


class FormatoPortalCambiado(RuntimeError):
    pass


async def _obtener_licitaciones(palabra_clave: str, limite: int) -> list[dict]:
    """Últimas licitaciones (en el orden del portal), filtradas solo por palabra clave."""
    limite = _ajustar_limite(limite)
    clave = _normalizar(palabra_clave.strip())
    semaforo = asyncio.Semaphore(MAX_DESCARGAS_PARALELAS)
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
        listado = _parsear_listado(pagina)
        if n == 1 and not listado:
            # El portal siempre publica licitaciones: una página 1 sin ninguna
            # reconocible es un cambio de formato, no "no hay resultados".
            raise FormatoPortalCambiado(
                "no se reconoció ninguna licitación en el listado; "
                "es posible que el portal haya cambiado su formato"
            )
        items = [i for i in listado if i["url"] not in vistos]
        if not items:
            break
        vistos.update(i["url"] for i in items)

        coincide = [True] * len(items)
        if clave:
            # Si no aparece en el listado, puede estar en la descripción u organismo
            # de la ficha: se revisan en paralelo (y quedan en caché).
            async def en_ficha(item: dict) -> bool:
                try:
                    ficha = await _obtener_ficha(item, semaforo)
                except Exception:
                    return False
                return clave in _normalizar(f"{ficha['organismo']} {ficha['descripcion']}")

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
        if len(resultado) >= limite:
            break

    async def completar(item: dict) -> dict:
        try:
            ficha = await _obtener_ficha(item, semaforo)
        except Exception:
            ficha = {"id": item["id"], "organismo": "", "cierre": "", "descripcion": "",
                     "mercado_publico": "", "url": item["url"], "requisitos": None}
        return {**ficha, "nombre": item["nombre"], "id": ficha["id"] or item["id"]}

    return list(await asyncio.gather(*(completar(i) for i in resultado)))


def _linea_licitacion(lic: dict, ahora: datetime | None = None) -> str:
    partes = [f"{lic['id'] or 's/ID'} · {lic['nombre']}"]
    if lic["organismo"]:
        partes.append(lic["organismo"])
    cierre = f"cierre: {lic['cierre'] or 'no informado'}"
    if _esta_cerrada(lic["cierre"], ahora):
        cierre += " [Cerrada]"
    partes.append(cierre)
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
    nota = _nota_limite(limite)
    if not licitaciones:
        return f"No se encontraron licitaciones recientes del MINVU{filtro}.{nota}"
    lineas = [f"{n}. {_linea_licitacion(l)}" for n, l in enumerate(licitaciones, 1)]
    return f"Últimas licitaciones MINVU{filtro}:\n" + "\n".join(lineas) + nota


# ------------------------------------------------------------- evaluación
def _rubros_ofertante(respuesta_renac: str) -> dict[str, int | None]:
    """Rubros vigentes del ofertante → categoría (1 = la más alta; None si no se informa).
    Si un rubro aparece en varios registros, se queda la mejor categoría."""
    rubros: dict[str, int | None] = {}
    for bloque in RE_BLOQUE_RUBROS.findall(respuesta_renac):
        for parte in bloque.split(";"):
            parte = parte.strip()
            codigo = RE_CODIGO_RUBRO.match(parte)
            if not codigo or parte.endswith("]"):  # "[NO VIGENTE]" lo agrega _describir_rubros
                continue
            rubro = f"{codigo.group(1)}{codigo.group(2)}"
            m_cat = RE_CAT_RUBRO.search(parte)
            cat = int(m_cat.group(1)) if m_cat else None
            previa = rubros.get(rubro)
            if rubro not in rubros or (cat is not None and (previa is None or cat < previa)):
                rubros[rubro] = cat
    return rubros


def _etiquetar(lic: dict, estado: str, rubros_ofertante: dict[str, int | None]) -> str:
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
    if not rubros_ofertante:
        # Vigente, pero no se pudieron leer sus rubros: no se puede afirmar una brecha.
        return f"[Revisar bases] (pide {', '.join(exigidos)}; no se pudieron leer los rubros del ofertante)"

    comunes = [r for r in exigidos if r in rubros_ofertante]
    if not comunes:
        return f"[Brecha de rubro] (pide {', '.join(exigidos)})"
    etiqueta = f"[Rubro coincide] ({', '.join(comunes)})"
    categorias_ofertante = [rubros_ofertante[r] for r in comunes if rubros_ofertante[r] is not None]
    if req["categorias"] and categorias_ofertante:
        # 1ª es la categoría más alta: el ofertante cumple si su cat. ≤ la exigida.
        exigida = max(req["categorias"])
        mejor = min(categorias_ofertante)
        if mejor > exigida:
            etiqueta += f" — categoría exigida {exigida}ª, ofertante {mejor}ª: revisar bases"
    return etiqueta


def _estado_ofertante(respuesta_renac: str) -> str:
    if "SÍ registra inscripción" in respuesta_renac:
        return "vigente"
    if "NO se encuentra vigente" in respuesta_renac:
        return "no_vigente"
    if "NO registra inscripciones" in respuesta_renac:
        return "no_inscrito"
    return "error"


def _clase_etiqueta(etiqueta: str) -> str:
    """Tipo de etiqueta, para que una interfaz la pinte sin parsear el texto."""
    for prefijo, clase in (
        ("[Rubro coincide]", "coincide"),
        ("[Brecha de rubro]", "brecha"),
        ("[Revisar bases]", "revisar"),
        ("[No inscrito en RENAC]", "no_inscrito"),
        ("[RENAC no vigente]", "no_vigente"),
    ):
        if etiqueta.startswith(prefijo):
            return clase
    return "sin_estado"


async def evaluar_estructurado(rut: str, palabra_clave: str = "", limite: int = 5) -> dict:
    """Lo mismo que evaluar_licitaciones_minvu, como datos (lo usa cli.py para el frontend)."""
    if validar_rut_sin_dv(rut) is None:
        return {"error": MENSAJE_RUT}
    # Paso 1: estado real del ofertante en el RENAC.
    estado_renac = await verificar_renac_minvu(rut)
    estado = _estado_ofertante(estado_renac)
    rubros = _rubros_ofertante(estado_renac) if estado == "vigente" else {}
    resultado = {
        "rut": rut.strip(),
        "estado": estado,
        "estado_texto": estado_renac,
        "rubros": rubros,
        "palabra_clave": palabra_clave.strip(),
        "limite": _ajustar_limite(limite),
        "nota_limite": _nota_limite(limite).strip(),
        "licitaciones": [],
        "error_licitaciones": None,
    }
    # Paso 2 y 3: mismas licitaciones que buscar_licitaciones_minvu, con ficha (caché).
    try:
        licitaciones = await _obtener_licitaciones(palabra_clave, limite)
    except Exception as exc:
        resultado["error_licitaciones"] = f"No se pudo consultar el portal de licitaciones del MINVU: {exc}"
        return resultado
    # Paso 4: etiquetar todas, sin excluir ninguna.
    for lic in licitaciones:
        etiqueta = _etiquetar(lic, estado, rubros)
        resultado["licitaciones"].append({
            "id": lic["id"],
            "nombre": lic["nombre"],
            "organismo": lic["organismo"],
            "cierre": lic["cierre"],
            "cerrada": _esta_cerrada(lic["cierre"]),
            "descripcion": lic["descripcion"],
            "url": lic["url"],
            "mercado_publico": lic.get("mercado_publico", ""),
            "etiqueta": etiqueta,
            "clase": _clase_etiqueta(etiqueta),
            "linea": _linea_licitacion(lic),
        })
    return resultado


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
    r = await evaluar_estructurado(rut, palabra_clave, limite)
    if "error" in r:
        return r["error"]
    cabeza = f"Estado RENAC:\n{r['estado_texto']}\n\nLicitaciones evaluadas:\n"
    if r["error_licitaciones"]:
        return cabeza + r["error_licitaciones"]
    if r["licitaciones"]:
        bloque = "\n".join(
            f"{n}. {l['etiqueta']} {l['linea']}" for n, l in enumerate(r["licitaciones"], 1)
        )
    else:
        filtro = f" con «{palabra_clave.strip()}»" if palabra_clave.strip() else ""
        bloque = f"No se encontraron licitaciones recientes del MINVU{filtro}."
    return cabeza + bloque + _nota_limite(limite)


if __name__ == "__main__":
    mcp.run()
