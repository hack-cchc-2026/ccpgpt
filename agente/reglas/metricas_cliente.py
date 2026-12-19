"""Métricas del cliente (etapa 5 del análisis de cliente): cifras deterministas para el LLM.

Entra el universo (filas del buscador de Mercado Público, con origen MP/BIP) y los registros de
historial de cada licitación (extractor/historial.py). Sale un resumen chico: cada cifra lleva su
`n` (sobre cuántas licitaciones se calculó) y hasta `MAX_EJEMPLOS` códigos que la respaldan, para
que el LLM cite y no generalice desde un caso. Aquí no hay juicios («confiable», «moroso»): eso
lo dice el LLM en la etapa 6, solo con estas cifras.

Sin red ni imports de extractor/bip: agente/ no sube de capa (tests/test_arquitectura.py).
"""
import re
import statistics
import unicodedata
from datetime import date, datetime

MAX_EJEMPLOS = 5
TOLERANCIA_ATRASO_DIAS = 1     # la hora programada suele ser 22:00 o 23:59: un día no es atraso
ATRASO_GRAVE_DIAS = 30
N_MINIMO = 10                  # con menos casos la cifra va marcada como «pocos datos»

# Palabras que distinguen un nuevo llamado de la misma obra y no su objeto.
# Un número o un ordinal solo se quita junto a «llamado», «proceso» o «licitación»: «sede N° 1» y
# «sede N° 2», o «etapa 1» y «etapa 2», son obras distintas.
_VUELTA = r"(?:llamado|convocatoria|proceso|licitacion)"
_ORDINAL = (r"(?:primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|nuev[oa]|"
            r"\d+\s*(?:er|do|ro|to|vo|°|º|a|o)?|i{1,3}|iv|v)")
_LLAMADO = re.compile(
    rf"\b{_ORDINAL}\s+{_VUELTA}\b(?:\s+publica\b)?|"
    rf"\b{_VUELTA}\b(?:\s+publica\b)?(?:\s+(?:n\s*[°º]?|numero)?\s*{_ORDINAL}(?![\w°º]))?|"
    r"\b(?:re ?licitacion|relicitar)\b|\s(?:ii|iii|iv)\s*$")


def _plano(t: str | None) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9°º ]+", " ", t)


def objeto_de(nombre: str | None) -> str:
    """Nombre sin «segundo llamado», «relicitación», números de llamado ni signos."""
    return " ".join(_LLAMADO.sub(" ", _plano(nombre)).split())


def _dia(x: str | None) -> date | None:
    try:
        return datetime.fromisoformat(x).date() if x else None
    except ValueError:
        return None


def _cifra(valores: list[tuple[float, str]], decimales: int = 0) -> dict | None:
    """{n, mediana, p25, p75, min, max, ejemplos_max} de [(valor, código)]."""
    if not valores:
        return None
    vs = sorted(v for v, _ in valores)
    q = statistics.quantiles(vs, n=4, method="inclusive") if len(vs) > 1 else [vs[0]] * 3
    r = lambda x: round(x, decimales) if decimales else round(x)      # noqa: E731
    peores = sorted(valores, key=lambda x: -x[0])[:MAX_EJEMPLOS]
    return {"n": len(vs), "mediana": r(statistics.median(vs)), "p25": r(q[0]), "p75": r(q[2]),
            "min": r(vs[0]), "max": r(vs[-1]), "pocos_datos": len(vs) < N_MINIMO,
            "mayores": [{"codigo": c, "valor": r(v)} for v, c in peores]}


def _proporcion(si: list[str], n: int) -> dict:
    return {"n": n, "casos": len(si), "pct": round(100 * len(si) / n, 1) if n else None,
            "pocos_datos": n < N_MINIMO, "ejemplos": si[:MAX_EJEMPLOS]}


def _clase_estado(estado: str | None) -> str:
    e = _plano(estado)
    for clave in ("adjudicada", "desierta", "revocada", "cancelada", "suspendida", "inadmisible",
                  "publicada", "cerrada"):
        if clave in e:
            return clave
    if "sin ofertas" in e:
        return "desierta"
    return "otro"


def plazos(regs: list[dict], hoy: date) -> dict:
    atraso, cierre_res, prorroga, pub_cierre, vencidas = [], [], [], [], []
    con_ambas = 0
    for r in regs:
        f, d, c = r["fechas"], r["dias"], r["codigo"]
        if d.get("atraso_resolucion") is not None:
            con_ambas += 1
            atraso.append((d["atraso_resolucion"], c))
        if d.get("cierre_a_resolucion") is not None:
            cierre_res.append((d["cierre_a_resolucion"], c))
        if d.get("prorroga_cierre") is not None:
            prorroga.append((d["prorroga_cierre"], c))
        if d.get("publicacion_a_cierre") is not None:
            pub_cierre.append((d["publicacion_a_cierre"], c))
        prog = _dia(f.get("adjudicacion_programada"))
        if not r.get("final") and not f.get("resolucion_real") and prog and prog < hoy:
            vencidas.append(((hoy - prog).days, c))
    tarde = [c for v, c in sorted(atraso, key=lambda x: -x[0]) if v > TOLERANCIA_ATRASO_DIAS]
    grave = [c for v, c in sorted(atraso, key=lambda x: -x[0]) if v > ATRASO_GRAVE_DIAS]
    prorrogadas = [c for v, c in sorted(prorroga, key=lambda x: -x[0]) if v > 0]
    de_base = sum(1 for r in regs if r.get("origen_foto") == "base_masiva"
                  and r["dias"].get("atraso_resolucion") is not None)
    aviso = {"nota_fecha_reprogramada": (
        f"En {de_base} de {con_ambas} el atraso se mide contra la ÚLTIMA fecha programada y no la original, "
        "porque los archivos masivos solo traen esa: los atrasos reales son iguales o mayores (en la "
        "Municipalidad de Castro, 48% resueltas tarde contra 38% con los archivos). Preséntalo como un mínimo. "
        "Las desiertas sin ofertas de los archivos no traen fecha de resolución y no entran.")} if de_base else {}
    return {
        **aviso,
        "atraso_resolucion_dias": _cifra(atraso),
        "resueltas_despues_de_lo_programado": _proporcion(tarde, con_ambas),
        "resueltas_mas_de_30_dias_tarde": _proporcion(grave, con_ambas),
        "cierre_a_resolucion_dias": _cifra(cierre_res),
        "cierres_prorrogados": _proporcion(prorrogadas, len(prorroga)),
        "prorroga_cierre_dias": _cifra([(v, c) for v, c in prorroga if v > 0]),
        "publicacion_a_cierre_dias": _cifra(pub_cierre),
        "abiertas_con_resolucion_vencida": {"n": len(vencidas), "dias_vencidas": _cifra(vencidas)},
        "definicion": ("atraso = resolución real (award o ficha ya resuelta) − adjudicación programada "
                       "(OCDS al publicar), en días; negativo = antes de lo programado. "
                       f"Tolerancia {TOLERANCIA_ATRASO_DIAS} día."),
    }


def resultados(regs: list[dict], universo: list[dict]) -> dict:
    """Cómo terminan: con historial (estado de la ficha) y, para todo el universo, el del buscador."""
    finales = [r for r in regs if r.get("final")]
    por: dict[str, list[str]] = {}
    for r in finales:
        por.setdefault(_clase_estado(r.get("estado")), []).append(r["codigo"])
    n = len(finales)
    salida = {k: _proporcion(v, n) for k, v in sorted(por.items(), key=lambda kv: -len(kv[1]))}
    univ: dict[str, int] = {}
    for x in universo:
        k = _clase_estado(x.get("estado"))
        univ[k] = univ.get(k, 0) + 1
    return {"finales_con_historial": salida, "n_finales": n,
            "universo_por_estado": dict(sorted(univ.items(), key=lambda kv: -kv[1])),
            "n_universo": len(universo)}


def _series(xs: list[dict]) -> list[list[dict]]:
    """Parte las licitaciones de un mismo objeto, por fecha, después de cada adjudicada."""
    series, actual = [], []
    for x in sorted(xs, key=lambda x: (x.get("fecha_publicacion") or "", x["codigo"])):
        actual.append(x)
        if _clase_estado(x.get("estado")) == "adjudicada":
            series.append(actual)
            actual = []
    return series + [actual] if actual else series


def relicitaciones(universo: list[dict]) -> dict:
    """Mismo objeto vuelto a licitar sin haberse adjudicado (por nombre sin «segundo llamado» o por
    código BIP). Una adjudicación cierra la serie: lo que sigue con el mismo nombre (un programa
    anual, otra etapa) es una compra nueva, no una relicitación."""
    grupos: dict[str, list[dict]] = {}
    for x in universo:
        claves = {f"bip:{b}" for b in x.get("codigos_bip") or []}
        obj = objeto_de(x.get("nombre"))
        if len(obj.split()) >= 3:              # nombres muy cortos («obras menores») agrupan de más
            claves.add(f"nombre:{obj}")
        for k in claves:
            grupos.setdefault(k, []).append(x)
    repetidos, vistos = [], set()
    for k, xs in sorted(grupos.items(), key=lambda kv: -len(kv[1])):
        for orden in _series(xs):
            codigos = tuple(sorted(x["codigo"] for x in orden))
            if len(codigos) < 2 or codigos in vistos:
                continue
            vistos.add(codigos)
            repetidos.append({"por": k.split(":")[0], "veces": len(codigos),
                              "nombre": orden[-1].get("nombre"),
                              "secuencia": [{"codigo": x["codigo"], "fecha": x.get("fecha_publicacion"),
                                             "estado": x.get("estado")} for x in orden]})
    repetidos.sort(key=lambda g: -g["veces"])
    en_grupo = {s["codigo"] for g in repetidos for s in g["secuencia"]}
    return {"objetos_relicitados": len(repetidos), "licitaciones_involucradas": len(en_grupo),
            "pct_del_universo": round(100 * len(en_grupo) / len(universo), 1) if universo else None,
            "mas_repetidos": repetidos[:MAX_EJEMPLOS],
            "definicion": ("mismo nombre sin «segundo llamado», «relicitación» ni números de llamado "
                           "(3 palabras o más), o mismo código BIP, licitado de nuevo sin que el llamado "
                           "anterior se adjudicara. No cuenta lo que sigue a una adjudicación. Puede juntar obras distintas de "
                           "nombre genérico: revisa la secuencia antes de afirmarlo.")}


IVA = 0.19


def montos(regs: list[dict]) -> dict:
    razon, sobre, estimados, adjudicados = [], [], [], []
    neto = []
    sin_monto = []
    for r in regs:
        e, a, c = r.get("monto_estimado_clp"), r.get("monto_adjudicado_clp"), r["codigo"]
        if e:
            estimados.append((e, c))
        elif r.get("monto_publicado") is False:
            sin_monto.append(c)
        if a:
            adjudicados.append((a, c))
        if e and a:
            razon.append((a / e, c))
            if abs(a * (1 + IVA) / e - 1) < 0.005:
                neto.append(c)
            if a > e * 1.001:
                sobre.append(c)
    return {"adjudicado_sobre_estimado": _cifra(razon, 2),
            "adjudicadas_sobre_el_estimado": _proporcion(sobre, len(razon)),
            "adjudicado_igual_al_estimado_sin_iva": _proporcion(neto, len(razon)),
            "nota_iva": ("El estimado de la ficha suele incluir IVA y el monto del award de OCDS a menudo "
                         "no: una razón ≈ 0,84 (1/1,19) es el mismo monto sin IVA, no una rebaja. No "
                         "concluyas ahorros ni sobrecostos sin mirar «adjudicado_igual_al_estimado_sin_iva»."),
            "monto_estimado_clp": _cifra(estimados),
            "monto_adjudicado_clp": _cifra(adjudicados),
            "total_adjudicado_clp": sum(v for v, _ in adjudicados),
            "sin_monto_publicado": _proporcion(sin_monto, len(regs)),
            # Sin dato de verdad: adjudicadas cuyo award no trae monto. Las de award omitido (sin
            # ofertas, revocada, cancelada) no se adjudicaron: no son «sin dato» aquí.
            "adjudicadas_sin_monto_adjudicado": _proporcion(
                [r["codigo"] for r in regs if _clase_estado(r.get("estado")) == "adjudicada"
                 and r.get("monto_adjudicado_clp") is None],
                sum(1 for r in regs if _clase_estado(r.get("estado")) == "adjudicada")),
            "sin_adjudicacion_award_omitido": sum(1 for r in regs if "ocds_award" in (r.get("omitidas") or {}))}


def competencia(regs: list[dict]) -> dict:
    cerradas = [r for r in regs if r.get("n_oferentes") is not None
                and (r.get("final") or _clase_estado(r.get("estado")) == "cerrada")]
    ofs = [(r["n_oferentes"], r["codigo"]) for r in cerradas]
    # Award omitido: «Sin ofertas recibidas» entra como 0 (lo dice el estado); una revocada o
    # cancelada queda fuera (no se sabe cuántos ofertaron), no como 0.
    return {"oferentes": _cifra(ofs),
            "con_un_oferente": _proporcion([c for v, c in ofs if v == 1], len(ofs)),
            "sin_oferentes": _proporcion([c for v, c in ofs if v == 0], len(ofs)),
            "ceros_por_estado_sin_ofertas": sum(1 for r in cerradas if r.get("n_oferentes_origen") == "estado_buscador"),
            "fuera_por_award_omitido": [r["codigo"] for r in regs if r.get("n_oferentes") is None
                                        and "ocds_award" in (r.get("omitidas") or {})][:MAX_EJEMPLOS],
            "n_fuera_por_award_omitido": sum(1 for r in regs if r.get("n_oferentes") is None
                                             and "ocds_award" in (r.get("omitidas") or {}))}


def pago(regs: list[dict], universo: list[dict]) -> dict:
    """Reclamos por pago no oportuno en 12 meses: dato del organismo que la ficha y el buscador
    muestran al día de la consulta (no por licitación). Se toma el más reciente."""
    con = sorted((r for r in regs if r.get("reclamos_pago_12m") is not None),
                 key=lambda r: r.get("fecha_descarga") or "")
    fila = next((x for x in sorted(universo, key=lambda x: x.get("fecha_publicacion") or "", reverse=True)
                 if x.get("reclamos_pago_12m") is not None or x.get("compras_12m") is not None), {})
    reclamos = con[-1]["reclamos_pago_12m"] if con else fila.get("reclamos_pago_12m")
    compras = fila.get("compras_12m")
    return {"reclamos_pago_12m": reclamos, "compras_12m": compras,
            "reclamos_por_100_compras": (round(100 * reclamos / compras, 2)
                                         if reclamos is not None and compras else None),
            "al": (con[-1].get("fecha_descarga") if con else None),
            "nota": "Lo informa Mercado Público para todo el organismo (todas sus compras, no solo obras)."}


def es_precio(criterio: str) -> bool:
    """¿El criterio (sin tildes) puntúa la oferta económica? «Capacidad económica» mide a la empresa, no el precio."""
    return ("precio" in criterio or "economic" in criterio) and not any(
        x in criterio for x in ("capacidad", "situacion", "solvencia", "financier", "patrimoni"))


def condiciones(regs: list[dict]) -> dict:
    precio, criterios, garantias = [], {}, {}
    for r in regs:
        for c in r.get("criterios") or []:
            k = _plano(c.get("nombre")).strip()
            if not k:
                continue
            criterios[k] = criterios.get(k, 0) + 1
            if es_precio(k):
                if c.get("ponderacion_pct") is not None:
                    precio.append((c["ponderacion_pct"], r["codigo"]))
        for g in r.get("garantias") or []:
            garantias[g] = garantias.get(g, 0) + 1
    con_criterios = sum(1 for r in regs if r.get("criterios"))
    top = sorted(criterios.items(), key=lambda kv: -kv[1])[:8]
    return {"peso_precio_pct": _cifra(precio), "criterios_frecuentes": dict(top),
            "con_criterios": con_criterios, "garantias_frecuentes": dict(
                sorted(garantias.items(), key=lambda kv: -kv[1])[:6])}


def por_anio(regs: list[dict], universo: list[dict]) -> dict:
    salida: dict[str, dict] = {}
    for x in universo:
        a = (x.get("fecha_publicacion") or "")[:4] or "sin fecha"
        salida.setdefault(a, {"licitaciones": 0, "con_historial": 0, "atrasos": []})["licitaciones"] += 1
    anio = {x["codigo"]: (x.get("fecha_publicacion") or "")[:4] or "sin fecha" for x in universo}
    for r in regs:
        s = salida.get(anio.get(r["codigo"], ""))
        if s is None:
            continue
        s["con_historial"] += 1
        if r["dias"].get("atraso_resolucion") is not None:
            s["atrasos"].append(r["dias"]["atraso_resolucion"])
    for s in salida.values():
        at = s.pop("atrasos")
        s["atraso_mediano_dias"] = round(statistics.median(at)) if at else None
        s["n_atraso"] = len(at)
    return dict(sorted(salida.items()))


def cobertura(regs: list[dict], universo: list[dict], historial_completo: bool | None) -> dict:
    """n de N, total y por año. preliminar: falta historial por bajar (los códigos con error no
    cuentan como pendientes: si el historial terminó, las cifras ya no cambian)."""
    n_u = len(universo)
    con = {r["codigo"] for r in regs}
    por: dict[str, dict] = {}
    for x in universo:
        a = (x.get("fecha_publicacion") or "")[:4] or "sin fecha"
        p = por.setdefault(a, {"con_historial": 0, "universo": 0})
        p["universo"] += 1
        p["con_historial"] += x["codigo"] in con
    completa = n_u > 0 and len(regs) >= n_u
    omitidas: dict[str, int] = {}
    for r in regs:
        for f in r.get("omitidas") or {}:
            omitidas[f] = omitidas.get(f, 0) + 1
    return {"universo": n_u, "con_historial": len(regs),
            "pct": round(100 * len(regs) / n_u, 1) if n_u else None, "completa": completa,
            "preliminar": not (historial_completo if historial_completo is not None else completa),
            "por_anio": dict(sorted(por.items())),
            "consultas_omitidas": omitidas}


def metricas_cliente(universo: list[dict], registros: list[dict], hoy: date | None = None,
                     historial_completo: bool | None = None) -> dict:
    """Todas las métricas. `registros`: los historial.json sin error (pueden ser parciales).
    historial_completo: lo que dice el avance del historial; si falta, preliminar = cobertura < 100%."""
    hoy = hoy or date.today()
    # Orden fijo: con empates, «mayores» y «ejemplos» dependían del orden de llegada y las mismas
    # cifras daban códigos de ejemplo (y un metricas_id) distintos entre llamadas.
    regs = sorted((r for r in registros if r and not r.get("error")), key=lambda r: r["codigo"])
    universo = sorted(universo, key=lambda x: x["codigo"])
    return {
        "cobertura": cobertura(regs, universo, historial_completo),
        "plazos": plazos(regs, hoy),
        "resultados": resultados(regs, universo),
        "relicitaciones": relicitaciones(universo),
        "montos": montos(regs),
        "competencia": competencia(regs),
        "pago": pago(regs, universo),
        "condiciones": condiciones(regs),
        "por_anio": por_anio(regs, universo),
    }
