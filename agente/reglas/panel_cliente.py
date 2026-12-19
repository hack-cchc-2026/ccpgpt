"""Panel, documento y planilla del análisis de un cliente, desde la extracción guardada. Sin red ni IA.

Entrada: lo que guarda la memoria del panel (frontend/servidor/memoria.py): los datos del análisis
(métricas, señales, avance), los patrones aceptados y una fila por licitación {universo, historial}.
Los conteos por año y por tramo se hacen aquí con las mismas reglas de metricas_cliente."""
from __future__ import annotations

import csv
import io
import statistics
from collections import Counter

from agente.reglas.metricas_cliente import IVA, TOLERANCIA_ATRASO_DIAS, _clase_estado, _plano, condiciones, es_precio

DESENLACES = ("adjudicada", "desierta", "revocada", "sin_resolver")
TRAMOS_ATRASO = (("Antes de lo programado", None, -TOLERANCIA_ATRASO_DIAS - 1),
                 ("En la fecha (±1 día)", -TOLERANCIA_ATRASO_DIAS, TOLERANCIA_ATRASO_DIAS),
                 ("2 a 7 días tarde", TOLERANCIA_ATRASO_DIAS + 1, 7), ("8 a 30 días tarde", 8, 30),
                 ("Más de 30 días tarde", 31, None))
TRAMOS_PRORROGA = (("Sin cambio", None, 0), ("1 a 3 días más", 1, 3), ("4 a 7 días más", 4, 7),
                   ("8 a 14 días más", 8, 14), ("15 días o más", 15, None))
TRAMOS_OFERENTES = (("0", None, 0), ("1", 1, 1), ("2", 2, 2), ("3", 3, 3), ("4", 4, 4), ("5 o más", 5, None))
TRAMOS_RESOLVER = (("Hasta 7 días", None, 7), ("8 a 15 días", 8, 15), ("16 a 30 días", 16, 30),
                   ("31 a 60 días", 31, 60), ("Más de 60 días", 61, None))
TRAMOS_POSTULAR = (("Hasta 7 días", None, 7), ("8 a 14 días", 8, 14), ("15 a 21 días", 15, 21),
                   ("22 a 30 días", 22, 30), ("Más de 30 días", 31, None))
MM = 1_000_000
TRAMOS_MONTO = (("Hasta $10 MM", None, 10 * MM), ("$10 a $50 MM", 10 * MM + 1, 50 * MM),
                ("$50 a $100 MM", 50 * MM + 1, 100 * MM), ("$100 a $500 MM", 100 * MM + 1, 500 * MM),
                ("Más de $500 MM", 500 * MM + 1, None))
TRAMOS_PRECIO = (("Hasta 30 %", None, 30), ("31 a 50 %", 30.01, 50), ("51 a 70 %", 50.01, 70), ("Más de 70 %", 70.01, None))
COLUMNAS_CSV = ("codigo", "nombre", "estado", "tipo", "organismo", "publicacion", "cierre_programado", "cierre",
                "dias_prorroga_cierre", "adjudicacion_programada", "resolucion_real", "dias_atraso_resolucion",
                "monto_estimado_clp", "monto_adjudicado_clp", "n_oferentes", "criterios", "garantias", "url")


def _fila(x: dict) -> dict:
    u, h = x["universo"], x.get("historial") or {}
    f, d = h.get("fechas") or {}, h.get("dias") or {}
    dia = lambda v: (v or "")[:10] or None  # noqa: E731
    return {"codigo": u["codigo"], "nombre": u.get("nombre") or h.get("nombre"), "estado": h.get("estado") or u.get("estado"),
            "tipo": h.get("tipo_licitacion"), "organismo": u.get("organismo"),
            "publicacion": dia(f.get("publicacion") or u.get("fecha_publicacion")),
            "cierre_programado": dia(f.get("cierre_programado")), "cierre": dia(f.get("cierre_real") or u.get("fecha_cierre")),
            "dias_prorroga_cierre": d.get("prorroga_cierre"), "adjudicacion_programada": dia(f.get("adjudicacion_programada")),
            "resolucion_real": dia(f.get("resolucion_real")), "dias_atraso_resolucion": d.get("atraso_resolucion"),
            "monto_estimado_clp": h.get("monto_estimado_clp") or u.get("monto_clp"),
            "monto_adjudicado_clp": h.get("monto_adjudicado_clp"), "n_oferentes": h.get("n_oferentes"),
            "criterios": h.get("criterios") or [], "garantias": h.get("garantias") or [], "url": u.get("url_ficha"),
            "final": bool(h.get("final")), "con_historial": bool(h), "dias_resolver": d.get("cierre_a_resolucion"),
            "dias_postular": d.get("publicacion_a_cierre"), "estimado_ficha": h.get("monto_estimado_clp"),
            "monto_publicado": h.get("monto_publicado")}


def desenlace(estado: str | None) -> str:
    c = _clase_estado(estado)
    if c in ("revocada", "cancelada", "suspendida", "inadmisible"):
        return "revocada"
    return c if c in ("adjudicada", "desierta") else "sin_resolver"


def _tramos(valores: list, tramos) -> list[dict]:
    return [{"etiqueta": t, "n": sum(1 for v in valores if (lo is None or v >= lo) and (hi is None or v <= hi))}
            for t, lo, hi in tramos]


def _como_se_escribe(filas: list[dict]) -> dict[str, str]:
    """{criterio normalizado: forma con tildes}. Las métricas los agrupan sin tildes; gana la escritura con más tildes."""
    formas: dict[str, Counter] = {}
    for f in filas:
        for c in f["criterios"]:
            n = " ".join((c.get("nombre") or "").split()).lower()
            formas.setdefault(_plano(n).strip(), Counter())[n] += 1
    return {k: max(v, key=lambda n: (sum(not ch.isascii() for ch in n), v[n])) for k, v in formas.items()}


def _condiciones(datos: dict, licitaciones: list[dict]) -> dict:
    """Desde la extracción cuando la hay: así un análisis guardado antes de una corrección también la recibe."""
    regs = [x["historial"] for x in licitaciones if x.get("historial")]
    return condiciones(regs) if regs else (datos.get("metricas") or {}).get("condiciones") or {}


def _graficos(filas: list[dict], anios: list[dict], p: dict, m: dict) -> list[dict]:
    """Un gráfico por cada dato del documento. «destacado» marca lo que conviene mirar; los vacíos no se ofrecen,
    salvo las ampliaciones, que dicen cómo obtenerlas."""
    pl, n0 = m.get("plazos") or {}, _num
    val = lambda k: [f[k] for f in filas if f[k] is not None]  # noqa: E731

    def barras(id_, titulo, boton, tramos, nota, destacar=lambda t, i: False, **mas):
        return {"id": id_, "forma": "barras", "titulo": titulo, "boton": boton, "nota": nota, **mas,
                "filas": [{**t, "texto": t.get("texto") or n0(t["n"]), "destacado": bool(destacar(t, i))}
                          for i, t in enumerate(tramos)]}

    def con_mediana(valores, tramos):
        """El tramo donde cae la mediana."""
        med = statistics.median(valores) if valores else None
        return lambda t, i: med is not None and _tramos([med], tramos)[i]["n"] == 1

    resolver, postular = val("dias_resolver"), val("dias_postular")
    adjudicado = [v for v in val("monto_adjudicado_clp") if v]
    estimado = [v for v in val("estimado_ficha") if v]
    sin_publicar = sum(f["monto_publicado"] is False and not f["estimado_ficha"] for f in filas)
    razones = [f["monto_adjudicado_clp"] / f["estimado_ficha"] for f in filas if f["estimado_ficha"] and f["monto_adjudicado_clp"]]
    relacion = Counter("neto" if abs(r * (1 + IVA) - 1) < 0.005 else "sobre" if r > 1.001 else "igual" if r >= 0.999 else "bajo"
                       for r in razones)
    precio = [c["ponderacion_pct"] for f in filas for c in f["criterios"]
              if es_precio(_plano(c.get("nombre")).strip()) and c.get("ponderacion_pct") is not None]
    garantias = Counter(g for f in filas for g in f["garantias"]).most_common(6)
    vencidas = (pl.get("abiertas_con_resolucion_vencida") or {}).get("n") or 0
    a, pr, cr, rel = p["atraso"], p["prorroga"], p["criterios"], p["relicitaciones"]
    max_anio = max((x["adjudicado_clp"] for x in anios), default=0)
    med = lambda v: n0(float(statistics.median(v)), 1) if v else "sin dato"  # noqa: E731
    g = [
        barras("atraso", "Retraso en resolver", "Retraso en resolver", a["tramos"],
               f"Días entre la adjudicación programada y la real, en {n0(a.get('n') or 0)} licitaciones."
               + (" Es un mínimo: parte de los datos solo trae la última fecha reprogramada." if a["es_minimo"] else "")
               + (f" Además, hoy hay {n0(vencidas)} sin resolver con la fecha ya vencida." if vencidas else ""), lambda t, i: i >= 2),
        {"id": "atraso_anio", "forma": "apiladas", "titulo": "Resueltas tarde, por año de publicación", "boton": "Retraso por año",
         "nota": "Tarde: más de un día después de la fecha programada. Solo licitaciones resueltas y con ambas fechas.",
         "filas": [{"etiqueta": x["anio"], "n": x["n_atraso"], "tarde": x["tarde"]} for x in anios if x["n_atraso"]]},
        barras("resolver", "Cuánto demora en resolver", "Días para resolver", _tramos(resolver, TRAMOS_RESOLVER),
               f"Días entre el cierre de ofertas y la resolución, en {n0(len(resolver))} licitaciones. Mediana: {med(resolver)}.",
               lambda t, i: i >= 3),
        barras("prorroga", "Ampliación del plazo de postulación", "Ampliación de plazos", pr["tramos"] if pr.get("n") else [],
               f"Días que se corrió el cierre de ofertas, en {n0(pr.get('n') or 0)} licitaciones revisadas una por una.",
               lambda t, i: i >= 1, vacio="Todavía no hay cronogramas revisados en detalle. Presiona «Actualizar» para bajarlos."),
        barras("postular", "Plazo para postular", "Plazo para postular", _tramos(postular, TRAMOS_POSTULAR),
               f"Días entre la publicación y el cierre de ofertas, en {n0(len(postular))} licitaciones. Mediana: {med(postular)}.",
               lambda t, i: i == 0),
        barras("oferentes", "Cuántas empresas ofertan", "Oferentes",
               [{**t, "etiqueta": t["etiqueta"] + (" oferente" if t["etiqueta"] == "1" else " oferentes")} for t in p["oferentes"]["tramos"]],
               f"Oferentes por licitación, en {n0(p['oferentes']['n'])} ya cerradas.", lambda t, i: i <= 1),
        barras("adjudicado_anio", "Monto adjudicado, por año de publicación", "Monto por año",
               [{"etiqueta": x["anio"], "n": x["adjudicado_clp"], "texto": f"${n0(round(x['adjudicado_clp'] / MM))} MM"} for x in anios],
               f"En pesos, sobre {n0(len(adjudicado))} licitaciones con monto adjudicado publicado.",
               lambda t, i: t["n"] == max_anio),
        barras("tamano", "Tamaño de lo que adjudica", "Tamaño de obras", _tramos(adjudicado, TRAMOS_MONTO),
               f"Monto adjudicado por licitación, en {n0(len(adjudicado))}. Destacado, el tramo de la mediana.",
               con_mediana(adjudicado, TRAMOS_MONTO)),
        barras("presupuesto", "Presupuesto que publica", "Presupuesto",
               [*_tramos(estimado, TRAMOS_MONTO), {"etiqueta": "Sin publicar", "n": sin_publicar}] if estimado or sin_publicar else [],
               f"Presupuesto por licitación, en {n0(len(estimado) + sin_publicar)}. Sin el monto publicado es más difícil decidir si conviene.",
               lambda t, i: i == len(TRAMOS_MONTO)),
        barras("relacion", "Adjudicado frente al presupuesto", "Adjudicado vs. presupuesto",
               [{"etiqueta": e, "n": relacion[k]} for k, e in (("bajo", "Bajo el presupuesto"), ("neto", "Igual, sin IVA"),
                                                             ("igual", "Igual"), ("sobre", "Sobre el presupuesto"))],
               f"En {n0(len(razones))} licitaciones con ambos montos. «Igual, sin IVA» es el mismo monto, no una rebaja.",
               lambda t, i: i == 3),
        {"id": "relicitadas", "forma": "llamados", "titulo": "Obras que ha vuelto a licitar", "boton": "Obras relicitadas",
         "nota": f"Las más repetidas de {n0(rel.get('objetos_relicitados') or 0)} obras en total. Un nombre genérico puede juntar obras distintas.",
         "filas": [{"etiqueta": x["nombre"], "n": x["veces"],
                    "llamados": [{"codigo": s["codigo"], "anio": (s["fecha"] or "")[:4], "desenlace": desenlace(s["estado"]),
                                  "estado": (s["estado"] or "Sin estado").split(" (")[0]} for s in x["secuencia"]]}
                   for x in rel.get("mas_repetidos") or []]},
        barras("criterios", "Qué criterios usa para evaluar", "Criterios",
               [{**c, "etiqueta": c["etiqueta"][:1].upper() + c["etiqueta"][1:]} for c in cr["frecuentes"][:6]],
               f"Veces que aparecen los más usados, en {n0(cr.get('n') or 0)} licitaciones. Destacado, el precio.",
               lambda t, i: es_precio(_plano(t["etiqueta"]).strip())),
        barras("precio", "Cuánto pesa el precio", "Peso del precio", _tramos(precio, TRAMOS_PRECIO),
               f"Ponderación del criterio de precio, en {n0(len(precio))} casos. Mediana: {med(precio)} %. Destacado, el tramo más frecuente.",
               lambda t, i: t["n"] == max(x["n"] for x in _tramos(precio, TRAMOS_PRECIO))),
        barras("garantias", "Qué garantías pide", "Garantías", [{"etiqueta": k, "n": v} for k, v in garantias],
               f"Veces que pide cada garantía, en {n0(sum(bool(f['garantias']) for f in filas))} licitaciones con ese dato.", lambda t, i: i == 0),
    ]
    return [x for x in g if x.get("vacio") or any(f["n"] for f in x["filas"])]


def panel(datos: dict, licitaciones: list[dict], patrones: dict | None = None) -> dict:
    """Lo que grafica el expediente. Cada cifra lleva su n; None es «sin dato», no cero."""
    m = datos.get("metricas") or {}
    filas = [_fila(x) for x in licitaciones]
    por_anio: dict[str, dict] = {}
    for f in filas:
        a = por_anio.setdefault((f["publicacion"] or "")[:4] or "sin fecha",
                                {**dict.fromkeys(DESENLACES, 0), "total": 0, "atrasos": [], "adjudicado_clp": 0})
        a[desenlace(f["estado"])] += 1
        a["total"] += 1
        a["adjudicado_clp"] += f["monto_adjudicado_clp"] or 0
        if f["dias_atraso_resolucion"] is not None:
            a["atrasos"].append(f["dias_atraso_resolucion"])
    anios = []
    for anio, a in sorted(por_anio.items()):
        at = a.pop("atrasos")
        anios.append({"anio": anio, **a, "n_atraso": len(at),
                      "tarde": sum(v > TOLERANCIA_ATRASO_DIAS for v in at),
                      "atraso_mediano_dias": statistics.median(at) if at else None})
    atrasos = [f["dias_atraso_resolucion"] for f in filas if f["dias_atraso_resolucion"] is not None]
    prorrogas = [f["dias_prorroga_cierre"] for f in filas if f["dias_prorroga_cierre"] is not None]
    # como en metricas_cliente.competencia: solo las cerradas a ofertas
    oferentes = [f["n_oferentes"] for f in filas if f["n_oferentes"] is not None
                 and (f["final"] or _clase_estado(f["estado"]) == "cerrada")]
    escritos = _como_se_escribe(filas)
    plazos, cond = m.get("plazos") or {}, _condiciones(datos, licitaciones)
    rel = m.get("relicitaciones") or {}
    p = {
        "cobertura": m.get("cobertura"), "periodo": (datos.get("universo") or {}).get("periodo"),
        "desenlaces": {k: sum(a[k] for a in anios) for k in DESENLACES}, "por_anio": anios,
        "atraso": {**(plazos.get("resueltas_despues_de_lo_programado") or {}),
                   "mediana": (plazos.get("atraso_resolucion_dias") or {}).get("mediana"),
                   "graves": plazos.get("resueltas_mas_de_30_dias_tarde"),
                   "es_minimo": "nota_fecha_reprogramada" in plazos, "tramos": _tramos(atrasos, TRAMOS_ATRASO)},
        "prorroga": {**(plazos.get("cierres_prorrogados") or {}),
                     "dias": plazos.get("prorroga_cierre_dias"), "tramos": _tramos(prorrogas, TRAMOS_PRORROGA)},
        "pago": m.get("pago"),
        "oferentes": {"n": len(oferentes), "mediana": ((m.get("competencia") or {}).get("oferentes") or {}).get("mediana"),
                      "tramos": _tramos(oferentes, TRAMOS_OFERENTES)},
        "montos": {k: (m.get("montos") or {}).get(k) for k in (
            "total_adjudicado_clp", "monto_adjudicado_clp", "adjudicado_sobre_estimado",
            "adjudicado_igual_al_estimado_sin_iva", "adjudicadas_sobre_el_estimado")},
        "relicitaciones": {k: rel.get(k) for k in ("objetos_relicitados", "licitaciones_involucradas",
                                                   "pct_del_universo", "mas_repetidos")},
        "criterios": {"n": cond.get("con_criterios"), "precio_pct": cond.get("peso_precio_pct"),
                      "frecuentes": [{"etiqueta": escritos.get(k, k), "n": v} for k, v in (cond.get("criterios_frecuentes") or {}).items()]},
        "senales": datos.get("senales") or [],
        "patrones": [p.get("afirmacion") for p in (patrones or {}).get("patrones") or []],
        "sintesis": (patrones or {}).get("sintesis"),
    }
    return {**p, "graficos": _graficos(filas, anios, p, m)}


# --- Documento -----------------------------------------------------------------------------------
def _num(v, dec: int = 0) -> str:
    if v is None:
        return "sin dato"
    t = f"{v:,.{dec}f}" if isinstance(v, float) and not float(v).is_integer() else f"{v:,.0f}"
    return t.replace(",", "·").replace(".", ",").replace("·", ".")


def _prop(p: dict | None) -> str:
    if not p or not p.get("n"):
        return "sin dato"
    return f"{_num(float(p['pct']), 1)}% ({_num(p['casos'])} de {_num(p['n'])}){' · pocos datos' if p.get('pocos_datos') else ''}"


def _cifra(c: dict | None, unidad: str = "", dec: int = 0) -> str:
    if not c or not c.get("n"):
        return "sin dato"
    u = f" {unidad}" if unidad else ""
    g = lambda k: _num(float(c[k]), dec)  # noqa: E731
    return (f"mediana {g('mediana')}{u}; la mitad central va de {g('p25')} a {g('p75')}; mínimo {g('min')}, "
            f"máximo {g('max')} (n {_num(c['n'])}){' · pocos datos' if c.get('pocos_datos') else ''}")


def _celda(v) -> str:
    return " ".join(str("—" if v is None else v).replace("|", "/").split())


def _tabla(cab: list[str], filas: list[list]) -> list[str]:
    return ["", "| " + " | ".join(cab) + " |", "|" + "---|" * len(cab),
            *("| " + " | ".join(_celda(c) for c in f) + " |" for f in filas), ""]


def documento(nombre: str, fecha: str, datos: dict, licitaciones: list[dict], patrones: dict | None = None,
              recientes: int = 25) -> str:
    """Resumen completo en Markdown: lo lee la persona en el expediente y la IA al responder."""
    p, m = panel(datos, licitaciones, patrones), datos.get("metricas") or {}
    cob, pl, mo = (m.get(k) or {} for k in ("cobertura", "plazos", "montos"))
    co = _condiciones(datos, licitaciones)
    res, comp, pago = m.get("resultados") or {}, m.get("competencia") or {}, p["pago"] or {}
    per = p["periodo"] or {}
    filas = sorted((_fila(x) for x in licitaciones), key=lambda f: (f["publicacion"] or "", f["codigo"]), reverse=True)
    peores = lambda c: ", ".join(f"{x['codigo']} ({_num(x['valor'])})" for x in (c or {}).get("mayores") or []) or "—"  # noqa: E731
    L = [f"# Análisis del cliente: {nombre}", "",
         f"Datos al {fecha[:10]}. Licitaciones de obras publicadas entre {per.get('desde', '—')} y {per.get('hasta', '—')}: "
         f"{_num(cob.get('universo') or len(filas))}, {_num(cob.get('con_historial'))} con historial.",
         "Calculado con Python desde datos públicos (Mercado Público, ChileCompra, OCDS y BIP), sin IA."]
    if cob.get("preliminar"):
        L += ["", f"**Preliminar:** falta historial; las cifras cubren {_num(cob.get('pct'), 1)}% de las licitaciones y pueden cambiar."]
    if p["patrones"]:
        L += ["", "## Conclusiones verificadas", "", *(f"- {t}" for t in p["patrones"])]
        L += ["", p["sintesis"]] if p["sintesis"] else []
    L += ["", "## Lo más relevante", "", *([f"- {s['texto']}" for s in p["senales"]] or ["- Sin señales destacadas."])]
    L += ["", "## Adjudicadas y desiertas por año de publicación"] + _tabla(
        ["Año", "Licitaciones", "Adjudicadas", "Desiertas", "Revocadas o suspendidas", "Sin resolver", "Adjudicado (CLP)"],
        [[a["anio"], a["total"], a["adjudicada"], a["desierta"], a["revocada"], a["sin_resolver"], _num(a["adjudicado_clp"])]
         for a in p["por_anio"]] + [["Total", len(filas), *p["desenlaces"].values(), _num(mo.get("total_adjudicado_clp"))]])
    L += ["De las terminadas con historial: " + "; ".join(f"{k} {_prop(v)}" for k, v in (res.get("finales_con_historial") or {}).items()) + ".",
          "", "## Retraso en resolver", "",
          f"- Resueltas después de lo programado: {_prop(pl.get('resueltas_despues_de_lo_programado'))}.",
          f"- Más de 30 días tarde: {_prop(pl.get('resueltas_mas_de_30_dias_tarde'))}.",
          f"- Días de atraso: {_cifra(pl.get('atraso_resolucion_dias'))}. Los mayores: {peores(pl.get('atraso_resolucion_dias'))}.",
          f"- Días entre el cierre de ofertas y la resolución: {_cifra(pl.get('cierre_a_resolucion_dias'))}.",
          f"- Hoy tiene {_num((pl.get('abiertas_con_resolucion_vencida') or {}).get('n') or 0)} licitaciones sin resolver con la fecha programada ya vencida."]
    L += [f"- {pl['nota_fecha_reprogramada']}"] if pl.get("nota_fecha_reprogramada") else []
    L += _tabla(["Año", "Con fechas", "Tarde", "Atraso mediano (días)"],
                [[a["anio"], a["n_atraso"], a["tarde"], _num(a["atraso_mediano_dias"], 1)] for a in p["por_anio"]])
    L += ["## Ampliaciones del plazo de postulación", "",
          f"- Cierres ampliados: {_prop(pl.get('cierres_prorrogados'))}. Solo cuentan las licitaciones cuyo cronograma se "
          "revisó una por una: los archivos masivos no traen este dato.",
          f"- Días agregados cuando se amplía: {_cifra(pl.get('prorroga_cierre_dias'))}. Los mayores: {peores(pl.get('prorroga_cierre_dias'))}.",
          f"- Días entre la publicación y el cierre: {_cifra(pl.get('publicacion_a_cierre_dias'))}.",
          "", "## Pagos", "",
          f"- Reclamos por pago no oportuno en 12 meses: {_num(pago.get('reclamos_pago_12m'))}, sobre {_num(pago.get('compras_12m'))} "
          f"compras ({_num(pago.get('reclamos_por_100_compras'), 2)} por cada 100).",
          "- Es un dato de todo el organismo, no solo de obras. Mercado Público no publica los días de atraso de cada pago.",
          "", "## Competencia", "",
          f"- Oferentes por licitación: {_cifra(comp.get('oferentes'))}.",
          f"- Con un solo oferente: {_prop(comp.get('con_un_oferente'))}. Sin oferentes: {_prop(comp.get('sin_oferentes'))}."]
    L += _tabla(["Oferentes", "Licitaciones"], [[t["etiqueta"], t["n"]] for t in p["oferentes"]["tramos"]])
    L += ["## Montos", "",
          f"- Total adjudicado: ${_num(mo.get('total_adjudicado_clp'))}.",
          f"- Monto adjudicado por licitación (CLP): {_cifra(mo.get('monto_adjudicado_clp'))}.",
          f"- Presupuesto publicado (CLP): {_cifra(mo.get('monto_estimado_clp'))}. Sin publicar: {_prop(mo.get('sin_monto_publicado'))}.",
          f"- Adjudicado dividido por el presupuesto: {_cifra(mo.get('adjudicado_sobre_estimado'), '', 2)}. "
          f"Sobre el presupuesto: {_prop(mo.get('adjudicadas_sobre_el_estimado'))}. "
          f"Igual al presupuesto sin IVA: {_prop(mo.get('adjudicado_igual_al_estimado_sin_iva'))}.",
          f"- {mo.get('nota_iva', '')}", "", "## Obras vueltas a licitar", "",
          f"- {_num(p['relicitaciones']['objetos_relicitados'])} obras se volvieron a licitar sin haberse adjudicado "
          f"({_num(p['relicitaciones']['licitaciones_involucradas'])} licitaciones). Un nombre genérico puede juntar obras distintas."]
    L += [f"- {_celda(g['nombre'])}: " + " → ".join(f"{s['codigo']} ({_celda(s['estado'])}, {s['fecha']})" for s in g["secuencia"])
          for g in p["relicitaciones"]["mas_repetidos"] or []]
    L += ["", "## Cómo evalúa", "", f"- Peso del precio (%): {_cifra(co.get('peso_precio_pct'))}."]
    L += _tabla(["Criterio", "Licitaciones que lo usan"], [[c["etiqueta"], c["n"]] for c in p["criterios"]["frecuentes"]])
    L += [f"- Garantías que pide: {', '.join(f'{k} ({v})' for k, v in (co.get('garantias_frecuentes') or {}).items()) or 'sin dato'}.",
          "", f"## Últimas {min(recientes, len(filas))} licitaciones"]
    L += _tabla(["Código", "Nombre", "Publicada", "Estado", "Oferentes", "Adjudicado (CLP)", "Atraso (días)"],
                [[f["codigo"], f["nombre"], f["publicacion"], f["estado"], f["n_oferentes"],
                  None if f["monto_adjudicado_clp"] is None else _num(f["monto_adjudicado_clp"]), f["dias_atraso_resolucion"]]
                 for f in filas[:recientes]])
    L += [f"La lista completa ({_num(len(filas))}) está en la planilla de licitaciones."]
    return "\n".join(L) + "\n"


def planilla(licitaciones: list[dict]) -> str:
    """Todas las licitaciones en CSV para Excel en español (punto y coma; se guarda con BOM)."""
    def celda(v):
        if v is None:
            return ""
        if isinstance(v, list):
            return " / ".join(x if isinstance(x, str) else x["nombre"] + (
                f" {x['ponderacion_pct']:g}%" if x.get("ponderacion_pct") is not None else "") for x in v)
        # un nombre que parte con = + - @ se ejecutaría como fórmula al abrir la planilla
        return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t" else v
    s = io.StringIO()
    w = csv.writer(s, delimiter=";", lineterminator="\r\n")
    w.writerow(COLUMNAS_CSV)
    for f in sorted((_fila(x) for x in licitaciones), key=lambda f: (f["publicacion"] or "", f["codigo"]), reverse=True):
        w.writerow([celda(f[k]) for k in COLUMNAS_CSV])
    return s.getvalue()
