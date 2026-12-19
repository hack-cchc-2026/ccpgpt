"""Revisión de admisibilidad de la oferta antes de enviarla (código, sin LLM ni red).

Por qué existe: en las 224 actas de deserción leídas (obras Mercado Público 2020-2025), la
primera causa fue «ofertas inadmisibles» (68) y la segunda «el adjudicatario no firma o no
entrega la garantía» (41); «precio sobre el presupuesto» explica 24. En JUNJI, 10 de 19
ofertas caídas lo fueron por un error formal (5 en la garantía de seriedad). Para una
constructora, no quedar fuera por forma es la palanca más directa y la que un agente sí controla.

Dos fuentes, sin CAPTCHA la primera:
1. La ficha de Mercado Público (`licitacion.json` de la foto): garantías con monto, unidad,
   vencimiento y glosa; requisitos administrativos, técnicos y económicos (anexos); fechas.
2. Las bases administrativas indexadas (si la persona las adjuntó): frases textuales de
   garantías, anexos y causales de rechazo, con doc_id y página para que F4 las verifique.

Si se entregan los datos de la oferta, se contrastan con lo exigido. Todo número sale de aquí
(con `calculo_id` en el conector): la IA no calcula ni infiere requisitos.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, timedelta

from agente.reglas.validacion import _fecha_dt
from agente.verificacion.citas import LARGO_MINIMO as LARGO_MINIMO_CITA

POR_QUE_IMPORTA = {
    "actas_desiertas_obras_2020_2025": {
        "total": 224,
        "ofertas_inadmisibles": 68,
        "adjudicatario_no_firma_o_no_entrega_garantia": 41,
        "error_en_las_bases": 24,
        "precio_sobre_presupuesto": 24,
    },
    "junji_ofertas_caidas": {"total": 19, "error_formal": 10, "en_garantia_de_seriedad": 5},
    "fuente": "modelos/riesgo_desierta/RESUMEN_TRABAJO.md y analisis/salida/junji_actas.md",
}

# Frases de las bases que suelen decidir la admisibilidad.
ANCLAS_BASES = {
    "garantia_seriedad": r"garant[ií]as?\s+de\s+(la\s+)?seriedad",
    "garantia_fiel_cumplimiento": r"fiel\s+(y\s+oportuno\s+)?cumplimiento",
    "anexos": r"\banexo\s*(n[°º.o]*\s*)?\d+",
    "causales_inadmisibilidad": (
        r"inadmisib|ser[áa]n?\s+rechazad|quedar[áa]\s+.{0,30}rechazad|no\s+ser[áa]n?\s+admitid"
        r"|causal(es)?\s+de\s+(rechazo|exclusi)|fuera\s+de\s+bases"
    ),
    "registro_inscripcion": r"registro\s+(general\s+|nacional\s+)?de\s+contratistas|chileproveedores|registro\s+de\s+proveedores",
    "experiencia": r"experiencia\s+(del\s+oferente|acreditad|m[ií]nima|en\s+obras)|obras\s+similares",
    "formato_oferta_economica": r"(formato|formulario)\s+(oficial|de\s+oferta)|itemizado\s+oficial|sin\s+modificar",
}

NOMBRES = {
    "garantia_seriedad": "Garantía de seriedad de la oferta",
    "garantia_fiel_cumplimiento": "Garantía de fiel cumplimiento (para poder firmar si se gana)",
    "anexos": "Anexos exigidos",
    "causales_inadmisibilidad": "Causales de inadmisibilidad o rechazo",
    "registro_inscripcion": "Registro o inscripción exigida",
    "experiencia": "Experiencia exigida",
    "formato_oferta_economica": "Formato de la oferta económica",
}

# Condiciones de forma que, según las actas, tumban ofertas: se marcan si la ficha o las bases las piden.
PUNTOS_DE_FALLA = {
    "entrega_fisica_oficina_partes": r"oficina\s+de\s+partes",
    "documento_original": r"\boriginal\b",
    "glosa_obligatoria": r"\bglosa\b",
    "fecha_de_emision_exigida": r"fecha\s+de\s+emisi[óo]n",
    "rechazo_automatico": r"rechaz|inadmisib",
    "copia_digital_en_portal": r"copia\s+digital|mercadopublico",
}

_MAX_CITA = 320
_INSTRUCCION = {"debera", "deberan", "decir", "indicar", "señalar", "senalar", "garantizar",
                "seriedad", "oferta", "proceso", "licitacion", "publica", "denominado"}
_ANEXO_NUM = re.compile(r"anexo\s*(?:n[°º.o]*\s*)?(\d+)", re.I)
# Identificador de anexo: 1, 1-A, 1B, A, II. Una letra o romano suelto solo cuenta si va seguido de
# ":", "." o guion o al final ("ANEXO A: IDENTIFICACIÓN"), para no leer «anexo a las bases».
_ANEXO_ID = re.compile(
    r"anexo\s*(?:n[°º.o]*\s*)?(\d+(?:(?:-?|\s*-\s*)[a-z](?![a-z]))?|(?:[ivx]+|[a-z])(?=\s*(?:[:.\-–]|$)))",
    re.I)


def _id_anexo(texto: str) -> str | None:
    m = _ANEXO_ID.search(str(texto))
    return re.sub(r"[\s-]", "", m.group(1)).upper() if m else None


def _ids_salida(ids) -> list:
    """Ids ordenados; los puramente numéricos vuelven como int (compatibilidad con anexos [1, 2, 6])."""
    return [int(x) if x.isdigit() else x for x in sorted(ids, key=_orden_anexo)]


def _orden_anexo(x: str):
    m = re.match(r"(\d+)(.*)", x)
    return (0, int(m.group(1)), m.group(2)) if m else (1, 0, x)
_VIGENCIA_DIAS = re.compile(r"vigencia[^.\n]{0,80}?(\d{1,3})\s*d[ií]as", re.I)
_PORCENTAJE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
# Instrumentos de garantía que aceptan las bases chilenas (Ley 19.886 y DS 75).
INSTRUMENTOS = {
    "boleta_bancaria": r"boleta(s)?(\s+bancaria|\s+de\s+garant[ií]a)?",
    "vale_vista": r"vales?\s+vistas?",
    "poliza_seguro": r"p[óo]lizas?(\s+de\s+seguro)?",
    "certificado_fianza": r"certificados?\s+de\s+fianza",
    "deposito_a_plazo": r"dep[óo]sitos?\s+a\s+plazo",
}
_NEGACION = re.compile(r"(no\s+se\s+(aceptar|admitir)|no\s+ser[áa]n?\s+(aceptad|admitid)|excepto|salvo|"
                       r"excluy|prohib)[^.\n]{0,60}$", re.I)


def _instrumento(texto: str) -> str | None:
    for clave, patron in INSTRUMENTOS.items():
        if re.search(patron, texto or "", re.I):
            return clave
    return None


def _instrumentos_en(textos: list[str]) -> tuple[set[str], set[str]]:
    """(admitidos, prohibidos) que mencionan la ficha y las bases."""
    admitidos, prohibidos = set(), set()
    for t in textos:
        for clave, patron in INSTRUMENTOS.items():
            for m in re.finditer(patron, t or "", re.I):
                (prohibidos if _NEGACION.search(t[max(0, m.start() - 80):m.start()]) else admitidos).add(clave)
    return admitidos - prohibidos, prohibidos


def _norm(texto: str) -> str:
    sin = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sin if not unicodedata.combining(c)).lower()


def _fecha(valor) -> date | None:
    if not valor:
        return None
    if isinstance(valor, date):
        return valor if not isinstance(valor, datetime) else valor.date()
    dt = _fecha_dt(str(valor))              # ISO con o sin zona, y DD-MM-AAAA o DD/MM/AAAA
    return dt.date() if dt else None


def _num(valor) -> float | None:
    if valor is None or valor == "" or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor) if math.isfinite(valor) else None
    s = re.sub(r"(?i)\s*clp\b", "", str(valor)).strip().replace("$", "").replace(" ", "")
    s = re.sub(r"\.-$", "", s)                                   # «2.817.000.-»
    if re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+(,\d+)?", s):  # 2.817.000 o -2.817.000,5
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _frase(texto: str, inicio: int, fin: int) -> str:
    """Frase textual (substring exacto de la página) alrededor de una coincidencia.

    Si la frase queda más corta que lo que F4 acepta como cita («Anexo 1.»), se suma la frase
    siguiente (o la anterior) hasta alcanzar el mínimo o agotar la página."""
    ini = max(texto.rfind(".", 0, inicio), texto.rfind("\n", 0, inicio)) + 1
    cands = [p for p in (texto.find(".", fin), texto.find("\n", fin)) if p != -1]
    fin_frase = min(cands) + 1 if cands else len(texto)
    while len(texto[ini:fin_frase].strip()) < LARGO_MINIMO_CITA:
        if fin_frase < len(texto):
            cands = [p for p in (texto.find(".", fin_frase + 1), texto.find("\n", fin_frase + 1)) if p != -1]
            fin_frase = min(cands) + 1 if cands else len(texto)
        elif ini > 0:
            ini = max(texto.rfind(".", 0, ini - 1), texto.rfind("\n", 0, ini - 1)) + 1
        else:
            break
    if fin_frase - ini > _MAX_CITA:
        ini = max(ini, inicio - _MAX_CITA // 2)
        fin_frase = min(len(texto), ini + _MAX_CITA)
    return texto[ini:fin_frase].strip()


def _citas_bases(indice, caso_id: str, docs: list[dict] | None = None) -> tuple[dict[str, list[dict]], list[str]]:
    if docs is None:
        # Las reconocidas solo por su contenido van por la vía de «otros», que pide confirmarlas.
        docs = [d for d in indice.documentos(caso_id)
                if d["tipo"] == "bases_administrativas" and "tipo_segun" not in d]
    citas: dict[str, list[dict]] = {k: [] for k in ANCLAS_BASES}
    for d in docs:
        for n in range(1, (indice.n_paginas(caso_id, d["doc_id"]) or 0) + 1):
            texto = indice.pagina(caso_id, d["doc_id"], n) or ""
            for clave, patron in ANCLAS_BASES.items():
                for m in re.finditer(patron, texto, re.I):
                    frase = _frase(texto, m.start(), m.end())
                    if frase and all(c["cita"] != frase for c in citas[clave]) and len(citas[clave]) < 6:
                        citas[clave].append({"doc_id": d["doc_id"], "pagina": n, "cita": frase})
    return citas, [d["doc_id"] for d in docs]


def _textos_ficha(lic: dict) -> list[str]:
    """Cláusulas y criterios de evaluación de la ficha como textos sueltos."""
    textos = []
    for campo in ("clausulas", "criterios_evaluacion"):
        for c in lic.get(campo) or []:
            if isinstance(c, dict):
                textos.append(" ".join(str(c.get(k) or "") for k in
                                       ("titulo", "nombre", "descripcion", "observaciones")).strip())
            elif isinstance(c, str):
                textos.append(c)
    return [t for t in textos if t]


def _garantias_ficha(lic: dict) -> dict[str, dict]:
    salida = {}
    for g in lic.get("garantias") or []:
        tipo = _norm(g.get("tipo"))
        clave = ("garantia_seriedad" if "seriedad" in tipo
                 else "garantia_fiel_cumplimiento" if "fiel" in tipo else None)
        if clave and clave not in salida:
            salida[clave] = g
    return salida


def _requisito_garantia(g: dict, presupuesto_oficial: float | None) -> dict:
    unidad = _norm(g.get("unidad"))
    monto = _num(g.get("monto"))
    exigido = {"monto_texto": g.get("monto"), "unidad": g.get("unidad"),
               "vencimiento": g.get("vencimiento"), "beneficiario": g.get("beneficiario"),
               "glosa_exigida": g.get("glosa")}
    if monto is not None and ("peso" in unidad or unidad in ("clp", "$")):
        exigido["monto_minimo_clp"] = round(monto)
    elif monto is not None and "%" in unidad:
        exigido["porcentaje"] = monto
        if presupuesto_oficial and "seriedad" in _norm(g.get("tipo")):
            exigido["monto_minimo_clp_referencial"] = round(presupuesto_oficial * monto / 100.0)
            exigido["base_porcentaje"] = "presupuesto oficial de la ficha (confirmar en bases)"
    texto = " ".join(str(g.get(k) or "") for k in ("descripcion", "glosa", "restitucion"))
    exigido["texto_ficha"] = texto.strip()
    puntos = []
    for clave, patron in PUNTOS_DE_FALLA.items():
        m = re.search(patron, texto, re.I)
        if m:
            puntos.append({"punto": clave, "cita_ficha": _frase(texto, m.start(), m.end())})
    if g.get("glosa") and not any(p["punto"] == "glosa_obligatoria" for p in puntos):
        # El campo «glosa» de la ficha es la glosa exigida, aunque el texto no diga «glosa».
        puntos.append({"punto": "glosa_obligatoria", "cita_ficha": str(g["glosa"])[:_MAX_CITA]})
    return {"exigido": exigido, "puntos_de_falla": puntos}


def _anexos_ficha(lic: dict) -> list[dict]:
    req = lic.get("requisitos_oferta") or {}
    salida = []
    for categoria in ("administrativos", "tecnicos", "economicos"):
        for texto in req.get(categoria) or []:
            m = _ANEXO_NUM.search(texto)
            salida.append({"categoria": categoria, "texto": texto,
                           "anexo_n": int(m.group(1)) if m else None, "anexo_id": _id_anexo(texto)})
    return salida


def revisar_admisibilidad(indice, caso_id: str, oferta: dict | None = None,
                          hoy: date | None = None) -> dict:
    """Checklist de admisibilidad con citas y, si hay `oferta`, contraste punto por punto.

    `oferta` (todo opcional): garantia_seriedad {monto_clp, vencimiento (AAAA-MM-DD),
    fecha_emision, instrumento, glosa}, anexos_incluidos (lista de números o textos),
    oferta_total_clp, itemizado_total_clp, fecha_entrega (AAAA-MM-DD), garantia_fiel_disponible
    (bool: la empresa puede emitir la de fiel cumplimiento si gana).
    """
    lic = indice.licitacion(caso_id) or {}
    oferta = oferta or {}
    presupuesto = _num(lic.get("monto_estimado_clp")) if lic.get("monto_publicado", True) else None
    citas, docs_ba = _citas_bases(indice, caso_id)
    # Sin documento marcado como bases, las bases suelen venir dentro de la resolución que las
    # aprueba (tipo «otro» en Mercado Público): se buscan ahí y se dice de dónde salieron.
    docs_otros: list[str] = []
    if not docs_ba:
        otros = [d for d in indice.documentos(caso_id)
                 if d["tipo"] == "otro" or (d["tipo"] == "bases_administrativas" and "tipo_segun" in d)]
        citas_o, docs_o = _citas_bases(indice, caso_id, otros)
        if any(citas_o.values()):
            citas, docs_otros = citas_o, docs_o
    # La ficha también trae cláusulas y criterios: sus anclas cuentan como fuente (con doc_id
    # «ficha»), sobre todo cuando no hay bases adjuntas.
    for i, texto in enumerate(_textos_ficha(lic)):
        for clave, patron in ANCLAS_BASES.items():
            for m in re.finditer(patron, texto, re.I):
                frase = _frase(texto, m.start(), m.end())
                if frase and all(c["cita"] != frase for c in citas[clave]) and len(citas[clave]) < 6:
                    citas[clave].append({"doc_id": "ficha", "pagina": None, "cita": frase,
                                         "campo_ficha": "clausulas/criterios_evaluacion"})
    entregas_garantia = [o for o in lic.get("fechas_otras") or []
                         if isinstance(o, dict) and "garant" in _norm(o.get("nombre"))]
    gar_ficha = _garantias_ficha(lic)
    anexos = _anexos_ficha(lic)
    cierre = _fecha((lic.get("fechas") or {}).get("cierre_ofertas"))
    publicacion = _fecha((lic.get("fechas") or {}).get("publicacion"))

    requisitos = []
    for clave, nombre in NOMBRES.items():
        r = {"id": clave, "requisito": nombre, "citas_bases": citas.get(clave, [])}
        if clave in gar_ficha:
            r["ficha"] = _requisito_garantia(gar_ficha[clave], presupuesto)
        if clave == "garantia_seriedad" and entregas_garantia:
            r["entrega_fisica"] = entregas_garantia
        if clave == "garantia_seriedad":
            vig = [int(m.group(1)) for c in citas[clave] for m in [_VIGENCIA_DIAS.search(c["cita"])] if m]
            pct = [float(m.group(1).replace(",", ".")) for c in citas[clave]
                   for m in [_PORCENTAJE.search(c["cita"])] if m]
            if vig:
                r["vigencia_minima_dias_bases"] = max(vig)
            if pct:
                r["porcentaje_bases"] = pct[0]
                if presupuesto:
                    r["monto_minimo_clp_segun_bases"] = round(presupuesto * pct[0] / 100.0)
        if clave == "anexos":
            nums = {m.group(1) for c in citas[clave] for m in _ANEXO_NUM.finditer(c["cita"])}
            nums |= {a["anexo_id"] for a in anexos if a["anexo_id"]}
            r["ficha"] = anexos
            # Ids como texto: 1-A y 1-B ya no colapsan en 1 (A05-07). Los numéricos siguen como int.
            r["anexos_exigidos_n"] = [int(x) if x.isdigit() else x for x in sorted(nums, key=_orden_anexo)]
            r["documentos_sin_numero"] = [a["texto"] for a in anexos if not a["anexo_id"]]
        r["encontrado"] = bool(r["citas_bases"] or r.get("ficha"))
        requisitos.append(r)

    chequeos = (_contrastar(requisitos, oferta, presupuesto, cierre, hoy or date.today(),
                            publicacion=publicacion) if oferta else [])
    if oferta and oferta.get("garantia_seriedad") and entregas_garantia:
        e = entregas_garantia[0]
        _chequeo(chequeos, "garantia_seriedad_entrega", "no_verificable",
                 f"La ficha fija «{e.get('nombre')}» hasta {e.get('fecha')}, antes del cierre de "
                 "ofertas: confirma que la garantía física llega a tiempo.", plazo=e.get("fecha"))
    n = {e: sum(1 for c in chequeos if c["estado"] == e) for e in ("falla", "ok", "no_verificable")}
    sin_fuente = [r["id"] for r in requisitos if not r["encontrado"]]
    advertencias = []
    if not docs_ba and docs_otros:
        advertencias.append(
            "Ningún documento viene marcado como bases administrativas; los requisitos se buscaron en "
            + ", ".join(docs_otros) + " (resoluciones u otros adjuntos). Confirma que contienen las bases.")
    elif not docs_ba:
        advertencias.append(
            "Sin bases administrativas en la foto: la revisión usa solo la ficha de Mercado Público. "
            "Adjunta las bases (python -m extractor adjuntos) para ver causales de rechazo y vigencias.")
    if sin_fuente:
        advertencias.append("Requisitos sin fuente en ficha ni bases (revísalos a mano): " + ", ".join(sin_fuente))
    for c in chequeos:
        if c.get("contradiccion_ficha_bases"):
            advertencias.append(
                f"CONTRADICCIÓN FICHA vs BASES ({c['chequeo']}): {c['contradiccion_ficha_bases']} "
                "Se contrastó contra lo más exigente; pregúntalo en el foro antes de ofertar.")
    # Honestidad: "lista para enviar" solo si nada falla, nada quedó sin verificar, hay bases y
    # todo requisito tiene fuente. Lo que no se revisó no se da por cumplido.
    motivos = []
    if n["falla"]:
        motivos.append(f"{n['falla']} chequeo(s) con falla")
    if n["no_verificable"]:
        motivos.append(f"{n['no_verificable']} chequeo(s) sin verificar")
    if not docs_ba and not docs_otros:
        motivos.append("sin bases administrativas")
    if sin_fuente:
        motivos.append("requisitos sin fuente: " + ", ".join(sin_fuente))
    return {
        "caso": caso_id,
        "fuentes": {"ficha": bool(lic), "bases_administrativas": docs_ba,
                    "bases_en_otros_documentos": docs_otros},
        "presupuesto_oficial_clp": round(presupuesto) if presupuesto else None,
        "cierre_ofertas": cierre.isoformat() if cierre else None,
        "requisitos": requisitos,
        "chequeos_oferta": chequeos,
        "resumen": {
            "n_falla": n["falla"], "n_ok": n["ok"], "n_no_verificable": n["no_verificable"],
            "lista_para_enviar": not motivos if chequeos else None,
            "motivos_no_lista": motivos if chequeos else [],
        },
        "por_que_importa": POR_QUE_IMPORTA,
        "advertencias": advertencias,
        "nota": ("Revisión de forma, no jurídica: lo que no aparece en ficha ni bases no se da por "
                 "cumplido. Las citas de bases traen doc_id y página para registrarlas como hallazgo."),
    }


def _chequeo(chequeos: list, id_: str, estado: str, detalle: str, **extra):
    chequeos.append({"chequeo": id_, "estado": estado, "detalle": detalle, **extra})


def _contrastar(requisitos: list[dict], oferta: dict, presupuesto: float | None,
                cierre: date | None, hoy: date, publicacion: date | None = None) -> list[dict]:
    req = {r["id"]: r for r in requisitos}
    ch: list[dict] = []
    gs = oferta.get("garantia_seriedad") or {}
    rs = req["garantia_seriedad"]
    exig = (rs.get("ficha") or {}).get("exigido") or {}

    if rs["encontrado"] and not gs:
        _chequeo(ch, "garantia_seriedad_presente", "falla",
                 "La licitación exige garantía de seriedad y la oferta no la declara.")
    if gs:
        # Ficha y bases pueden pedir cosas distintas: se contrasta contra lo más exigente y la
        # diferencia se reporta (pregunta típica de foro), en vez de quedarse con la ficha (A05-06).
        min_ficha, min_bases = exig.get("monto_minimo_clp"), rs.get("monto_minimo_clp_segun_bases")
        candidatos = [m for m in (min_ficha, min_bases) if m is not None]
        minimo = max(candidatos) if candidatos else exig.get("monto_minimo_clp_referencial")
        contra_monto = (f"la ficha pide {round(min_ficha)} CLP y las bases {round(min_bases)} CLP."
                        if min_ficha is not None and min_bases is not None and round(min_ficha) != round(min_bases)
                        else None)
        monto = _num(gs.get("monto_clp"))
        if monto is not None and monto <= 0:
            _chequeo(ch, "garantia_seriedad_monto", "falla", "La garantía declarada es de $0 o negativa.")
        elif minimo is None or monto is None:
            _chequeo(ch, "garantia_seriedad_monto", "no_verificable",
                     "Falta el monto exigido (ficha/bases) o el monto de la garantía de la oferta.")
        else:
            _chequeo(ch, "garantia_seriedad_monto", "ok" if monto >= minimo else "falla",
                     f"Garantía {round(monto)} CLP frente a mínimo {round(minimo)} CLP.",
                     exigido_clp=round(minimo), ofertado_clp=round(monto),
                     diferencia_clp=round(monto - minimo),
                     **({"contradiccion_ficha_bases": contra_monto} if contra_monto else {}))

        venc_of = _fecha(gs.get("vencimiento"))
        venc_ficha = _fecha(exig.get("vencimiento"))
        dias_bases = rs.get("vigencia_minima_dias_bases")
        venc_bases = cierre + timedelta(days=dias_bases) if (dias_bases and cierre) else None
        exigidos = [v for v in (venc_ficha, venc_bases) if v]
        if venc_of and ((cierre and venc_of < cierre) or venc_of < hoy):
            # Vencida o vence antes del cierre: no cubre la oferta, exija lo que exija la ficha.
            _chequeo(ch, "garantia_seriedad_vencimiento", "falla",
                     f"Vence {venc_of.isoformat()}, antes del cierre de ofertas"
                     + (f" ({cierre.isoformat()})" if cierre else "") + " o ya vencida.")
        elif exigidos and venc_of:
            venc_exig = max(exigidos)
            contra_venc = (f"la ficha pide vencimiento {venc_ficha.isoformat()} y las bases {dias_bases} días "
                           f"desde el cierre ({venc_bases.isoformat()})."
                           if venc_ficha and venc_bases and venc_ficha != venc_bases else None)
            fuente = "las bases" if venc_exig == venc_bases and venc_exig != venc_ficha else "la ficha"
            _chequeo(ch, "garantia_seriedad_vencimiento", "ok" if venc_of >= venc_exig else "falla",
                     f"Vence {venc_of.isoformat()}; {fuente} exige hasta al menos {venc_exig.isoformat()}.",
                     dias_de_holgura=(venc_of - venc_exig).days,
                     **({"dias_vigencia": (venc_of - cierre).days, "dias_exigidos": dias_bases}
                        if venc_bases and cierre else {}),
                     **({"contradiccion_ficha_bases": contra_venc} if contra_venc else {}))
        else:
            _chequeo(ch, "garantia_seriedad_vencimiento", "no_verificable",
                     "Falta el vencimiento exigido (ficha/bases) o el de la garantía de la oferta.")

        emision = _fecha(gs.get("fecha_emision"))
        pide_emision = any(p["punto"] == "fecha_de_emision_exigida"
                           for p in (rs.get("ficha") or {}).get("puntos_de_falla", []))
        if emision and cierre and emision > cierre:
            _chequeo(ch, "garantia_seriedad_emision", "falla",
                     f"Emitida {emision.isoformat()}, después del cierre {cierre.isoformat()}.")
        elif emision and publicacion and emision < publicacion:
            _chequeo(ch, "garantia_seriedad_emision", "falla",
                     f"Emitida {emision.isoformat()}, antes de publicarse la licitación "
                     f"({publicacion.isoformat()}): no puede referirse a este proceso.")
        elif pide_emision:
            # La regla exacta de las bases no se verifica en código: nunca "ok" (A05-04).
            _chequeo(ch, "garantia_seriedad_emision", "no_verificable",
                     "La ficha condiciona la fecha de emisión de la garantía: confírmala contra el "
                     "plazo de las bases antes de enviar.")

        textos_inst = [exig.get("texto_ficha") or ""] + [c["cita"] for c in rs.get("citas_bases") or []]
        admitidos, prohibidos = _instrumentos_en(textos_inst)
        ofrecido_txt = gs.get("instrumento")
        ofrecido = _instrumento(ofrecido_txt) if ofrecido_txt else None
        if ofrecido_txt or admitidos or prohibidos:
            if not ofrecido_txt:
                estado, det = "no_verificable", ("Las fuentes mencionan " + ", ".join(sorted(admitidos | prohibidos))
                                                 + " y la oferta no declara el instrumento.")
            elif ofrecido is None:
                estado, det = "no_verificable", f"Instrumento «{ofrecido_txt}» no reconocido."
            elif ofrecido in prohibidos:
                estado, det = "falla", f"Las fuentes excluyen {ofrecido} como garantía de seriedad."
            elif ofrecido in admitidos:
                estado, det = "ok", f"{ofrecido} figura entre los instrumentos mencionados por ficha/bases."
            elif admitidos:
                estado, det = "falla", (f"Las fuentes piden {', '.join(sorted(admitidos))} y la oferta trae "
                                        f"{ofrecido}: confirma en las bases si se acepta otro instrumento.")
            else:
                estado, det = "no_verificable", "Ficha y bases no indican qué instrumentos se aceptan."
            _chequeo(ch, "garantia_seriedad_instrumento", estado, det,
                     instrumento_ofrecido=ofrecido, instrumentos_mencionados=sorted(admitidos),
                     instrumentos_excluidos=sorted(prohibidos))

        if exig.get("glosa_exigida"):
            glosa = _norm(gs.get("glosa"))
            exigida = exig["glosa_exigida"]
            citada = re.search(r"[“\"«](.+?)[”\"»]", exigida)
            fuente_glosa = _norm(citada.group(1) if citada else exigida)
            palabras = [w for w in re.findall(r"[a-z]{5,}", fuente_glosa) if w not in _INSTRUCCION][:10]
            # Códigos con dígitos (ruta W-571, BIP 40077951-0, LP 29-2026) deben venir exactos (A05-05).
            codigos = list(dict.fromkeys(t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", fuente_glosa)
                                         if re.search(r"\d", t)))
            clave_glosa = palabras + codigos
            tokens_glosa = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", glosa))
            faltan = [w for w in clave_glosa if (w not in tokens_glosa if w in codigos else w not in glosa)]
            if not glosa or not clave_glosa:
                estado = "no_verificable"
            else:
                estado = "ok" if not faltan else "falla"
            _chequeo(ch, "garantia_seriedad_glosa", estado,
                     "La glosa de la garantía debe decir lo que pide la ficha."
                     + (f" Faltan términos: {', '.join(faltan)}." if glosa and faltan else "")
                     + (" No se extrajeron términos comparables de la glosa exigida." if glosa and not clave_glosa else ""))

    exig_n = {str(x) for x in req["anexos"].get("anexos_exigidos_n") or []}
    incluidos = oferta.get("anexos_incluidos")
    sin_numero = req["anexos"].get("documentos_sin_numero") or []
    if sin_numero:
        textos_inc = [_norm(str(a)) for a in incluidos or []]
        faltan_doc = [d for d in sin_numero
                      if not any(_norm(d).split(":")[0].strip() in t for t in textos_inc)]
        _chequeo(ch, "documentos_sin_numero", "ok" if incluidos is not None and not faltan_doc else "no_verificable",
                 "Documentos exigidos sin número de anexo: " + "; ".join(sin_numero)
                 + (". Confirma que la oferta los trae." if faltan_doc or incluidos is None else "."),
                 exigidos=sin_numero, sin_confirmar=faltan_doc if incluidos is not None else sin_numero)
    if exig_n and incluidos is None:
        _chequeo(ch, "anexos_completos", "no_verificable",
                 f"La licitación exige los anexos {', '.join(sorted(exig_n, key=_orden_anexo))} y la oferta "
                 "no declara cuáles incluye (anexos_incluidos).", exigidos=_ids_salida(exig_n))
    elif exig_n:
        nums = set()
        for a in incluidos:
            if isinstance(a, bool) or not isinstance(a, (int, str)):
                continue
            ident = _id_anexo(a if str(a).lower().lstrip().startswith("anexo") else f"anexo {a}")
            if ident:
                nums.add(ident)
        faltan = sorted(exig_n - nums, key=_orden_anexo)
        _chequeo(ch, "anexos_completos", "ok" if not faltan else "falla",
                 "Todos los anexos exigidos están." if not faltan
                 else f"Faltan los anexos: {', '.join(map(str, faltan))}.",
                 exigidos=_ids_salida(exig_n), faltantes=_ids_salida(faltan))

    total, itemizado = _num(oferta.get("oferta_total_clp")), _num(oferta.get("itemizado_total_clp"))
    if total is not None and itemizado is not None:
        dif = round(total - itemizado)
        _chequeo(ch, "itemizado_cuadra_con_oferta", "ok" if abs(dif) <= 1 else "falla",
                 "El itemizado suma lo mismo que la oferta." if abs(dif) <= 1
                 else f"El itemizado difiere de la oferta en {dif} CLP.", diferencia_clp=dif)
    if total is not None and total <= 0:
        _chequeo(ch, "oferta_sobre_presupuesto", "falla",
                 "El monto total de la oferta es cero o negativo: revisa la oferta económica.")
    elif total is not None and presupuesto:
        razon = total / presupuesto
        _chequeo(ch, "oferta_sobre_presupuesto", "ok" if razon <= 1.0 else "falla",
                 f"Oferta = {razon:.4f} veces el presupuesto oficial de la ficha"
                 + ("." if razon <= 1.0 else
                    "; el mandante puede declararla inadmisible o desierta si no tiene fondos (24 de 224 actas)."),
                 razon_sobre_presupuesto=round(razon, 4))

    entrega = _fecha(oferta.get("fecha_entrega"))
    if entrega and cierre:
        _chequeo(ch, "entrega_antes_del_cierre", "ok" if entrega <= cierre else "falla",
                 f"Entrega {entrega.isoformat()}, cierre {cierre.isoformat()}.")
    elif cierre and cierre < hoy:
        _chequeo(ch, "entrega_antes_del_cierre", "falla", f"La licitación cerró el {cierre.isoformat()}.")

    if req["garantia_fiel_cumplimiento"]["encontrado"]:
        fiel = oferta.get("garantia_fiel_disponible")
        _chequeo(ch, "puede_firmar_si_gana",
                 "no_verificable" if fiel is None else ("ok" if fiel else "falla"),
                 "Si gana, debe entregar la garantía de fiel cumplimiento para firmar "
                 "(41 de 224 desiertas: el adjudicado no firmó o no entregó la garantía)."
                 + (" La oferta no dice si puede emitirla (garantia_fiel_disponible)." if fiel is None else ""))
    return ch
