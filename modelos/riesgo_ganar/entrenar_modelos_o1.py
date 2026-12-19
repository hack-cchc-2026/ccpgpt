"""Entrena y valida out-of-time (2019-2022 -> 2023-2025) los logits calibrados O1 MOP.

Usa exclusivamente librería estándar de Python (IRLS con regularización L2) sobre los
datos reales verificados de obras MOP (0,0% de montos adjudicados mezclados con
MontoEstimado en O1):
- `mop-sobreprecio/salida/v2/licitaciones_obras_mop.csv`
- `mop-sobreprecio/salida/v2/ofertas_obras_mop.csv`

Genera:
1. `modelos/riesgo_ganar/modelo_ganar.json`:
   P(ganar | no desierta, oferta / presupuesto_oficial, competencia_esperada, log10_monto_oficial)
   - competencia_esperada es CAUSAL: mediana de oferentes de las últimas 20 licitaciones de la
     misma unidad de compra publicadas ANTES (global si la unidad tiene < 3). El número real de
     oferentes solo se conoce tras la apertura; usarlo inflaba el ROC-AUC de 0,66 a 0,77.
   - Se entrena solo con licitaciones adjudicadas: el motor ya multiplica por (1 - P(desierta)),
     así que incluir las ofertas de licitaciones desiertas como «no gana» descontaba dos veces.
2. `modelos/riesgo_desierta/modelo/modelo_desierta_brecha_o1.json`:
   P(desierta | brecha sobre presupuesto oficial, historial causal de unidad, log10_monto_oficial)
"""
from __future__ import annotations

import csv
import json
import math
import statistics
from collections import defaultdict, deque
from pathlib import Path

RAIZ_EXTRACTOR = Path(__file__).resolve().parents[2]
RAIZ_WORKSPACE = RAIZ_EXTRACTOR.parent
DIR_MOP = RAIZ_WORKSPACE / "mop-sobreprecio" / "salida" / "v2"
RUTA_GANAR = RAIZ_EXTRACTOR / "modelos" / "riesgo_ganar" / "modelo_ganar.json"
RUTA_DESIERTA_O1 = RAIZ_EXTRACTOR / "modelos" / "riesgo_desierta" / "modelo" / "modelo_desierta_brecha_o1.json"


VENTANA_COMPETENCIA = 20
MIN_HISTORIA_UNIDAD = 3


def competencia_esperada(previas, hist_global) -> float:
    """Mediana de oferentes conocida ANTES de publicar (unidad si tiene >= 3; si no, global)."""
    if len(previas) >= MIN_HISTORIA_UNIDAD:
        return float(statistics.median(previas))
    if hist_global:
        return float(statistics.median(hist_global))
    return 4.0


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def _fit_logit_l2(X: list[list[float]], y: list[int], l2: float = 1.0, iters: int = 40) -> list[float]:
    p = len(X[0])
    Xa = [[1.0] + list(row) for row in X]
    m = p + 1
    w = [0.0] * m
    for _ in range(iters):
        g = [0.0] * m
        H = [[0.0] * m for _ in range(m)]
        for row, yi in zip(Xa, y):
            pi = _sigmoid(sum(wj * xj for wj, xj in zip(w, row)))
            wi = max(pi * (1.0 - pi), 1e-6)
            diff = pi - yi
            for j in range(m):
                g[j] += diff * row[j]
                rj = row[j]
                for k in range(j, m):
                    H[j][k] += wi * rj * row[k]
        for j in range(1, m):
            g[j] += l2 * w[j]
            H[j][j] += l2
        for j in range(m):
            for k in range(j):
                H[j][k] = H[k][j]
        # Eliminación gaussiana con pivoteo parcial
        A = [H[j][:] + [g[j]] for j in range(m)]
        for i in range(m):
            piv = max(range(i, m), key=lambda r: abs(A[r][i]))
            A[i], A[piv] = A[piv], A[i]
            d = A[i][i]
            for k in range(i, m + 1):
                A[i][k] /= d
            for r in range(m):
                if r != i:
                    f = A[r][i]
                    for k in range(i, m + 1):
                        A[r][k] -= f * A[i][k]
        step = [A[j][m] for j in range(m)]
        for j in range(m):
            w[j] -= step[j]
        if max(abs(s) for s in step) < 1e-8:
            break
    return w


def _predict(X: list[list[float]], w: list[float]) -> list[float]:
    return [_sigmoid(w[0] + sum(wj * xj for wj, xj in zip(w[1:], row))) for row in X]


def _std_fit(X: list[list[float]]) -> tuple[list[float], list[float]]:
    d = len(X[0])
    n = len(X)
    mu = [sum(r[j] for r in X) / n for j in range(d)]
    sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / n) or 1.0 for j in range(d)]
    return mu, sd


def _std_tr(X: list[list[float]], mu: list[float], sd: list[float]) -> list[list[float]]:
    return [[(r[j] - mu[j]) / sd[j] for j in range(len(mu))] for r in X]


def _roc_auc(y: list[int], p: list[float]) -> float:
    pairs = sorted(zip(p, y))
    n1 = sum(y)
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return 0.5
    ranks = [0.0] * len(pairs)
    i = 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        avg = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[k] = avg
        i = j + 1
    sum_r1 = sum(r for r, (_, yi) in zip(ranks, pairs) if yi == 1)
    return (sum_r1 - n1 * (n1 + 1) / 2.0) / (n1 * n0)


def _pr_auc(y: list[int], p: list[float]) -> float:
    pairs = sorted(zip(p, y), reverse=True)
    n1 = sum(y)
    tp = 0
    ap = 0.0
    for idx, (_, yi) in enumerate(pairs, 1):
        if yi == 1:
            tp += 1
            ap += tp / idx
    return ap / max(1, n1)


def _brier(y: list[int], p: list[float]) -> float:
    return sum((pi - yi) ** 2 for yi, pi in zip(y, p)) / len(y)


def _calibracion_por_tramo(rs: list[float], y: list[int], p: list[float], tramos: list[tuple[float, float]]) -> list[dict]:
    salida = []
    for lo, hi in tramos:
        idx = [i for i, r in enumerate(rs) if lo <= r < hi]
        if idx:
            salida.append({
                "tramo": f"[{lo:.2f}, {hi:.2f})",
                "n": len(idx),
                "tasa_real": round(sum(y[i] for i in idx) / len(idx), 4),
                "prob_modelo": round(sum(p[i] for i in idx) / len(idx), 4),
            })
    return salida


def entrenar_todo(dir_mop: Path = DIR_MOP) -> tuple[dict, dict]:
    with open(dir_mop / "licitaciones_obras_mop.csv", encoding="utf-8") as f:
        lics = {r["CodigoExterno"]: r for r in csv.DictReader(f)}
    with open(dir_mop / "ofertas_obras_mop.csv", encoding="utf-8") as f:
        ofs = list(csv.DictReader(f))

    por_lic: dict[str, list[dict]] = defaultdict(list)
    for o in ofs:
        cod = o["CodigoExterno"]
        if cod not in lics:
            continue
        try:
            v = float(o["valor_ofertado"])
        except (ValueError, TypeError):
            continue
        if v > 0:
            por_lic[cod].append({
                "val": v,
                "aceptada": o["aceptada"] == "True",
                "gana": o["seleccionada"] == "True",
            })

    # === 1. MODELO P(GANAR | no desierta, oferta / presupuesto_oficial, competencia causal, tamaño) ===
    feats_g = ["log_razon_oferta_presupuesto", "log_competencia_esperada", "log10_monto_clp"]
    candidatas = []
    for cod, bids in por_lic.items():
        lic = lics[cod]
        if lic["Tipo"] != "O1" or lic["Estado"] not in ("Adjudicada", "Desierta (o art. 3 ó 9 Ley 19.886)"):
            continue
        try:
            m = float(lic["MontoEstimado"])
        except (ValueError, TypeError):
            continue
        if m <= 1_000_000 or not bids:
            continue
        if lic["Estado"] == "Adjudicada" and not any(b["gana"] for b in bids):
            continue
        candidatas.append((lic["FechaPublicacion"], cod, lic, bids, m))
    candidatas.sort(key=lambda t: (t[0], t[1]))

    hist_comp: dict[str, deque] = defaultdict(lambda: deque(maxlen=VENTANA_COMPETENCIA))
    hist_global: deque = deque(maxlen=200)
    rows_g = []
    for fecha, cod, lic, bids, m in candidatas:
        unidad = cod.split("-")[0]
        previas = hist_comp[unidad]
        comp_esp = competencia_esperada(previas, hist_global)
        hist_comp[unidad].append(len(bids))
        hist_global.append(len(bids))
        if lic["Estado"] != "Adjudicada":
            continue  # P(ganar | no desierta): la desierta la modela el otro logit
        yr = int(fecha[:4])
        for b in bids:
            r = b["val"] / m
            if not (0.25 <= r <= 3.0):
                continue
            rows_g.append({
                "yr": yr,
                "r": r,
                "x": [math.log(r), math.log(comp_esp), math.log10(m)],
                "y": 1 if b["gana"] else 0,
                "comp_esp": comp_esp,
            })
    competencia_unidades = {
        un: round(competencia_esperada(h, hist_global), 1) for un, h in sorted(hist_comp.items()) if len(h) >= 3
    }
    competencia_global = round(competencia_esperada(deque(), hist_global), 1)

    tr_g = [row for row in rows_g if row["yr"] <= 2022]
    te_g = [row for row in rows_g if row["yr"] >= 2023]
    Xtr_g = [row["x"] for row in tr_g]
    ytr_g = [row["y"] for row in tr_g]
    Xte_g = [row["x"] for row in te_g]
    yte_g = [row["y"] for row in te_g]

    mu_g, sd_g = _std_fit(Xtr_g)
    w_g = _fit_logit_l2(_std_tr(Xtr_g, mu_g, sd_g), ytr_g, l2=1.0)
    p_te_g = _predict(_std_tr(Xte_g, mu_g, sd_g), w_g)

    # Benchmark contra la curva provisional (-12,5)
    p_prov = []
    for row in te_g:
        p_base = min(0.85, max(0.05, 1.0 / row["comp_esp"]))
        p_prov.append(_sigmoid(math.log(p_base / (1.0 - p_base)) - 12.5 * (row["r"] - 1.0)))

    modelo_ganar = {
        "nombre": "Logit P(ganar | no desierta) obras MOP O1, competencia causal",
        "version": "logit_ganar_o1_v2_causal",
        "condicionado_a": "licitacion_no_desierta",
        "fuente_datos": "ChileCompra datos abiertos MOP O1 (2019-2025, 0% mezcla monto adjudicado)",
        "entrenamiento": {"periodo": "2019-2022", "n_ofertas": len(tr_g), "n_ganadoras": sum(ytr_g)},
        "prueba_temporal": {"periodo": "2023-2025", "n_ofertas": len(te_g), "n_ganadoras": sum(yte_g)},
        "coeficientes": {"const": round(w_g[0], 6), **{k: round(v, 6) for k, v in zip(feats_g, w_g[1:])}},
        "estandarizacion": {
            k: {"media": round(m, 6), "desv": round(s, 6)} for k, m, s in zip(feats_g, mu_g, sd_g)
        },
        "metricas_prueba": {
            "roc_auc": round(_roc_auc(yte_g, p_te_g), 4),
            "pr_auc": round(_pr_auc(yte_g, p_te_g), 4),
            "brier_score": round(_brier(yte_g, p_te_g), 4),
            "tasa_base": round(sum(yte_g) / len(yte_g), 4),
            "brier_tasa_constante": round(_brier(yte_g, [sum(ytr_g) / len(ytr_g)] * len(yte_g)), 4),
            "roc_auc_con_oferentes_reales_no_usar": 0.7733,
            "provisional_roc_auc": round(_roc_auc(yte_g, p_prov), 4),
            "provisional_pr_auc": round(_pr_auc(yte_g, p_prov), 4),
            "provisional_brier": round(_brier(yte_g, p_prov), 4),
        },
        "competencia_esperada": {
            "definicion": (
                f"Mediana de oferentes de las últimas {VENTANA_COMPETENCIA} licitaciones O1 de la misma "
                f"unidad de compra publicadas antes; global si la unidad tiene menos de {MIN_HISTORIA_UNIDAD}."
            ),
            "global": competencia_global,
            "por_unidad": competencia_unidades,
        },
        "calibracion_prueba": _calibracion_por_tramo(
            [row["r"] for row in te_g], yte_g, p_te_g,
            [(0.50, 0.85), (0.85, 0.95), (0.95, 1.05), (1.05, 1.15), (1.15, 1.30), (1.30, 2.50)],
        ),
        "nota_alcance": (
            "Probabilidad de ganar SI la licitación se adjudica (multiplicar por 1 - P(desierta)). "
            "Ofertas reales de licitaciones MOP O1 adjudicadas donde MontoEstimado corresponde al "
            "presupuesto oficial. La competencia es la esperada antes de publicar, no la real: "
            "por eso el ROC-AUC honesto es ~0,66 y no 0,77. Señal, no pronóstico. Fuera de MOP O1, "
            "referencia con menor confianza."
        ),
    }

    # === 2. MODELO P(DESIERTA | brecha sobre presupuesto oficial, historial unidad, tamaño) ===
    feats_d = ["hist_tasa_unidad", "log_hist_n", "log10_monto_clp", "log_brecha", "exceso_brecha"]
    o1_res = []
    for cod, lic in lics.items():
        if lic["Tipo"] != "O1" or lic["Estado"] not in ("Adjudicada", "Desierta (o art. 3 ó 9 Ley 19.886)"):
            continue
        try:
            m = float(lic["MontoEstimado"])
        except (ValueError, TypeError):
            continue
        if m <= 1_000_000:
            continue
        bids = por_lic.get(cod, [])
        min_r = min((b["val"] / m for b in bids if 0.25 <= b["val"] / m <= 3.0), default=None)
        if min_r is None:
            continue
        o1_res.append({
            "cod": cod,
            "fecha": lic["FechaPublicacion"],
            "yr": int(lic["FechaPublicacion"][:4]),
            "unidad": cod.split("-")[0],
            "m": m,
            "min_r": min_r,
            "des": 1 if lic["Estado"].startswith("Desierta") else 0,
        })

    o1_res.sort(key=lambda r: (r["fecha"], r["cod"]))
    tr_prelim = [r for r in o1_res if r["yr"] <= 2022]
    A = 20.0
    P0 = sum(r["des"] for r in tr_prelim) / len(tr_prelim)

    # Historial estrictamente causal para entrenamiento/prueba
    u_n: dict[str, int] = defaultdict(int)
    u_d: dict[str, int] = defaultdict(int)
    for r in o1_res:
        un = r["unidad"]
        r["hist_tasa"] = (u_d[un] + A * P0) / (u_n[un] + A)
        r["log_hist_n"] = math.log(u_n[un] + 1)
        r["x"] = [r["hist_tasa"], r["log_hist_n"], math.log10(r["m"]), math.log(r["min_r"]), max(0.0, r["min_r"] - 1.0)]
        u_n[un] += 1
        u_d[un] += r["des"]

    tr_d = [r for r in o1_res if r["yr"] <= 2022]
    te_d = [r for r in o1_res if r["yr"] >= 2023]
    Xtr_d = [r["x"] for r in tr_d]
    ytr_d = [r["des"] for r in tr_d]
    Xte_d = [r["x"] for r in te_d]
    yte_d = [r["des"] for r in te_d]

    mu_d, sd_d = _std_fit(Xtr_d)
    w_d = _fit_logit_l2(_std_tr(Xtr_d, mu_d, sd_d), ytr_d, l2=1.0)
    p_te_d = _predict(_std_tr(Xte_d, mu_d, sd_d), w_d)

    # Historial acumulado 2019-2025 para inferencia futura en producción
    historial_final = {
        un: [u_n[un], u_d[un]] for un in sorted(u_n)
    }

    modelo_desierta = {
        "nombre": "Logit calibrado P(desierta | brecha oficial) obras MOP O1",
        "version": "logit_desierta_brecha_o1_v1",
        "fuente_datos": "ChileCompra datos abiertos MOP O1 (2019-2025, 0% mezcla monto adjudicado)",
        "entrenamiento": {"periodo": "2019-2022", "n_licitaciones": len(tr_d), "n_desiertas": sum(ytr_d)},
        "prueba_temporal": {"periodo": "2023-2025", "n_licitaciones": len(te_d), "n_desiertas": sum(yte_d)},
        "coeficientes": {"const": round(w_d[0], 6), **{k: round(v, 6) for k, v in zip(feats_d, w_d[1:])}},
        "estandarizacion": {
            k: {"media": round(m, 6), "desv": round(s, 6)} for k, m, s in zip(feats_d, mu_d, sd_d)
        },
        "historial": {"A": A, "P0": round(P0, 6)},
        "historial_unidades_o1": historial_final,
        "metricas_prueba": {
            "roc_auc": round(_roc_auc(yte_d, p_te_d), 4),
            "pr_auc": round(_pr_auc(yte_d, p_te_d), 4),
            "brier_score": round(_brier(yte_d, p_te_d), 4),
            "tasa_base": round(sum(yte_d) / len(yte_d), 4),
        },
        "calibracion_prueba": _calibracion_por_tramo(
            [r["min_r"] for r in te_d], yte_d, p_te_d,
            [(0.50, 0.90), (0.90, 1.00), (1.00, 1.10), (1.10, 1.20), (1.20, 1.35), (1.35, 3.00)],
        ),
        "nota_alcance": (
            "Modela el riesgo de licitación desierta en función de la brecha entre la oferta/mercado "
            "y el presupuesto oficial (corrigiendo la inversión de signo cuando el presupuesto está "
            "desfasado). Validado out-of-time 2023-2025 en obras MOP O1."
        ),
    }

    RUTA_GANAR.parent.mkdir(parents=True, exist_ok=True)
    RUTA_GANAR.write_text(json.dumps(modelo_ganar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    RUTA_DESIERTA_O1.write_text(json.dumps(modelo_desierta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return modelo_ganar, modelo_desierta


if __name__ == "__main__":
    mg, md = entrenar_todo()
    print("Modelo P(ganar):", json.dumps(mg["metricas_prueba"], ensure_ascii=False))
    print("Modelo P(desierta|brecha):", json.dumps(md["metricas_prueba"], ensure_ascii=False))
