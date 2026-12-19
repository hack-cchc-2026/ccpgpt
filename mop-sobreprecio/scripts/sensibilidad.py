"""Chequeos de robustez del paso 5 (no reemplazan la revision manual de los pares).

Uso: python3 -I sensibilidad.py CARPETA_SALIDA
A) Grupo de razon de cada licitacion marcada con termino.
B) Tabla del paso 5 solo con MontoEstimado de 3 o mas cifras significativas y razon entre 0,3 y 3
   (saca presupuestos redondeados y posibles errores de unidad).
C) Tabla del paso 5 sacando los originales cuyo par parece falso a simple vista (lista abajo, lectura
   preliminar del asistente; la decision final es de la revision manual).
"""
import sys, os, csv, math

OUT = sys.argv[1]
G = ["bajo 1", "entre 1 y 1,2", "sobre 1,2"]
val = list(csv.DictReader(open(os.path.join(OUT, "paso3_licitaciones_con_razon.csv"), encoding="utf-8")))
pares = list(csv.DictReader(open(os.path.join(OUT, "paso4_pares_para_revisar.csv"), encoding="utf-8")))
con = set(p["original_codigo"] for p in pares if p["usado_para_marcar"] == "si")
# Pares que a simple vista unen contratos distintos (otra ruta, otro sector u otra region):
SOSPECHOSOS = {"5268-63-O119",  # Arauco NORTE etapa III -> terminacion Arauco CENTRO etapa II
               "5895-60-O120",  # Ruta T-85 -> terminacion Ruta A-133
               "2261-49-O122",  # Costa Sur etapa I -> terminacion Lacustre etapa III
               "1297-31-O122"}  # Teno IV (Maule) -> terminacion Cuenca Baker (Aysen)


def cifras(txt):
    s = txt.replace(",", ".").lower()
    try:
        v = float(s)
    except ValueError:
        return 0
    s = ("%.15g" % v).replace(".", "").lstrip("0").rstrip("0")
    return len(s)


def tabla(filas, marcados, titulo):
    out = [[titulo, "", "", "", ""]]
    cnt = {}
    for k in G:
        g = [r for r in filas if r["grupo"] == k]
        a = sum(1 for r in g if r["CodigoExterno"] in marcados); b = len(g) - a
        cnt[k] = (a, b)
        out.append([k, len(g), a, round(a / len(g), 4) if g else "", round(a / b, 4) if b else ""])
    (a, b), (c, d) = cnt["sobre 1,2"], cnt["bajo 1"]
    if min(a, b, c, d) == 0:
        out.append(["odds ratio sobre 1,2 vs bajo 1", "no calculable (celda en cero)", "", "", ""])
    else:
        o = (a / b) / (c / d); se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
        out.append(["odds ratio sobre 1,2 vs bajo 1", round(o, 3), "IC95% referencia",
                    f"{math.exp(math.log(o) - 1.96 * se):.3f} a {math.exp(math.log(o) + 1.96 * se):.3f}", f"celdas {a},{b},{c},{d}"])
    for x in out:
        print(x)
    return out


print("A) Licitaciones marcadas con término y su grupo:")
filasA = [[r["CodigoExterno"], r["grupo"], r["razon"], r["MontoEstimado_txt"], r["Nombre"][:60],
           "sospechoso" if r["CodigoExterno"] in SOSPECHOSOS else ""] for r in val if r["CodigoExterno"] in con]
for f in filasA:
    print(f)
limpias = [r for r in val if cifras(r["MontoEstimado_txt"]) >= 3 and 0.3 <= float(r["razon"]) <= 3]
print("\nB) Con presupuesto de 3+ cifras y razón entre 0,3 y 3:", len(limpias), "de", len(val))
tB = tabla(limpias, con, "B) presupuesto no redondeado y razon 0,3-3")
print("\nC) Sin los 4 pares sospechosos:")
tC = tabla(val, con - SOSPECHOSOS, "C) sin pares sospechosos")
with open(os.path.join(OUT, "sensibilidad.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["grupo", "licitaciones", "con_termino", "tasa", "odds"])
    w.writerows(tB + tC)
with open(os.path.join(OUT, "sensibilidad_marcadas.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["CodigoExterno", "grupo", "razon", "MontoEstimado_txt", "nombre", "lectura_preliminar"])
    w.writerows(filasA)
