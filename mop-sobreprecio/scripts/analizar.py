"""Pasos 2 a 6: universo, sobreprecio, cruce de licitaciones de termino, odds ratio y RUT.

Uso: python3 -I analizar.py CARPETA_SALIDA
Lee CARPETA_SALIDA/licitaciones_obras_mop.csv (de extraer_mop.py) y escribe los CSV de resultado ahi mismo.
Fuente de todo: descargas mensuales de licitaciones de ChileCompra (lic-da), 2019-1 a 2024-12.
"""
import sys, os, csv, re, math, unicodedata, difflib, collections

OUT = sys.argv[1]
UMBRAL_ALTO = 0.80   # similitud desde la cual el par se usa para marcar "con termino"
UMBRAL_LISTA = 0.60  # pares desde esta similitud se guardan para revision manual

rows = list(csv.DictReader(open(os.path.join(OUT, "licitaciones_obras_mop.csv"), encoding="utf-8")))
for r in rows:
    r["MontoEstimado"] = float(r["MontoEstimado"]) if r["MontoEstimado"] not in ("", "None") else None
    r["monto_adjudicado"] = float(r["monto_adjudicado"])
    r["anio"] = r["FechaPublicacion"][:4]


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s


PAL = re.compile(r"\b(termino|terminacion|saldo(s)? de (las )?obra(s)?|continuacion|reanudacion)\b")


def limpio(s):
    s = PAL.sub(" ", norm(s))
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(de|del|la|las|el|los|y|en|a|para|por|con)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def escribir(nombre, campos, filas):
    with open(os.path.join(OUT, nombre), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(campos); w.writerows(filas)


rep = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); rep.append(s)

# ---- Paso 2: universo
adj = [r for r in rows if r["Estado"] == "Adjudicada"]
p("Licitaciones de obra MOP en los archivos 2019-2024 (cualquier estado):", len(rows))
p("Estados:", dict(collections.Counter(r["Estado"] for r in rows)))
p("Tipos (todas):", dict(collections.Counter(r["Tipo"] for r in rows).most_common()))
anios = sorted(set(r["anio"] for r in adj))
t2 = []
for a in anios:
    g = [r for r in adj if r["anio"] == a]
    sin = sum(1 for r in g if not r["MontoEstimado"] or r["MontoEstimado"] <= 0)
    sinadj = sum(1 for r in g if r["monto_adjudicado"] <= 1)
    t2.append([a, len(g), sin, sinadj])
p("\nPaso 2. Adjudicadas por año de publicación: [año, adjudicadas, sin MontoEstimado (vacío o 0), sin monto adjudicado (<=1)]")
for t in t2: p(t)
escribir("paso2_universo_por_anio.csv", ["anio_publicacion", "adjudicadas", "sin_monto_estimado", "sin_monto_adjudicado"], t2)
# precision del MontoEstimado
def cifras(v):
    if not v or v <= 0: return None
    s = ("%.15g" % v).replace(".", "").lstrip("0").rstrip("0")
    return len(s)
cs = collections.Counter(min(cifras(r["MontoEstimado"]) or 0, 9) for r in adj)
p("Cifras significativas del MontoEstimado en adjudicadas (0 = sin monto; 9 = 9 o más):", dict(sorted(cs.items())))
p("MontoEstimado escrito en notación científica en el archivo:", sum(1 for r in adj if "e+" in r["MontoEstimado_txt"]), "de", len(adj))
p("Estados por tipo O1 (todas las de obra MOP):", dict(collections.Counter(r["Estado"] for r in rows if r["Tipo"] == "O1")))

# ---- Paso 3: sobreprecio
def grupo(x):
    if x < 1: return "bajo 1"
    if x <= 1.2: return "entre 1 y 1,2"
    return "sobre 1,2"

val = [r for r in adj if r["MontoEstimado"] and r["MontoEstimado"] > 0 and r["monto_adjudicado"] > 1]
for r in val:
    r["razon"] = r["monto_adjudicado"] / r["MontoEstimado"]
    r["grupo"] = grupo(r["razon"])
rz = sorted(r["razon"] for r in val)
q = lambda k: rz[int(k * (len(rz) - 1))]
p("\nPaso 3. Licitaciones con razón calculable:", len(val), "| cuantiles 10/25/50/75/90:",
  [round(q(k), 3) for k in (.1, .25, .5, .75, .9)])
p("  razón en [0,835 ; 0,845] (posible oferta sin IVA vs presupuesto con IVA):", sum(1 for x in rz if .835 <= x <= .845),
  "| en [1,185 ; 1,195]:", sum(1 for x in rz if 1.185 <= x <= 1.195),
  "| razón > 3 o < 0,3 (posible error de unidad):", sum(1 for x in rz if x > 3 or x < .3))
G = ["bajo 1", "entre 1 y 1,2", "sobre 1,2"]
t3 = []
for a in anios:
    g = [r for r in val if r["anio"] == a]
    t3.append([a] + [sum(1 for r in g if r["grupo"] == k) for k in G] + [len(g)])
t3.append(["total"] + [sum(1 for r in val if r["grupo"] == k) for k in G] + [len(val)])
p("[año] + " + str(G) + " + [total]")
for t in t3: p(t)
escribir("paso3_sobreprecio_por_anio.csv", ["anio_publicacion"] + G + ["total"], t3)
escribir("paso3_licitaciones_con_razon.csv",
         ["CodigoExterno", "anio", "CodigoOrganismo", "NombreUnidad", "Nombre", "MontoEstimado_txt", "monto_adjudicado", "razon", "grupo", "rut_adjudicados"],
         [[r["CodigoExterno"], r["anio"], r["CodigoOrganismo"], r["NombreUnidad"], r["Nombre"], r["MontoEstimado_txt"],
           round(r["monto_adjudicado"]), round(r["razon"], 4), r["grupo"], r["rut_adjudicados"]] for r in val])

# ---- Paso 4: cruce con licitaciones de termino
seg = [r for r in rows if PAL.search(norm(r["Nombre"]))]
p("\nPaso 4. Licitaciones de obra MOP (cualquier estado) con palabra de término en el nombre:", len(seg))
por_org = collections.defaultdict(list)
for r in adj:
    por_org[r["CodigoOrganismo"]].append(r)
pares = []
for s in seg:
    ls = limpio(s["Nombre"])
    if len(ls) < 8:
        continue
    for o in por_org[s["CodigoOrganismo"]]:
        if o["CodigoExterno"] == s["CodigoExterno"]:
            continue
        fo = o["FechaAdjudicacion"] or o["FechaPublicacion"]
        if not (s["FechaPublicacion"] and fo and s["FechaPublicacion"] > fo):
            continue
        sim = difflib.SequenceMatcher(None, ls, limpio(o["Nombre"])).ratio()
        if sim >= UMBRAL_LISTA:
            pares.append([round(sim, 3), "si" if sim >= UMBRAL_ALTO else "no", o["CodigoExterno"], o["FechaAdjudicacion"],
                          o["NombreUnidad"], o["Nombre"], o["rut_adjudicados"], o["nombre_adjudicados"],
                          s["CodigoExterno"], s["FechaPublicacion"], s["Estado"], s["Nombre"]])
pares.sort(key=lambda x: -x[0])
escribir("paso4_pares_para_revisar.csv",
         ["similitud", "usado_para_marcar", "original_codigo", "original_fecha_adjudicacion", "unidad", "original_nombre",
          "original_rut_adjudicados", "original_proveedores", "termino_codigo", "termino_fecha_publicacion",
          "termino_estado", "termino_nombre"], pares)
con = set(x[2] for x in pares if x[1] == "si")
p("Pares guardados (similitud >= %.2f): %d | pares con similitud >= %.2f: %d | originales marcados con término: %d"
  % (UMBRAL_LISTA, len(pares), UMBRAL_ALTO, sum(1 for x in pares if x[1] == "si"), len(con)))

# ---- Paso 5: tabla
for r in val:
    r["termino"] = r["CodigoExterno"] in con
t5 = []
cnt = {}
for k in G:
    g = [r for r in val if r["grupo"] == k]
    a = sum(1 for r in g if r["termino"]); b = len(g) - a
    cnt[k] = (a, b)
    t5.append([k, len(g), a, round(a / len(g), 4) if g else "", round(a / b, 4) if b else "no calculable"])
p("\nPaso 5. [grupo, licitaciones, con término, tasa, odds]")
for t in t5: p(t)
(a, b), (c, d) = cnt["sobre 1,2"], cnt["bajo 1"]
if min(a, b, c, d) == 0:
    orr = ic = "no calculable (hay una celda en cero)"
    p("Odds ratio sobre 1,2 vs bajo 1: no calculable, hay una celda en cero:", (a, b, c, d))
else:
    orv = (a / b) / (c / d); se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    lo, hi = math.exp(math.log(orv) - 1.96 * se), math.exp(math.log(orv) + 1.96 * se)
    orr, ic = round(orv, 3), f"{lo:.3f} a {hi:.3f}"
    p(f"Odds ratio sobre 1,2 vs bajo 1: {orr} (IC95% Woolf, solo referencia: {ic}); celdas {a},{b},{c},{d}")
escribir("paso5_resultado.csv", ["grupo", "licitaciones", "con_termino", "tasa", "odds"],
         t5 + [["odds ratio sobre 1,2 vs bajo 1", orr, "IC95% (referencia)", ic, ""]])

# ---- Paso 6: RUT
ruts = collections.OrderedDict()
for r in val:
    if r["termino"]:
        for rut, nom in zip(r["rut_adjudicados"].split("|"), r["nombre_adjudicados"].split("|")):
            ruts.setdefault(rut, [nom, []])[1].append(r["CodigoExterno"])
escribir("paso6_rut_contratos_con_termino.csv", ["rut", "nombre_proveedor", "n_licitaciones_con_termino", "licitaciones"],
         [[k, v[0], len(v[1]), "|".join(v[1])] for k, v in ruts.items()])
p("\nPaso 6. RUT adjudicados en licitaciones marcadas con término:", len(ruts))
open(os.path.join(OUT, "log_analisis.txt"), "w", encoding="utf-8").write("\n".join(rep) + "\n")
