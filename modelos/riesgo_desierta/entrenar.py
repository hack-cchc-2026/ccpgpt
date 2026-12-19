"""Reentrena el riesgo de desierta con la base masiva (extractor/masivo.py): modelo M8.

Diferencias con M7 (notebooks/, entrenado con los CSV del sector Obras Públicas):
- cuenta **todas** las desiertas, también las que no recibieron ofertas (M7 no las veía);
- usa el presupuesto publicado, no el «MontoEstimado» del CSV, que en muchas adjudicadas trae el monto
  adjudicado; si no se publicó, queda como «sin presupuesto publicado» y no se rellena con ese dato;
- historial de todas las unidades de compra del país, solo con lo resuelto antes de cada publicación.

    pip install -e ".[notebooks]"
    python -m modelos.riesgo_desierta.entrenar [--base estado/masivo/licitacion_historica.sqlite]
"""
import argparse
import csv
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from modelos.riesgo_desierta.predecir_m8 import institucion

CARPETA = Path(__file__).resolve().parent / "modelo"
PRUEBA_DESDE = "2025-01-01"
A = 20.0                      # licitaciones «de la tasa base» que pesa el suavizado del historial
DIAS_RESOLVER = 45            # sin fecha de resolución: cierre + 45 días, como en M7
TIPOS = ("L1", "LP", "LQ", "LR", "O1", "CO")       # referencia: LE; el resto, «otro»
NUMERICAS = ("tasa_unidad", "log_n_unidad", "log10_monto")


def cargar(ruta: Path, tramos: list[tuple[str, str]]) -> pd.DataFrame:
    """Resueltas (adjudicada o desierta) publicadas en los meses que la base tiene completos: en los
    demás faltan justo las desiertas sin ofertas y la tasa saldría baja."""
    db = sqlite3.connect(f"{Path(ruta).resolve().as_uri()}?mode=ro", uri=True)
    d = pd.read_sql("SELECT codigo, organismo, estado, moneda, presupuesto, n_oferentes, publicacion, cierre, resolucion, "
                    "tipo, cod_organismo FROM licitacion_historica WHERE estado IN ('Adjudicada', 'Desierta') "
                    "AND publicacion IS NOT NULL", db)
    uf = dict(db.execute("SELECT fecha, valor FROM uf"))
    db.close()
    for c in ("publicacion", "cierre", "resolucion"):
        d[c] = pd.to_datetime(d[c].str[:10], errors="coerce")
    dentro = np.zeros(len(d), bool)
    for a, b in tramos:
        dentro |= d["publicacion"].between(a, b).to_numpy()
    d = d[dentro].copy()
    d["desierta"] = (d["estado"] == "Desierta").astype(int)
    d["unidad"] = d["codigo"].str.split("-").str[0]
    d["f_res"] = d["resolucion"].fillna(d["cierre"] + pd.Timedelta(days=DIAS_RESOLVER)).fillna(
        d["publicacion"] + pd.Timedelta(days=2 * DIAS_RESOLVER))
    dia = d["publicacion"].dt.strftime("%Y-%m-%d").map(uf)
    factor = np.where(d["moneda"].isna() | (d["moneda"] == "CLP"), 1.0, np.where(d["moneda"] == "CLF", dia, np.nan))
    d["monto"] = d["presupuesto"] * factor
    d.loc[d["monto"] < 10_000, "monto"] = np.nan          # montos simbólicos ($1)
    return d.sort_values("codigo").reset_index(drop=True)


def historial(d: pd.DataFrame, p0: float) -> None:
    """Tasa y volumen de la unidad al publicar, solo con licitaciones resueltas antes de ese día."""
    n, k = np.zeros(len(d)), np.zeros(len(d))
    for _, g in d.groupby("unidad"):
        g2 = g.sort_values("f_res")
        acum = np.r_[0, np.cumsum(g2["desierta"].to_numpy())]
        i = np.searchsorted(g2["f_res"].to_numpy(), g["publicacion"].to_numpy(), side="left")
        n[g.index], k[g.index] = i, acum[i]
    d["tasa_unidad"], d["log_n_unidad"] = (k + A * p0) / (n + A), np.log1p(n)


def diseno(d: pd.DataFrame, med_monto: float, escala: dict | None = None) -> tuple[pd.DataFrame, dict]:
    x = pd.DataFrame(index=d.index)
    x["tasa_unidad"], x["log_n_unidad"] = d["tasa_unidad"], d["log_n_unidad"]
    x["log10_monto"] = np.log10(d["monto"]).fillna(med_monto)
    escala = escala or {c: {"media": float(x[c].mean()), "desv": float(x[c].std(ddof=0))} for c in NUMERICAS}
    for c in NUMERICAS:
        x[c] = (x[c] - escala[c]["media"]) / escala[c]["desv"]
    x["sin_presupuesto"] = d["monto"].isna().astype(float)
    inst = d["organismo"].map(institucion)
    for v in ("MOP", "SERVIU", "Otra"):                   # referencia: Municipalidad
        x[f"institucion_{v}"] = (inst == v).astype(float)
    for t in TIPOS:
        x[f"tipo_{t}"] = (d["tipo"] == t).astype(float)
    x["tipo_otro"] = (~d["tipo"].isin((*TIPOS, "LE"))).astype(float)
    return x, escala


def ic_auc(y, p, por: np.ndarray, b: int = 300) -> list[float]:
    """IC 95% del ROC-AUC remuestreando organismos: las licitaciones de uno mismo no son independientes."""
    rng = np.random.default_rng(0)
    grupos = [np.where(por == g)[0] for g in np.unique(por)]
    v = []
    for _ in range(b):
        i = np.concatenate([grupos[j] for j in rng.integers(0, len(grupos), len(grupos))])
        if 0 < y[i].sum() < len(i):
            v.append(roc_auc_score(y[i], p[i]))
    return [round(float(q), 3) for q in np.percentile(v, [2.5, 97.5])]


def evaluar(y, p, por) -> dict:
    top = p >= np.quantile(p, 0.9)
    return {"n": len(y), "desiertas": int(y.sum()), "tasa_base": round(float(y.mean()), 4),
            "roc_auc": round(float(roc_auc_score(y, p)), 3), "roc_auc_ic95": ic_auc(y, p, por),
            "pr_auc": round(float(average_precision_score(y, p)), 3), "brier": round(float(brier_score_loss(y, p)), 4),
            "tasa_predicha": round(float(p.mean()), 4), "precision_top10": round(float(y[top].mean()), 3),
            "captura_top10": f"{int(y[top].sum())}/{int(y.sum())}"}


def entrenar(d: pd.DataFrame, prueba_desde: str = PRUEBA_DESDE) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    es_train = (d["publicacion"] < prueba_desde).to_numpy()
    p0 = float(d.loc[es_train, "desierta"].mean())
    historial(d, p0)
    tr, te = d[es_train], d[~es_train]
    med = float(np.log10(tr["monto"]).median())
    xtr, escala = diseno(tr, med)
    xte, _ = diseno(te, med, escala)
    # Errores agrupados por organismo: sus licitaciones se parecen entre sí.
    r = sm.Logit(tr["desierta"], sm.add_constant(xtr)).fit(
        disp=0, maxiter=200, cov_type="cluster", cov_kwds={"groups": pd.factorize(tr["cod_organismo"].fillna("?"))[0]})
    pte = r.predict(sm.add_constant(xte, has_constant="add")).to_numpy()
    y, org = te["desierta"].to_numpy(), te["cod_organismo"].fillna("?").to_numpy()
    con_ofertas = ((te["desierta"] == 0) | (te["n_oferentes"] > 0)).to_numpy()
    sin_ofertas = ((te["desierta"] == 0) | (te["n_oferentes"] == 0)).to_numpy()
    modelo = {
        "nombre": "M8 riesgo de licitación desierta (con y sin ofertas)",
        "entrenamiento": f"{tr['publicacion'].min():%Y-%m-%d} a {tr['publicacion'].max():%Y-%m-%d}",
        "prueba": f"{te['publicacion'].min():%Y-%m-%d} a {te['publicacion'].max():%Y-%m-%d}",
        "n_entrenamiento": len(tr), "desiertas_entrenamiento": int(tr["desierta"].sum()),
        "coeficientes": {k: float(v) for k, v in r.params.items()},
        "p_valor": {k: float(f"{v:.3g}") for k, v in r.pvalues.items()},
        "estandarizacion": escala, "historial": {"A": A, "P0": p0}, "mediana_log10_monto": med,
        "metricas_prueba": {"todas": evaluar(y, pte, org),
                            "solo_desiertas_sin_ofertas": evaluar(y[sin_ofertas], pte[sin_ofertas], org[sin_ofertas]),
                            "solo_desiertas_con_ofertas": evaluar(y[con_ofertas], pte[con_ofertas], org[con_ofertas])}}
    ver = xte.assign(p_statsmodels=pte).iloc[::max(1, len(xte) // 40)]
    unidades = d.groupby("unidad").agg(n_resueltas=("desierta", "size"), desiertas=("desierta", "sum")).reset_index()
    return modelo, ver, unidades


def main() -> None:
    from extractor.masivo import BaseMasiva
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", type=Path)
    ap.add_argument("--salida", type=Path, default=CARPETA)
    a = ap.parse_args()
    base = BaseMasiva(a.base)
    tramos = base.cobertura()
    if not tramos:
        raise SystemExit("La base no tiene meses completos: corre «python -m extractor.masivo actualizar».")
    d = cargar(base.ruta, tramos)
    modelo, ver, unidades = entrenar(d)
    modelo["meses_completos"] = tramos
    (a.salida / "modelo_m8.json").write_text(json.dumps(modelo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ver.to_csv(a.salida / "verificacion_m8.csv", index=False)
    unidades.to_csv(a.salida / "historial_unidades_m8.csv", index=False, quoting=csv.QUOTE_MINIMAL)
    print(json.dumps({k: modelo[k] for k in ("entrenamiento", "prueba", "n_entrenamiento", "desiertas_entrenamiento",
                                             "coeficientes", "p_valor", "metricas_prueba")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
