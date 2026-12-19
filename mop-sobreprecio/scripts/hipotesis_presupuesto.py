"""Prueba de la hipotesis "el presupuesto del Estado esta bajo el precio real" en licitaciones de obra MOP.

Uso: python3 -I hipotesis_presupuesto.py CARPETA_SALIDA
Rama 1: en las desiertas, ¿las ofertas venian sobre el presupuesto?
Rama 2: en las adjudicadas, ¿cuanto sobre el presupuesto, como evoluciona por año, y las que terminaron
anticipadamente ganaron con ofertas mas bajas que la competencia?
Fuente: descargas de licitaciones de ChileCompra 2019-2024. Cuenta licitaciones de obra del MOP.
"""
import sys, os, csv, collections, statistics as st

OUT = sys.argv[1]
lic = {r["CodigoExterno"]: r for r in csv.DictReader(open(os.path.join(OUT, "v2", "licitaciones_obras_mop.csv"), encoding="utf-8"))
       if "2019" <= r["FechaPublicacion"][:4] <= "2024"}
of = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(OUT, "v2", "ofertas_obras_mop.csv"), encoding="utf-8")):
    if r["CodigoExterno"] in lic:
        r["valor"] = float(r["valor_ofertado"]); of[r["CodigoExterno"]].append(r)
term = set()
for r in csv.DictReader(open(os.path.join(OUT, "llm", "pares_llm.csv"), encoding="utf-8")):
    if (r["elegido"] and r["veredicto"] != "no") or (not r["elegido"] and r["veredicto"] == "si"):
        term.add(r["original_codigo"])


def cifras(v):
    s = ("%.15g" % v).replace(".", "").lstrip("0").rstrip("0")
    return len(s)


def me(r):
    try:
        return float(r["MontoEstimado"])
    except ValueError:
        return 0.0


rep = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); rep.append(s)


def pct(a, b):
    return f"{a} de {b} ({a / b * 100:.0f}%)" if b else f"{a} de 0"


# --- IVA: donde se agrupan las ofertas respecto del presupuesto
rat = []
for c, os_ in of.items():
    m = me(lic[c])
    if m > 0 and cifras(m) >= 3:
        rat += [o["valor"] / m for o in os_ if o["valor"] > 1000]
rat.sort()
p("Ofertas con presupuesto de 3+ cifras:", len(rat), "| mediana oferta/presupuesto:", round(st.median(rat), 3),
  "| en 0,835-0,845:", sum(1 for x in rat if .835 <= x <= .845), "| en 0,995-1,005:", sum(1 for x in rat if .995 <= x <= 1.005))

# --- Rama 1: desiertas
for filtro, nombre in [(lambda m: m > 0, "todas con presupuesto"), (lambda m: m > 0 and cifras(m) >= 3, "presupuesto de 3+ cifras")]:
    des = [c for c, r in lic.items() if r["Estado"].startswith("Desierta") and filtro(me(r))]
    con_of = [c for c in des if any(o["valor"] > 1000 for o in of[c])]
    cats = collections.Counter()
    for c in con_of:
        m = me(lic[c]); vals = [o["valor"] / m for o in of[c] if o["valor"] > 1000]
        acc = [o["valor"] / m for o in of[c] if o["valor"] > 1000 and o["aceptada"] == "True"]
        lo = min(vals)
        if lo > 1.0:
            cats["todas las ofertas sobre el presupuesto"] += 1
        elif not acc:
            cats["alguna oferta dentro del presupuesto, pero todas rechazadas"] += 1
        elif min(acc) > 1.0:
            cats["la unica aceptable venia sobre el presupuesto (las bajas rechazadas)"] += 1
        else:
            cats["habia una oferta aceptada dentro del presupuesto"] += 1
    p(f"\nRama 1 ({nombre}): desiertas {len(des)}, con ofertas valoradas {len(con_of)}")
    for k, v in cats.most_common():
        p("  ", k, ":", pct(v, len(con_of)))
    lo_ = sorted(min(o["valor"] for o in of[c] if o["valor"] > 1000) / me(lic[c]) for c in con_of)
    if lo_:
        p("   oferta más baja / presupuesto, mediana:", round(st.median(lo_), 3), "| sobre 1,2:", pct(sum(1 for x in lo_ if x > 1.2), len(lo_)))

# --- Rama 2: adjudicadas
adj = [c for c, r in lic.items() if r["Estado"] == "Adjudicada" and me(r) > 0 and float(r["monto_adjudicado"]) > 1]
p("\nRama 2: adjudicadas con razón:", len(adj))
por_anio = collections.defaultdict(lambda: [0, 0, 0])
for c in adj:
    r = lic[c]; x = float(r["monto_adjudicado"]) / me(r); y = r["FechaPublicacion"][:4]
    por_anio[y][0] += 1; por_anio[y][1] += x > 1; por_anio[y][2] += x > 1.2
p("  [año, adjudicadas, % sobre presupuesto, % más de 20% sobre]")
for y in sorted(por_anio):
    n, a, b = por_anio[y]; p("  ", y, n, f"{a / n * 100:.0f}%", f"{b / n * 100:.0f}%")

# ganador frente a la segunda oferta aceptada (descuento agresivo)
def brecha(c):
    os_ = [o for o in of[c] if o["valor"] > 1000]
    g = [o for o in os_ if o["seleccionada"] == "True"]
    otras = sorted(o["valor"] for o in os_ if o["seleccionada"] != "True" and o["aceptada"] == "True")
    if len(g) != 1 or not otras:
        return None
    return g[0]["valor"] / otras[0]

b_t = [x for x in (brecha(c) for c in adj if c in term) if x]
b_n = [x for x in (brecha(c) for c in adj if c not in term) if x]
p("\n  Ganadora / segunda oferta aceptada más baja (mediana):",
  "con término", round(st.median(b_t), 3) if b_t else "sin datos", f"(n={len(b_t)})",
  "| sin término", round(st.median(b_n), 3), f"(n={len(b_n)})")
p("  ganadora más de 10% bajo la segunda:", "con término", pct(sum(1 for x in b_t if x < .9), len(b_t)),
  "| sin término", pct(sum(1 for x in b_n if x < .9), len(b_n)))
n_t = [len(of[c]) for c in adj if c in term]; n_n = [len(of[c]) for c in adj if c not in term]
p("  oferentes por licitación (mediana): con término", st.median(n_t) if n_t else "-", "| sin término", st.median(n_n))
open(os.path.join(OUT, "v2", "hipotesis_presupuesto.txt"), "w", encoding="utf-8").write("\n".join(rep) + "\n")
