"""Impacto del presupuesto bajo en licitaciones de obra MOP: desierta y atraso en adjudicar.

Uso: python3 -I impacto_presupuesto.py CARPETA_SALIDA
Entradas: v2/licitaciones_obras_mop.csv (2019-2025) y v2/ofertas_obras_mop.csv (ofertas 2019-2024).
Salidas en v2/: impacto_desierta.csv, impacto_dias.csv, impacto_llamados.csv, proyectos_llamados.csv, impacto_log.txt

Brecha = oferta mas baja / MontoEstimado. Fuente: descargas de licitaciones de ChileCompra.
Impacto 1 (desierta): entre licitaciones con resultado (adjudicada o desierta) y con ofertas valoradas, tasa de
  desierta por tramo de brecha. Las "Cerrada" se excluyen: muchas O1 parecen adjudicadas fuera del portal.
Impacto 2a (dias): dias entre publicacion y adjudicacion de las adjudicadas, por tramo de razon adjudicada.
Impacto 2b (llamados): se agrupan llamados del mismo proyecto (misma unidad compradora, nombre casi igual sin
  marcas de "2do llamado", llamado previo no adjudicado y a menos de 400 dias). Por proyecto: llamados hasta
  adjudicar y dias desde el primer llamado, segun si el primer llamado tuvo todas las ofertas sobre el presupuesto.
"""
import sys, os, csv, re, math, unicodedata, difflib, collections, statistics as st
from datetime import date

OUT = sys.argv[1]; V2 = os.path.join(OUT, "v2")
lic = list(csv.DictReader(open(os.path.join(V2, "licitaciones_obras_mop.csv"), encoding="utf-8")))
of = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(V2, "ofertas_obras_mop.csv"), encoding="utf-8")):
    try:
        v = float(r["valor_ofertado"])
    except ValueError:
        continue
    if v > 1000:
        of[r["CodigoExterno"]].append((v, r["aceptada"] == "True"))

log = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append(s)

def f(s):
    try: return float(s)
    except (TypeError, ValueError): return 0.0

def fecha(s):
    try:
        y, m, d = s[:10].split("-"); return date(int(y), int(m), int(d))
    except Exception:
        return None

def cifras(v):
    return len(("%.15g" % v).replace(".", "").lstrip("0").rstrip("0"))

def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))

LLAM = re.compile(r"\b(\d+\s*(er|do|ro|to|vo|no|mo)?\.?\s*llamado|(primer|segundo|tercer|cuarto|nuevo|2do|3er)\s+llamado|"
                  r"llamado\s*\d+|re\s*licitacion|relicitacion|segunda licitacion)\b")

def limpio(s):
    s = LLAM.sub(" ", norm(s))
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

TR = [(0, 0.9, "menos de 0,9"), (0.9, 1.0, "0,9 a 1"), (1.0, 1.1, "1 a 1,1"), (1.1, 1.2, "1,1 a 1,2"),
      (1.2, 1.5, "1,2 a 1,5"), (1.5, 99, "más de 1,5")]
def tramo(x):
    for a, b, n in TR:
        if a <= x < b: return n
    return "más de 1,5"

# ---------- Impacto 1: desierta segun brecha
p("IMPACTO 1. Probabilidad de quedar desierta según la oferta más baja / presupuesto")
p("Licitaciones de obra MOP publicadas 2019-2024, adjudicadas o desiertas, con ofertas valoradas.")
tab1 = []
for nombre, filtro in [("todas", lambda me: me > 0), ("presupuesto no redondeado", lambda me: me > 0 and cifras(me) >= 3)]:
    cnt = collections.OrderedDict((n, [0, 0]) for _, _, n in TR)
    for r in lic:
        y = r["FechaPublicacion"][:4]
        if not ("2019" <= y <= "2024"): continue
        des = r["Estado"].startswith("Desierta"); adj = r["Estado"] == "Adjudicada"
        me = f(r["MontoEstimado"])
        if not (des or adj) or not filtro(me) or not of[r["CodigoExterno"]]: continue
        b = min(v for v, _ in of[r["CodigoExterno"]]) / me
        c = cnt[tramo(b)]; c[0] += 1; c[1] += des
    p(f"  [{nombre}] tramo | licitaciones | desiertas | tasa")
    for n, (tot, d) in cnt.items():
        p(f"    {n}: {tot} | {d} | {d / tot * 100:.1f}%" if tot else f"    {n}: 0")
        tab1.append([nombre, n, tot, d, round(d / tot * 100, 1) if tot else ""])
    dentro = [cnt[k] for k in ("menos de 0,9", "0,9 a 1")]; sobre = [cnt[k] for k in ("1,2 a 1,5", "más de 1,5")]
    td = sum(x[1] for x in dentro) / max(1, sum(x[0] for x in dentro)); ts = sum(x[1] for x in sobre) / max(1, sum(x[0] for x in sobre))
    p(f"  [{nombre}] tasa de desierta con oferta más baja dentro del presupuesto: {td * 100:.1f}% | con oferta más baja más de 20% sobre: {ts * 100:.1f}% | razón de tasas {ts / td:.1f}x")

# ---------- Impacto 2a: dias publicacion -> adjudicacion
p("\nIMPACTO 2a. Días entre publicación y adjudicación, según monto adjudicado / presupuesto")
p("Adjudicadas MOP publicadas 2019-2024 con ambas fechas.")
dias = collections.defaultdict(list)
for r in lic:
    if r["Estado"] != "Adjudicada" or not ("2019" <= r["FechaPublicacion"][:4] <= "2024"): continue
    me, ma = f(r["MontoEstimado"]), f(r["monto_adjudicado"])
    a, b = fecha(r["FechaPublicacion"]), fecha(r["FechaAdjudicacion"])
    if me <= 0 or ma <= 1 or not (a and b) or (b - a).days < 0: continue
    x = ma / me
    g = "bajo 1" if x < 1 else ("entre 1 y 1,2" if x <= 1.2 else "sobre 1,2")
    dias[g].append((b - a).days)
tab2 = []
for g in ["bajo 1", "entre 1 y 1,2", "sobre 1,2"]:
    d = sorted(dias[g]); q = lambda k: d[int(k * (len(d) - 1))]
    p(f"  {g}: n={len(d)} | mediana {st.median(d):.0f} días | p75 {q(.75)} | promedio {st.mean(d):.0f}")
    tab2.append([g, len(d), st.median(d), q(.25), q(.75), round(st.mean(d))])

# ---------- Impacto 2b: llamados del mismo proyecto
p("\nIMPACTO 2b. Llamados y días hasta adjudicar un mismo proyecto")
todas = [r for r in lic if fecha(r["FechaPublicacion"])]
for r in todas:
    r["_f"] = fecha(r["FechaPublicacion"]); r["_n"] = limpio(r["Nombre"])
por_u = collections.defaultdict(list)
for r in todas:
    por_u[(r["CodigoOrganismo"], r["NombreUnidad"].strip().lower())].append(r)
padre = {}
for u, rs in por_u.items():
    rs.sort(key=lambda r: r["_f"])
    for i, r in enumerate(rs):
        best, bs = None, 0.0
        for q_ in rs[max(0, i - 200):i]:
            dd = (r["_f"] - q_["_f"]).days
            if dd <= 0 or dd > 400 or q_["Estado"] == "Adjudicada" or q_["CodigoExterno"] in padre.values() and False:
                continue
            s = difflib.SequenceMatcher(None, r["_n"], q_["_n"]).ratio() if abs(len(r["_n"]) - len(q_["_n"])) < 25 else 0
            if s >= 0.9 and s > bs:
                best, bs = q_, s
        if best is not None:
            padre[r["CodigoExterno"]] = best["CodigoExterno"]
hijos = collections.defaultdict(list)
for h, pa in padre.items():
    hijos[pa].append(h)
by = {r["CodigoExterno"]: r for r in todas}
proyectos = []
for r in todas:
    if r["CodigoExterno"] in padre: continue  # no es primer llamado
    if not ("2019" <= r["FechaPublicacion"][:4] <= "2024"): continue
    cadena = [r]; cur = r
    while hijos.get(cur["CodigoExterno"]):
        cur = by[min(hijos[cur["CodigoExterno"]], key=lambda c: by[c]["_f"])]; cadena.append(cur)
        if cur["Estado"] == "Adjudicada": break
    fin = cadena[-1]
    me = f(r["MontoEstimado"]); ofs = of[r["CodigoExterno"]]
    if r["Estado"] == "Adjudicada":
        primero = "adjudicado al primer llamado"
    elif r["Estado"].startswith("Desierta") and ofs and me > 0 and min(v for v, _ in ofs) / me > 1:
        primero = "1er llamado desierto, todas las ofertas sobre el presupuesto"
    elif r["Estado"].startswith("Desierta"):
        primero = "1er llamado desierto por otra causa o sin dato de ofertas"
    else:
        primero = "1er llamado " + r["Estado"].split(" ")[0].lower()
    adj = fin["Estado"] == "Adjudicada"
    fa = fecha(fin["FechaAdjudicacion"]) if adj else None
    proyectos.append({"primer_llamado": r["CodigoExterno"], "unidad": r["NombreUnidad"], "nombre": r["Nombre"],
                      "estado_primer": r["Estado"], "clase": primero, "llamados": len(cadena),
                      "termina_adjudicado": adj, "dias_hasta_adjudicar": (fa - r["_f"]).days if fa else "",
                      "codigos": "|".join(c["CodigoExterno"] for c in cadena)})
cl = collections.defaultdict(list)
for pr in proyectos:
    cl[pr["clase"]].append(pr)
tab3 = []
p("  Proyectos (primer llamado publicado 2019-2024):", len(proyectos), "| con más de un llamado:", sum(1 for x in proyectos if x["llamados"] > 1))
for k in sorted(cl, key=lambda k: -len(cl[k])):
    xs = cl[k]; ad = [x for x in xs if x["termina_adjudicado"]]
    d = [x["dias_hasta_adjudicar"] for x in ad if x["dias_hasta_adjudicar"] != ""]
    ll = [x["llamados"] for x in ad]
    p(f"  {k}: {len(xs)} proyectos | adjudicados en estos datos {len(ad)} ({len(ad) / len(xs) * 100:.0f}%) | "
      f"llamados promedio hasta adjudicar {st.mean(ll) if ll else 0:.2f} | días mediana {st.median(d) if d else '-'}")
    tab3.append([k, len(xs), len(ad), round(len(ad) / len(xs) * 100), round(st.mean(ll), 2) if ll else "", st.median(d) if d else ""])

def w(nombre, cab, filas):
    with open(os.path.join(V2, nombre), "w", encoding="utf-8", newline="") as fo:
        wr = csv.writer(fo); wr.writerow(cab); wr.writerows(filas)
w("impacto_desierta.csv", ["muestra", "tramo_oferta_mas_baja_sobre_presupuesto", "licitaciones", "desiertas", "tasa_pct"], tab1)
w("impacto_dias.csv", ["grupo_razon_adjudicada", "n", "mediana_dias", "p25", "p75", "promedio"], tab2)
w("impacto_llamados.csv", ["primer_llamado", "proyectos", "adjudicados", "pct_adjudicados", "llamados_promedio", "mediana_dias"], tab3)
with open(os.path.join(V2, "proyectos_llamados.csv"), "w", encoding="utf-8", newline="") as fo:
    wr = csv.DictWriter(fo, fieldnames=list(proyectos[0].keys())); wr.writeheader(); wr.writerows(proyectos)
open(os.path.join(V2, "impacto_log.txt"), "w", encoding="utf-8").write("\n".join(log) + "\n")
