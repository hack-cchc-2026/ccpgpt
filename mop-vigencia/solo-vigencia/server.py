"""Servidor MCP que consulta el Registro de Contratistas y Consultores del MOP (Chile).

Expone una sola tool, verificar_vigencia_mop, que abre certificadosproveedores.mop.gob.cl
con Playwright, descarga el certificado de vigencia en PDF y lo lee con pypdf.
"""

import asyncio
import io
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
from pypdf import PdfReader

mcp = FastMCP("mop-vigencia")

MOP_PORTAL = "https://certificadosproveedores.mop.gob.cl/"
CACHE_DB = Path(__file__).with_name("mop_cache.db")


# ---------------------------------------------------------------------------
# Caché SQLite del perfil MOP (una consulta al portal por RUT y por día)
# ---------------------------------------------------------------------------

def _cache_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(CACHE_DB)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS perfiles_mop (
               rut            TEXT PRIMARY KEY,
               fecha_consulta TEXT,  -- YYYY-MM-DD
               perfil         TEXT   -- JSON (ver _consultar_portal_mop)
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
# Formato (certificadosproveedores.mop.gob.cl, dic-2026):
#   "... mantiene una inscripción VIGENTE como CONTRATISTA OBRA MAYOR en el Registro ..."
#   "ESPECIALIDADES Y CATEGORÍAS VIGENTES 8 especialidades informadas"
#   "ESPECIALIDAD DESCRIPCIÓN CATEGORÍA"
#   "1.O.C. Obras de Movimiento de Tierra Segunda"
#   "CAPACIDAD ECONÓMICA REGISTRADA\n148.218 U.T.M."
#   "VÁLIDO HASTA\n18-01-2027"
# ---------------------------------------------------------------------------

_CAT_PALABRA = {"primera": "1ra", "segunda": "2da", "tercera": "3ra", "1ra": "1ra", "2da": "2da", "3ra": "3ra"}

_RE_PDF_CODIGO = re.compile(r"^\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*(?=\s)")
_RE_PDF_FILA = re.compile(
    r"^(?P<codigo>\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*)\s+(?P<desc>.*?)\s+"
    r"(?P<cat>Primera|Segunda|Tercera|1ra|2da|3ra)(?:\s+(?P<sub>Superior|[AB]))?$",
    re.I,
)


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


# ---------------------------------------------------------------------------
# Consulta al portal MOP con Playwright
# ---------------------------------------------------------------------------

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


if __name__ == "__main__":
    mcp.run()
