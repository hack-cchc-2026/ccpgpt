"""Por que el presupuesto del MOP queda corto: descomposicion del desfase.

Uso: python3 -I causas_desfase.py CARPETA_SALIDA
Entradas: v2/licitaciones_obras_mop.csv, v2/ofertas_obras_mop.csv, v2/proyectos_llamados.csv
Salidas en v2/: causas_univariado.csv, causas_modelo.csv, causas_varianza.csv, causas_unidades.csv,
                causas_relicitacion.csv, causas_log.txt

Medida del desfase (por licitacion de obra MOP publicada 2019-2024, adjudicada o desierta, con 2+ ofertas):
  brecha = mediana de las ofertas / MontoEstimado   (precio que pide el mercado frente al presupuesto)
  Se usa en log; los efectos se informan como % de cambio en la brecha.
  Sensibilidad: oferta mas baja en vez de mediana; excluir licitaciones con alguna oferta en 0,835-0,845 del
  presupuesto (posible mezcla con y sin IVA).
Hipotesis de causa (variables):
  H1 precios viejos: semestre de publicacion; y, en relicitaciones con el mismo presupuesto, meses transcurridos.
  H2 presupuesto "disponible" y no de ingenieria: MontoEstimado redondeado a 1-2 cifras significativas.
  H3 tipo de obra (palabras del nombre) y H4 direccion del MOP.
  H5 region (logistica, zonas extremas).
  H6 competencia: numero de ofertas.
  H7 tamaño (log del presupuesto).
  H8 tipo de licitacion (O1 vs otras).
"""
import sys, os, csv, re, math, collections, unicodedata, statistics as st
from datetime import date

OUT = sys.argv[1]; V2 = os.path.join(OUT, "v2")
SOLO_O1 = len(sys.argv) > 2 and sys.argv[2] == "O1"
SUF = "_O1" if SOLO_O1 else ""
log = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append(s)

def f(s):
    try: return float(s)
    except (TypeError, ValueError): return 0.0

def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c)))

def cifras(v):
    return len(("%.15g" % v).replace(".", "").lstrip("0").rstrip("0"))

def fecha(s):
    try:
        y, m, d = s[:10].split("-"); return date(int(y), int(m), int(d))
    except Exception:
        return None

lic = {r["CodigoExterno"]: r for r in csv.DictReader(open(os.path.join(V2, "licitaciones_obras_mop.csv"), encoding="utf-8"))}
of = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(V2, "ofertas_obras_mop.csv"), encoding="utf-8")):
    v = f(r["valor_ofertado"])
    if v > 1000: of[r["CodigoExterno"]].append(v)

TIPOS = [  # (tipo, patron) en orden de prioridad
    ("emergencia", r"emergencia"),
    ("puente", r"\bpuente|pasarela"),
    ("agua potable / saneamiento", r"\bapr\b|agua potable|servicio sanitario|alcantarill|saneamiento|sistema de agua"),
    ("portuaria / borde costero", r"caleta|muelle|rampa|borde costero|portuari|espigon|embarcadero|malecon|varadero"),
    ("aeroportuaria", r"aerodromo|aeropuerto|aerodr|pista|helipuerto"),
    ("hidraulica (cauces, riego, aguas lluvia)", r"defensa|cauce|\brio\b|embalse|canal|colector|aguas lluvia|riego|aluvion|estero|drenaje|quebrada"),
    ("edificacion", r"escuela|liceo|edificio|hospital|cesfam|cuartel|reten|museo|restaur|teatro|biblioteca|jardin infantil|internado|gimnasio|centro|recinto|monumento|iglesia|casa"),
    ("pavimentacion / camino basico", r"paviment|asfalt|carpeta|\btsd\b|tratamiento superficial|camino basico|\bcbi?\b|cb por|doble tratamiento|ruta|camino|mejoramiento"),
    ("conservacion vial", r"conserv|\bcons\b|rutinaria|periodica|global|mantenci|mantenimiento|seguridad vial|demarcac|bacheo"),
]
def tipo_obra(nombre):
    n = norm(nombre)
    for t, pat in TIPOS:
        if re.search(pat, n): return t
    return "otro"

def direccion(u):
    n = norm(u)
    for k, d in [("vialidad", "Vialidad"), ("hidraul", "Obras Hidráulicas"), ("portuar", "Obras Portuarias"),
                 ("aeropuert", "Aeropuertos"), ("arquitect", "Arquitectura"), ("general de aguas", "DGA")]:
        if k in n: return d
    return "Otra"

base = []
for c, r in lic.items():
    y = r["FechaPublicacion"][:4]
    if not ("2019" <= y <= "2024"): continue
    if not (r["Estado"] == "Adjudicada" or r["Estado"].startswith("Desierta")): continue
    me = f(r["MontoEstimado"]); os_ = sorted(of[c])
    if me <= 0 or len(os_) < 2: continue
    med = st.median(os_) / me; lo = os_[0] / me
    if not (0.2 <= med <= 5): continue
    m = int(r["FechaPublicacion"][5:7])
    base.append({"cod": c, "y": math.log(med), "y_lo": math.log(max(lo, 0.05)), "med": med, "lo": lo,
                 "iva": any(0.835 <= v / me <= 0.845 for v in os_),
                 "sem": f"{y}-S{1 if m <= 6 else 2}", "anio": y,
                 "redondeado": "redondeado (1-2 cifras)" if cifras(me) <= 2 else "detallado (3+ cifras)",
                 "tipo": tipo_obra(r["Nombre"]), "dir": direccion(r["NombreUnidad"]),
                 "region": r["RegionUnidad"].strip() or "sin región",
                 "unidad": re.sub(r"\s+", " ", r["NombreUnidad"].upper()).strip(),
                 "n_of": len(os_), "ofertas": "2" if len(os_) == 2 else ("3" if len(os_) == 3 else ("4-5" if len(os_) <= 5 else "6+")),
                 "tam": "< 100 M" if me < 1e8 else ("100 M - 1.000 M" if me < 1e9 else "> 1.000 M"),
                 "log_me": math.log10(me), "tipo_lic": "O1" if r["Tipo"] == "O1" else "otra (LE, LP, ...)",
                 "estado": r["Estado"]})
p("IVA posible (alguna oferta en 0,835-0,845) por tipo de licitación:", {k: f"{sum(r['iva'] for r in base if r['tipo_lic']==k)}/{sum(1 for r in base if r['tipo_lic']==k)}" for k in ("O1", "otra (LE, LP, ...)")})
p("Mediana de la brecha por tipo de licitación y tamaño:", {(k, t): round(st.median([r["med"] for r in base if r["tipo_lic"]==k and r["tam"]==t] or [0]), 3) for k in ("O1", "otra (LE, LP, ...)") for t in ("< 100 M", "100 M - 1.000 M", "> 1.000 M")})
if SOLO_O1:
    base = [r for r in base if r["tipo_lic"] == "O1"]
p("Licitaciones de obra MOP 2019-2024, adjudicadas o desiertas, con 2+ ofertas y presupuesto" + (" (solo O1)" if SOLO_O1 else "") + ":", len(base))
q = sorted(r["med"] for r in base)
p("Dispersión de la brecha: p10 %.2f | p25 %.2f | p50 %.2f | p75 %.2f | p90 %.2f" % tuple(q[int(k * (len(q) - 1))] for k in (.1, .25, .5, .75, .9)))
p("Brecha (mediana de ofertas / presupuesto): mediana", round(st.median(r["med"] for r in base), 3),
  "| sobre 1:", f"{sum(r['med'] > 1 for r in base) / len(base) * 100:.0f}%",
  "| sobre 1,2:", f"{sum(r['med'] > 1.2 for r in base) / len(base) * 100:.0f}%")
p("Con alguna oferta en 0,835-0,845 del presupuesto (posible IVA):", sum(r["iva"] for r in base))

# ---------- univariado
GR0 = [("sem", "H1 Semestre de publicación"), ("redondeado", "H2 Presupuesto redondeado"), ("tipo", "H3 Tipo de obra"),
      ("dir", "H4 Dirección MOP"), ("region", "H5 Región"), ("ofertas", "H6 Número de ofertas"), ("tam", "H7 Tamaño"),
      ("tipo_lic", "H8 Tipo de licitación")]
GR = [x for x in GR0 if not (SOLO_O1 and x[0] == "tipo_lic")]
uni = []
p("\nUNIVARIADO: mediana de la brecha y % de licitaciones con la mediana de ofertas sobre el presupuesto")
for g, nom in GR:
    p(" ", nom)
    d = collections.defaultdict(list)
    for r in base: d[r[g]].append(r)
    for k in sorted(d, key=lambda k: (k if g == "sem" else -len(d[k]))):
        xs = d[k]
        row = [nom, k, len(xs), round(st.median(x["med"] for x in xs), 3),
               round(sum(x["med"] > 1 for x in xs) / len(xs) * 100, 1), round(sum(x["med"] > 1.2 for x in xs) / len(xs) * 100, 1),
               round(sum(x["estado"].startswith("Desierta") for x in xs) / len(xs) * 100, 1)]
        uni.append(row); p(f"    {k}: n={row[2]} | mediana {row[3]} | sobre 1 {row[4]}% | sobre 1,2 {row[5]}% | desierta {row[6]}%")

# ---------- OLS con dummies (Python estandar, X'X disperso)
def inv(A):
    n = len(A); M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda i: abs(M[i][c]))
        M[c], M[piv] = M[piv], M[c]; pv = M[c][c]
        if abs(pv) < 1e-12: raise ValueError("singular")
        M[c] = [v / pv for v in M[c]]
        for i in range(n):
            if i != c and M[i][c]:
                fc = M[i][c]; M[i] = [a - fc * b for a, b in zip(M[i], M[c])]
    return [row[n:] for row in M]

REF = {"sem": "2019-S1", "redondeado": "detallado (3+ cifras)", "tipo": "conservacion vial", "dir": "Vialidad",
       "region": "Región Metropolitana de Santiago", "ofertas": "2", "tam": "100 M - 1.000 M", "tipo_lic": "O1"}

def ols(filas, grupos, yk="y"):
    cols = ["const"]
    for g in grupos:
        cols += [f"{g}={k}" for k in sorted({r[g] for r in filas}) if k != REF[g]]
    ix = {c: i for i, c in enumerate(cols)}; k = len(cols)
    XtX = [[0.0] * k for _ in range(k)]; Xty = [0.0] * k; ys = []
    for r in filas:
        nz = [0] + [ix[f"{g}={r[g]}"] for g in grupos if r[g] != REF[g]]
        y = r[yk]; ys.append(y)
        for a in nz:
            Xty[a] += y
            for b in nz: XtX[a][b] += 1
    for a in range(k): XtX[a][a] += 1e-9
    Ii = inv(XtX); b = [sum(Ii[i][j] * Xty[j] for j in range(k)) for i in range(k)]
    sse = 0.0
    for r in filas:
        pred = b[0] + sum(b[ix[f"{g}={r[g]}"]] for g in grupos if r[g] != REF[g]); sse += (r[yk] - pred) ** 2
    my = sum(ys) / len(ys); sst = sum((y - my) ** 2 for y in ys); n = len(ys)
    s2 = sse / (n - k); se = [math.sqrt(max(Ii[i][i] * s2, 0)) for i in range(k)]
    return cols, b, se, 1 - sse / sst

G = [g for g, _ in GR]
p("\nMODELO CONJUNTO: log(brecha) con todas las causas a la vez. Efecto = % de cambio en la brecha frente a la referencia")
p("Referencias:", REF)
cols, b, se, r2 = ols(base, G)
p(f"  n={len(base)} | R2={r2:.3f}")
res_sd = math.sqrt(sum((r["y"] - st.mean(x["y"] for x in base)) ** 2 for r in base) / len(base) * (1 - r2))
p(f"  Error típico que queda sin explicar: ±{(math.exp(res_sd) - 1) * 100:.0f}% en la brecha de cada licitación")
mod = []
for c, bi, si in zip(cols, b, se):
    if c == "const": continue
    ef = (math.exp(bi) - 1) * 100; lo, hi = (math.exp(bi - 1.96 * si) - 1) * 100, (math.exp(bi + 1.96 * si) - 1) * 100
    mod.append([c, round(ef, 1), round(lo, 1), round(hi, 1)])
    p(f"  {c}: {ef:+.1f}% ({lo:+.1f} a {hi:+.1f})")

p("\nCUANTO EXPLICA CADA CAUSA (R2): sola, y lo que se pierde al sacarla del modelo conjunto")
var = []
for g, nom in GR:
    _, _, _, r2s = ols(base, [g]); _, _, _, r2m = ols(base, [x for x in G if x != g])
    var.append([nom, round(r2s, 4), round(r2 - r2m, 4)]); p(f"  {nom}: sola {r2s:.3f} | aporte único {r2 - r2m:.3f}")
var.append(["Modelo completo", round(r2, 4), ""])

p("\nSENSIBILIDAD del modelo conjunto (efectos seleccionados)")
for nombre, filas, yk in [("oferta más baja en vez de mediana", base, "y_lo"),
                          ("sin licitaciones con posible mezcla de IVA", [r for r in base if not r["iva"]], "y"),
                          ("solo presupuestos detallados", [r for r in base if r["redondeado"].startswith("detallado")], "y")]:
    gg = G if nombre != "solo presupuestos detallados" else [x for x in G if x != "redondeado"]
    cc, bb, ss, rr = ols(filas, gg, yk)
    sel = {c: (math.exp(x) - 1) * 100 for c, x in zip(cc, bb) if c in ("redondeado=redondeado (1-2 cifras)", "sem=2021-S2", "sem=2022-S2", "sem=2023-S1", "sem=2023-S2", "ofertas=6+", "tipo=puente", "tipo=edificacion", "tipo=pavimentacion / camino basico")}
    p(f"  {nombre}: n={len(filas)} R2={rr:.3f} |", " | ".join(f"{k} {v:+.0f}%" for k, v in sel.items()))

# ---------- H4b: sesgo persistente por unidad compradora (residuos, mitades del periodo)
cols, b, se, _ = ols(base, [x for x in G if x not in ("region", "dir")])
ix = {c: i for i, c in enumerate(cols)}
for r in base:
    r["res"] = r["y"] - (b[0] + sum(b[ix[f"{g}={r[g]}"]] for g in G if g not in ("region", "dir") and r[g] != REF[g]))
U = collections.defaultdict(lambda: {"a": [], "b": []})
for r in base:
    U[r["unidad"]]["a" if r["anio"] <= "2021" else "b"].append(r["res"])
pares = [(st.mean(v["a"]), st.mean(v["b"]), k, len(v["a"]), len(v["b"])) for k, v in U.items() if len(v["a"]) >= 15 and len(v["b"]) >= 15]
xa = [x[0] for x in pares]; xb = [x[1] for x in pares]
ma, mb = st.mean(xa), st.mean(xb)
corr = sum((a - ma) * (c - mb) for a, c in zip(xa, xb)) / math.sqrt(sum((a - ma) ** 2 for a in xa) * sum((c - mb) ** 2 for c in xb))
p(f"\nH4b SESGO PERSISTENTE POR UNIDAD: {len(pares)} unidades con 15+ licitaciones en 2019-2021 y en 2022-2024.")
p(f"  Correlación del sesgo de la unidad entre los dos periodos (residuo, ya descontado semestre, tipo, tamaño, ofertas): {corr:.2f}")
uni_rows = sorted(([k, n1, n2, round((math.exp(a) - 1) * 100, 1), round((math.exp(c) - 1) * 100, 1)] for a, c, k, n1, n2 in pares), key=lambda x: -(x[3] + x[4]))
for row in uni_rows[:6] + uni_rows[-4:]:
    p(f"  {row[0][:60]}: 2019-21 {row[3]:+.0f}% | 2022-24 {row[4]:+.0f}%")

# ---------- H1b: relicitaciones con el mismo presupuesto
rel = []
for pr in csv.DictReader(open(os.path.join(V2, "proyectos_llamados.csv"), encoding="utf-8")):
    cs = pr["codigos"].split("|")
    if len(cs) < 2: continue
    a, z = lic.get(cs[0]), lic.get(cs[1])
    if not a or not z: continue
    m1, m2 = f(a["MontoEstimado"]), f(z["MontoEstimado"])
    o1, o2 = of[cs[0]], of[cs[1]]
    d1, d2 = fecha(a["FechaPublicacion"]), fecha(z["FechaPublicacion"])
    if m1 <= 0 or m2 <= 0 or not d1 or not d2: continue
    rel.append({"meses": (d2 - d1).days / 30.4, "cambio_pres": m2 / m1 - 1, "mismo": abs(m2 / m1 - 1) < 0.001,
                "o1": st.median(o1) / m1 if o1 else None, "o2": st.median(o2) / m2 if o2 else None,
                "ofmed_cambio": (st.median(o2) / st.median(o1) - 1) if o1 and o2 else None,
                "c1": cs[0], "c2": cs[1], "anio": a["FechaPublicacion"][:4]})
p(f"\nH1b RELICITACIONES (llamado 1 -> llamado 2 del mismo proyecto): {len(rel)}")
p(f"  Presupuesto idéntico en el 2do llamado: {sum(r['mismo'] for r in rel)} ({sum(r['mismo'] for r in rel) / len(rel) * 100:.0f}%)")
sube = [r["cambio_pres"] for r in rel if not r["mismo"]]
p(f"  Cuando cambia: mediana {st.median(sube) * 100:+.1f}% | sube en {sum(x > 0 for x in sube)} de {len(sube)}")
both = [r for r in rel if r["ofmed_cambio"] is not None]
for tramo, lo_, hi_ in [("menos de 6 meses", 0, 6), ("6 a 12 meses", 6, 12), ("más de 12 meses", 12, 999)]:
    xs = [r for r in both if lo_ <= r["meses"] < hi_]
    if xs:
        p(f"  {tramo}: n={len(xs)} | cambio mediano de la mediana de ofertas {st.median(r['ofmed_cambio'] for r in xs) * 100:+.1f}% | "
          f"cambio mediano del presupuesto {st.median(r['cambio_pres'] for r in xs) * 100:+.1f}%")
pre = [r for r in both if r["anio"] <= "2020"]; post = [r for r in both if "2021" <= r["anio"] <= "2022"]
for nom, xs in [("1er llamado 2019-2020", pre), ("1er llamado 2021-2022", post)]:
    if xs:
        p(f"  {nom}: n={len(xs)} | ofertas {st.median(r['ofmed_cambio'] for r in xs) * 100:+.1f}% | presupuesto {st.median(r['cambio_pres'] for r in xs) * 100:+.1f}% | meses {st.median(r['meses'] for r in xs):.1f}")

def w(nombre, cab, filas):
    with open(os.path.join(V2, nombre.replace(".csv", SUF + ".csv")), "w", encoding="utf-8", newline="") as fo:
        wr = csv.writer(fo); wr.writerow(cab); wr.writerows(filas)
w("causas_univariado.csv", ["hipotesis", "categoria", "n", "mediana_brecha", "pct_sobre_1", "pct_sobre_1_2", "pct_desierta"], uni)
w("causas_modelo.csv", ["variable", "efecto_pct", "ic95_inf", "ic95_sup"], mod)
w("causas_varianza.csv", ["causa", "r2_sola", "aporte_unico_r2"], var)
w("causas_unidades.csv", ["unidad", "n_2019_21", "n_2022_24", "sesgo_2019_21_pct", "sesgo_2022_24_pct"], uni_rows)
w("causas_relicitacion.csv", ["llamado1", "llamado2", "anio", "meses", "cambio_presupuesto", "cambio_mediana_ofertas", "brecha1", "brecha2"],
  [[r["c1"], r["c2"], r["anio"], round(r["meses"], 1), round(r["cambio_pres"], 4),
    round(r["ofmed_cambio"], 4) if r["ofmed_cambio"] is not None else "", round(r["o1"], 3) if r["o1"] else "", round(r["o2"], 3) if r["o2"] else ""] for r in rel])
open(os.path.join(V2, f"causas_log{SUF}.txt"), "w", encoding="utf-8").write("\n".join(log) + "\n")
