"""Patrones del cliente (etapa 6 del análisis de cliente): señales y verificación de lo que escribe el LLM.

El LLM (el cliente MCP) redacta los patrones del organismo comprador: si suele resolver tarde,
si deja licitaciones desiertas, si tiene reclamos por pago… Aquí hay dos piezas deterministas:

1. `senales(metricas)`: lecturas sugeridas a partir de las métricas de la etapa 5, con umbrales
   fijos y explícitos (UMBRALES). Cada una trae un texto con sus cifras exactas, las rutas de las
   métricas que la respaldan, códigos de ejemplo y su fuerza según n. Son un punto de partida:
   el LLM puede redactarlas a su modo, pero no inventar otras cifras.
2. `verificar_patrones(metricas, universo, patrones, sintesis)`: lo que el LLM quiere entregar
   pasa por aquí antes de llegar a la persona (como hallazgo_registrar con las citas). Cada patrón
   debe citar rutas que existan; sus números deben estar en esas cifras (números huérfanos, §8);
   sus códigos, en la evidencia citada; si una cifra trae pocos_datos, decirlo; si las métricas
   son preliminares, decirlo; y los juicios globales («confiable», «riesgoso»…) solo en la
   síntesis y con al menos dos temas distintos que los respalden.

Los umbrales son criterios de lectura, no normas: ningún reglamento dice que 30% de desiertas
sea «alto». Por eso cada señal lleva la cifra y el umbral, y el LLM debe mostrar la cifra.

Sin red ni imports de extractor/bip (tests/test_arquitectura.py).
"""
import hashlib
import json
import re

from agente.verificacion.numeros import huerfanos

TEMAS = ("plazos", "resultados", "relicitaciones", "competencia", "montos", "pago", "condiciones", "tendencia")

# Umbrales de lectura (porcentajes sobre n). Un cambio aquí cambia qué se sugiere, nunca una cifra.
UMBRALES = {
    "resueltas_tarde_alto": 50.0,      # resuelve después de lo programado en la mitad o más
    "resueltas_tarde_medio": 25.0,     # una de cada cuatro o más
    "atraso_grave_alto": 10.0,         # más de 30 días tarde en 1 de cada 10 o más
    "prorroga_cierre_alto": 30.0,
    "desiertas_alto": 30.0,
    "revocadas_alto": 10.0,            # revocadas + canceladas
    "relicitadas_alto": 25.0,          # % del universo en objetos licitados más de una vez
    "un_oferente_alto": 30.0,
    "sin_oferentes_alto": 30.0,
    "sobre_estimado_alto": 30.0,
    "reclamos_100_alto": 5.0,          # reclamos por pago por cada 100 compras (todo el organismo)
    "reclamos_100_medio": 2.0,
    "tendencia_dias": 7,               # cambio del atraso mediano entre primera y segunda mitad de años
}
N_FUERTE = 30                          # con n ≥ 30 la señal es «fuerte»; con n ≥ 10, «moderada»
N_MODERADA = 10
MAX_PATRONES = 8
MAX_SINTESIS = 900

# Palabras que reconocen pocos datos o carácter preliminar en el texto del LLM.
RESGUARDO = re.compile(r"poc[oa]s (?:datos|casos|licitaciones)|muestra (?:chica|peque|reducida)|"
                       r"pocos_datos|escas[oa]s? (?:datos|casos)|n (?:bajo|chico|peque)", re.I)
PRELIMINAR = re.compile(r"prelimin", re.I)
# Juicios globales sobre el organismo: solo en la síntesis y con respaldo de dos temas o más.
JUICIO = re.compile(r"\b(?:confiable|no confiable|poco confiable|riesgos[oa]|cumplidor|incumplidor|"
                    r"moros[oa]|buen pagador|mal pagador|serio|desordenad[oa]|recomendable)\b", re.I)


def _pct(x: float | None) -> str:
    """Cifra en formato chileno, exacta hasta 2 decimales (7,05; 38,3; 45)."""
    if x is None:
        return "—"
    t = f"{round(x, 2):.2f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


def _dias_txt(d: int) -> str:
    """«5 días después», «1 día antes», «0 días»: un «atraso de -1 días» no se entiende."""
    return f"{abs(d)} {'día' if abs(d) == 1 else 'días'}{' antes' if d < 0 else ' después' if d > 0 else ''}"


def _fuerza(n: int | None, preliminar: bool) -> str:
    n = n or 0
    if n < N_MODERADA:
        return "debil"
    if n >= N_FUERTE and not preliminar:
        return "fuerte"
    return "moderada"


def _ruta(metricas: dict, ruta: str):
    x = metricas
    for parte in ruta.split("."):
        if not isinstance(x, dict) or parte not in x:
            raise KeyError(ruta)
        x = x[parte]
    return x


def _codigos_en(x) -> set[str]:
    """Códigos de licitación que aparecen en un subárbol de métricas (ejemplos, mayores, secuencias)."""
    salida: set[str] = set()
    if isinstance(x, dict):
        if isinstance(x.get("codigo"), str):
            salida.add(x["codigo"])
        for k, v in x.items():
            if k == "ejemplos" or k.startswith("fuera_por"):
                salida.update(c for c in v if isinstance(c, str))
            else:
                salida |= _codigos_en(v)
    elif isinstance(x, list):
        for v in x:
            salida |= _codigos_en(v)
    return salida


def _senal(id_, tema, nivel, texto, cifras, metricas, preliminar, n):
    codigos = sorted(set().union(*(_codigos_en(_ruta(metricas, r)) for r in cifras)))[:5]
    pocos = any(isinstance(_ruta(metricas, r), dict) and _ruta(metricas, r).get("pocos_datos") for r in cifras)
    if pocos:
        texto += " (pocos datos)"
    return {"id": id_, "tema": tema, "nivel": nivel, "texto": texto, "cifras": cifras,
            "codigos": codigos, "n": n, "fuerza": _fuerza(n, preliminar), "pocos_datos": pocos}


def metricas_id(metricas: dict) -> str:
    return hashlib.sha256(json.dumps(metricas, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def senales(metricas: dict) -> list[dict]:
    """Lecturas sugeridas, ordenadas de más a menos fuerte. Solo con cifras de `metricas`."""
    u, m, pre = UMBRALES, metricas, bool(metricas.get("cobertura", {}).get("preliminar"))
    out: list[dict] = []
    p = m.get("plazos") or {}

    tarde = p.get("resueltas_despues_de_lo_programado") or {}
    if tarde.get("n"):
        nivel = ("alto" if tarde["pct"] >= u["resueltas_tarde_alto"] else
                 "medio" if tarde["pct"] >= u["resueltas_tarde_medio"] else "bajo")
        verbo = {"alto": "Suele resolver", "medio": "Con frecuencia resuelve", "bajo": "Pocas veces resuelve"}[nivel]
        atr = p.get("atraso_resolucion_dias") or {}
        extra = (f"; respecto de lo programado, la mediana es {_dias_txt(atr['mediana'])} y el p75 "
                 f"{_dias_txt(atr['p75'])}" if atr else "")
        out.append(_senal("plazos_resuelve_tarde", "plazos", nivel,
                          f"{verbo} después de lo programado: {_pct(tarde['pct'])}% "
                          f"({tarde['casos']} de {tarde['n']}){extra}.",
                          ["plazos.resueltas_despues_de_lo_programado", "plazos.atraso_resolucion_dias"],
                          m, pre, tarde["n"]))
    grave = p.get("resueltas_mas_de_30_dias_tarde") or {}
    if grave.get("n") and grave["pct"] >= u["atraso_grave_alto"]:
        out.append(_senal("plazos_atraso_grave", "plazos", "alto",
                          f"Atrasos largos: {_pct(grave['pct'])}% se resolvió más de 30 días después de lo "
                          f"programado ({grave['casos']} de {grave['n']}).",
                          ["plazos.resueltas_mas_de_30_dias_tarde"], m, pre, grave["n"]))
    pro = p.get("cierres_prorrogados") or {}
    if pro.get("n") and pro["pct"] >= u["prorroga_cierre_alto"]:
        out.append(_senal("plazos_prorroga_cierre", "plazos", "alto",
                          f"Prorroga el cierre de ofertas en {_pct(pro['pct'])}% de las licitaciones "
                          f"({pro['casos']} de {pro['n']}).", ["plazos.cierres_prorrogados"], m, pre, pro["n"]))
    venc = (p.get("abiertas_con_resolucion_vencida") or {})
    if venc.get("n"):
        dv = venc.get("dias_vencidas") or {}
        out.append(_senal("plazos_vencidas_abiertas", "plazos", "informativo",
                          f"Hoy tiene {venc['n']} licitaciones abiertas con la adjudicación programada ya "
                          f"vencida (la más atrasada, {dv.get('max')} días).",
                          ["plazos.abiertas_con_resolucion_vencida"], m, pre, venc["n"]))

    res = (m.get("resultados") or {})
    fin, n_fin = res.get("finales_con_historial") or {}, res.get("n_finales") or 0
    des = fin.get("desierta") or {}
    if n_fin and des.get("pct") is not None and des["pct"] >= u["desiertas_alto"]:
        out.append(_senal("resultados_desiertas", "resultados", "alto",
                          f"Deja desiertas muchas licitaciones: {_pct(des['pct'])}% de las terminadas "
                          f"({des['casos']} de {n_fin}).", ["resultados.finales_con_historial.desierta"],
                          m, pre, n_fin))
    rev = [fin[k] for k in ("revocada", "cancelada") if k in fin]
    rev_casos = sum(x["casos"] for x in rev)
    if n_fin and rev and 100 * rev_casos / n_fin >= u["revocadas_alto"]:
        rutas = [f"resultados.finales_con_historial.{k}" for k in ("revocada", "cancelada") if k in fin]
        pct = round(100 * rev_casos / n_fin, 1)
        out.append(_senal("resultados_revoca", "resultados", "alto",
                          f"Revoca o cancela {rev_casos} de {n_fin} licitaciones terminadas ({_pct(pct)}%).",
                          rutas, m, pre, n_fin))
        out[-1]["calculo"] = {"pct": pct, "casos": rev_casos, "n": n_fin}

    rel = m.get("relicitaciones") or {}
    if rel.get("pct_del_universo") is not None and rel["pct_del_universo"] >= u["relicitadas_alto"]:
        out.append(_senal("relicitaciones_frecuentes", "relicitaciones", "alto",
                          f"Relicita con frecuencia: {rel['objetos_relicitados']} obras vueltas a licitar sin adjudicarse, "
                          f"{rel['licitaciones_involucradas']} licitaciones ({_pct(rel['pct_del_universo'])}% del "
                          "universo). Revisa la secuencia: un nombre genérico puede juntar obras distintas.",
                          ["relicitaciones"], m, pre, m.get("cobertura", {}).get("universo")))

    c = m.get("competencia") or {}
    sin = c.get("sin_oferentes") or {}
    if sin.get("n") and sin["pct"] >= u["sin_oferentes_alto"]:
        out.append(_senal("competencia_sin_oferentes", "competencia", "alto",
                          f"Muchas licitaciones no reciben ofertas: {_pct(sin['pct'])}% ({sin['casos']} de {sin['n']}).",
                          ["competencia.sin_oferentes"], m, pre, sin["n"]))
    uno = c.get("con_un_oferente") or {}
    if uno.get("n") and uno["pct"] >= u["un_oferente_alto"]:
        out.append(_senal("competencia_un_oferente", "competencia", "alto",
                          f"Poca competencia: {_pct(uno['pct'])}% con un solo oferente ({uno['casos']} de {uno['n']}).",
                          ["competencia.con_un_oferente"], m, pre, uno["n"]))
    ofs = c.get("oferentes") or {}
    if ofs.get("n"):
        out.append(_senal("competencia_oferentes", "competencia", "informativo",
                          f"Oferentes por licitación: mediana {ofs['mediana']} (p75 {ofs['p75']}, n {ofs['n']}).",
                          ["competencia.oferentes"], m, pre, ofs["n"]))

    mo = m.get("montos") or {}
    sobre, neto = mo.get("adjudicadas_sobre_el_estimado") or {}, mo.get("adjudicado_igual_al_estimado_sin_iva") or {}
    if sobre.get("n") and sobre["pct"] >= u["sobre_estimado_alto"]:
        out.append(_senal("montos_sobre_estimado", "montos", "alto",
                          f"Adjudica sobre el monto estimado en {_pct(sobre['pct'])}% ({sobre['casos']} de {sobre['n']}).",
                          ["montos.adjudicadas_sobre_el_estimado"], m, pre, sobre["n"]))
    if neto.get("n") and neto["pct"] >= 30:
        out.append(_senal("montos_iva", "montos", "informativo",
                          f"En {_pct(neto['pct'])}% ({neto['casos']} de {neto['n']}) lo adjudicado es el estimado "
                          "sin IVA: no es una rebaja ni un ahorro.", ["montos.adjudicado_igual_al_estimado_sin_iva"],
                          m, pre, neto["n"]))

    pago = m.get("pago") or {}
    r100 = pago.get("reclamos_por_100_compras")
    if r100 is not None:
        nivel = ("alto" if r100 >= u["reclamos_100_alto"] else "medio" if r100 >= u["reclamos_100_medio"] else "bajo")
        out.append(_senal("pago_reclamos", "pago", nivel,
                          f"Reclamos por pago no oportuno: {pago['reclamos_pago_12m']} en 12 meses sobre "
                          f"{pago['compras_12m']} compras ({_pct(r100)} por cada 100). Es un dato de todo el "
                          "organismo, no solo de obras.", ["pago"], m, pre, pago.get("compras_12m")))

    anios = [(a, x) for a, x in sorted((m.get("por_anio") or {}).items())
             if a[:2] == "20" and x.get("atraso_mediano_dias") is not None and x.get("n_atraso", 0) >= 5]
    if len(anios) >= 4:
        mitad = len(anios) // 2
        primero = sorted(x["atraso_mediano_dias"] for _, x in anios[:mitad])
        segundo = sorted(x["atraso_mediano_dias"] for _, x in anios[mitad:])
        a1, a2 = primero[len(primero) // 2], segundo[len(segundo) // 2]
        if abs(a2 - a1) >= u["tendencia_dias"]:
            out.append(_senal("tendencia_atraso", "tendencia", "empeora" if a2 > a1 else "mejora",
                              f"El atraso mediano por año pasó de {a1} días ({anios[0][0]}–{anios[mitad - 1][0]}) "
                              f"a {a2} días ({anios[mitad][0]}–{anios[-1][0]}).", ["por_anio"], m, pre,
                              sum(x["n_atraso"] for _, x in anios)))

    orden = {"fuerte": 0, "moderada": 1, "debil": 2}
    return sorted(out, key=lambda s: (orden[s["fuerza"]], s["nivel"] == "informativo"))


# --- verificación de lo que escribe el LLM ----------------------------------------------------
_CONSTANTES = {
    "plazos.resueltas_mas_de_30_dias_tarde": {"umbral_dias": 30},
    "pago": {"meses": 12, "por_cada": 100},
}


def _fuentes(metricas: dict, rutas: list[str], senales_: list[dict]) -> list[str]:
    fuentes = [json.dumps(_ruta(metricas, r), ensure_ascii=False) for r in rutas]
    fuentes.append(json.dumps(metricas.get("cobertura", {}), ensure_ascii=False))
    for s in senales_:                       # cifras calculadas por una señal (ej. revocadas + canceladas)
        if "calculo" in s and set(s["cifras"]) & set(rutas):
            fuentes.append(json.dumps(s["calculo"]))
    # Constantes que forman parte de la definición de una cifra, solo para esa cifra (no como
    # comodín: un «promedio de 12 días» inventado no puede pasar por los «12 meses» del pago).
    for r in rutas:
        fuentes += [json.dumps(c) for prefijo, c in _CONSTANTES.items() if r.startswith(prefijo)]
    return fuentes


_PORCENTAJE = re.compile(r"(?<![\w.,])[-−]?\d[\d.,]*\s?%")


def _porcentajes(x, dentro: bool = False) -> list[float]:
    """Cifras que de verdad son porcentajes (clave con «pct»), para no aceptar un n como «222%»."""
    if isinstance(x, dict):
        return [v for k, y in x.items() for v in _porcentajes(y, "pct" in k or (dentro and k not in ("n", "codigo")))]
    if isinstance(x, list):
        return [v for y in x for v in _porcentajes(y, dentro)]
    return [x] if dentro and isinstance(x, (int, float)) and not isinstance(x, bool) else []


def _falsos_porcentajes(texto: str, metricas: dict, rutas: list[str], senales_: list[dict]) -> list[str]:
    """Porcentajes del texto que en las métricas citadas son otra cosa (una cantidad, unos días)."""
    texto = re.sub(r"\s?por ciento\b", "%", texto, flags=re.I)
    validos = _porcentajes(metricas.get("cobertura", {}))
    for r in rutas:
        validos += _porcentajes(_ruta(metricas, r), "pct" in r)
    for s in senales_:
        if "calculo" in s and set(s["cifras"]) & set(rutas):
            validos += _porcentajes(s["calculo"])
    return huerfanos(" ; ".join(_PORCENTAJE.findall(texto)), [json.dumps(validos)])


def verificar_patrones(metricas: dict, universo_codigos: set[str], patrones: list[dict],
                       sintesis: str | None = None) -> dict:
    """{"aceptado": bool, "problemas": [..], "patrones": [...], "sintesis": ..., "preliminar": bool}."""
    problemas: list[str] = []
    preliminar = bool(metricas.get("cobertura", {}).get("preliminar"))
    sen = senales(metricas)
    if not patrones:
        problemas.append("Falta al menos un patrón.")
    if len(patrones) > MAX_PATRONES:
        problemas.append(f"Máximo {MAX_PATRONES} patrones: elige los más fuertes.")
    aceptados, temas, rutas_todas = [], set(), []
    for i, p in enumerate(patrones[:MAX_PATRONES], 1):
        pref = f"Patrón {i}"
        tema, texto = p.get("tema"), (p.get("afirmacion") or "").strip()
        rutas, codigos = list(p.get("cifras") or []), list(p.get("codigos") or [])
        if tema not in TEMAS:
            problemas.append(f"{pref}: «tema» debe ser uno de {', '.join(TEMAS)}.")
        if not texto:
            problemas.append(f"{pref}: falta «afirmacion».")
            continue
        if not rutas:
            problemas.append(f"{pref}: cita al menos una cifra en «cifras» (ruta en las métricas, "
                             "ej. plazos.resueltas_despues_de_lo_programado).")
            continue
        malas = []
        for r in rutas:
            try:
                _ruta(metricas, r)
            except KeyError:
                malas.append(r)
        if malas:
            problemas.append(f"{pref}: estas rutas no existen en las métricas: {', '.join(malas)}.")
            continue
        sueltos = huerfanos(texto, _fuentes(metricas, rutas, sen))
        if sueltos:
            problemas.append(f"{pref}: números que no están en las cifras citadas: {', '.join(sueltos)}. "
                             "Cita la ruta que los respalda o quítalos.")
        falsos = [x for x in _falsos_porcentajes(texto, metricas, rutas, sen) if x not in sueltos]
        if falsos:
            problemas.append(f"{pref}: {', '.join(falsos)} está en las cifras citadas pero no es un porcentaje: "
                             "usa «pct» de esa cifra.")
        evidencia = set().union(*(_codigos_en(_ruta(metricas, r)) for r in rutas))
        fuera = [c for c in codigos if c not in universo_codigos]
        if fuera:
            problemas.append(f"{pref}: códigos que no son del universo del cliente: {', '.join(fuera)}.")
        sin_respaldo = [c for c in codigos if c in universo_codigos and c not in evidencia]
        if sin_respaldo:
            problemas.append(f"{pref}: los códigos {', '.join(sin_respaldo)} no aparecen en la evidencia de las "
                             "cifras citadas (ejemplos, mayores o secuencias): usa los de esa evidencia.")
        pocos = [r for r in rutas if isinstance(_ruta(metricas, r), dict) and _ruta(metricas, r).get("pocos_datos")]
        if pocos and not RESGUARDO.search(texto):
            problemas.append(f"{pref}: {', '.join(pocos)} tiene pocos datos (n < 10): dilo en la afirmación "
                             "(ej. «con pocos casos»).")
        if JUICIO.search(texto):
            problemas.append(f"{pref}: los juicios globales («{JUICIO.search(texto).group(0)}») van solo en la "
                             "síntesis; en el patrón describe la cifra.")
        if tema in TEMAS:
            temas.add(tema)
        rutas_todas += rutas
        aceptados.append({"tema": tema, "afirmacion": texto, "cifras": rutas, "codigos": codigos})
    sintesis = (sintesis or "").strip() or None
    if sintesis:
        if len(sintesis) > MAX_SINTESIS:
            problemas.append(f"La síntesis supera {MAX_SINTESIS} caracteres.")
        if rutas_todas:
            sueltos = huerfanos(sintesis, _fuentes(metricas, rutas_todas, sen))
            if sueltos:
                problemas.append(f"Síntesis: números que no están en las cifras de los patrones: {', '.join(sueltos)}.")
            falsos = [x for x in _falsos_porcentajes(sintesis, metricas, rutas_todas, sen) if x not in sueltos]
            if falsos:
                problemas.append(f"Síntesis: {', '.join(falsos)} no es un porcentaje en las cifras de los patrones.")
        j = JUICIO.search(sintesis)
        if j and len(temas) < 2:
            problemas.append(f"Síntesis: un juicio global («{j.group(0)}») necesita patrones de al menos dos "
                             "temas distintos que lo respalden.")
    if preliminar and not ((sintesis and PRELIMINAR.search(sintesis))
                           or (aceptados and all(PRELIMINAR.search(a["afirmacion"]) for a in aceptados))):
        problemas.append("Las métricas son preliminares (falta historial): dilo en la síntesis (o en cada "
                         "patrón) con la palabra «preliminar» y su cobertura.")
    return {"aceptado": not problemas, "problemas": problemas, "patrones": aceptados,
            "sintesis": sintesis, "preliminar": preliminar}
