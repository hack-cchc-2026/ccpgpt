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

import re
import unicodedata
from datetime import date, datetime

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
_VIGENCIA_DIAS = re.compile(r"vigencia[^.\n]{0,80}?(\d{1,3})\s*d[ií]as", re.I)
_PORCENTAJE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def _norm(texto: str) -> str:
    sin = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sin if not unicodedata.combining(c)).lower()


def _fecha(valor) -> date | None:
    if not valor:
        return None
    if isinstance(valor, date):
        return valor if not isinstance(valor, datetime) else valor.date()
    try:
        return datetime.fromisoformat(str(valor).strip()[:19]).date()
    except ValueError:
        return None


def _num(valor) -> float | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace("$", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):        # 2.817.000 o 2.817.000,5
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _frase(texto: str, inicio: int, fin: int) -> str:
    """Frase textual (substring exacto de la página) alrededor de una coincidencia."""
    ini = max(texto.rfind(".", 0, inicio), texto.rfind("\n", 0, inicio)) + 1
    cands = [p for p in (texto.find(".", fin), texto.find("\n", fin)) if p != -1]
    fin_frase = min(cands) + 1 if cands else len(texto)
    if fin_frase - ini > _MAX_CITA:
        ini = max(ini, inicio - _MAX_CITA // 2)
        fin_frase = min(len(texto), ini + _MAX_CITA)
    return texto[ini:fin_frase].strip()


def _citas_bases(indice, caso_id: str) -> tuple[dict[str, list[dict]], list[str]]:
    docs = [d for d in indice.documentos(caso_id) if d["tipo"] == "bases_administrativas"]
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
                           "anexo_n": int(m.group(1)) if m else None})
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
    gar_ficha = _garantias_ficha(lic)
    anexos = _anexos_ficha(lic)
    cierre = _fecha((lic.get("fechas") or {}).get("cierre_ofertas"))

    requisitos = []
    for clave, nombre in NOMBRES.items():
        r = {"id": clave, "requisito": nombre, "citas_bases": citas.get(clave, [])}
        if clave in gar_ficha:
            r["ficha"] = _requisito_garantia(gar_ficha[clave], presupuesto)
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
            nums = {int(m.group(1)) for c in citas[clave] for m in _ANEXO_NUM.finditer(c["cita"])}
            nums |= {a["anexo_n"] for a in anexos if a["anexo_n"] is not None}
            r["ficha"] = anexos
            r["anexos_exigidos_n"] = sorted(nums)
        r["encontrado"] = bool(r["citas_bases"] or r.get("ficha"))
        requisitos.append(r)

    chequeos = _contrastar(requisitos, oferta, presupuesto, cierre, hoy or date.today()) if oferta else []
    n = {e: sum(1 for c in chequeos if c["estado"] == e) for e in ("falla", "ok", "no_verificable")}
    sin_fuente = [r["id"] for r in requisitos if not r["encontrado"]]
    advertencias = []
    if not docs_ba:
        advertencias.append(
            "Sin bases administrativas en la foto: la revisión usa solo la ficha de Mercado Público. "
            "Adjunta las bases (python -m extractor adjuntos) para ver causales de rechazo y vigencias.")
    if sin_fuente:
        advertencias.append("Requisitos sin fuente en ficha ni bases (revísalos a mano): " + ", ".join(sin_fuente))
    # Honestidad: "lista para enviar" solo si nada falla, nada quedó sin verificar, hay bases y
    # todo requisito tiene fuente. Lo que no se revisó no se da por cumplido.
    motivos = []
    if n["falla"]:
        motivos.append(f"{n['falla']} chequeo(s) con falla")
    if n["no_verificable"]:
        motivos.append(f"{n['no_verificable']} chequeo(s) sin verificar")
    if not docs_ba:
        motivos.append("sin bases administrativas")
    if sin_fuente:
        motivos.append("requisitos sin fuente: " + ", ".join(sin_fuente))
    return {
        "caso": caso_id,
        "fuentes": {"ficha": bool(lic), "bases_administrativas": docs_ba},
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
                cierre: date | None, hoy: date) -> list[dict]:
    req = {r["id"]: r for r in requisitos}
    ch: list[dict] = []
    gs = oferta.get("garantia_seriedad") or {}
    rs = req["garantia_seriedad"]
    exig = (rs.get("ficha") or {}).get("exigido") or {}

    if rs["encontrado"] and not gs:
        _chequeo(ch, "garantia_seriedad_presente", "falla",
                 "La licitación exige garantía de seriedad y la oferta no la declara.")
    if gs:
        minimo = exig.get("monto_minimo_clp") or rs.get("monto_minimo_clp_segun_bases") \
            or exig.get("monto_minimo_clp_referencial")
        monto = _num(gs.get("monto_clp"))
        if minimo is None or monto is None:
            _chequeo(ch, "garantia_seriedad_monto", "no_verificable",
                     "Falta el monto exigido (ficha/bases) o el monto de la garantía de la oferta.")
        else:
            _chequeo(ch, "garantia_seriedad_monto", "ok" if monto >= minimo else "falla",
                     f"Garantía {round(monto)} CLP frente a mínimo {round(minimo)} CLP.",
                     exigido_clp=round(minimo), ofertado_clp=round(monto),
                     diferencia_clp=round(monto - minimo))

        venc_exig, venc_of = _fecha(exig.get("vencimiento")), _fecha(gs.get("vencimiento"))
        if venc_exig and venc_of:
            _chequeo(ch, "garantia_seriedad_vencimiento", "ok" if venc_of >= venc_exig else "falla",
                     f"Vence {venc_of.isoformat()}; la ficha exige hasta al menos {venc_exig.isoformat()}.",
                     dias_de_holgura=(venc_of - venc_exig).days)
        elif rs.get("vigencia_minima_dias_bases") and venc_of and cierre:
            dias = (venc_of - cierre).days
            minimo_d = rs["vigencia_minima_dias_bases"]
            _chequeo(ch, "garantia_seriedad_vigencia", "ok" if dias >= minimo_d else "falla",
                     f"Vigencia {dias} días desde el cierre frente a {minimo_d} exigidos por las bases.",
                     dias_vigencia=dias, dias_exigidos=minimo_d)
        else:
            _chequeo(ch, "garantia_seriedad_vencimiento", "no_verificable",
                     "Falta el vencimiento exigido (ficha/bases) o el de la garantía de la oferta.")

        emision = _fecha(gs.get("fecha_emision"))
        pide_emision = any(p["punto"] == "fecha_de_emision_exigida"
                           for p in (rs.get("ficha") or {}).get("puntos_de_falla", []))
        if pide_emision and emision and cierre and emision > cierre:
            _chequeo(ch, "garantia_seriedad_emision", "falla",
                     f"Emitida {emision.isoformat()}, después del cierre {cierre.isoformat()}.")
        elif pide_emision:
            _chequeo(ch, "garantia_seriedad_emision", "no_verificable" if not emision else "ok",
                     "La ficha condiciona la fecha de emisión de la garantía: confírmala contra el "
                     "plazo de las bases antes de enviar.")
        if exig.get("glosa_exigida"):
            glosa = _norm(gs.get("glosa"))
            exigida = exig["glosa_exigida"]
            citada = re.search(r"[“\"«](.+?)[”\"»]", exigida)
            clave_glosa = [w for w in re.findall(r"[a-z]{5,}", _norm(citada.group(1) if citada else exigida))
                           if w not in _INSTRUCCION][:10]
            faltan = [w for w in clave_glosa if w not in glosa]
            _chequeo(ch, "garantia_seriedad_glosa",
                     "no_verificable" if not glosa else ("ok" if not faltan else "falla"),
                     "La glosa de la garantía debe decir lo que pide la ficha."
                     + (f" Faltan términos: {', '.join(faltan)}." if glosa and faltan else ""))

    exig_n = set(req["anexos"].get("anexos_exigidos_n") or [])
    incluidos = oferta.get("anexos_incluidos")
    if exig_n and incluidos is None:
        _chequeo(ch, "anexos_completos", "no_verificable",
                 f"La licitación exige los anexos {', '.join(map(str, sorted(exig_n)))} y la oferta "
                 "no declara cuáles incluye (anexos_incluidos).", exigidos=sorted(exig_n))
    elif exig_n:
        nums = set()
        for a in incluidos:
            m = _ANEXO_NUM.search(f"anexo {a}") if isinstance(a, (int, str)) else None
            if m:
                nums.add(int(m.group(1)))
        faltan = sorted(exig_n - nums)
        _chequeo(ch, "anexos_completos", "ok" if not faltan else "falla",
                 "Todos los anexos exigidos están." if not faltan
                 else f"Faltan los anexos: {', '.join(map(str, faltan))}.",
                 exigidos=sorted(exig_n), faltantes=faltan)

    total, itemizado = _num(oferta.get("oferta_total_clp")), _num(oferta.get("itemizado_total_clp"))
    if total is not None and itemizado is not None:
        dif = round(total - itemizado)
        _chequeo(ch, "itemizado_cuadra_con_oferta", "ok" if abs(dif) <= 1 else "falla",
                 "El itemizado suma lo mismo que la oferta." if abs(dif) <= 1
                 else f"El itemizado difiere de la oferta en {dif} CLP.", diferencia_clp=dif)
    if total is not None and presupuesto:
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
