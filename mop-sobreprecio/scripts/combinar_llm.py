"""Combina los veredictos del modelo local con las reglas del cruce v2 y recalcula el paso 5.

Uso: python3 -I combinar_llm.py CARPETA_SALIDA
Lee salida/v2/licitaciones_obras_mop.csv, salida/llm/candidatos.csv y salida/llm/candidatos_veredictos.jsonl.
Escribe salida/llm/resultado_llm.csv, salida/llm/pares_llm.csv y salida/llm/rut_llm.csv.

Variantes de "con termino":
  reglas   : cruce v2 tal cual (paso4_v2).
  modelo   : pares que el modelo juzga "si" (entre los 25 elegidos y los 242 dudosos). Cada terminacion
             va a un solo original: el de mayor puntaje entre los que el modelo acepta.
  consenso : elegidos por las reglas que el modelo no rechaza, mas dudosos que el modelo acepta.
"""
import sys, os, csv, json, math, collections

OUT = sys.argv[1]
G = ["bajo 1", "entre 1 y 1,2", "sobre 1,2"]
lic = list(csv.DictReader(open(os.path.join(OUT, "v2", "licitaciones_obras_mop.csv"), encoding="utf-8")))
cand = list(csv.DictReader(open(os.path.join(OUT, "llm", "candidatos.csv"), encoding="utf-8")))
ver = {}
for l in open(os.path.join(OUT, "llm", "candidatos_veredictos.jsonl"), encoding="utf-8"):
    j = json.loads(l); ver[(j["original_codigo"], j["termino_codigo"])] = j
for c in cand:
    j = ver.get((c["original_codigo"], c["termino_codigo"]), {})
    c["veredicto"] = j.get("veredicto", "sin juicio"); c["razon_modelo"] = j.get("razon", "")
print("Veredictos:", dict(collections.Counter((("elegido" if c["elegido"] else "dudoso"), c["veredicto"]) for c in cand)))


def asignar(acepta):
    por_t = collections.defaultdict(list)
    for c in cand:
        if acepta(c):
            por_t[c["termino_codigo"]].append(c)
    orig, elegidos = set(), []
    for t, cs in por_t.items():
        cs.sort(key=lambda c: -float(c["puntaje"]))
        orig.add(cs[0]["original_codigo"]); elegidos.append(cs[0])
    return orig, elegidos


V = {"reglas": asignar(lambda c: bool(c["elegido"])),
     "modelo": asignar(lambda c: c["veredicto"] == "si"),
     "consenso": asignar(lambda c: (bool(c["elegido"]) and c["veredicto"] != "no") or (not c["elegido"] and c["veredicto"] == "si"))}

val = []
for r in lic:
    if r["Estado"] != "Adjudicada" or not ("2019" <= r["FechaPublicacion"][:4] <= "2024"):
        continue
    me = float(r["MontoEstimado"]) if r["MontoEstimado"] not in ("", "None") else 0
    ma = float(r["monto_adjudicado"])
    if me > 0 and ma > 1:
        x = ma / me
        r["razon"] = x; r["grupo"] = "bajo 1" if x < 1 else ("entre 1 y 1,2" if x <= 1.2 else "sobre 1,2")
        val.append(r)

filas = []
for nom, (orig, el) in V.items():
    cnt = {}
    for k in G:
        g = [r for r in val if r["grupo"] == k]
        a = sum(1 for r in g if r["CodigoExterno"] in orig); cnt[k] = (a, len(g) - a)
        filas.append([nom, k, len(g), a, f"{a / len(g) * 100:.2f}%"])
    (a, b), (c, d) = cnt["sobre 1,2"], cnt["bajo 1"]
    if min(a, b, c, d) == 0:
        filas.append([nom, "odds ratio sobre 1,2 vs bajo 1", "no calculable", f"celdas {a},{b},{c},{d}", ""])
    else:
        o = (a / b) / (c / d); se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
        filas.append([nom, "odds ratio sobre 1,2 vs bajo 1", round(o, 3),
                      f"IC95% {math.exp(math.log(o) - 1.96 * se):.2f} a {math.exp(math.log(o) + 1.96 * se):.2f}",
                      f"celdas {a},{b},{c},{d}"])
    filas.append([nom, "originales con termino (todos)", len(orig), "con razon calculable",
                  sum(1 for r in val if r["CodigoExterno"] in orig)])
for f in filas:
    print(f)
with open(os.path.join(OUT, "llm", "resultado_llm.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["variante", "grupo", "licitaciones", "con_termino", "tasa"]); w.writerows(filas)

campos = ["elegido", "veredicto", "razon_modelo", "puntaje", "motivo_rechazo", "original_codigo", "original_nombre",
          "original_fecha_adjudicacion", "region", "original_proveedores", "original_rut_adjudicados",
          "termino_codigo", "termino_fecha_publicacion", "termino_estado", "termino_nombre"]
with open(os.path.join(OUT, "llm", "pares_llm.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore"); w.writeheader()
    orden = {"si": 0, "duda": 1, "no": 2}
    w.writerows(sorted(cand, key=lambda c: (orden.get(c["veredicto"], 3), -float(c["puntaje"]))))

g = {r["CodigoExterno"]: r for r in val}
nuevos = V["consenso"][0] - V["reglas"][0]
quitados = V["reglas"][0] - V["consenso"][0]
print("\nConsenso agrega", len(nuevos), "originales y quita", len(quitados))
for c in V["consenso"][1]:
    if c["original_codigo"] in nuevos:
        print("  +", c["original_codigo"], g.get(c["original_codigo"], {}).get("grupo", "sin razón"), "|",
              c["original_nombre"][:45], "=>", c["termino_nombre"][:45], "|", c["razon_modelo"][:60])
for k in quitados:
    print("  -", k, g.get(k, {}).get("grupo", "sin razón"))

ruts = collections.OrderedDict()
for c in V["consenso"][1]:
    for rut, nom in zip(c["original_rut_adjudicados"].split("|"), c["original_proveedores"].split("|")):
        ruts.setdefault(rut, [nom, set()])[1].add(c["original_codigo"])
with open(os.path.join(OUT, "llm", "rut_llm.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["rut", "nombre_proveedor", "n_originales_con_termino", "originales (grupo)"])
    for k, (nom, cs) in sorted(ruts.items(), key=lambda kv: -len(kv[1][1])):
        w.writerow([k, nom, len(cs), "|".join(f"{x} ({g.get(x, {}).get('grupo', 'sin razón')})" for x in sorted(cs))])
print("RUT en variante consenso:", len(ruts))
