import asyncio
import io
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
from pypdf import PdfReader

load_dotenv()

mcp = FastMCP("mercado-publico")

MP_BASE = "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
MP_TICKET = os.environ.get("MP_TICKET", "").strip()
MOP_PORTAL = "https://certificadosproveedores.mop.gob.cl/"
CACHE_DB = Path(__file__).with_name("licitaciones_cache.db")


# ---------------------------------------------------------------------------
# Caché SQLite de requisitos DS 75 (una fila por código de licitación)
# ---------------------------------------------------------------------------

def _cache_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(CACHE_DB)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS requisitos_ds75 (
               codigo         TEXT PRIMARY KEY,
               nombre         TEXT,
               registro       TEXT,
               especialidades TEXT,  -- lista JSON
               categoria      TEXT,
               analizado_en   TEXT
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS perfiles_mop (
               rut            TEXT PRIMARY KEY,
               fecha_consulta TEXT,  -- YYYY-MM-DD
               perfil         TEXT   -- JSON (ver _consultar_portal_mop)
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS resumen_bases (
               codigo       TEXT PRIMARY KEY,
               resumen_json TEXT,  -- JSON (ver _procesar_bases)
               updated_at   TEXT
           )"""
    )
    return conn


def _perfil_cache_get(rut: str) -> dict | None:
    """Perfil MOP del RUT solo si se consultó hoy."""
    with _cache_conn() as conn:
        row = conn.execute(
            "SELECT perfil FROM perfiles_mop WHERE rut = ? AND fecha_consulta = ?",
            (rut, datetime.now().date().isoformat()),
        ).fetchone()
    conn.close()
    return json.loads(row[0]) if row else None


def _perfil_cache_put(rut: str, perfil: dict) -> None:
    with _cache_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO perfiles_mop VALUES (?, ?, ?)",
            (rut, datetime.now().date().isoformat(), json.dumps(perfil, ensure_ascii=False)),
        )
    conn.close()


# ---------------------------------------------------------------------------
# Parser del PDF del certificado de vigencia MOP.
# Formato real (certificadosproveedores.mop.gob.cl, dic-2026):
#   "... mantiene una inscripción VIGENTE como CONTRATISTA OBRA MAYOR en el Registro ..."
#   "ESPECIALIDADES Y CATEGORÍAS VIGENTES 8 especialidades informadas"
#   "ESPECIALIDAD DESCRIPCIÓN CATEGORÍA"
#   "1.O.C. Obras de Movimiento de Tierra Segunda"
#   "CAPACIDAD ECONÓMICA REGISTRADA\n148.218 U.T.M."
#   "VÁLIDO HASTA\n18-01-2027"
# ---------------------------------------------------------------------------

_CAT_PALABRA = {"primera": "1ra", "segunda": "2da", "tercera": "3ra", "1ra": "1ra", "2da": "2da", "3ra": "3ra"}
_RANGO_CATEGORIA = {"1ra Superior": 5, "1ra": 4, "2da": 3, "3ra A": 2, "3ra": 1, "3ra B": 1}

_RE_PDF_CODIGO = re.compile(r"^\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*(?=\s)")
_RE_PDF_FILA = re.compile(
    r"^(?P<codigo>\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*)\s+(?P<desc>.*?)\s+"
    r"(?P<cat>Primera|Segunda|Tercera|1ra|2da|3ra)(?:\s+(?P<sub>Superior|[AB]))?$",
    re.I,
)


def _clave_especialidad(codigo: str) -> str:
    """'1.O.C.' / '1 O.C.' / '1 OC' -> '1OC' para comparar."""
    return re.sub(r"[^0-9A-Z]", "", codigo.upper())


def _normalizar_registro(texto: str) -> str | None:
    t = texto.lower()
    if "consultor" in t:
        return "Consultores"
    if "mayor" in t:
        return "Obras Mayores"
    if "menor" in t:
        return "Obras Menores"
    return None


def parse_certificado_mop(texto: str) -> dict:
    """Extrae registro, estado, vigencia y especialidades del texto del PDF del certificado MOP."""
    plano = re.sub(r"\s+", " ", texto)
    m_ins = re.search(r"inscripci[oó]n (\w+) como (.+?) en el Registro", plano, re.I)
    m_num = re.search(r"CERTIFICADO N° ([\d.]+)", plano)
    m_hasta = re.search(r"V[ÁA]LIDO HASTA (\d{2}-\d{2}-\d{4})", plano)
    m_emit = re.search(r"EMITIDO (\d{2}-\d{2}-\d{4})", plano)
    m_cap = re.search(r"CAPACIDAD ECON[ÓO]MICA REGISTRADA ([\d.,]+ U\.T\.M\.)", plano)
    m_total = re.search(r"(\d+) especialidad(?:es)? informadas?", plano, re.I)

    # Tabla: líneas entre el encabezado y "CAPACIDAD ECONÓMICA". Una fila puede venir partida
    # en varias líneas si la descripción es larga: se acumula hasta encontrar la categoría al final.
    especialidades, no_leidas = [], []
    lineas = texto.splitlines()
    try:
        inicio = next(i for i, l in enumerate(lineas) if re.match(r"\s*ESPECIALIDAD\s+DESCRIPCI", l)) + 1
    except StopIteration:
        inicio = None
    if inicio is not None:
        buffer = ""
        for linea in lineas[inicio:]:
            linea = linea.strip()
            if re.match(r"CAPACIDAD ECON|VERIFICACI[ÓO]N DEL DOC", linea, re.I):
                break
            if not linea:
                continue
            if _RE_PDF_CODIGO.match(linea) and buffer:
                no_leidas.append(buffer)  # fila anterior sin categoría reconocible
                buffer = ""
            buffer = f"{buffer} {linea}".strip()
            m = _RE_PDF_FILA.match(buffer)
            if m:
                cat = _CAT_PALABRA[m.group("cat").lower()]
                sub = m.group("sub")
                if sub:
                    cat = f"{cat} {sub.capitalize() if len(sub) > 1 else sub.upper()}"
                especialidades.append(
                    {"codigo": m.group("codigo").replace(" ", ""), "descripcion": m.group("desc"), "categoria": cat}
                )
                buffer = ""
        if buffer:
            no_leidas.append(buffer)

    avisos = [f"fila no interpretada: {f}" for f in no_leidas]
    if m_total and int(m_total.group(1)) != len(especialidades):
        avisos.append(f"el certificado informa {m_total.group(1)} especialidades y se leyeron {len(especialidades)}")
    if inicio is None:
        avisos.append("no se encontró la tabla de especialidades en el PDF")

    return {
        "registro": _normalizar_registro(m_ins.group(2)) if m_ins else None,
        "registro_texto": m_ins.group(2).strip() if m_ins else None,
        "estado": m_ins.group(1).capitalize() if m_ins else None,
        "certificado_n": m_num.group(1) if m_num else None,
        "emitido": m_emit.group(1) if m_emit else None,
        "valido_hasta": m_hasta.group(1) if m_hasta else None,
        "capacidad_economica": m_cap.group(1) if m_cap else None,
        "especialidades": especialidades,
        "avisos": avisos,
    }


def _cache_get(codigo: str) -> dict | None:
    with _cache_conn() as conn:
        row = conn.execute(
            "SELECT registro, especialidades, categoria FROM requisitos_ds75 WHERE codigo = ?",
            (codigo,),
        ).fetchone()
    conn.close()
    if row is None:
        return None
    return {"registro": row[0], "especialidades": json.loads(row[1] or "[]"), "categoria": row[2]}


def _cache_put(codigo: str, nombre: str, req: dict) -> None:
    with _cache_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO requisitos_ds75 VALUES (?, ?, ?, ?, ?, ?)",
            (
                codigo,
                nombre,
                req["registro"],
                json.dumps(req["especialidades"], ensure_ascii=False),
                req["categoria"],
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
    conn.close()


# ---------------------------------------------------------------------------
# Extracción de requisitos DS 75 por regex (sin LLM)
# ---------------------------------------------------------------------------

# Códigos de especialidad: "1 O.C.", "2 OC", "3 O. C.", "1 M", "4 O.M." ...
# Se exige mayúscula (sin IGNORECASE) para no confundir "5 m" (metros) con "5 M".
_RE_ESPECIALIDAD = re.compile(
    r"(?<![\w.,])(\d{1,2})\s?°?\s?"
    r"(O\.?\s?C\.?|O\.?\s?M\.?|O\.?\s?E\.?|M\.?|E\.?)"
    r"(?![\wÁÉÍÓÚÑáéíóúñ²³])"
)

_ORDINALES = {
    "primera": "1ra", "1": "1ra",
    "segunda": "2da", "2": "2da",
    "tercera": "3ra", "3": "3ra",
}
_ORD = r"\b(primera|segunda|tercera|[123]\s?(?:ra|era|da|°|º|ª|a)?)"
_SUB = r"(?-i:([AB]))"  # subcategoría A/B solo en mayúscula
_RE_CATEGORIA = [
    # "1ra categoría", "tercera categoría A", "3ra A categoría"
    re.compile(_ORD + r"\s*" + _SUB + r"?\s*categor[ií]a(?:\s+" + _SUB + r"\b)?", re.I),
    # "categoría 1ra", "categoría 3ra B"
    re.compile(r"categor[ií]a\s*:?\s*" + _ORD + r"\s*" + _SUB + r"?\b", re.I),
]


def parse_ds75_from_text(texto: str) -> dict:
    """Detecta registro, especialidades y categoría DS 75 en un texto, solo con regex.

    Devuelve {"registro": "Obras Mayores"|"Obras Menores"|None,
              "especialidades": ["1 O.C.", ...],
              "categoria": "1ra"|"2da"|"3ra A"|"3ra B"|"3ra"|None}
    """
    texto = texto or ""

    # Registro: si aparecen ambos (o ninguno) no se puede afirmar cuál exige.
    mayores = re.search(r"obras?\s+(?:menores\s*(?:o|y|u|/)\s*)?mayores", texto, re.I)
    menores = re.search(r"obras?\s+(?:mayores\s*(?:o|y|u|/)\s*)?menores", texto, re.I)
    registro = "Obras Mayores" if mayores and not menores else "Obras Menores" if menores and not mayores else None
    # "Registro de Consultores" (no confundir con "Registro de Contratistas y Consultores").
    if registro is None and not mayores and not menores and re.search(r"registro\s+de\s+consultores", texto, re.I):
        registro = "Consultores"

    # Especialidades normalizadas, sin duplicados y en orden de aparición.
    especialidades: list[str] = []
    for num, letras in _RE_ESPECIALIDAD.findall(texto):
        letras = re.sub(r"[\s.]", "", letras)
        codigo = f"{int(num)} " + (".".join(letras) + "." if len(letras) > 1 else letras)
        if codigo not in especialidades:
            especialidades.append(codigo)

    # Categoría: primera coincidencia.
    categoria = None
    for patron in _RE_CATEGORIA:
        m = patron.search(texto)
        if m:
            ordinal = re.match(r"primera|segunda|tercera|\d", m.group(1), re.I).group(0).lower()
            categoria = _ORDINALES[ordinal]
            sub = next((g for g in m.groups()[1:] if g), None)
            if categoria == "3ra" and sub:
                categoria = f"3ra {sub}"
            break

    return {"registro": registro, "especialidades": especialidades, "categoria": categoria}


def normalizar_y_validar_rut(raw_rut: str) -> str | None:
    limpio = re.sub(r"[^0-9kK]", "", raw_rut).upper()
    if len(limpio) < 2:
        return None

    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit():
        return None

    suma, factor = 0, 2
    for d in reversed(cuerpo):
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1

    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else "K" if resto == 10 else str(resto)
    return f"{cuerpo}-{dv}" if dv == esperado else None


async def _descargar_texto_pdf(page, boton) -> str:
    """Descarga el PDF del certificado, extrae su texto en memoria y borra el archivo temporal."""
    async with page.expect_download(timeout=45000) as info:
        await boton.click()
    descarga = await info.value
    try:
        ruta = await descarga.path()
        datos = Path(ruta).read_bytes()
    finally:
        await descarga.delete()  # Playwright también borra sus temporales al cerrar el navegador
    lector = PdfReader(io.BytesIO(datos))
    return "\n".join(pagina.extract_text() or "" for pagina in lector.pages)


async def _consultar_portal_mop(rut_norm: str) -> dict:
    """Consulta el portal MOP y devuelve el perfil del RUT.

    {"rut", "nombre", "estado": "sin_inscripcion"|"no_habilitada"|"inscrito"|"error",
     "mensaje_error", "inscripciones": [{"titulo", "estado_web", "fecha_inscripcion", ...parse_certificado_mop}]}
    """
    perfil = {"rut": rut_norm, "nombre": None, "estado": "error", "mensaje_error": None, "inscripciones": []}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(accept_downloads=True)
                page = await context.new_page()
                await page.goto(MOP_PORTAL, wait_until="networkidle", timeout=30000)

                # Llena el campo RUT (Paso 1 de 3) y presiona Continuar
                input_rut = page.locator("input[type='text'], input:not([type='hidden'])").first
                await input_rut.fill(rut_norm)
                await page.get_by_role("button", name=re.compile("Continuar", re.I)).click()

                # Espera el error del Paso 1 ("No encontramos inscripciones...") o la vista de resultados.
                try:
                    await page.wait_for_function(
                        """() => {
                            const t = document.body.innerText.toLowerCase();
                            return t.includes('no encontramos inscripciones')
                                || t.includes('consultar otro rut');
                        }""",
                        timeout=25000,
                    )
                except PlaywrightTimeout:
                    pass
                await page.wait_for_timeout(500)
                texto = re.sub(r"\s+", " ", await page.inner_text("body")).strip()

                textos_pdf: list[str | Exception] = []
                if re.search(r"\d+ certificados? disponibles?", texto.lower()):
                    botones = page.get_by_role("button", name=re.compile("Descargar certificado", re.I))
                    for i in range(await botones.count()):
                        try:
                            textos_pdf.append(await _descargar_texto_pdf(page, botones.nth(i)))
                        except Exception as exc:  # se informa, no se oculta
                            textos_pdf.append(exc)
            finally:
                await browser.close()
    except Exception as exc:
        perfil["mensaje_error"] = f"No se pudo consultar el portal MOP para {rut_norm}: {exc}"
        return perfil

    lower = texto.lower()

    # Caso 1: RUT no encontrado. El portal se queda en el Paso 1 y muestra este error.
    if "no encontramos inscripciones" in lower:
        perfil["estado"] = "sin_inscripcion"
        return perfil

    # Si sigue visible el Paso 1, el portal no avanzó: no se puede concluir nada.
    # (El Paso 1 contiene "vigente" y "certificado", así que no se usan esas palabras para detectar.)
    if "paso 1 de 3" in lower or "ingrese el rut" in lower:
        perfil["mensaje_error"] = f"Respuesta inesperada del portal MOP para {rut_norm}: no avanzó del Paso 1."
        return perfil

    m_nombre = re.search(r"REGISTRO DE CONTRATISTAS Y CONSULTORES (.+?) RUT [\d.]+-[\dkK]", texto)
    perfil["nombre"] = m_nombre.group(1).strip() if m_nombre else None

    # Caso 2: RUT encontrado, pero sin inscripción habilitada.
    if "sin certificados disponibles" in lower or "el rut fue encontrado, pero" in lower:
        perfil["estado"] = "no_habilitada"
        return perfil

    # Caso 3: RUT con inscripciones y certificados disponibles (tarjetas en el mismo orden que los botones).
    if re.search(r"\d+ certificados? disponibles?", lower):
        perfil["estado"] = "inscrito"
        tarjetas = list(re.finditer(
            r"Certificado de vigencia para la inscripción como (.+?)\. Fecha de inscripción: (\d{2}-\d{2}-\d{4})",
            texto,
        ))
        for i in range(max(len(tarjetas), len(textos_pdf))):
            ins = {"titulo": None, "estado_web": None, "fecha_inscripcion": None}
            if i < len(tarjetas):
                m = tarjetas[i]
                titulo = m.group(1)
                m_estado = re.search(re.escape(titulo) + r" (\S+(?: \S+)?) $", texto[: m.start()].rstrip() + " ")
                ins.update(titulo=titulo, fecha_inscripcion=m.group(2),
                           estado_web=m_estado.group(1) if m_estado else None,
                           registro=_normalizar_registro(titulo))
            pdf = textos_pdf[i] if i < len(textos_pdf) else None
            if isinstance(pdf, str):
                datos = parse_certificado_mop(pdf)
                if datos["registro"] is None:
                    datos.pop("registro")  # conserva el registro deducido del título web
                ins.update(datos)
            else:
                ins.update(especialidades=[], avisos=[f"no se pudo leer el PDF del certificado: {pdf or 'sin botón de descarga'}"])
            perfil["inscripciones"].append(ins)
        return perfil

    perfil["mensaje_error"] = f"Respuesta inesperada del portal MOP para {rut_norm}: {texto[:300]}"
    return perfil


async def obtener_perfil_mop(rut_norm: str) -> tuple[dict, bool]:
    """Perfil MOP desde la caché del día o, si no está, desde el portal. Devuelve (perfil, desde_cache)."""
    perfil = await asyncio.to_thread(_perfil_cache_get, rut_norm)
    if perfil is not None:
        return perfil, True
    perfil = await _consultar_portal_mop(rut_norm)
    # Solo se cachea un resultado concluyente y completo (sin errores de portal ni de PDF).
    completo = perfil["estado"] != "error" and not any(
        a.startswith("no se pudo leer") for ins in perfil["inscripciones"] for a in ins.get("avisos", [])
    )
    if completo:
        await asyncio.to_thread(_perfil_cache_put, rut_norm, perfil)
    return perfil, False


def _formatear_perfil(perfil: dict, desde_cache: bool) -> str:
    rut = perfil["rut"]
    nombre = f" ({perfil['nombre']})" if perfil.get("nombre") else ""
    if perfil["estado"] == "error":
        return perfil["mensaje_error"]
    if perfil["estado"] == "sin_inscripcion":
        texto = f"El RUT {rut} NO registra inscripciones en el Registro de Contratistas y Consultores del MOP."
    elif perfil["estado"] == "no_habilitada":
        texto = (
            f"El RUT {rut}{nombre} figura en el portal del MOP, pero NO tiene una inscripción "
            f"habilitada para emitir certificado de vigencia."
        )
    else:
        bloques = []
        for ins in perfil["inscripciones"]:
            cab = ins.get("registro_texto") or ins.get("titulo") or "Inscripción"
            datos = [d for d in (
                ins.get("estado") or ins.get("estado_web"),
                f"inscrito el {ins['fecha_inscripcion']}" if ins.get("fecha_inscripcion") else None,
                f"certificado N° {ins['certificado_n']} válido hasta {ins['valido_hasta']}" if ins.get("valido_hasta") else None,
                f"capacidad económica {ins['capacidad_economica']}" if ins.get("capacidad_economica") else None,
            ) if d]
            lineas = [f"• {cab} [{ins.get('registro') or 'registro no identificado'}] ({', '.join(datos)})"]
            for e in ins.get("especialidades", []):
                lineas.append(f"   - {e['codigo']} {e['descripcion']}: {e['categoria']}")
            for a in ins.get("avisos", []):
                lineas.append(f"   ⚠ {a}")
            bloques.append("\n".join(lineas))
        texto = f"El RUT {rut}{nombre} SÍ registra inscripción en el Registro del MOP:\n" + "\n".join(bloques)
    if desde_cache:
        texto += "\n(Perfil desde caché: ya consultado hoy en el portal MOP.)"
    return texto


@mcp.tool()
async def verificar_vigencia_mop(rut: str) -> str:
    """Consulta certificadosproveedores.mop.gob.cl y devuelve vigencia, registro, especialidades y categorías del RUT."""
    rut_norm = normalizar_y_validar_rut(rut)
    if not rut_norm:
        return f"RUT inválido: {rut}"
    perfil, desde_cache = await obtener_perfil_mop(rut_norm)
    return _formatear_perfil(perfil, desde_cache)


def _mp_get(params: dict) -> list[dict]:
    """GET a la API de Mercado Público. Devuelve 'Listado' o lanza RuntimeError con el motivo."""
    if not MP_TICKET:
        raise RuntimeError("falta MP_TICKET en .env.")
    try:
        resp = requests.get(MP_BASE, params={**params, "ticket": MP_TICKET}, timeout=20)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(str(exc)) from exc
    if "Listado" not in data:
        # La API responde {"Codigo": ..., "Mensaje": ...} ante errores (p. ej. peticiones simultáneas).
        raise RuntimeError(data.get("Mensaje") or "respuesta sin 'Listado'")
    return data["Listado"] or []


def _listar_activas(palabra_clave: str, limite: int) -> list[dict]:
    """Licitaciones activas filtradas solo por palabra clave en el nombre (nunca por categoría ni inscripción)."""
    listado = _mp_get({"estado": "activas"})
    kw = palabra_clave.strip().lower()
    if kw:
        listado = [item for item in listado if kw in (item.get("Nombre") or "").lower()]
    return listado[: max(1, min(limite, 25))]


@mcp.tool()
def buscar_licitaciones_activas(palabra_clave: str = "", limite: int = 10) -> str:
    """Lista licitaciones activas de Mercado Público, opcionalmente filtradas por palabra clave."""
    if not MP_TICKET:
        return "Error: falta MP_TICKET en .env."

    try:
        listado = _listar_activas(palabra_clave, limite)
    except RuntimeError as exc:
        return f"No se pudo consultar Mercado Público: {exc}"

    if not listado:
        return "No se encontraron licitaciones activas con ese criterio."

    lineas = [
        f"- {item.get('CodigoExterno')} | {item.get('Nombre', '')[:90]} | Cierre: {item.get('FechaCierre', 'N/A')}"
        f" | [Ver bases]({url_ficha_mercadopublico(item.get('CodigoExterno') or '')})"
        for item in listado
    ]
    return "\n".join(lineas)


@mcp.tool()
def ver_detalle_licitacion(codigo: str) -> str:
    """Obtiene el resumen de una licitación de Mercado Público usando su código."""
    if not MP_TICKET:
        return "Error: falta MP_TICKET en .env."

    try:
        listado = _mp_get({"codigo": codigo.strip()})
    except RuntimeError as exc:
        return f"No se pudo obtener la licitación {codigo}: {exc}"

    if not listado:
        return f"No se encontró la licitación {codigo}."

    lic = listado[0]
    comprador = lic.get("Comprador", {}).get("NombreOrganismo", "N/A")
    desc = (lic.get("Descripcion") or "")[:400]
    return (
        f"Código: {lic.get('CodigoExterno')}\n"
        f"Nombre: {lic.get('Nombre')}\n"
        f"Organismo: {comprador}\n"
        f"Estado: {lic.get('Estado')}\n"
        f"Descripción: {desc}"
    )


def _requisitos_licitacion(codigo: str, nombre: str) -> tuple[dict | None, str]:
    """Requisitos DS 75 de una licitación: desde SQLite o, si no está, desde la API (y se guardan).

    Devuelve (requisitos | None, origen) donde origen es "caché", "API" o el motivo del fallo.
    """
    req = _cache_get(codigo)
    if req is not None:
        return req, "caché"
    try:
        listado = _mp_get({"codigo": codigo})
    except RuntimeError as exc:
        return None, f"detalle no disponible: {exc}"  # no se cachea: se reintenta la próxima vez
    if not listado:
        return None, "detalle no disponible: la API no devolvió la ficha"
    lic = listado[0]
    req = parse_ds75_from_text(f"{lic.get('Nombre') or nombre}\n{lic.get('Descripcion') or ''}")
    _cache_put(codigo, lic.get("Nombre") or nombre, req)
    return req, "API"


def _etiqueta_licitacion(perfil: dict, req: dict | None) -> str:
    """Etiqueta de una licitación comparando registro + especialidad + categoría del perfil MOP
    del ofertante con lo detectado en la ficha. Nunca excluye: solo etiqueta."""
    req = req or {"registro": None, "especialidades": [], "categoria": None}
    pide, esp_req, cat_req = req.get("registro"), req.get("especialidades") or [], req.get("categoria")
    pide_txt = ", ".join(
        ([f"pide {pide}"] if pide else [])
        + ([f"especialidad {', '.join(esp_req)}"] if esp_req else [])
        + ([f"categoría {cat_req}"] if cat_req else [])
    )

    def con(*partes: str) -> str:
        partes = [p for p in partes if p]
        return f" ({'; '.join(partes)})" if partes else ""

    estado = perfil["estado"]
    if estado == "sin_inscripcion":
        return "[Sin inscripción MOP]" + con(pide_txt)
    if estado == "no_habilitada":
        return "[Inscripción no habilitada]" + con(pide_txt)
    if estado != "inscrito":
        return "[Estado MOP no verificado]" + con(pide_txt)

    if not (pide or esp_req or cat_req):
        return "[Revisar bases]" + con("la ficha no especifica registro, especialidad ni categoría")

    inscripciones = perfil.get("inscripciones", [])
    registros = {ins.get("registro") for ins in inscripciones if ins.get("registro")}
    if pide and pide not in registros:
        tiene = ", ".join(sorted(registros)) or "registro no identificado"
        return f"[Brecha de registro: pide {pide}]" + con(pide_txt, f"tiene {tiene}")

    # Especialidades del ofertante en los registros que sirven (todos si la ficha no indica registro).
    tenidas: dict[str, dict] = {}
    for ins in inscripciones:
        if pide and ins.get("registro") != pide:
            continue
        for e in ins.get("especialidades", []):
            clave = _clave_especialidad(e["codigo"])
            previa = tenidas.get(clave)
            if previa is None or _RANGO_CATEGORIA.get(e["categoria"], 0) > _RANGO_CATEGORIA.get(previa["categoria"], 0):
                tenidas[clave] = e
    nota_reg = None if pide else "la ficha no indica registro"

    if not esp_req:
        mejor = max(tenidas.values(), key=lambda e: _RANGO_CATEGORIA.get(e["categoria"], 0), default=None)
        return "[Revisar bases]" + con(
            pide_txt,
            "la ficha no indica especialidad",
            f"mejor categoría del ofertante: {mejor['categoria']} ({mejor['codigo']})" if mejor else None,
        )

    faltan = [e for e in esp_req if _clave_especialidad(e) not in tenidas]
    if faltan:
        return "[Brecha de especialidad]" + con(pide_txt, f"no tiene {', '.join(faltan)}", nota_reg)

    tiene_txt = "tiene " + ", ".join(f"{tenidas[_clave_especialidad(e)]['codigo']} en {tenidas[_clave_especialidad(e)]['categoria']}" for e in esp_req)
    if not cat_req:
        return "[Revisar bases]" + con(pide_txt, tiene_txt, "la ficha no indica categoría", nota_reg)

    rango_req = _RANGO_CATEGORIA.get(cat_req)
    rangos = [_RANGO_CATEGORIA.get(tenidas[_clave_especialidad(e)]["categoria"]) for e in esp_req]
    if rango_req is None or None in rangos:
        return "[Revisar bases]" + con(pide_txt, tiene_txt, "categoría no comparable")
    if min(rangos) < rango_req:
        return "[Brecha de categoría]" + con(pide_txt, tiene_txt, nota_reg)
    return "[Elegible]" + con(pide_txt, tiene_txt, nota_reg)


@mcp.tool()
async def evaluar_licitaciones_para_ofertante(rut: str, palabra_clave: str = "obra", limite: int = 5) -> str:
    """Cruza el perfil MOP del ofertante (registro, especialidades y categorías del certificado) con los
    requisitos DS 75 detectados en licitaciones activas, sin excluir ninguna."""
    rut_norm = normalizar_y_validar_rut(rut)
    if not rut_norm:
        return f"RUT inválido: {rut}"

    # Paso 1: perfil real del ofertante en el MOP (caché del día o portal + PDF del certificado).
    perfil, desde_cache = await obtener_perfil_mop(rut_norm)
    estado = _formatear_perfil(perfil, desde_cache)

    # Paso 2: licitaciones activas, sin filtrar por categoría ni por estado del ofertante.
    try:
        listado = await asyncio.to_thread(_listar_activas, palabra_clave, limite)
    except RuntimeError as exc:
        return f"Estado MOP del ofertante:\n{estado}\n\nNo se pudo consultar Mercado Público: {exc}"
    if not listado:
        return f"Estado MOP del ofertante:\n{estado}\n\nNo se encontraron licitaciones activas con ese criterio."

    # Paso 3: requisitos DS 75 por licitación (caché SQLite primero; la API solo si falta).
    # Secuencial a propósito: la API de Mercado Público rechaza peticiones simultáneas.
    lineas = []
    for item in listado:
        codigo = item.get("CodigoExterno") or ""
        nombre = item.get("Nombre") or ""
        req, origen = await asyncio.to_thread(_requisitos_licitacion, codigo, nombre)
        etiqueta = _etiqueta_licitacion(perfil, req)
        nota = f" — {origen}" if req is None else ""
        lineas.append(
            f"- {codigo} | {nombre[:90]} | Cierre: {item.get('FechaCierre', 'N/A')} {etiqueta}{nota}"
            f" | [Ver bases]({url_ficha_mercadopublico(codigo)})"
        )

    return (
        f"Estado MOP del ofertante:\n{estado}\n\n"
        f"Licitaciones activas evaluadas (requisitos DS 75 detectados por regex en la ficha; "
        f"confirmar siempre en las bases):\n" + "\n".join(lineas)
    )


# ---------------------------------------------------------------------------
# Consultar bases: link directo a la ficha + checklist DS 75 (sin descargar PDFs:
# Mercado Público protege los anexos con CAPTCHA/login)
# ---------------------------------------------------------------------------

FICHA_URL = "https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idLicitacion={}"

_CHECKLIST_DS75: list[tuple[str, list[str]]] = [
    ("Requisitos previos y habilitantes", [
        "Certificado de inscripción vigente en el Registro de Contratistas del MOP "
        "(mínimo obligatorio, renovación anual).",
        "Categoría y especialidad acorde (Obras Mayores > 6.000 UTM u Obras Menores < 6.000 UTM).",
        "Capacidad económica disponible mínima del 10% del presupuesto oficial/estimativo "
        "(Art. 73 DS 75).",
        "Declaración jurada de beneficiarios finales (DGOP).",
    ]),
    ("Sobre Propuesta Técnica (Arts. 75 y 76 DS 75)", [
        "Nómina completa de obras iniciadas o en vías de iniciar (omitir una es causal de rechazo).",
        "Intención de participación laboral femenina (mínimo 10% o lo que fijen las bases).",
        "Garantía de seriedad de la oferta (cuando lo exijan las bases).",
        "Sobre cerrado caratulado Propuesta Técnica (en español, unidades métricas y moneda "
        "nacional, salvo estipulación distinta).",
    ]),
    ("Sobre Propuesta Económica (Art. 75 y bases)", [
        "Formulario Especial entregado por la Dirección convocante.",
        "Detalle de Gastos Generales y Utilidades según formato de las bases.",
        "Sobre cerrado caratulado Propuesta Económica.",
    ]),
]

_NOTA_BASES = (
    "Las bases completas están protegidas en Mercado Público. Haz clic en 'Ver bases' "
    "para revisar manualmente los documentos específicos adicionales de esta licitación."
)


def url_ficha_mercadopublico(codigo: str) -> str:
    """URL oficial directa de la ficha de la licitación en Mercado Público (código limpio y codificado)."""
    limpio = (codigo or "").strip().upper()
    return FICHA_URL.format(quote(limpio, safe="-"))


def _checklist_ds75_lineas() -> list[str]:
    """Los tres bloques completos del checklist transversal DS 75, sin resumir."""
    lineas = ["Checklist transversal DS 75:"]
    for titulo, items in _CHECKLIST_DS75:
        lineas.append("")
        lineas.append(f"**{titulo}**")
        lineas.extend(f"- {item}" for item in items)
    return lineas


@mcp.tool()
def consultar_bases_licitacion(codigo: str) -> str:
    """Link directo a la ficha pública de la licitación en Mercado Público y checklist transversal
    completo del DS 75 (tres bloques). No descarga ni lee PDFs (están protegidos con CAPTCHA/login)."""
    codigo = codigo.strip()
    if not re.fullmatch(r"[\w-]+", codigo):
        return f"Código de licitación inválido: {codigo}"
    return "\n".join([
        f"[Ver bases en Mercado Público]({url_ficha_mercadopublico(codigo)})",
        "",
        f"Licitación: {codigo}",
        "",
        *_checklist_ds75_lineas(),
        "",
        f"Nota: {_NOTA_BASES}",
    ])


if __name__ == "__main__":
    mcp.run()
