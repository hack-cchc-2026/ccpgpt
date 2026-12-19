import nbformat as nbf
src=nbf.read('EDA_licitaciones_desiertas_v2.ipynb',4)
C=[]; md=lambda s: C.append(nbf.v4.new_markdown_cell(s)); code=lambda s: C.append(nbf.v4.new_code_cell(s))
md("""# Modelo v2: lasso, iteración de modelos y selección por AIC/BIC

**Objetivo:** estimar el riesgo de que una licitación quede desierta usando solo información conocida al publicarse (variables *pre*).

**Datos:**
- Entrenamiento: licitaciones publicadas entre 2020 y 2023.
- Prueba: licitaciones publicadas entre 2024 y 2025.
- El conjunto de prueba no se usa para nada hasta la evaluación final. La selección de variables, el ajuste de λ (lasso), AIC y BIC se calculan solo con el entrenamiento.

**Problemas del modelo anterior y cómo se atacan:**

| # | Problema | Solución |
|---|---|---|
| 1 | Montos en 0 por error de exportación, que inflaban el resultado | Se corrigen 79 montos con la ficha de Mercado Público y se **excluyen** las 67 licitaciones que siguen sin monto. Es un problema de calidad del dato, no una señal |
| 2 | Pocas variables informativas | Nueva variable: **historial de la unidad de compra** (tasa suavizada de desiertas previas, usando solo licitaciones resueltas antes de la publicación) |
| 3 | Multicolinealidad (por ejemplo, días de publicación ~ días de preguntas, monto ~ tipo) | Diagnóstico con **VIF** y selección con **lasso (L1)** |
| 4 | Categorías con muy pocos casos | Se agrupan los niveles con menos de 150 licitaciones |
| 5 | Nulos (duración del contrato, 65%) | Imputación por la mediana más un indicador de dato faltante |
| 6 | Desbalance (1,1% de positivos) | La métrica es PR-AUC, con IC por bootstrap. No se hace sobremuestreo, para no distorsionar las probabilidades |
| 7 | Sobreajuste | Validación cruzada de 5 particiones, regla de 1 error estándar para λ, y evaluación temporal |""")
code(src.cells[1].source+"""
import statsmodels.api as sm
from statsmodels.stats.outliers_influence import variance_inflation_factor
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.metrics import average_precision_score, roc_auc_score, brier_score_loss, precision_recall_curve, log_loss
import warnings; warnings.filterwarnings("ignore")
pl.Config.set_tbl_cols(20); pl.Config.set_tbl_width_chars(250)""")
md("## 1. Datos (misma preparación y corrección de montos que el EDA v2)")
for i in (3,4,8): code(src.cells[i].source)
md("""## 2. Variables del modelo

- **Fila excluida:** licitación que, después de la corrección, sigue con monto 0 o vacío en pesos (problema 1).
- **Categóricas, en one-hot:** tramo de monto, institución, rubro y tipo de licitación. Los niveles con menos de 150 casos se agrupan.
- **Numéricas, estandarizadas:**
  - log del monto
  - días de publicación
  - días para preguntas
  - duración del contrato (más su indicador de faltante)
  - log del número de ítems
  - año
  - historial de la unidad de compra (tasa suavizada y log del número de licitaciones previas)
- **Binarias:** obra pública, subcontratación, dos etapas, toma de razón, ofertas técnicas públicas, extensión de plazo y base "presupuesto disponible".""")
code("""# --- Historial de la unidad de compra (sin fuga: solo licitaciones resueltas antes de la publicación)
base = (lic.with_columns(pl.col("NroLicitacion").str.split("-").list.first().alias("unidad"),
                         fecha("FechaAdjudicacion").alias("f_res"))
           .with_columns(pl.coalesce("f_res", pl.col("f_cierre") + pl.duration(days=45)).alias("f_res")))
P0, A = base.filter(pl.col("anio") <= 2023)["desierta"].mean(), 50.0   # tasa base del entrenamiento y fuerza del suavizado
hist_n, hist_d = np.zeros(base.height), np.zeros(base.height)
pdf = base.select("unidad", "f_pub", "f_res", "desierta").with_row_index("i").to_pandas()
for u, g in pdf.groupby("unidad"):
    g2 = g.sort_values("f_res"); fr = g2["f_res"].values; cum = np.cumsum(g2["desierta"].values)
    k = np.searchsorted(fr, g["f_pub"].values, side="left")
    hist_n[g["i"].values] = k; hist_d[g["i"].values] = np.where(k > 0, cum[np.maximum(k-1, 0)], 0)
base = base.with_columns(pl.Series("hist_n", hist_n), pl.Series("hist_d", hist_d)).with_columns(
    ((pl.col("hist_d") + A*P0) / (pl.col("hist_n") + A)).alias("hist_tasa_unidad"),
    (pl.col("hist_n") + 1).log().alias("log_hist_n"))
print(f"Tasa base de entrenamiento: {P0:.4f}")

# --- Tramos, agrupación de niveles raros, imputación
TR = [(0,5,"<5"),(5,20,"5-20"),(20,50,"20-50"),(50,100,"50-100"),(100,500,"100-500"),(500,1e12,">500")]
e = pl.when(pl.col("MonedaLicitacion") != "CLP").then(pl.lit("Otra moneda")).when(pl.col("monto").fill_null(0) <= 0).then(pl.lit("Sin monto"))
for lo, hi, lab in TR: e = e.when((pl.col("monto")/1e6 > lo) & (pl.col("monto")/1e6 <= hi)).then(pl.lit(lab))
d = base.with_columns(e.alias("tramo_monto"), pl.col("tipo_cod").alias("tipo"))
n_excl = d.filter(pl.col("tramo_monto") == "Sin monto")
print(f"Excluidas por monto 0/vacío tras la corrección: {n_excl.height} ({n_excl['desierta'].sum()} desiertas)")
d = d.filter(pl.col("tramo_monto") != "Sin monto")
def agrupa(df, col, minimo=150, otro="Otro"):
    vc = df.filter(pl.col("anio") <= 2023)[col].value_counts()
    keep = vc.filter(pl.col("count") >= minimo)[col].to_list()
    return df.with_columns(pl.when(pl.col(col).is_in(keep)).then(pl.col(col)).otherwise(pl.lit(otro)).alias(col))
d = d.with_columns(pl.when(pl.col("grupo_institucion").is_in(["MOP","SERVIU","MINVU Subsecretaría"])).then(pl.col("grupo_institucion")).otherwise(pl.lit("Otra")).alias("institucion"),
                   pl.col("rubro").str.slice(0, 35))
for c in ["tipo", "rubro"]: d = agrupa(d, c)
med_dur = d.filter(pl.col("anio") <= 2023)["duracion_contrato_dias"].median()
d = d.with_columns(pl.col("duracion_contrato_dias").is_null().cast(pl.Int8).alias("duracion_faltante"),
                   pl.col("duracion_contrato_dias").fill_null(med_dur).clip(upper_bound=3650).alias("duracion_contrato_dias"),
                   (pl.col("n_items") + 1).log().alias("log_n_items"),
                   pl.col("dias_publicacion").clip(upper_bound=120), pl.col("dias_preguntas").clip(lower_bound=0, upper_bound=90))
BIN = ["obra_publica","subcontratacion","dos_etapas","toma_razon","ofertas_tecnicas_publicas","extension_plazo","base_presupuesto_disponible"]
d = d.with_columns([pl.col(b).fill_null(0).cast(pl.Float64) for b in BIN])
NUM = ["log10_monto_clp","dias_publicacion","dias_preguntas","duracion_contrato_dias","duracion_faltante","log_n_items","anio","hist_tasa_unidad","log_hist_n"]
CAT = {"tramo_monto": "20-50", "institucion": "MOP", "rubro": "Otros", "tipo": "LE"}   # categoría de referencia
# Mediana solo del entrenamiento (2020-2023): usar todo el dataset filtra información de prueba.
med_monto = d.filter(pl.col("anio") <= 2023)["log10_monto_clp"].median()
d = d.with_columns(pl.col("log10_monto_clp").fill_null(med_monto))
d = d.sort("NroLicitacion")   # orden fijo: polars group_by no garantiza orden y eso cambiaba los folds y remuestreos
train, test = d.filter(pl.col("anio") <= 2023), d.filter(pl.col("anio") >= 2024)
pl.DataFrame({"conjunto": ["entrenamiento 2020–2023", "prueba 2024–2025"], "licitaciones": [train.height, test.height],
              "desiertas": [train["desierta"].sum(), test["desierta"].sum()],
              "tasa": [round(train["desierta"].mean(), 4), round(test["desierta"].mean(), 4)]})""")
code("""def diseno(df, num=NUM, cat=CAT, binv=BIN, scaler=None):
    X = df.select(num + binv).to_pandas().astype(float)
    for c, ref in cat.items():
        dm = df.select(pl.col(c)).to_dummies().to_pandas()
        dm = dm[[x for x in dm.columns if x != f"{c}_{ref}"]]
        X = pd.concat([X, dm.astype(float)], axis=1)
    if scaler is None: scaler = StandardScaler().fit(X[num])
    X[num] = scaler.transform(X[num])
    return X, scaler
import pandas as pd
Xtr, sc = diseno(train); Xte, _ = diseno(test, scaler=sc)
Xte = Xte.reindex(columns=Xtr.columns, fill_value=0.0)
ytr, yte = train["desierta"].to_numpy(), test["desierta"].to_numpy()
print("Variables candidatas:", Xtr.shape[1])""")
md("""## 3. Diagnóstico de multicolinealidad (VIF)
Un VIF mayor que 5 indica que la variable está muy explicada por las demás. Un VIF mayor que 10 indica un problema serio.""")
code("""Xv = sm.add_constant(Xtr)
vif = pl.DataFrame({"variable": Xtr.columns, "VIF": [variance_inflation_factor(Xv.values, i+1) for i in range(Xtr.shape[1])]}).sort("VIF", descending=True)
vif.with_columns(pl.col("VIF").round(1)).head(15)""")
md("""## 4. Lasso (regresión logística con penalización L1)
- **Qué hace:** a mayor penalización λ, el lasso lleva a cero los coeficientes de las variables que no aportan.
- **Cómo se elige λ:** con validación cruzada de 5 particiones sobre el entrenamiento, minimizando la log-loss.
- **Regla de 1 error estándar:** se toma el λ más fuerte (el modelo más simple) cuya log-loss esté dentro de 1 error estándar del mínimo.""")
code("""Cs = np.logspace(-3.2, 0.5, 26)
cv = StratifiedKFold(5, shuffle=True, random_state=42)
res_cv, coefs = [], []
for Cc in Cs:
    m = LogisticRegression(penalty="l1", solver="liblinear", C=Cc, max_iter=5000, random_state=0)
    sc_ll = -cross_val_score(m, Xtr, ytr, cv=cv, scoring="neg_log_loss")
    sc_ap = cross_val_score(m, Xtr, ytr, cv=cv, scoring="average_precision")
    res_cv.append((Cc, sc_ll.mean(), sc_ll.std()/np.sqrt(5), sc_ap.mean()))
    coefs.append(m.fit(Xtr, ytr).coef_[0])
cvr = pl.DataFrame(res_cv, schema=["C", "logloss", "se", "pr_auc_cv"], orient="row")
imin = int(np.argmin(cvr["logloss"])); umbral = cvr["logloss"][imin] + cvr["se"][imin]
i1se = int(np.min(np.where(cvr["logloss"].to_numpy() <= umbral)[0]))
C_min, C_1se = Cs[imin], Cs[i1se]
coefs = np.array(coefs)
fig, ax = plt.subplots(1, 2, figsize=(13, 4.3))
ax[0].errorbar(np.log10(1/Cs), cvr["logloss"], yerr=cvr["se"], color=AZUL, marker="o", ms=3, capsize=2)
for c_, lab, col in [(C_min, "mínimo", ROJO), (C_1se, "1 error estándar", "#e69f00")]: ax[0].axvline(np.log10(1/c_), color=col, ls="--", label=lab)
ax[0].set_xlabel("log10(λ)  (más a la derecha = más penalización)"); ax[0].set_ylabel("log-loss (validación cruzada)"); ax[0].legend(); ax[0].set_title("Elección de λ")
nz = (np.abs(coefs) > 1e-8).sum(1)
for j in range(coefs.shape[1]): ax[1].plot(np.log10(1/Cs), coefs[:, j], lw=1, alpha=.8)
for c_, col in [(C_min, ROJO), (C_1se, "#e69f00")]: ax[1].axvline(np.log10(1/c_), color=col, ls="--")
ax2 = ax[1].twinx(); ax2.plot(np.log10(1/Cs), nz, color="k", ls=":", lw=1); ax2.set_ylabel("n° de variables ≠ 0")
ax[1].set_xlabel("log10(λ)"); ax[1].set_ylabel("coeficiente"); ax[1].set_title("Trayectoria de coeficientes del lasso")
plt.tight_layout(); plt.show()
sel_min = list(Xtr.columns[np.abs(coefs[imin]) > 1e-8]); sel_1se = list(Xtr.columns[np.abs(coefs[i1se]) > 1e-8])
print(f"λ mínimo: {len(sel_min)} variables · λ 1-SE: {len(sel_1se)} variables de {Xtr.shape[1]}")
pl.DataFrame({"variable": Xtr.columns, "coef_λmin": coefs[imin].round(3), "coef_λ1se": coefs[i1se].round(3)}).filter(
    (pl.col("coef_λmin") != 0) | (pl.col("coef_λ1se") != 0)).sort(pl.col("coef_λ1se").abs(), descending=True)""")
md("""### Estabilidad de la selección (100 remuestreos bootstrap)
Con solo ~130 desiertas en el entrenamiento, el conjunto de variables que elige el lasso puede cambiar de una muestra a otra. Por eso se repite el lasso con λ 1-SE sobre 100 remuestreos del entrenamiento y se cuenta cuántas veces queda elegida cada variable. Se consideran **estables** las variables elegidas en al menos 60% de los remuestreos.""")
code("""rng = np.random.default_rng(1); B = 100; frec = np.zeros(Xtr.shape[1])
pos, neg = np.where(ytr == 1)[0], np.where(ytr == 0)[0]
for b in range(B):
    idx = np.r_[rng.choice(pos, len(pos)), rng.choice(neg, len(neg))]
    m = LogisticRegression(penalty="l1", solver="liblinear", C=C_1se, max_iter=5000, random_state=b).fit(Xtr.iloc[idx], ytr[idx])
    frec += (np.abs(m.coef_[0]) > 1e-8)
st = pl.DataFrame({"variable": Xtr.columns, "frecuencia": frec / B}).sort("frecuencia", descending=True)
sel_estable = st.filter(pl.col("frecuencia") >= .6)["variable"].to_list()
s15 = st.head(15).sort("frecuencia")
fig, ax = plt.subplots(figsize=(8, 5))
ax.barh(s15["variable"], s15["frecuencia"]*100, color=[ROJO if f >= .6 else AZUL for f in s15["frecuencia"]])
ax.axvline(60, color="k", ls="--", lw=.8); ax.set_xlabel("% de remuestreos en que el lasso la elige"); ax.set_title("Estabilidad de la selección (λ 1-SE)")
plt.tight_layout(); plt.show()
print("Variables estables (≥60%):", sel_estable)""")
md("""## 5. Iteración de modelos y comparación por AIC / BIC

Cada modelo se reajusta como una **logística sin penalización (máxima verosimilitud)**, para que AIC y BIC sean comparables:

- **AIC** = 2k − 2·logL: premia el ajuste y penaliza cada parámetro con 2.
- **BIC** = k·ln(n) − 2·logL: penaliza cada parámetro con ln(n) ≈ 9,6, así que favorece modelos más simples.
- En ambos casos, **menor es mejor**. Una diferencia de más de 10 se considera evidencia fuerte.

| Modelo | Variables |
|---|---|
| M0 | solo intercepto (referencia) |
| M1 | tramo de monto + institución + rubro (el modelo anterior) |
| M2 | M1 + historial de la unidad de compra |
| M3 | todas las variables *pre* (modelo completo) |
| M4 | variables elegidas por el lasso con λ mínimo |
| M5 | variables elegidas por el lasso con λ 1-SE |
| M6 | variables **estables** del lasso (elegidas en ≥60% de los remuestreos) |""")
code("""def cols_de(prefijos): return [c for c in Xtr.columns if any(c == p or c.startswith(p + "_") for p in prefijos)]
MODELOS = {"M0 nulo": [],
           "M1 tramo+institución+rubro": cols_de(["tramo_monto","institucion","rubro"]),
           "M2 M1 + historial unidad": cols_de(["tramo_monto","institucion","rubro","hist_tasa_unidad","log_hist_n"]),
           "M3 completo": list(Xtr.columns),
           "M4 lasso λmin": sel_min,
           "M5 lasso λ1-SE": sel_1se,
           "M6 lasso estable": sel_estable}
def pr_ic(y, p, B=1000, seed=0):
    rng = np.random.default_rng(seed); pos, neg = np.where(y==1)[0], np.where(y==0)[0]
    v = [average_precision_score(y[np.r_[rng.choice(pos,len(pos)), rng.choice(neg,len(neg))]], p[np.r_[rng.choice(pos,len(pos)), rng.choice(neg,len(neg))]]) for _ in range(B)]
    return np.percentile(v, [2.5, 97.5])
filas, ajustes, preds = [], {}, {}
for nom, cols in MODELOS.items():
    Xa = sm.add_constant(Xtr[cols], has_constant="add"); Xb = sm.add_constant(Xte[cols], has_constant="add")
    r = sm.Logit(ytr, Xa).fit(disp=0, method="bfgs", maxiter=2000)
    p = r.predict(Xb); ajustes[nom] = r; preds[nom] = p
    lo, hi = pr_ic(yte, p) if nom != "M0 nulo" else (np.nan, np.nan)
    filas.append([nom, len(cols)+1, r.llf, r.aic, r.bic, r.prsquared, average_precision_score(yte, p), lo, hi,
                  roc_auc_score(yte, p) if nom != "M0 nulo" else 0.5, brier_score_loss(yte, p)])
tab = pl.DataFrame(filas, schema=["modelo","k","logL","AIC","BIC","pseudoR2_McFadden","PR_AUC_test","IC_inf","IC_sup","ROC_AUC_test","Brier_test"], orient="row")
tab = tab.with_columns((pl.col("AIC")-pl.col("AIC").min()).alias("ΔAIC"), (pl.col("BIC")-pl.col("BIC").min()).alias("ΔBIC"))
tab.with_columns(pl.col(pl.Float64).round(4))""")
code("""fig, ax = plt.subplots(1, 3, figsize=(16, 4))
nm = tab["modelo"].to_list(); y = np.arange(len(nm))
for a, col, tit in [(ax[0], "ΔAIC", "ΔAIC (0 = mejor)"), (ax[1], "ΔBIC", "ΔBIC (0 = mejor)")]:
    v = tab[col].to_numpy(); a.barh(y, v, color=[ROJO if x == 0 else AZUL for x in v])
    for yy, vv in zip(y, v): a.text(vv, yy, f" {vv:.1f}", va="center", fontsize=8)
    a.set_yticks(y, nm if a is ax[0] else [""]*len(nm)); a.invert_yaxis(); a.set_title(tit)
pr = tab["PR_AUC_test"].to_numpy()
ax[2].errorbar(pr[1:], y[1:], xerr=[pr[1:]-tab["IC_inf"].to_numpy()[1:], tab["IC_sup"].to_numpy()[1:]-pr[1:]], fmt="o", color=AZUL, capsize=3)
ax[2].axvline(yte.mean(), color="k", ls="--", lw=.8, label=f"azar {yte.mean():.4f}")
ax[2].set_yticks(y, [""]*len(nm)); ax[2].invert_yaxis(); ax[2].set_title("PR-AUC en prueba 2024–2025 (IC 95%)"); ax[2].legend(fontsize=8)
plt.tight_layout(); plt.show()""")
code("""# Test de razón de verosimilitud entre modelos anidados
from scipy.stats import chi2
def lr(a, b):
    ra, rb = ajustes[a], ajustes[b]; LR = 2*(rb.llf - ra.llf); gl = rb.df_model - ra.df_model
    return [f"{a} → {b}", round(LR, 2), int(gl), chi2.sf(LR, gl)]
pl.DataFrame([lr("M0 nulo","M1 tramo+institución+rubro"), lr("M1 tramo+institución+rubro","M2 M1 + historial unidad"),
              lr("M2 M1 + historial unidad","M3 completo")], schema=["comparación","LR","gl","p_valor"], orient="row")""")
md("""## 6. Modelo seleccionado

**Cómo leer AIC y BIC aquí:**
- El **BIC** penaliza cada parámetro con ln(n) ≈ 9,5 y puede preferir el modelo nulo si las variables aportan poco. Una diferencia de 2 a 6 puntos es evidencia "positiva" y una de más de 10 es "fuerte" (Kass y Raftery).
- La regla para elegir es la siguiente: entre los modelos **con variables**, se toma el de menor BIC. Si su ΔAIC respecto del mejor es menor que 2, se considera equivalente en ajuste y se prefiere por parsimonia.""")
code("""print("Menor AIC:", tab.sort("AIC")["modelo"][0], "· Menor BIC (todos):", tab.sort("BIC")["modelo"][0])
cand = tab.filter(pl.col("modelo") != "M0 nulo").sort("BIC")
elegido = cand["modelo"][0]
print(f"Elegido: {elegido} (ΔAIC = {cand['ΔAIC'][0]:.2f}; ΔBIC vs. nulo = {cand['BIC'][0] - tab.filter(pl.col('modelo')=='M0 nulo')['BIC'][0]:+.1f})")
r = ajustes[elegido]
coef = pl.DataFrame({"variable": r.params.index, "coef": r.params.values, "odds_ratio": np.exp(r.params.values),
                     "p_valor": r.pvalues.values, "IC_inf_OR": np.exp(r.conf_int()[0].values), "IC_sup_OR": np.exp(r.conf_int()[1].values)})
coef = coef.filter(pl.col("variable") != "const").sort("coef")
fig, ax = plt.subplots(figsize=(8, max(3, .35*coef.height)))
ax.errorbar(coef["odds_ratio"], range(coef.height), xerr=[coef["odds_ratio"]-coef["IC_inf_OR"], coef["IC_sup_OR"]-coef["odds_ratio"]],
            fmt="o", color=AZUL, capsize=3)
ax.axvline(1, color="k", lw=.8); ax.set_xscale("log"); ax.set_yticks(range(coef.height), coef["variable"])
ax.set_title(f"{elegido}: odds ratio con IC 95% (numéricas estandarizadas: efecto de +1 desviación estándar)")
plt.tight_layout(); plt.show()
coef.with_columns(pl.col(pl.Float64).round(3))""")
code("""p = preds[elegido]
fig, ax = plt.subplots(1, 2, figsize=(12, 4))
for nom, col in [("M1 tramo+institución+rubro", GRIS), ("M3 completo", "#e69f00"), (elegido, ROJO)]:
    pr_, rc_, _ = precision_recall_curve(yte, preds[nom]); ax[0].step(rc_, pr_, where="post", color=col, label=f"{nom} AP={average_precision_score(yte, preds[nom]):.3f}")
ax[0].axhline(yte.mean(), color="k", ls="--", lw=.8); ax[0].set_xlabel("recall"); ax[0].set_ylabel("precisión"); ax[0].legend(fontsize=7); ax[0].set_title("Precisión–recall (prueba)")
dec = pl.DataFrame({"p": p, "y": yte}).with_columns(((pl.col("p").rank("ordinal")-1)*10 // pl.len() + 1).alias("dec")).group_by("dec").agg(
    pl.col("p").mean().alias("predicha"), pl.col("y").mean().alias("observada"), pl.len()).sort("dec")
ax[1].plot(dec["predicha"]*100, dec["observada"]*100, "o-", color=ROJO); m_ = max(dec["predicha"].max(), dec["observada"].max())*100
ax[1].plot([0, m_], [0, m_], "k--", lw=.8); ax[1].set_xlabel("riesgo predicho (%)"); ax[1].set_ylabel("tasa observada (%)"); ax[1].set_title("Calibración por decil (prueba)")
plt.tight_layout(); plt.show()
k = int(.10*len(p)); idx = np.argsort(-p)[:k]
print(f"Top 10% de riesgo: captura {yte[idx].sum()}/{yte.sum()} desiertas ({yte[idx].sum()/yte.sum():.0%}), precisión {yte[idx].mean():.1%} vs base {yte.mean():.1%}")""")
md("### Tabla completa de statsmodels (Logit) del modelo elegido")
code("""print(ajustes[elegido].summary())""")
md("""### Poda de variables no significativas del modelo elegido
El lasso elige variables por su aporte predictivo con penalización, no por su p-valor. Aquí se prueba quitar las variables no significativas (p > 0,05) y se compara con AIC, BIC, test de razón de verosimilitud y PR-AUC en prueba.""")
code("""from scipy.stats import chi2
base_m6 = list(MODELOS[elegido]); r0 = ajustes[elegido]
def ajusta(cols):
    r = sm.Logit(ytr, sm.add_constant(Xtr[cols], has_constant="add")).fit(disp=0, method="bfgs", maxiter=2000)
    p = r.predict(sm.add_constant(Xte[cols], has_constant="add")); return r, p
nosig = [c for c in base_m6 if r0.pvalues[c] > 0.05]
print("No significativas en M6 (p > 0,05):", nosig)
quitar = {"M6 completo": []} | {f"sin {c}": [c] for c in nosig} | {"M7 = M6 sin todas las no significativas": nosig}
f = []
for nom, q in quitar.items():
    cols = [c for c in base_m6 if c not in q]; r, p = ajusta(cols)
    lr = 2*(r0.llf - r.llf); gl = len(q)
    f.append([nom, len(cols)+1, r.aic, r.bic, lr if gl else np.nan, chi2.sf(lr, gl) if gl else np.nan, average_precision_score(yte, p), roc_auc_score(yte, p)])
    ajustes["poda: "+nom] = r
poda = pl.DataFrame(f, schema=["modelo","k","AIC","BIC","LR_vs_M6","p_LR","PR_AUC_test","ROC_AUC_test"], orient="row")
poda.with_columns(pl.col(pl.Float64).round(4))""")
code("""m7 = ajustes["poda: M7 = M6 sin todas las no significativas"]
print(f"M7: AIC {m7.aic:.1f} · BIC {m7.bic:.1f} · ΔBIC vs. nulo = {m7.bic - ajustes['M0 nulo'].bic:+.1f}")
print(m7.summary())
p7 = m7.predict(sm.add_constant(Xte[[c for c in base_m6 if c not in nosig]], has_constant="add"))
lo7, hi7 = pr_ic(yte, p7); top = p7 >= np.quantile(p7, 0.9)
print(f"M7 en prueba: PR-AUC {average_precision_score(yte, p7):.4f} (IC {lo7:.4f}–{hi7:.4f}) · top 10% captura {yte[top].sum()}/{yte.sum()} desiertas, precisión {yte[top].mean():.1%}")""")
md("""### Exportación del modelo final (M7) para usarlo fuera del notebook""")
code("""import json
cols7 = [c for c in MODELOS[elegido] if c not in nosig]
num_usadas = [c for c in cols7 if c in NUM]
idx = [NUM.index(c) for c in num_usadas]
modelo = {"nombre": "M7 riesgo de licitación desierta", "entrenamiento": "2020-2023", "prueba": "2024-2025",
          "coeficientes": {k: float(v) for k, v in m7.params.items()},
          "estandarizacion": {c: {"media": float(sc.mean_[i]), "desv": float(sc.scale_[i])} for c, i in zip(num_usadas, idx)},
          "historial": {"A": A, "P0": float(P0)}, "tramos_millones": TR,
          # predecir.py la usa para montos en otra moneda o sin monto
          "imputacion_log10_monto_otra_moneda": float(med_monto),
          "instituciones": ["MOP", "SERVIU", "MINVU Subsecretaría", "Otra"]}
os.makedirs("modelo", exist_ok=True)
json.dump(modelo, open("modelo/modelo_m7.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
# historial por unidad con TODAS las licitaciones resueltas (para predecir licitaciones nuevas)
hu = base.group_by("unidad").agg(pl.len().alias("n_resueltas"), pl.col("desierta").sum().alias("desiertas"),
                                  pl.col("f_res").max().alias("ultima_resolucion")).sort("unidad")
hu.write_csv("modelo/historial_unidades.csv")
ver = pd.DataFrame({c: test[c].to_numpy() for c in num_usadas})
for c in cols7:
    if c not in NUM: ver[c] = Xte[c].to_numpy()
ver["p_statsmodels"] = m7.predict(sm.add_constant(Xte[cols7], has_constant="add")).to_numpy()
ver.iloc[::400].to_csv("modelo/verificacion_m7.csv", index=False)
print(json.dumps(modelo["coeficientes"], indent=1)); print(hu.height, "unidades en el historial")""")
md("""## 7. Conclusiones

**Datos:**
- Entrenamiento: 13.984 licitaciones de 2020–2023, con 133 desiertas.
- Prueba: 5.684 licitaciones de 2024–2025, con 56 desiertas.
- Se excluyeron 62 licitaciones que siguen sin monto tras la corrección (35 de ellas desiertas), porque el 0 es un error de exportación.

**Resultados:**
1. **Lasso:**
   - Con λ mínimo deja 18 de 41 variables; con λ 1-SE deja 11.
   - En 100 remuestreos, 10 variables quedan elegidas en al menos 60% de las veces:
     - historial de la unidad de compra (tasa de desiertas y volumen previo)
     - monto (log y tramo < $5 millones)
     - moneda distinta de pesos
     - SERVIU
     - días de publicación
     - duración del contrato y su indicador de faltante
     - número de ítems
   - Ni el rubro ni el tipo de licitación sobreviven.
2. **AIC:** los tres modelos de lasso (M4, M5 y M6) empatan, con ΔAIC < 1. Todos son mejores que el modelo anterior M1 (ΔAIC ≈ 38) y que el modelo completo M3 (ΔAIC ≈ 31), que sobreajusta.
3. **BIC:** entre M0 y M6, prefiere el **modelo nulo** por 3,4 puntos. La causa son 4 variables de M6 que no son significativas (duración del contrato, su indicador de faltante, días de publicación y número de ítems) y que el BIC castiga con ln(n) ≈ 9,5 cada una.
4. **Poda (M7):** quitar esas 4 variables no empeora el ajuste (razón de verosimilitud p = 0,34), baja el AIC a 1429,5 y el BIC a 1482,3. Así **M7 supera al nulo por 30 puntos de BIC** (evidencia muy fuerte) y tiene el menor AIC y BIC de todos.
   - **Modelo final: M7**, con 6 variables, todas significativas: historial de la unidad (tasa y volumen), monto, tramo < $5 millones, moneda distinta de pesos y SERVIU.
   - En prueba rinde igual que M6: PR-AUC 0,019 (IC 0,014–0,031), unas 2 veces el azar; el 10% de mayor riesgo captura 15 de 56 desiertas (27%), con precisión de 2,6%.
5. **Variable nueva útil:** el **historial de la unidad de compra**. Es la única que mejora claramente el ajuste (test de razón de verosimilitud M1 → M2: p < 0,001), y el lasso la elige siempre.
6. **Desempeño práctico:**
   - La discriminación es débil (ROC-AUC ≈ 0,64).
   - Revisar el 10% de licitaciones de mayor riesgo captura 25% de las desiertas, con una precisión de 2,5% (contra 1,0% de base).
   - Sirve como **semáforo de riesgo**, no como predicción.

**Por qué no se puede mejorar mucho más con estos datos:** según las actas, las causas principales (ofertas inadmisibles, adjudicatario que falla) ocurren **después** de la publicación. El siguiente salto requiere información de las bases (requisitos, garantías, plazos) y del propio oferente.""")
nb=nbf.v4.new_notebook(); nb.cells=C; nb.metadata["kernelspec"]={"name":"python3","display_name":"Python 3","language":"python"}
nbf.write(nb,"Modelo_v2_lasso_AIC_BIC.ipynb")
