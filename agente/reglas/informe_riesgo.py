"""Generador determinista y ultrarrápido de informes ejecutivos de riesgo y oferta.

Toma la salida auditada de `evaluar_riesgo_hibrido` / `evaluar_riesgo_hibrido_caso` y
construye un informe HTML autocontenido listo para imprimir o guardar en PDF (<10 ms,
cero llamadas a LLM, solo librería estándar).
"""
from __future__ import annotations

import html
import re
import time
from datetime import datetime
from pathlib import Path


_COLORES_ARANA = (
    "#1d4ed8",  # azul
    "#dc2626",  # rojo
    "#d97706",  # ámbar
    "#0f766e",  # verde petróleo
    "#7c3aed",  # violeta
    "#db2777",  # magenta
    "#475569",  # gris pizarra
)

_VEREDICTO_LABEL = {
    "favorable": ("Conviene ofertar", "#15803d", "#dcfce7"),
    "cautela": ("Ofertar con cautela", "#b45309", "#fef3c7"),
    "alto_riesgo": ("Alto riesgo", "#b91c1c", "#fee2e2"),
}

_SEV_STYLE = {
    "critico": ("Crítico", "#991b1b", "#fee2e2"),
    "alto": ("Alto", "#b91c1c", "#ffedd5"),
    "medio": ("Medio", "#92400e", "#fef3c7"),
    "bajo": ("Bajo", "#166534", "#dcfce7"),
}


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _fmt_clp(val: int | float | None) -> str:
    if val is None:
        return "—"
    signo = "−" if val < 0 else ""
    n = round(abs(float(val)))
    return f"{signo}${n:,}".replace(",", ".")


def _fmt_pct(val: int | float | None, dec: int = 1, signo: bool = False) -> str:
    if val is None:
        return "—"
    f = float(val)
    pref = "+" if (signo and f > 0) else ""
    return f"{pref}{f:.{dec}f}%".replace(".", ",")


def _svg_arana(arana: dict) -> str:
    """Genera un gráfico de araña SVG autocontenido con línea de quiebre en 0% de margen."""
    variables = arana.get("variables") or []
    variaciones = arana.get("variaciones_pct") or []
    if not variables or not variaciones:
        return ""

    w, h = 680, 310
    ml, mr, mt, mb = 58, 22, 22, 42
    pw, ph = w - ml - mr, h - mt - mb

    x_min, x_max = float(min(variaciones)), float(max(variaciones))
    todos_y = [p["margen_pct"] for v in variables for p in (v.get("puntos") or [])] + [0.0]
    y_min = min(todos_y) - 2.0
    y_max = max(todos_y) + 2.0
    if y_max - y_min < 8.0:
        mid = (y_max + y_min) / 2.0
        y_min, y_max = mid - 4.0, mid + 4.0

    def sx(x: float) -> float:
        return ml + ((x - x_min) / max(1e-6, x_max - x_min)) * pw

    def sy(y: float) -> float:
        return mt + (1.0 - (y - y_min) / max(1e-6, y_max - y_min)) * ph

    partes: list[str] = [
        f'<svg viewBox="0 0 {w} {h}" class="svg-arana" role="img" '
        f'aria-label="Gráfico de araña de sensibilidad de margen">',
    ]

    # Zona de pérdida (margen < 0)
    y0 = sy(0.0)
    if mt <= y0 <= mt + ph:
        partes.append(
            f'<rect x="{ml}" y="{y0:.1f}" width="{pw}" height="{max(0.0, mt + ph - y0):.1f}" '
            f'fill="#fee2e2" opacity="0.45"/>'
        )

    # Grilla horizontal
    paso_y = 5.0 if (y_max - y_min) <= 35 else 10.0
    y_tick = int(y_min // paso_y) * paso_y
    while y_tick <= y_max + 0.01:
        if y_min <= y_tick <= y_max:
            yy = sy(y_tick)
            es_cero = abs(y_tick) < 1e-6
            partes.append(
                f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" '
                f'stroke="{"#b91c1c" if es_cero else "#e2e8f0"}" '
                f'stroke-width="{"1.6" if es_cero else "1"}" '
                f'{"stroke-dasharray=\"5 4\"" if es_cero else ""}/>'
            )
            partes.append(
                f'<text x="{ml - 8}" y="{yy + 4:.1f}" text-anchor="end" '
                f'font-size="11" fill="{"#991b1b" if es_cero else "#64748b"}">'
                f'{y_tick:.0f}%</text>'
            )
        y_tick += paso_y

    # Grilla vertical y referencia 0% / +30%
    for dv in variaciones:
        xx = sx(float(dv))
        es_base = abs(float(dv)) < 1e-6
        es_30 = abs(float(dv) - 30.0) < 1e-6
        stroke = "#94a3b8" if es_base else ("#f59e0b" if es_30 else "#f1f5f9")
        dash = ' stroke-dasharray="3 3"' if (es_base or es_30) else ""
        partes.append(
            f'<line x1="{xx:.1f}" y1="{mt}" x2="{xx:.1f}" y2="{mt + ph}" '
            f'stroke="{stroke}" stroke-width="{"1.3" if (es_base or es_30) else "1"}"{dash}/>'
        )
        etq = f"{'+' if dv > 0 else ''}{int(dv)}%"
        partes.append(
            f'<text x="{xx:.1f}" y="{mt + ph + 18}" text-anchor="middle" '
            f'font-size="11" font-weight="{"600" if (es_base or es_30) else "400"}" '
            f'fill="{"#b45309" if es_30 else "#475569"}">{etq}</text>'
        )

    partes.append(
        f'<text x="{ml + pw / 2:.1f}" y="{h - 5}" text-anchor="middle" '
        f'font-size="11" fill="#475569">Variación de la variable respecto al costo base (%)</text>'
    )
    if mt <= y0 <= mt + ph:
        partes.append(
            f'<text x="{ml + pw - 4}" y="{y0 - 5:.1f}" text-anchor="end" '
            f'font-size="10.5" font-weight="600" fill="#991b1b">Quiebre (margen 0%)</text>'
        )

    # Curvas por variable
    for idx, var in enumerate(variables):
        color = _COLORES_ARANA[idx % len(_COLORES_ARANA)]
        pts = var.get("puntos") or []
        coords = " ".join(f"{sx(p['variacion_pct']):.1f},{sy(p['margen_pct']):.1f}" for p in pts)
        partes.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.2" points="{coords}"/>'
        )
        for p in pts:
            cx, cy = sx(p["variacion_pct"]), sy(p["margen_pct"])
            partes.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3" fill="{color}"/>')

        # Marcar punto exacto de quiebre si cae dentro del rango visible
        q = var.get("quiebre_margen_cero_pct")
        if q is not None and x_min <= float(q) <= x_max:
            qx = sx(float(q))
            partes.append(
                f'<circle cx="{qx:.1f}" cy="{y0:.1f}" r="4.5" fill="#fff" '
                f'stroke="{color}" stroke-width="2.2"/>'
            )

    partes.append("</svg>")

    # Leyenda compacta
    leyenda = []
    for idx, var in enumerate(variables):
        color = _COLORES_ARANA[idx % len(_COLORES_ARANA)]
        leyenda.append(
            f'<span class="ley-item"><i style="background:{color}"></i>{_esc(var["nombre"])}</span>'
        )
    return "".join(partes) + f'<div class="leyenda">{"".join(leyenda)}</div>'


def construir_informe_html(
    resultado: dict,
    *,
    nombre: str | None = None,
    mandante: str | None = None,
    calculo_id: str | None = None,
) -> dict:
    """Construye un informe HTML ejecutivo y un resumen estructurado a partir de `resultado`."""
    t0 = time.perf_counter()

    codigo = str(resultado.get("codigo") or "SIN-CODIGO")
    obra_nombre = nombre or resultado.get("nombre") or f"Licitación {codigo}"
    org = mandante or resultado.get("mandante") or "Mandante no especificado"
    fecha_emision = datetime.now().strftime("%Y-%m-%d %H:%M")

    semaforo = str(resultado.get("semaforo_integrado") or "cautela")
    sem_txt, sem_fg, sem_bg = _VEREDICTO_LABEL.get(semaforo, ("Evaluado", "#334155", "#e2e8f0"))
    motivos = resultado.get("motivos_semaforo") or []

    params = resultado.get("parametros_simulacion") or {}
    mc = resultado.get("monte_carlo_oferta") or {}
    van = resultado.get("flujo_caja_van") or {}
    van_res = van.get("resumen") or {}
    van_par = van.get("parametros") or {}
    arana = resultado.get("sensibilidad_arana") or {}
    matriz = resultado.get("matriz_riesgo") or {}
    red = resultado.get("reduccion_incertidumbre") or {}
    m7 = resultado.get("desierta_m7") or {}
    o1 = resultado.get("desierta_brecha_o1") or {}
    ganar = resultado.get("probabilidad_ganar") or {}
    ve = resultado.get("valor_esperado_oferta") or {}
    recs = resultado.get("recomendaciones_precio") or {}
    opt = recs.get("optimo_valor_esperado") or {}
    cons = recs.get("conservador_max_15pct_perdida") or {}
    curva = resultado.get("curva_valor_esperado") or []
    advs = resultado.get("advertencias") or []

    pres_raw = resultado.get("presupuesto_al_presente") or {}
    pres_res = pres_raw.get("resumen") if isinstance(pres_raw, dict) and "resumen" in pres_raw else pres_raw
    if not isinstance(pres_res, dict):
        pres_res = {}

    monto_oficial = (
        params.get("presupuesto_oficial_clp")
        or resultado.get("monto_publicado_clp")
        or pres_res.get("monto_original_clp")
    )
    monto_act = params.get("presupuesto_actualizado_clp") or pres_res.get("monto_actualizado_clp")
    delta_pres_pct = pres_res.get("delta_pct")

    # Desierta principal: O1 si está disponible, con M7 como referencia
    if o1.get("disponible") and o1.get("probabilidad") is not None:
        desierta_txt = _fmt_pct(float(o1["probabilidad"]) * 100.0, 1)
        desierta_sub = (
            f"Logit O1 ({o1.get('nivel', '—')}, {o1.get('veces_tasa_base', '—')}× base) · "
            f"M7: {_fmt_pct(float(m7.get('probabilidad') or 0) * 100.0, 1)}"
        )
    else:
        desierta_txt = _fmt_pct(float(m7.get("probabilidad") or 0) * 100.0, 1)
        desierta_sub = f"Semáforo M7 ({m7.get('nivel', '—')}, {m7.get('veces_tasa_base', '—')}× tasa base)"

    # Filas tabla de quiebre (araña)
    filas_arana = []
    for v in arana.get("variables") or []:
        alerta = bool(v.get("pierde_si_sube_30pct"))
        badge = (
            '<span class="pill pill--crit">Pérdida en +30%</span>'
            if alerta
            else '<span class="pill pill--ok">Resiste +30%</span>'
        )
        q_van = v.get("quiebre_van_cero_pct")
        q_van_txt = (
            f"<div class='sub'>VAN=0: {'+' if q_van > 0 else ''}{q_van:.1f}%</div>".replace(".", ",")
            if q_van is not None
            else ""
        )
        filas_arana.append(
            f"<tr>"
            f"<td><strong>{_esc(v['nombre'])}</strong><div class='sub'>{_esc(v['accion_sugerida'])}</div></td>"
            f"<td class='num'>{_fmt_pct(v.get('peso_efectivo_costo_pct'), 1)}</td>"
            f"<td class='num'><strong>{_esc(v.get('quiebre_texto'))}</strong>{q_van_txt}</td>"
            f"<td class='num'>{_fmt_pct(v.get('margen_en_mas_30_pct'), 1)}<div class='sub'>{_fmt_clp(v.get('margen_en_mas_30_clp'))}</div></td>"
            f"<td>{badge}</td>"
            f"</tr>"
        )

    # Matriz 3x3
    celdas = matriz.get("celdas_3x3") or {}
    riesgos = matriz.get("riesgos") or []
    mapa_riesgos = {r["id"]: r for r in riesgos if "id" in r}
    niveles_p = (("alta", "Prob. Alta (≥40%)"), ("media", "Prob. Media (15–40%)"), ("baja", "Prob. Baja (<15%)"))
    niveles_i = ("bajo", "medio", "alto")
    celda_clase = {
        ("alta", "alto"): "c-crit", ("alta", "medio"): "c-alto", ("alta", "bajo"): "c-med",
        ("media", "alto"): "c-alto", ("media", "medio"): "c-med", ("media", "bajo"): "c-bajo",
        ("baja", "alto"): "c-med", ("baja", "medio"): "c-bajo", ("baja", "bajo"): "c-bajo",
    }
    filas_m3 = []
    for pk, plab in niveles_p:
        tds = [f"<th>{_esc(plab)}</th>"]
        for ik in niveles_i:
            ids = (celdas.get(pk) or {}).get(ik) or []
            etqs = [
                f"<div class='m-chip'>{_esc((mapa_riesgos.get(rid) or {}).get('nombre', rid).split(':')[0])}</div>"
                for rid in ids
            ]
            tds.append(
                f"<td class='{celda_clase[(pk, ik)]}'>"
                f"{''.join(etqs) if etqs else '<span class=\"vacio\">—</span>'}</td>"
            )
        filas_m3.append(f"<tr>{''.join(tds)}</tr>")

    filas_riesgos = []
    for r in riesgos:
        st_lbl, st_fg, st_bg = _SEV_STYLE.get(str(r.get("severidad")), ("—", "#334155", "#e2e8f0"))
        filas_riesgos.append(
            f"<tr>"
            f"<td><span class='pill' style='color:{st_fg};background:{st_bg}'>{st_lbl}</span></td>"
            f"<td><strong>{_esc(r.get('nombre'))}</strong><div class='sub'>{_esc(r.get('factor_dominante'))}</div></td>"
            f"<td class='num'>{_fmt_pct(r.get('probabilidad_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_pct(r.get('impacto_p90_margen_pp'), 1)}<div class='sub'>{_fmt_clp(r.get('impacto_p90_clp'))}</div></td>"
            f"<td>{_esc(r.get('mitigacion'))}</td>"
            f"</tr>"
        )

    # Tornado Spearman
    filas_tornado = []
    for t in (mc.get("tornado_spearman") or [])[:6]:
        ancho = min(100.0, abs(float(t.get("impacto_absoluto") or 0)) * 100.0)
        filas_tornado.append(
            f"<tr>"
            f"<td>{_esc(t.get('descripcion'))}</td>"
            f"<td style='width:140px'><div class='bar-bg'><div class='bar-fg' style='width:{ancho:.1f}%'></div></div></td>"
            f"<td class='num'>{float(t.get('correlacion_spearman') or 0):+.2f}</td>"
            f"</tr>"
        )

    # Palancas reducción incertidumbre
    filas_palancas = []
    for p in red.get("palancas") or []:
        estado = "Ya aplicada" if p.get("ya_aplicada") else "Acción disponible"
        filas_palancas.append(
            f"<tr>"
            f"<td><strong>{_esc(p.get('nombre'))}</strong><div class='sub'>{estado}</div></td>"
            f"<td class='num'>{_fmt_pct(p.get('reduccion_amplitud_pp'), 2, signo=True).replace('%', ' pp')}</td>"
            f"<td class='num'>{_fmt_pct(p.get('mejora_p10_pp'), 2, signo=True).replace('%', ' pp')}</td>"
            f"<td class='num'>{_fmt_pct(p.get('reduccion_prob_perdida_pp'), 1, signo=True).replace('%', ' pp')}</td>"
            f"</tr>"
        )

    # Curva VE
    r_actual = float(params.get("razon_oferta_sobre_actualizado") or 1.0)
    r_opt = float(opt.get("razon_sobre_presupuesto_actualizado") or -1.0)
    filas_curva = []
    for c in curva:
        r_val = float(c.get("razon_sobre_presupuesto_actualizado") or 0)
        marcas = []
        if abs(r_val - r_actual) < 0.0005:
            marcas.append("Evaluada")
        if abs(r_val - r_opt) < 0.0005:
            marcas.append("Máx. VE")
        clase = " class='row-hi'" if marcas else ""
        etq_m = f" <span class='sub'>({' · '.join(marcas)})</span>" if marcas else ""
        filas_curva.append(
            f"<tr{clase}>"
            f"<td class='num'>{round(r_val * 100)}%{etq_m}</td>"
            f"<td class='num'>{_fmt_clp(c.get('oferta_clp'))}</td>"
            f"<td class='num'>{_fmt_pct(c.get('prob_ganar_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_pct(c.get('prob_desierta_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_pct(c.get('margen_esperado_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_pct(c.get('margen_p10_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_pct(c.get('prob_perdida_si_gana_pct'), 1)}</td>"
            f"<td class='num'><strong>{_fmt_clp(c.get('valor_esperado_clp'))}</strong></td>"
            f"</tr>"
        )

    # Flujo de caja y sensibilidad VAN según exigencia del propietario
    filas_exig = []
    for s in van.get("sensibilidad_exigencia") or []:
        clase_e = " class='row-hi'" if s.get("es_actual") else ""
        pill_e = (
            '<span class="pill pill--ok">Crea valor</span>'
            if s.get("crea_valor")
            else '<span class="pill pill--crit">VAN negativo</span>'
        )
        filas_exig.append(
            f"<tr{clase_e}>"
            f"<td class='num'><strong>{_fmt_pct(s.get('tasa_exigencia_anual_pct'), 1)}</strong>"
            f"{' <span class=\"sub\">(actual)</span>' if s.get('es_actual') else ''}</td>"
            f"<td class='num'>{_fmt_pct(s.get('tasa_mensual_pct'), 2)}</td>"
            f"<td class='num'>{_fmt_clp(s.get('van_base_clp'))}</td>"
            f"<td class='num'><strong>{_fmt_clp(s.get('van_esperado_clp'))}</strong></td>"
            f"<td>{pill_e}</td>"
            f"</tr>"
        )

    filas_flujo = []
    for f in van.get("flujo_mensual") or []:
        ing_tot = (f.get("ingresos_edp_clp") or 0) + (f.get("retencion_devuelta_clp") or 0)
        filas_flujo.append(
            f"<tr>"
            f"<td class='num'>Mes {f.get('mes')}</td>"
            f"<td class='num'>{_fmt_pct(f.get('avance_curva_s_pct'), 1)}</td>"
            f"<td class='num'>{_fmt_clp(ing_tot)}</td>"
            f"<td class='num'>{_fmt_clp(f.get('egresos_clp'))}</td>"
            f"<td class='num'><strong>{_fmt_clp(f.get('flujo_neto_clp'))}</strong></td>"
            f"<td class='num'>{_fmt_clp(f.get('caja_acumulada_clp'))}</td>"
            f"<td class='num'>{_fmt_clp(f.get('flujo_descontado_clp'))}</td>"
            f"</tr>"
        )

    seccion_van_html = ""
    if van_res:
        tir_val = van_res.get("tir_anual_base_pct")
        tir_txt = _fmt_pct(tir_val, 1) if tir_val is not None else "N/A"
        seccion_van_html = f"""
  <h2>2. Caja de flujos futuros y VAN (exigencia del propietario: {_fmt_pct(van_par.get('tasa_exigencia_anual_pct'), 1)} anual)</h2>
  <p class="meta">Curva S de ejecución en {van_par.get('plazo_obra_meses', '—')} meses, cobro EDP con desfase de {van_par.get('desfase_pago_meses', 1)} mes(es) y retención de {_fmt_pct(van_par.get('retencion_pct'), 1)} devuelta al cierre.</p>
  <section class="kpis">
    <div class="kpi">
      <span>VAN esperado (Monte Carlo)</span>
      <strong>{_fmt_clp(van_res.get('van_esperado_clp'))}</strong>
      <small>P10–P90: {_fmt_clp(van_res.get('van_p10_clp'))} a {_fmt_clp(van_res.get('van_p90_clp'))}</small>
    </div>
    <div class="kpi">
      <span>Prob. VAN &lt; 0</span>
      <strong>{_fmt_pct(van_res.get('prob_van_negativo_pct'), 1)}</strong>
      <small>VAN base sin shocks: {_fmt_clp(van_res.get('van_base_clp'))}</small>
    </div>
    <div class="kpi">
      <span>Capital de trabajo máx.</span>
      <strong>{_fmt_clp(van_res.get('capital_trabajo_max_clp'))}</strong>
      <small>Pico mes {van_res.get('mes_mayor_exposicion', '—')} · recupera mes {van_res.get('mes_recuperacion_caja', '—')}</small>
    </div>
    <div class="kpi">
      <span>Exigencia máxima (TIR base)</span>
      <strong>{tir_txt}</strong>
      <small>Tasa mensual usada: {_fmt_pct(van_par.get('tasa_mensual_equivalente_pct'), 2)}</small>
    </div>
  </section>
  <table>
    <thead>
      <tr><th class="num">Exigencia anual</th><th class="num">Tasa mensual</th><th class="num">VAN base</th><th class="num">VAN esperado (MC)</th><th>Decisión</th></tr>
    </thead>
    <tbody>{''.join(filas_exig)}</tbody>
  </table>
  <table style="margin-top:14px">
    <thead>
      <tr><th class="num">Periodo</th><th class="num">Avance S</th><th class="num">Ingresos EDP + Ret.</th><th class="num">Egresos</th><th class="num">Flujo neto</th><th class="num">Caja acumulada</th><th class="num">Flujo descontado</th></tr>
    </thead>
    <tbody>{''.join(filas_flujo)}</tbody>
  </table>"""

    motivos_html = "".join(f"<li>{_esc(m)}</li>" for m in motivos)
    advs_html = "".join(f"<li>{_esc(a)}</li>" for a in advs)
    puntaje_matriz = (matriz.get("resumen") or {}).get("puntaje_riesgo_total_0_100", "—")
    svg_arana_html = _svg_arana(arana)

    doc_html = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Informe de Riesgo y Oferta — {_esc(codigo)}</title>
<style>
  :root {{ --ink:#0f172a; --muted:#475569; --line:#e2e8f0; --bg:#f8fafc; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; color:var(--ink); background:var(--bg); line-height:1.45; }}
  .barra-print {{ position:sticky; top:0; z-index:10; display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px 24px; background:#0f172a; color:#fff; font-size:13px; }}
  .barra-print button {{ border:0; background:#fff; color:#0f172a; font-weight:600; padding:7px 14px; border-radius:8px; cursor:pointer; }}
  .hoja {{ max-width:980px; margin:20px auto 40px; background:#fff; border:1px solid var(--line); border-radius:14px; padding:28px 32px; box-shadow:0 4px 20px rgba(15,23,42,.05); }}
  .cab {{ display:flex; justify-content:space-between; align-items:flex-start; gap:16px; border-bottom:1px solid var(--line); padding-bottom:16px; margin-bottom:20px; }}
  .cod {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12.5px; color:var(--muted); }}
  h1 {{ margin:4px 0 6px; font-size:21px; line-height:1.25; }}
  h2 {{ margin:24px 0 10px; font-size:15.5px; border-bottom:1px solid var(--line); padding-bottom:6px; }}
  .meta {{ font-size:12.5px; color:var(--muted); }}
  .badge-ver {{ padding:7px 14px; border-radius:999px; font-weight:600; font-size:13px; white-space:nowrap; color:{sem_fg}; background:{sem_bg}; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin:16px 0; }}
  .kpi {{ border:1px solid var(--line); border-radius:10px; padding:12px 14px; }}
  .kpi span {{ display:block; font-size:11.5px; color:var(--muted); }}
  .kpi strong {{ display:block; font-size:20px; margin:4px 0 2px; font-variant-numeric:tabular-nums; }}
  .kpi small {{ font-size:11.5px; color:var(--muted); }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; margin-top:8px; }}
  th, td {{ padding:8px 9px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }}
  th {{ font-size:11.5px; color:var(--muted); background:#f8fafc; font-weight:600; }}
  td.num, th.num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  .sub {{ font-size:11px; color:var(--muted); margin-top:2px; font-weight:400; white-space:normal; }}
  .row-hi {{ background:#f0fdf4; }}
  .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; white-space:nowrap; }}
  .pill--crit {{ color:#991b1b; background:#fee2e2; }}
  .pill--ok {{ color:#166534; background:#dcfce7; }}
  .svg-arana {{ width:100%; height:auto; display:block; margin-top:6px; }}
  .leyenda {{ display:flex; flex-wrap:wrap; gap:8px 16px; margin:8px 0 14px; font-size:11.5px; color:var(--muted); }}
  .ley-item {{ display:inline-flex; align-items:center; gap:6px; }}
  .ley-item i {{ width:11px; height:3px; display:inline-block; border-radius:2px; }}
  .m3 td {{ width:27%; border:1px solid var(--line); padding:8px; vertical-align:top; }}
  .m3 th {{ border:1px solid var(--line); }}
  .c-crit {{ background:#fee2e2; }} .c-alto {{ background:#ffedd5; }} .c-med {{ background:#fef9c3; }} .c-bajo {{ background:#dcfce7; }}
  .m-chip {{ font-size:11px; background:rgba(255,255,255,.85); border:1px solid rgba(15,23,42,.12); border-radius:6px; padding:3px 6px; margin-bottom:4px; }}
  .vacio {{ color:#94a3b8; }}
  .bar-bg {{ height:7px; background:#e2e8f0; border-radius:4px; overflow:hidden; }}
  .bar-fg {{ height:100%; background:#334155; border-radius:4px; }}
  .grid-2 {{ display:grid; grid-template-columns:1fr 1fr; gap:18px; }}
  .lista {{ margin:6px 0 0; padding-left:18px; font-size:12.5px; color:var(--muted); }}
  .lista li {{ margin-bottom:4px; }}
  @media print {{
    body {{ background:#fff; }}
    .barra-print {{ display:none; }}
    .hoja {{ margin:0; border:0; box-shadow:none; padding:12px 16px; max-width:none; }}
    h2 {{ break-after:avoid; }}
    table, .svg-arana {{ break-inside:avoid; }}
  }}
</style>
</head>
<body>
<div class="barra-print">
  <span>Informe determinista generado desde el motor híbrido (INE IPMIC + Logit + Monte Carlo)</span>
  <button type="button" onclick="window.print()">Imprimir / Guardar PDF</button>
</div>
<main class="hoja">
  <header class="cab">
    <div>
      <div class="cod">{_esc(codigo)}{f' · ID cálculo: {_esc(calculo_id)}' if calculo_id else ''}</div>
      <h1>{_esc(obra_nombre)}</h1>
      <div class="meta">{_esc(org)} · Emitido {_esc(fecha_emision)} · {params.get('n_iteraciones', '—')} escenarios Monte Carlo (semilla {params.get('semilla', '—')})</div>
    </div>
    <span class="badge-ver">{_esc(sem_txt)}</span>
  </header>

  {f'<ul class="lista">{motivos_html}</ul>' if motivos_html else ''}

  <section class="kpis">
    <div class="kpi">
      <span>Presupuesto al presente (INE)</span>
      <strong>{_fmt_clp(monto_act)}</strong>
      <small>Oficial: {_fmt_clp(monto_oficial)}{f' ({_fmt_pct(delta_pres_pct, 1, signo=True)})' if delta_pres_pct is not None else ''}</small>
    </div>
    <div class="kpi">
      <span>Margen esperado si ganas</span>
      <strong>{_fmt_pct(mc.get('margen_esperado_pct'), 1)}</strong>
      <small>P10–P90: {_fmt_pct(mc.get('margen_p10_pct'), 1)} a {_fmt_pct(mc.get('margen_p90_pct'), 1)}</small>
    </div>
    <div class="kpi">
      <span>Prob. de pérdida / CVaR10</span>
      <strong>{_fmt_pct(mc.get('prob_perdida_pct'), 1)}</strong>
      <small>Peor 10% prom.: {_fmt_pct(mc.get('cvar_10_pct'), 1)} ({_fmt_clp(mc.get('cvar_10_clp'))})</small>
    </div>
    <div class="kpi">
      <span>Desierta y prob. de ganar</span>
      <strong>{_fmt_pct(float(ganar.get('prob_ganar') or 0) * 100.0, 1)} ganar</strong>
      <small>Desierta: {desierta_txt} · {desierta_sub}</small>
    </div>
  </section>

  <section class="kpis">
    <div class="kpi">
      <span>Oferta evaluada</span>
      <strong>{_fmt_clp(params.get('oferta_evaluada_clp'))}</strong>
      <small>{round(r_actual * 100)}% del presupuesto actualizado</small>
    </div>
    <div class="kpi">
      <span>Costo directo base</span>
      <strong>{_fmt_clp(params.get('costo_esperado_base_clp'))}</strong>
      <small>{_esc(params.get('tipo_contrato', 'suma_alzada').replace('_', ' '))} · {params.get('plazo_meses', 12)} meses</small>
    </div>
    <div class="kpi">
      <span>Valor esperado oferta</span>
      <strong>{_fmt_clp(ve.get('valor_esperado_clp'))}</strong>
      <small>Costo de ofertar: {_fmt_clp(params.get('costo_ofertar_clp'))}</small>
    </div>
    <div class="kpi">
      <span>Alternativa conservadora (≤15% pérd.)</span>
      <strong>{_fmt_clp(cons.get('oferta_clp'))}</strong>
      <small>Margen esp. {_fmt_pct(cons.get('margen_esperado_pct'), 1)} · Máx VE: {_fmt_clp(opt.get('oferta_clp'))}</small>
    </div>
  </section>

  <h2>1. Análisis de sensibilidad (Gráfico de araña y punto de quiebre)</h2>
  <p class="meta">Muestra cómo cae tu margen cuando cada variable sube por separado (−20% a +40%) y en qué porcentaje exacto tu margen llega a 0% (umbral de pérdida).</p>
  {svg_arana_html}
  <table>
    <thead>
      <tr><th>Variable y acción recomendada</th><th class="num">Peso en costo</th><th class="num">Punto de quiebre</th><th class="num">Margen en +30%</th><th>Estado +30%</th></tr>
    </thead>
    <tbody>{''.join(filas_arana)}</tbody>
  </table>

  {seccion_van_html}

  <h2>3. Matriz de riesgo 3×3 (Puntaje global: {_esc(puntaje_matriz)}/100)</h2>
  <table class="m3">
    <thead>
      <tr><th>Probabilidad \\ Impacto P90</th><th>Bajo (&lt;2 pp)</th><th>Medio (2–6 pp)</th><th>Alto (≥6 pp)</th></tr>
    </thead>
    <tbody>{''.join(filas_m3)}</tbody>
  </table>
  <table>
    <thead>
      <tr><th>Severidad</th><th>Riesgo y factor dominante</th><th class="num">Prob.</th><th class="num">Impacto P90</th><th>Mitigación sugerida</th></tr>
    </thead>
    <tbody>{''.join(filas_riesgos)}</tbody>
  </table>

  <div class="grid-2">
    <div>
      <h2>3. Qué mueve tu margen (Tornado Spearman)</h2>
      <table>
        <thead><tr><th>Factor</th><th>Peso relativo</th><th class="num">ρ</th></tr></thead>
        <tbody>{''.join(filas_tornado)}</tbody>
      </table>
    </div>
    <div>
      <h2>4. Palancas de reducción de incertidumbre</h2>
      <table>
        <thead><tr><th>Palanca</th><th class="num">Δ P90–P10</th><th class="num">Δ P10</th><th class="num">Δ P(pérd.)</th></tr></thead>
        <tbody>{''.join(filas_palancas)}</tbody>
      </table>
    </div>
  </div>

  <h2>5. Curva de Valor Esperado por precio ofertado</h2>
  <table>
    <thead>
      <tr><th class="num">% Presup.</th><th class="num">Oferta</th><th class="num">P(ganar)</th><th class="num">P(desierta)</th><th class="num">Margen esp.</th><th class="num">P10</th><th class="num">P(pérdida)</th><th class="num">Valor esperado</th></tr>
    </thead>
    <tbody>{''.join(filas_curva)}</tbody>
  </table>

  <h2>6. Supuestos y advertencias auditables</h2>
  <p class="meta">Contrato: {_esc(params.get('tipo_contrato'))} · Reajuste polinómico: {'Sí (' + _fmt_pct(float(params.get('cobertura_reajuste') or 0) * 100, 0) + ')' if params.get('reajuste_polinomico') else 'No'} · Peso materiales: {_fmt_pct(float(params.get('peso_materiales') or 0.55) * 100, 0)} · Competidores esperados: {params.get('n_competidores_esperados', '—')} ({_esc(params.get('origen_competencia'))})</p>
  <ul class="lista">{advs_html}</ul>
</main>
</body>
</html>"""

    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", codigo).strip("_") or "simulacion"
    archivo_sugerido = f"informe_riesgo_{slug}.html"
    generado_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    alertas_30 = arana.get("alertas_alza_30pct") or []
    resumen = {
        "codigo": codigo,
        "nombre": obra_nombre,
        "semaforo_integrado": semaforo,
        "veredicto": sem_txt,
        "puntaje_riesgo_total_0_100": puntaje_matriz,
        "margen_esperado_pct": mc.get("margen_esperado_pct"),
        "prob_perdida_pct": mc.get("prob_perdida_pct"),
        "variables_en_perdida_con_alza_30pct": [a["nombre"] for a in alertas_30],
    }
    return {
        "archivo_sugerido": archivo_sugerido,
        "generado_ms": generado_ms,
        "resumen": resumen,
        "html": doc_html,
    }


def guardar_informe_html(
    resultado: dict,
    carpeta: Path,
    *,
    nombre: str | None = None,
    mandante: str | None = None,
    calculo_id: str | None = None,
) -> dict:
    """Genera y escribe el informe HTML en disco, devolviendo ruta, resumen y tiempo."""
    info = construir_informe_html(
        resultado, nombre=nombre, mandante=mandante, calculo_id=calculo_id
    )
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / info["archivo_sugerido"]
    ruta.write_text(info["html"], encoding="utf-8")
    return {
        "ruta_informe": str(ruta),
        "archivo": info["archivo_sugerido"],
        "generado_ms": info["generado_ms"],
        "resumen": info["resumen"],
    }
