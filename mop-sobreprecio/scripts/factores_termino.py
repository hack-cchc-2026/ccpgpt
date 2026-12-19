"""Factores asociados al termino anticipado de obras MOP y peso del presupuesto (analisis exploratorio).

Uso: python3 -I factores_termino.py CARPETA_SALIDA
Entradas (de pasos anteriores): v2/licitaciones_obras_mop.csv, v2/ofertas_obras_mop.csv, llm/pares_llm.csv.
Salidas: v2/factores_univariado.csv, v2/factores_multivariado.csv, v2/sensibilidad_presupuesto.csv, v2/factores_log.txt

Unidad: licitacion de obra MOP adjudicada en Mercado Publico. Evento: el original tiene una licitacion de
terminacion detectada (cruce por nombre; variantes reglas, modelo, consenso). No mide quiebra.
Variables, todas conocidas al adjudicar (sin informacion de la ejecucion, para evitar fuga):
  presupuesto: razon = monto adjudicado / MontoEstimado, en log, por cada 20% mas (OR por x1,2)
  log_monto: log del MontoEstimado (tamaño), por cada vez que se duplica. No se usa el monto adjudicado
             porque es el numerador de la razon y ajustar por el borraria parte del efecto del presupuesto.
  oferentes: numero de proveedores que ofertaron
  agresiva: 1 si la ganadora quedo mas de 10% bajo la segunda oferta aceptada
  oferta_unica: 1 si no hubo segunda oferta aceptada
  vialidad: 1 si la unidad compradora es de la Direccion de Vialidad
  cartera: obras MOP adjudicadas al mismo RUT en los 365 dias previos (en estos datos)
  anio: año de publicacion (controla el distinto tiempo de seguimiento)
Modelo: regresion logistica con penalizacion de Firth (sesgo menor con pocos eventos), escrita a mano en
Python estandar. IC95% de Wald sobre el modelo penalizado: referencia, no prueba.
"""
import sys, os, csv, math, collections, bisect
from datetime import date

OUT = sys.argv[1]
V2 = os.path.join(OUT, "v2")
lic = list(csv.DictReader(open(os.path.join(V2, "licitaciones_obras_mop.csv"), encoding="utf-8")))
of = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(V2, "ofertas_obras_mop.csv"), encoding="utf-8")):
    of[r["CodigoExterno"]].append(r)
pares = list(csv.DictReader(open(os.path.join(OUT, "llm", "pares_llm.csv"), encoding="utf-8")))


def asignar(acepta):
    por_t = collections.defaultdict(list)
    for c in pares:
        if acepta(c):
            por_t[c["termino_codigo"]].append(c)
    return {max(cs, key=lambda c: float(c["puntaje"]))["original_codigo"] for cs in por_t.values()}


ETIQ = {"reglas": asignar(lambda c: bool(c["elegido"])),
        "modelo": asignar(lambda c: c["veredicto"] == "si"),
        "consenso": asignar(lambda c: (bool(c["elegido"]) and c["veredicto"] != "no") or (not c["elegido"] and c["veredicto"] == "si"))}


def f(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def fecha(s):
    try:
        y, m, d = s[:10].split("-"); return date(int(y), int(m), int(d))
    except Exception:
        return None


def cifras(v):
    return len(("%.15g" % v).replace(".", "").lstrip("0").rstrip("0"))


# cartera previa por RUT (todas las adjudicadas MOP 2019-2025)
por_rut = collections.defaultdict(list)
for r in lic:
    if r["Estado"] == "Adjudicada" and r["rut_adjudicados"]:
        d = fecha(r["FechaAdjudicacion"]) or fecha(r["FechaPublicacion"])
        if d:
            for rut in r["rut_adjudicados"].split("|"):
                por_rut[rut].append(d.toordinal())
for k in por_rut:
    por_rut[k].sort()

base = []
for r in lic:
    y = r["FechaPublicacion"][:4]
    if r["Estado"] != "Adjudicada" or not ("2019" <= y <= "2024"):
        continue
    me, ma = f(r["MontoEstimado"]), f(r["monto_adjudicado"])
    if me <= 0 or ma <= 1:
        continue
    razon = ma / me
    os_ = [o for o in of[r["CodigoExterno"]] if f(o["valor_ofertado"]) > 1000]
    gan = [o for o in os_ if o["seleccionada"] == "True"]
    otras = sorted(f(o["valor_ofertado"]) for o in os_ if o["seleccionada"] != "True" and o["aceptada"] == "True")
    if len(gan) == 1 and otras:
        bre = f(gan[0]["valor_ofertado"]) / otras[0]; unica = 0
    else:
        bre = 1.0; unica = 1
    d = fecha(r["FechaAdjudicacion"]) or fecha(r["FechaPublicacion"])
    rut = r["rut_adjudicados"].split("|")[0]
    lst = por_rut.get(rut, [])
    cart = bisect.bisect_left(lst, d.toordinal()) - bisect.bisect_left(lst, d.toordinal() - 365) if d else 0
    base.append({"cod": r["CodigoExterno"], "anio": int(y), "razon": razon, "limpio": cifras(me) >= 3 and 0.3 <= razon <= 3,
                 "x_presupuesto": math.log(min(max(razon, 0.3), 3)) / math.log(1.2),
                 "sobre_1_2": 1.0 if razon > 1.2 else 0.0, "sobre_1": 1.0 if razon > 1 else 0.0,
                 "log_monto": math.log2(me / 1e8),
                 "oferentes": float(len(os_)), "agresiva": 1.0 if bre < 0.9 else 0.0, "oferta_unica": float(unica),
                 "vialidad": 1.0 if "vialidad" in r["NombreUnidad"].lower() else 0.0, "cartera": float(cart),
                 "rut": rut, "nombre": r["Nombre"]})


# ---------- regresion logistica de Firth (Python estandar)
def inv(A):
    n = len(A); M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda i: abs(M[i][c]))
        if abs(M[p][c]) < 1e-12:
            raise ValueError("matriz singular")
        M[c], M[p] = M[p], M[c]
        pv = M[c][c]; M[c] = [v / pv for v in M[c]]
        for i in range(n):
            if i != c and M[i][c] != 0:
                fct = M[i][c]; M[i] = [a - fct * b for a, b in zip(M[i], M[c])]
    return [row[n:] for row in M]


def firth(X, y, iters=100):
    n, k = len(X), len(X[0]); b = [0.0] * k
    for _ in range(iters):
        eta = [sum(xi[j] * b[j] for j in range(k)) for xi in X]
        p = [1 / (1 + math.exp(-min(max(e, -30), 30))) for e in eta]
        w = [pi * (1 - pi) for pi in p]
        I = [[sum(w[i] * X[i][a] * X[i][c] for i in range(n)) for c in range(k)] for a in range(k)]
        Ii = inv(I)
        h = [w[i] * sum(X[i][a] * sum(Ii[a][c] * X[i][c] for c in range(k)) for a in range(k)) for i in range(n)]
        U = [sum(X[i][j] * (y[i] - p[i] + h[i] * (0.5 - p[i])) for i in range(n)) for j in range(k)]
        paso = [sum(Ii[a][c] * U[c] for c in range(k)) for a in range(k)]
        mx = max(abs(s) for s in paso)
        if mx > 2:
            paso = [s * 2 / mx for s in paso]
        b = [bi + s for bi, s in zip(b, paso)]
        if mx < 1e-7:
            break
    se = [math.sqrt(Ii[j][j]) for j in range(k)]
    return b, se


def ajustar(filas, etiq, vars_):
    X = [[1.0] + [r[v] for v in vars_] for r in filas]
    # centrar año
    y = [1.0 if r["cod"] in etiq else 0.0 for r in filas]
    b, se = firth(X, y)
    return {v: (math.exp(b[i + 1]), math.exp(b[i + 1] - 1.96 * se[i + 1]), math.exp(b[i + 1] + 1.96 * se[i + 1]))
            for i, v in enumerate(vars_)}, int(sum(y)), len(y)


for r in base:
    r["anio_c"] = r["anio"] - 2020.0
    r["a2020"] = 1.0 if r["anio"] == 2020 else 0.0
    r["a2021"] = 1.0 if r["anio"] == 2021 else 0.0

log = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append(s)

principal = [r for r in base if r["anio"] <= 2021]
E = ETIQ["consenso"]
p("Muestra principal: adjudicadas MOP publicadas 2019-2021 (seguimiento hasta dic-2025):", len(principal),
  "| con término (consenso):", sum(1 for r in principal if r["cod"] in E))
p("Toda la muestra 2019-2024:", len(base), "| con término:", sum(1 for r in base if r["cod"] in E))

ETQ = {"x_presupuesto": "Presupuesto: por cada 20% más pagado sobre el estimado", "sobre_1_2": "Presupuesto: adjudicada más de 20% sobre el estimado",
       "log_monto": "Tamaño (monto estimado): por cada vez que se duplica", "oferentes": "Oferentes: por cada oferente más",
       "agresiva": "Ganadora más de 10% bajo la segunda oferta", "oferta_unica": "Sin segunda oferta aceptada",
       "vialidad": "Unidad de Vialidad (vs. otras direcciones)", "cartera": "Cartera: por cada obra MOP ganada en los 12 meses previos",
       "a2020": "Año 2020 (vs. 2019)", "a2021": "Año 2021 (vs. 2019)"}
VARS = ["x_presupuesto", "log_monto", "oferentes", "agresiva", "oferta_unica", "vialidad", "cartera", "a2020", "a2021"]

p("\nUnivariado (cada factor solo, con años), muestra principal, etiqueta consenso: OR (IC95% Wald)")
uni = []
for v in VARS[:-2]:
    res, ev, n = ajustar(principal, E, [v, "a2020", "a2021"])
    o, lo, hi = res[v]; uni.append([ETQ[v], round(o, 2), round(lo, 2), round(hi, 2)]); p(f"  {ETQ[v]}: {o:.2f} ({lo:.2f} a {hi:.2f})")
p("\nDescriptivo (muestra principal): mediana o % con término vs sin término")
for v in ["razon", "log_monto", "oferentes", "agresiva", "oferta_unica", "vialidad", "cartera"]:
    a = sorted(r[v] for r in principal if r["cod"] in E); b = sorted(r[v] for r in principal if r["cod"] not in E)
    med = lambda s: s[len(s) // 2]
    if v in ("agresiva", "oferta_unica", "vialidad"):
        p(f"  {v}: {sum(a) / len(a) * 100:.0f}% vs {sum(b) / len(b) * 100:.0f}%")
    else:
        p(f"  {v}: {med(a):.2f} vs {med(b):.2f}")

p("\nMultivariado (todos juntos), muestra principal, consenso: OR (IC95% Wald)")
res, ev, n = ajustar(principal, E, VARS)
multi = []
for v in VARS:
    o, lo, hi = res[v]; multi.append([ETQ[v], round(o, 2), round(lo, 2), round(hi, 2)]); p(f"  {ETQ[v]}: {o:.2f} ({lo:.2f} a {hi:.2f})")
p(f"  eventos {ev} de {n}: {ev / len(VARS):.1f} eventos por variable (la regla usual pide 10)")

p("\nSensibilidad del efecto del presupuesto")
sens = []
for etq_nom, et in ETIQ.items():
    for mu_nom, mu in [("2019-2021", principal), ("2019-2021, presupuesto no redondeado", [r for r in principal if r["limpio"]]),
                       ("2019-2024 con año", base)]:
        anios = ["a2020", "a2021"] if mu is not base else ["anio_c"]
        for var in ["x_presupuesto", "sobre_1_2", "sobre_1"]:
            for ajuste_nom, otras in [("solo año", []), ("ajustado", ["log_monto", "oferentes", "agresiva", "vialidad", "cartera"])]:
                try:
                    res, ev, n = ajustar(mu, et, [var] + otras + anios)
                    o, lo, hi = res[var]
                    sens.append([etq_nom, mu_nom, var, ajuste_nom, ev, n, round(o, 2), round(lo, 2), round(hi, 2)])
                except ValueError as e:
                    sens.append([etq_nom, mu_nom, var, ajuste_nom, "", "", "error", str(e), ""])
for s in sens:
    p("  ", s)

with open(os.path.join(V2, "factores_univariado.csv"), "w", encoding="utf-8", newline="") as fo:
    w = csv.writer(fo); w.writerow(["factor", "OR", "IC95_inf", "IC95_sup"]); w.writerows(uni)
with open(os.path.join(V2, "factores_multivariado.csv"), "w", encoding="utf-8", newline="") as fo:
    w = csv.writer(fo); w.writerow(["factor", "OR", "IC95_inf", "IC95_sup"]); w.writerows(multi)
with open(os.path.join(V2, "sensibilidad_presupuesto.csv"), "w", encoding="utf-8", newline="") as fo:
    w = csv.writer(fo); w.writerow(["etiqueta", "muestra", "variable_presupuesto", "ajuste", "eventos", "n", "OR", "IC95_inf", "IC95_sup"]); w.writerows(sens)
open(os.path.join(V2, "factores_log.txt"), "w", encoding="utf-8").write("\n".join(log) + "\n")
