"""Automatización de postulación: vigencia MOP, cruce DS 75 y paquete de postulación.

Integra al harness y al panel web las capacidades de `mop-vigencia/`:
1. `verificar_vigencia_mop(rut)`: consulta `certificadosproveedores.mop.gob.cl` con Playwright,
   extrae el certificado PDF (registro, vigencia, capacidad económica en UTM, especialidades y
   categorías) y guarda caché diaria en SQLite.
2. `evaluar_licitaciones_para_ofertante(rut, palabra_clave, region, limite)`: cruza el perfil MOP
   real de la empresa contra licitaciones activas en Mercado Público (sin requerir ticket de API,
   usando `extractor.busqueda` + `extractor.ficha`), detecta requisitos DS 75 por regex y etiqueta
   cada licitación sin excluir ninguna (`elegible`, `brecha_*`, `revisar_bases`, `sin_inscripcion`).
3. `evaluar_ds75_sobre_texto(perfil, texto)`: evalúa elegibilidad DS 75 sobre cualquier texto de
   ficha/bases para armar el paquete de postulación.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

RAIZ = Path(__file__).resolve().parents[2]
MOP_PORTAL = "https://certificadosproveedores.mop.gob.cl/"
CACHE_DB_DEFECTO = RAIZ / "estado" / "mop_vigencia.sqlite"
FICHA_MP_URL = "https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idLicitacion={}"


def url_ficha_mercadopublico(codigo: str) -> str:
    """URL oficial directa de la ficha (y sus bases) en Mercado Público; igual que mop-vigencia/server.py."""
    limpio = (codigo or "").strip().upper()
    return FICHA_MP_URL.format(quote(limpio, safe="-"))

# ---------------------------------------------------------------------------
# Tablas y patrones de parsing (compatibles con mop-vigencia/server.py)
# ---------------------------------------------------------------------------
_CAT_PALABRA = {
    "primera": "1ra",
    "segunda": "2da",
    "tercera": "3ra",
    "1ra": "1ra",
    "2da": "2da",
    "3ra": "3ra",
}
_RANGO_CATEGORIA = {
    "1ra Superior": 5,
    "1ra": 4,
    "2da": 3,
    "3ra A": 2,
    "3ra": 1,
    "3ra B": 1,
}

_RE_PDF_CODIGO = re.compile(r"^\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*(?=\s)")
_RE_PDF_FILA = re.compile(
    r"^(?P<codigo>\d{1,2}(?:\.\d{1,2})?\.?(?:\s?[A-Z]{1,2}\.)*)\s+(?P<desc>.*?)\s+"
    r"(?P<cat>Primera|Segunda|Tercera|1ra|2da|3ra)(?:\s+(?P<sub>Superior|[AB]))?$",
    re.I,
)

# Códigos de especialidad DS 75: "1 O.C.", "2 OC", "3 O. C.", "1 M", "4 O.M."...
# Sin IGNORECASE para no confundir "5 m" (metros) con "5 M".
_RE_ESPECIALIDAD = re.compile(
    r"(?<![\w.,])(\d{1,2})\s?°?\s?"
    r"(O\.?\s?C\.?|O\.?\s?M\.?|O\.?\s?E\.?|M\.?|E\.?)"
    r"(?![\wÁÉÍÓÚÑáéíóúñ²³])"
)

# Un código o categoría solo cuenta si cerca (VENTANA_DS75 caracteres) se habla del registro MOP.
# Evita leer «MURO DE 5 M» como especialidad 5 M o «categoría 1 de suelos» como 1ª categoría.
# Los códigos O.C./O.M./O.E. son contexto por sí mismos.
VENTANA_DS75 = 80
_RE_CONTEXTO_DS75 = re.compile(
    r"especialidad|registro|contratista|\bMOP\b|obras?\s+(?:mayores|menores)"
    r"|\bD\.?\s?S\.?\s?(?:N[°º.]?\s?)?75\b|\b\d{1,2}\s?°?\s?O\.?\s?[CME]\.",
    re.I,
)


def _con_contexto_ds75(texto: str, inicio: int, fin: int) -> bool:
    return bool(_RE_CONTEXTO_DS75.search(texto[max(0, inicio - VENTANA_DS75): fin + VENTANA_DS75]))


_ORDINALES = {
    "primera": "1ra",
    "1": "1ra",
    "segunda": "2da",
    "2": "2da",
    "tercera": "3ra",
    "3": "3ra",
}
_ORD = r"\b(primera|segunda|tercera|[123]\s?(?:ra|era|da|°|º|ª|a)?)"
_SUB = r"(?-i:([AB]))"
_RE_CATEGORIA = [
    re.compile(_ORD + r"\s*" + _SUB + r"?\s*categor[ií]a(?:\s+" + _SUB + r"\b)?", re.I),
    re.compile(r"categor[ií]a\s*:?\s*" + _ORD + r"\s*" + _SUB + r"?\b", re.I),
]


def _cache_db_ruta() -> Path:
    env = os.environ.get("CCPGPT_MOP_DB")
    ruta = Path(env) if env else CACHE_DB_DEFECTO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    return ruta


def _cache_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_cache_db_ruta())
    conn.execute(
        """CREATE TABLE IF NOT EXISTS requisitos_ds75 (
               codigo         TEXT PRIMARY KEY,
               nombre         TEXT,
               registro       TEXT,
               especialidades TEXT,
               categoria      TEXT,
               analizado_en   TEXT
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS perfiles_mop (
               rut            TEXT PRIMARY KEY,
               fecha_consulta TEXT,
               perfil         TEXT
           )"""
    )
    return conn


def _perfil_cache_get(rut: str) -> dict | None:
    conn = _cache_conn()
    try:
        row = conn.execute(
            "SELECT perfil FROM perfiles_mop WHERE rut = ? AND fecha_consulta = ?",
            (rut, datetime.now().date().isoformat()),
        ).fetchone()
        return json.loads(row[0]) if row else None
    finally:
        conn.close()


def _perfil_cache_put(rut: str, perfil: dict) -> None:
    conn = _cache_conn()
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO perfiles_mop VALUES (?, ?, ?)",
                (rut, datetime.now().date().isoformat(), json.dumps(perfil, ensure_ascii=False)),
            )
    finally:
        conn.close()


def _ds75_cache_get(codigo: str) -> dict | None:
    conn = _cache_conn()
    try:
        row = conn.execute(
            "SELECT registro, especialidades, categoria FROM requisitos_ds75 WHERE codigo = ?",
            (codigo,),
        ).fetchone()
        if row is None:
            return None
        return {
            "registro": row[0],
            "especialidades": json.loads(row[1] or "[]"),
            "categoria": row[2],
        }
    finally:
        conn.close()


def _ds75_cache_put(codigo: str, nombre: str, req: dict) -> None:
    conn = _cache_conn()
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO requisitos_ds75 VALUES (?, ?, ?, ?, ?, ?)",
                (
                    codigo,
                    nombre,
                    req.get("registro"),
                    json.dumps(req.get("especialidades") or [], ensure_ascii=False),
                    req.get("categoria"),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
    finally:
        conn.close()


def _clave_especialidad(codigo: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", codigo.upper())


def _normalizar_registro(texto: str) -> str | None:
    t = (texto or "").lower()
    if "consultor" in t:
        return "Consultores"
    if "mayor" in t:
        return "Obras Mayores"
    if "menor" in t:
        return "Obras Menores"
    return None


def normalizar_y_validar_rut(raw_rut: str) -> str | None:
    """Valida el dígito verificador chileno y normaliza a `12345678-K`."""
    limpio = re.sub(r"[^0-9kK]", "", str(raw_rut or "")).upper()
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


def parse_certificado_mop(texto: str) -> dict:
    """Extrae registro, estado, vigencia, capacidad económica y especialidades del PDF del MOP."""
    plano = re.sub(r"\s+", " ", texto or "")
    m_ins = re.search(r"inscripci[oó]n (\w+) como (.+?) en el Registro", plano, re.I)
    m_num = re.search(r"CERTIFICADO N° ([\d.]+)", plano)
    m_hasta = re.search(r"V[ÁA]LIDO HASTA (\d{2}-\d{2}-\d{4})", plano)
    m_emit = re.search(r"EMITIDO (\d{2}-\d{2}-\d{4})", plano)
    m_cap = re.search(r"CAPACIDAD ECON[ÓO]MICA REGISTRADA ([\d.,]+ U\.T\.M\.)", plano)
    m_total = re.search(r"(\d+) especialidad(?:es)? informadas?", plano, re.I)

    especialidades, no_leidas = [], []
    lineas = (texto or "").splitlines()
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
                no_leidas.append(buffer)
                buffer = ""
            buffer = f"{buffer} {linea}".strip()
            m = _RE_PDF_FILA.match(buffer)
            if m:
                cat = _CAT_PALABRA[m.group("cat").lower()]
                sub = m.group("sub")
                if sub:
                    cat = f"{cat} {sub.capitalize() if len(sub) > 1 else sub.upper()}"
                especialidades.append(
                    {
                        "codigo": m.group("codigo").replace(" ", ""),
                        "descripcion": m.group("desc"),
                        "categoria": cat,
                    }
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


def parse_ds75_from_text(texto: str) -> dict:
    """Detecta registro, especialidades y categoría DS 75 en un texto de ficha o bases (solo regex)."""
    texto = texto or ""
    mayores = re.search(r"obras?\s+(?:menores\s*(?:o|y|u|/)\s*)?mayores", texto, re.I)
    menores = re.search(r"obras?\s+(?:mayores\s*(?:o|y|u|/)\s*)?menores", texto, re.I)
    registro = (
        "Obras Mayores"
        if mayores and not menores
        else "Obras Menores"
        if menores and not mayores
        else None
    )
    if registro is None and not mayores and not menores and re.search(r"registro\s+de\s+consultores", texto, re.I):
        registro = "Consultores"

    especialidades: list[str] = []
    for m_esp in _RE_ESPECIALIDAD.finditer(texto):
        if not _con_contexto_ds75(texto, m_esp.start(), m_esp.end()):
            continue
        num, letras = m_esp.groups()
        letras = re.sub(r"[\s.]", "", letras)
        codigo = f"{int(num)} " + (".".join(letras) + "." if len(letras) > 1 else letras)
        if codigo not in especialidades:
            especialidades.append(codigo)

    categoria = None
    candidatos = sorted(
        (m for patron in _RE_CATEGORIA for m in patron.finditer(texto)), key=lambda m: m.start()
    )
    for m in candidatos:
        if not _con_contexto_ds75(texto, m.start(), m.end()):
            continue
        m_ord = re.match(r"primera|segunda|tercera|\d", m.group(1), re.I)
        if m_ord:
            categoria = _ORDINALES[m_ord.group(0).lower()]
            sub = next((g for g in m.groups()[1:] if g), None)
            if categoria == "3ra" and sub:
                categoria = f"3ra {sub}"
            break

    return {"registro": registro, "especialidades": especialidades, "categoria": categoria}


def _extraer_texto_pdf_bytes(datos: bytes) -> str:
    """Extrae texto de un PDF en memoria usando pypdf (con fallback a PyMuPDF/fitz)."""
    try:
        from pypdf import PdfReader

        lector = PdfReader(io.BytesIO(datos))
        return "\n".join(p.extract_text() or "" for p in lector.pages)
    except ImportError:
        import pymupdf

        with pymupdf.open(stream=datos, filetype="pdf") as doc:
            return "\n".join(p.get_text("text") or "" for p in doc)


async def _descargar_texto_pdf(page: Any, boton: Any) -> str:
    async with page.expect_download(timeout=45000) as info:
        await boton.click()
    descarga = await info.value
    try:
        ruta = await descarga.path()
        datos = Path(ruta).read_bytes()
    finally:
        await descarga.delete()
    return _extraer_texto_pdf_bytes(datos)


async def _consultar_portal_mop_async(rut_norm: str) -> dict:
    """Consulta en vivo `certificadosproveedores.mop.gob.cl` con Playwright y lee el PDF oficial."""
    perfil: dict[str, Any] = {
        "rut": rut_norm,
        "nombre": None,
        "estado": "error",
        "mensaje_error": None,
        "inscripciones": [],
    }
    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeout
        from playwright.async_api import async_playwright
    except ImportError as exc:
        perfil["mensaje_error"] = (
            "Playwright no está instalado en el entorno Python (.venv). "
            f"Instálalo con `pip install playwright pypdf && playwright install chromium`. ({exc})"
        )
        return perfil

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(accept_downloads=True)
                page = await context.new_page()
                await page.goto(MOP_PORTAL, wait_until="networkidle", timeout=30000)

                input_rut = page.locator("input[type='text'], input:not([type='hidden'])").first
                await input_rut.fill(rut_norm)
                await page.get_by_role("button", name=re.compile("Continuar", re.I)).click()

                try:
                    await page.wait_for_function(
                        """() => {
                            const t = document.body.innerText.toLowerCase();
                            return t.includes('no encontramos inscripciones')
                                || t.includes('consultar otro rut')
                                || t.includes('ingrese un rut válido');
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
                        except Exception as exc:
                            textos_pdf.append(exc)
            finally:
                await browser.close()
    except Exception as exc:
        perfil["mensaje_error"] = f"No se pudo consultar el portal MOP para {rut_norm}: {exc}"
        return perfil

    lower = texto.lower()
    if "no encontramos inscripciones" in lower:
        perfil["estado"] = "sin_inscripcion"
        return perfil

    if "paso 1 de 3" in lower or "ingrese el rut" in lower:
        if "ingrese un rut válido" in lower:
            perfil["mensaje_error"] = (
                f"El portal del MOP no aceptó el RUT {rut_norm} («Ingrese un RUT válido»). "
                "Revisa que sea el RUT completo de la empresa, con su dígito verificador."
            )
        else:
            perfil["mensaje_error"] = (
                f"El portal del MOP no avanzó después de ingresar el RUT {rut_norm}: puede estar lento "
                "o haber cambiado. Reintenta en unos minutos."
            )
        return perfil

    m_nombre = re.search(r"REGISTRO DE CONTRATISTAS Y CONSULTORES (.+?) RUT [\d.]+-[\dkK]", texto)
    perfil["nombre"] = m_nombre.group(1).strip() if m_nombre else None

    if "sin certificados disponibles" in lower or "el rut fue encontrado, pero" in lower:
        perfil["estado"] = "no_habilitada"
        return perfil

    if re.search(r"\d+ certificados? disponibles?", lower):
        perfil["estado"] = "inscrito"
        tarjetas = list(
            re.finditer(
                r"Certificado de vigencia para la inscripción como (.+?)\. Fecha de inscripción: (\d{2}-\d{2}-\d{4})",
                texto,
            )
        )
        for i in range(max(len(tarjetas), len(textos_pdf))):
            ins: dict[str, Any] = {"titulo": None, "estado_web": None, "fecha_inscripcion": None}
            if i < len(tarjetas):
                m = tarjetas[i]
                titulo = m.group(1)
                m_estado = re.search(re.escape(titulo) + r" (\S+(?: \S+)?) $", texto[: m.start()].rstrip() + " ")
                ins.update(
                    titulo=titulo,
                    fecha_inscripcion=m.group(2),
                    estado_web=m_estado.group(1) if m_estado else None,
                    registro=_normalizar_registro(titulo),
                )
            pdf = textos_pdf[i] if i < len(textos_pdf) else None
            if isinstance(pdf, str):
                datos = parse_certificado_mop(pdf)
                if datos["registro"] is None:
                    datos.pop("registro")
                ins.update(datos)
            else:
                ins.update(
                    especialidades=[],
                    avisos=[f"no se pudo leer el PDF del certificado: {pdf or 'sin botón de descarga'}"],
                )
            perfil["inscripciones"].append(ins)
        return perfil

    perfil["mensaje_error"] = f"Respuesta inesperada del portal MOP para {rut_norm}: {texto[:300]}"
    return perfil


def _formatear_resumen_perfil(perfil: dict, desde_cache: bool) -> str:
    rut = perfil["rut"]
    nombre = f" ({perfil['nombre']})" if perfil.get("nombre") else ""
    if perfil["estado"] == "error":
        return str(perfil.get("mensaje_error") or "Error al consultar el portal MOP.")
    if perfil["estado"] == "sin_inscripcion":
        texto = f"El RUT {rut} NO registra inscripciones en el Registro de Contratistas y Consultores del MOP."
    elif perfil["estado"] == "no_habilitada":
        texto = (
            f"El RUT {rut}{nombre} figura en el portal del MOP, pero NO tiene una inscripción "
            "habilitada para emitir certificado de vigencia."
        )
    else:
        partes = []
        for ins in perfil.get("inscripciones") or []:
            cab = ins.get("registro_texto") or ins.get("titulo") or "Inscripción"
            n_esp = len(ins.get("especialidades") or [])
            cap = ins.get("capacidad_economica")
            hasta = ins.get("valido_hasta")
            detalles = [
                x
                for x in (
                    ins.get("estado") or ins.get("estado_web"),
                    f"{n_esp} especialidades" if n_esp else None,
                    f"cap. {cap}" if cap else None,
                    f"válido hasta {hasta}" if hasta else None,
                )
                if x
            ]
            partes.append(f"{cab} ({', '.join(detalles)})")
        texto = f"El RUT {rut}{nombre} registra inscripción vigente en el MOP: " + "; ".join(partes) + "."
    if desde_cache:
        texto += " (Desde caché consultada hoy.)"
    return texto


def verificar_vigencia_mop(rut: str, forzar_recarga: bool = False) -> dict:
    """Consulta (con caché diaria) la vigencia MOP de un RUT y devuelve JSON estructurado."""
    rut_norm = normalizar_y_validar_rut(rut)
    if not rut_norm:
        raise ValueError(f"RUT inválido: «{rut}». Usa formato chileno con dígito verificador (ej. 76.123.456-K).")

    if not forzar_recarga:
        cacheado = _perfil_cache_get(rut_norm)
        if cacheado is not None:
            return {
                **cacheado,
                "desde_cache": True,
                "fuente": MOP_PORTAL,
                "resumen_texto": _formatear_resumen_perfil(cacheado, True),
            }

    perfil = asyncio.run(_consultar_portal_mop_async(rut_norm))
    completo = perfil["estado"] != "error" and not any(
        str(a).startswith("no se pudo leer")
        for ins in perfil.get("inscripciones") or []
        for a in ins.get("avisos") or []
    )
    if completo:
        _perfil_cache_put(rut_norm, perfil)

    return {
        **perfil,
        "desde_cache": False,
        "fuente": MOP_PORTAL,
        "resumen_texto": _formatear_resumen_perfil(perfil, False),
    }


def evaluar_ds75(perfil: dict, req: dict | None) -> dict:
    """Evalúa elegibilidad DS 75 sin excluir ninguna licitación: siempre devuelve clasificación y brecha."""
    req = req or {"registro": None, "especialidades": [], "categoria": None}
    pide = req.get("registro")
    esp_req: list[str] = req.get("especialidades") or []
    cat_req = req.get("categoria")

    pide_txt = ", ".join(
        ([f"pide {pide}"] if pide else [])
        + ([f"especialidad {', '.join(esp_req)}"] if esp_req else [])
        + ([f"categoría {cat_req}"] if cat_req else [])
    )

    def _resultado(clasificacion: str, etiqueta: str, *motivos: str | None) -> dict:
        partes = [m for m in motivos if m]
        return {
            "clasificacion": clasificacion,
            "etiqueta": etiqueta,
            "motivo": "; ".join(partes) if partes else etiqueta,
            "requisitos_ds75": req,
        }

    estado = perfil.get("estado")
    if estado == "sin_inscripcion":
        return _resultado("sin_inscripcion", "Sin inscripción MOP", pide_txt or "La empresa no figura inscrita en el MOP")
    if estado == "no_habilitada":
        return _resultado("no_habilitada", "Inscripción no habilitada", pide_txt or "Inscripción sin certificado vigente")
    if estado != "inscrito":
        return _resultado("no_verificado", "Estado MOP no verificado", pide_txt or perfil.get("mensaje_error"))

    if not (pide or esp_req or cat_req):
        return _resultado("revisar_bases", "Revisar bases", "La ficha no especifica registro, especialidad ni categoría DS 75")

    inscripciones = perfil.get("inscripciones") or []
    registros = {ins.get("registro") for ins in inscripciones if ins.get("registro")}
    if pide and pide not in registros:
        tiene = ", ".join(sorted(str(r) for r in registros)) or "registro no identificado"
        return _resultado("brecha_registro", f"Brecha de registro ({pide})", pide_txt, f"tiene {tiene}")

    tenidas: dict[str, dict] = {}
    for ins in inscripciones:
        if pide and ins.get("registro") != pide:
            continue
        for e in ins.get("especialidades") or []:
            clave = _clave_especialidad(str(e.get("codigo") or ""))
            previa = tenidas.get(clave)
            if previa is None or _RANGO_CATEGORIA.get(str(e.get("categoria")), 0) > _RANGO_CATEGORIA.get(
                str(previa.get("categoria")), 0
            ):
                tenidas[clave] = e

    nota_reg = None if pide else "la ficha no indica registro"

    if not esp_req:
        mejor = max(tenidas.values(), key=lambda e: _RANGO_CATEGORIA.get(str(e.get("categoria")), 0), default=None)
        return _resultado(
            "revisar_bases",
            "Revisar bases",
            pide_txt,
            "la ficha no indica especialidad",
            f"mejor categoría del ofertante: {mejor['categoria']} ({mejor['codigo']})" if mejor else None,
        )

    faltan = [e for e in esp_req if _clave_especialidad(e) not in tenidas]
    if faltan:
        return _resultado("brecha_especialidad", "Brecha de especialidad", pide_txt, f"no tiene {', '.join(faltan)}", nota_reg)

    tiene_txt = "tiene " + ", ".join(
        f"{tenidas[_clave_especialidad(e)]['codigo']} en {tenidas[_clave_especialidad(e)]['categoria']}" for e in esp_req
    )
    if not cat_req:
        return _resultado("revisar_bases", "Revisar bases", pide_txt, tiene_txt, "la ficha no indica categoría", nota_reg)

    rango_req = _RANGO_CATEGORIA.get(cat_req)
    rangos = [_RANGO_CATEGORIA.get(str(tenidas[_clave_especialidad(e)].get("categoria"))) for e in esp_req]
    if rango_req is None or any(r is None for r in rangos):
        return _resultado("revisar_bases", "Revisar bases", pide_txt, tiene_txt, "categoría no comparable")
    if min(int(r) for r in rangos if r is not None) < rango_req:
        return _resultado("brecha_categoria", "Brecha de categoría", pide_txt, tiene_txt, nota_reg)

    return _resultado("elegible", "Coincide con la ficha", pide_txt, tiene_txt, nota_reg, "confirmar en las bases")


def _texto_ficha_para_ds75(ficha_dict: dict) -> str:
    partes = [
        str(ficha_dict.get("nombre") or ""),
        str(ficha_dict.get("descripcion") or ""),
        str(ficha_dict.get("ambito") or ""),
        str(ficha_dict.get("tipo_contratacion") or ""),
    ]
    req_of = ficha_dict.get("requisitos_oferta") or {}
    if isinstance(req_of, dict):
        for lista in req_of.values():
            if isinstance(lista, list):
                partes.extend(str(x) for x in lista)
    for c in ficha_dict.get("clausulas") or []:
        if isinstance(c, dict):
            partes.append(f"{c.get('titulo') or ''} {c.get('descripcion') or ''}")
    for c in ficha_dict.get("campos") or []:
        if isinstance(c, dict):
            partes.append(f"{c.get('etiqueta') or ''}: {c.get('valor') or ''}")
    return "\n".join(p for p in partes if p.strip())


def _ficha_publica(codigo: str, obtener_get: Any = None) -> dict | None:
    """Lee la ficha pública de Mercado Público sin ticket; None si no está disponible."""
    from extractor import ficha as ficha_mod
    from extractor.red import get as get_real

    try:
        return ficha_mod.leer((obtener_get or get_real)(ficha_mod.URL.format(codigo)), codigo)
    except Exception:
        return None


def _evaluar_ds127_licitacion(
    item: dict, minvu: Any, obtener_get: Any = None, obtener_uf: Any = None
) -> tuple[dict, str] | None:
    """Si la licitación es SERVIU/MINVU, la cruza contra el registro MINVU (DS 127); si no, None."""
    from agente.reglas.postulacion_minvu import aplica_ds127, evaluar_ds127, monto_en_uf, parse_ds127_from_text

    codigo = str(item.get("codigo") or "")
    nombre = str(item.get("nombre") or "")
    organismo = str(item.get("organismo") or item.get("comprador") or "")
    if not aplica_ds127(organismo, nombre):
        return None
    f = _ficha_publica(codigo, obtener_get)
    texto = _texto_ficha_para_ds75(f) if f else nombre
    if f and not aplica_ds127(organismo or f.get("mandante"), texto):
        return None
    if callable(minvu):  # declaración perezosa: se consulta el RENAC solo si hay obras MINVU
        minvu = minvu()
    monto_clp = item.get("monto_clp") if isinstance(item.get("monto_clp"), (int, float)) else (f or {}).get("monto_estimado_clp")
    monto_uf = monto_en_uf(
        monto_clp, (f or {}).get("moneda_codigo"), (f or {}).get("monto_estimado_original"), obtener_uf
    )
    origen = "ficha pública MP" if f else "nombre licitación (ficha no disponible)"
    return evaluar_ds127(minvu, parse_ds127_from_text(texto), monto_uf), origen


def _uf_del_dia(obtener_get: Any = None) -> Any:
    """Función perezosa que consulta la UF una sola vez (mindicador.cl)."""
    memo: dict[str, Any] = {}

    def _f() -> dict | None:
        if "uf" not in memo:
            from extractor.moneda import obtener_uf

            try:
                memo["uf"] = obtener_uf(obtener=obtener_get) if obtener_get else obtener_uf()
            except Exception:
                memo["uf"] = None
        return memo["uf"]

    return _f


def _obtener_requisitos_ds75_ficha(codigo: str, nombre: str, obtener_get: Any = None) -> tuple[dict, str]:
    """Obtiene requisitos DS 75 desde caché SQLite o leyendo la ficha pública sin ticket."""
    cacheado = _ds75_cache_get(codigo)
    if cacheado is not None:
        return cacheado, "caché"

    from extractor import ficha as ficha_mod
    from extractor.red import ErrorRed, get as get_real

    get_fn = obtener_get or get_real
    f = None
    try:
        html = get_fn(ficha_mod.URL.format(codigo))
        f = ficha_mod.leer(html, codigo)
        texto = _texto_ficha_para_ds75(f) if f else nombre
        origen = "ficha pública MP" if f else "nombre licitación"
    except (ErrorRed, Exception):
        texto = nombre
        origen = "nombre licitación (ficha no disponible)"

    req = parse_ds75_from_text(texto)
    # Solo se guarda lo leído de la ficha: si falló (red caída, formato nuevo) se reintenta la próxima vez.
    if f:
        _ds75_cache_put(codigo, nombre, req)
    return req, origen


def _fecha_cierre_item(item: dict) -> date | None:
    fechas = item.get("fechas") if isinstance(item.get("fechas"), dict) else {}
    texto = str(fechas.get("cierre") or item.get("fecha_cierre") or "")
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _sin_cerradas(resultados: list[dict], hoy: date) -> tuple[list[dict], int]:
    """Quita las que cerraron antes de hoy (el buscador las sigue listando como «Publicada»).

    Solo se compara la fecha: una que cierra hoy se mantiene, porque la hora no viene. Sin fecha
    legible no se quita (no hay cómo saberlo).
    """
    vigentes = [it for it in resultados if (f := _fecha_cierre_item(it)) is None or f >= hoy]
    return vigentes, len(resultados) - len(vigentes)


def evaluar_licitaciones_para_ofertante(
    rut: str,
    palabra_clave: str = "obra",
    region: str | None = None,
    limite: int = 8,
    forzar_recarga_mop: bool = False,
    obtener_post: Any = None,
    obtener_get: Any = None,
    minvu: Any = None,
    obtener_uf: Any = None,
) -> dict:
    """Cruza el perfil del RUT contra licitaciones activas en Mercado Público (sin ticket).

    Las obras SERVIU/MINVU se cruzan contra la inscripción MINVU declarada (`minvu`, DS 127);
    el resto, contra el certificado MOP (DS 75).
    """
    from extractor.busqueda import ErrorBusqueda, buscar
    from extractor.red import ErrorRed, get as get_real, post_buscador

    limite_seguro = max(1, min(int(limite or 8), 20))
    perfil = verificar_vigencia_mop(rut, forzar_recarga=forzar_recarga_mop)

    kw = (palabra_clave or "").strip()
    palabras = [kw] if kw and kw.lower() not in ("obra", "obras", "todas") else None
    kwargs: dict[str, Any] = {
        "estado": "publicada",
        "categoria": "obras",
        # Holgura: las primeras (orden por cierre) suelen ser «Publicada» con el cierre ya pasado.
        "max_resultados": min(limite_seguro + 10, 40),
    }
    if palabras:
        kwargs["palabras"] = palabras
    if region and region.strip():
        kwargs["region"] = region.strip()

    try:
        busq = buscar(**kwargs, obtener=obtener_post or post_buscador, obtener_get=obtener_get or get_real)
    except (ErrorRed, ErrorBusqueda) as exc:
        return {
            "perfil_mop": perfil,
            "filtros": {"palabra_clave": kw, "region": region, "limite": limite_seguro},
            "error_mercado_publico": str(exc),
            "resumen": {"total": 0, "elegibles": 0, "con_brecha": 0, "revisar_bases": 0},
            "licitaciones": [],
            "advertencia_ds75": "No se pudo consultar Mercado Público en este momento.",
        }

    vigentes, cerradas_omitidas = _sin_cerradas(busq.get("resultados") or [], date.today())
    resultados = vigentes[:limite_seguro]
    uf_fn = obtener_uf or _uf_del_dia(obtener_get)
    renac: dict[str, Any] = {}
    if minvu is None:
        # Sin registro MINVU declarado: se consulta el RENAC por RUT la primera vez que aparece una obra SERVIU/MINVU.
        def minvu() -> dict | None:  # noqa: F811
            if "perfil" not in renac:
                from agente.reglas.renac_minvu import verificar_renac

                try:
                    renac["perfil"] = verificar_renac(rut)
                except ValueError:
                    renac["perfil"] = None
            return (renac["perfil"] or {}).get("declaracion")
    evaluadas: list[dict[str, Any]] = []
    elegibles = 0
    con_brecha = 0
    revisar_bases = 0

    for item in resultados:
        codigo = str(item.get("codigo") or "")
        nombre = str(item.get("nombre") or "")
        ds127 = _evaluar_ds127_licitacion(item, minvu, obtener_get=obtener_get, obtener_uf=uf_fn)
        if ds127 is not None:
            ev, origen = ds127
        else:
            req, origen = _obtener_requisitos_ds75_ficha(codigo, nombre, obtener_get=obtener_get)
            ev = {"regimen": "DS 75", **evaluar_ds75(perfil, req)}
        cl = ev["clasificacion"]
        if cl == "elegible":
            elegibles += 1
        elif cl == "revisar_bases":
            revisar_bases += 1
        else:
            con_brecha += 1

        fechas = item.get("fechas") if isinstance(item.get("fechas"), dict) else {}
        evaluadas.append(
            {
                "codigo": codigo,
                "nombre": nombre,
                "organismo": item.get("organismo") or item.get("comprador"),
                "region": item.get("region"),
                "estado": item.get("estado") or "Publicada",
                "monto_estimado_clp": (
                    item.get("monto_clp")
                    if isinstance(item.get("monto_clp"), (int, float))
                    else item.get("monto_estimado_clp")
                    if isinstance(item.get("monto_estimado_clp"), (int, float))
                    else item.get("monto")
                    if isinstance(item.get("monto"), (int, float))
                    else None
                ),
                "monto_texto": item.get("monto") if isinstance(item.get("monto"), str) else None,
                "moneda": item.get("moneda") or "CLP",
                "fecha_cierre": fechas.get("cierre") or item.get("fecha_cierre"),
                "reclamos_pago_12m": item.get("reclamos_pago_12m"),
                "origen_ds75": origen,
                "url_bases": url_ficha_mercadopublico(codigo),
                **ev,
            }
        )

    return {
        "perfil_mop": perfil,
        "perfil_renac": renac.get("perfil"),
        "filtros": {"palabra_clave": kw or "obras", "region": region or None, "limite": limite_seguro},
        "cerradas_omitidas": cerradas_omitidas,
        "resumen": {
            "total": len(evaluadas),
            "elegibles": elegibles,
            "con_brecha": con_brecha,
            "revisar_bases": revisar_bases,
        },
        "licitaciones": evaluadas,
        "advertencia_ds75": (
            "Requisitos DS 75 (MOP) y DS 127 (SERVIU/MINVU) detectados por regex solo en la ficha pública de "
            "Mercado Público; el registro MINVU es el que declaró la empresa. Las bases (archivos adjuntos) están "
            "protegidas con CAPTCHA y no se leen: ninguna licitación se marca como «puede postular» y el ofertante "
            "debe revisar las bases (url_bases). No se excluye ninguna."
        ),
    }
