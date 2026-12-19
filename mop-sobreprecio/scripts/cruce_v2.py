"""Version 2 del cruce de termino anticipado (paso 4) y de los pasos 5 y 6.

Uso: python3 -I cruce_v2.py CARPETA_V2
Lee CARPETA_V2/licitaciones_obras_mop.csv (extraer_mop.py sobre 2019-1 a 2025-12) y escribe ahi los CSV v2.
Fuente: descargas mensuales de licitaciones de ChileCompra (lic-da).

Cambios frente a la version 1:
  - Originales: adjudicadas publicadas en 2019-2024. Licitaciones de terminacion: 2019-2025 (mas tiempo de seguimiento).
  - Palabras: termino, terminacion y formas cortadas o con error (termin., terminac., terminiacion, "- termina" al
    final), finalizacion, obras inconclusas, saldo de obra, continuacion, reanudacion. Se excluyen terminal(es) y
    terminaciones (son terminales portuarios o terminaciones de edificio).
  - Reglas duras: mismo CodigoOrganismo, misma region, la terminacion se publica al menos MIN_DIAS despues de la
    adjudicacion original, codigos de ruta compatibles (si ambas traen codigo, deben compartir uno), etapas compatibles.
  - Puntaje: mitad similitud de texto (difflib, nombres normalizados y sin abreviaturas) y mitad coincidencia de palabras
    distintivas (lugares, nombres propios; sin palabras genericas como conservacion, ruta, camino). Codigo de ruta
    compartido suma.
  - Nombres de region y provincia no cuentan como distintivos; se exigen 2 palabras distintivas comunes o un
    numero de ruta comun (N-683, T345 y "Ruta 683" se comparan por el numero).
  - Cada licitacion de terminacion se asigna a un solo original: el de mayor puntaje. Empates quedan marcados.
"""
import sys, os, csv, re, math, unicodedata, difflib, collections
from datetime import date

D = sys.argv[1]
MIN_DIAS = 60
UMBRAL = 0.60          # puntaje minimo para marcar el original "con termino"

rows = list(csv.DictReader(open(os.path.join(D, "licitaciones_obras_mop.csv"), encoding="utf-8")))


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


PAL = re.compile(r"(\b(termino|terminacion|terminiacion|terminac|termin|finalizacion|reanudacion|continuacion)\b"
                 r"|\bsaldos? de (las )?obras?\b|\bobras? inconcl\w*|-\s*termina\s*$)")
EXCLUIR = re.compile(r"\b(terminal|terminales|terminaciones)\b")
ABREV = {"cons": "conservacion", "conserv": "conservacion", "csv": "conservacion", "conserva": "conservacion",
         "mej": "mejoramiento", "mejor": "mejoramiento", "rep": "reposicion", "repos": "reposicion",
         "const": "construccion", "constr": "construccion", "pte": "puente", "ptes": "puentes", "reg": "region",
         "ind": "indigena", "indig": "indigena", "pav": "pavimentacion", "infraest": "infraestructura",
         "insfraest": "infraestructura", "prot": "proteccion", "cbi": "camino basico", "cb": "camino basico",
         "cg": "conservacion global", "cc": "caminos", "ccbb": "caminos basicos", "ns": "", "pu": "",
         "pta": "punta", "sta": "santa", "sto": "santo", "elem": "elementos", "lga": "laguna"}
GENERICAS = set("""conservacion mejoramiento reposicion construccion camino caminos basico basicos intermedio ruta rutas
region regional comuna comunas sector sectores etapa global mixto mixta red vial viales seguridad elementos obra obras
puente puentes infraestructura portuaria portuario defensa defensas fluvial fluviales riego agua potable rural apr
pavimentacion acceso accesos mantencion programa ano anos varios varias diversas diversos provincia km tramo tramos
indigena indigenas proteccion ribera rio caleta caletas borde costero normalizacion habilitacion ampliacion reparacion
edificio sistema obras mop direccion vialidad arquitectura hidraulicas territorio contrato servicio servicios
saneamiento canal canales evacuacion aguas lluvias colector colectores escuela liceo colegio prov provincial
arica parinacota tarapaca antofagasta atacama coquimbo valparaiso metropolitana santiago ohiggins libertador maule nuble
biobio araucania rios lagos aysen magallanes antartica chiloe llanquihue osorno palena cautin malleco arauco concepcion
cachapoal colchagua cardenal caro curico talca linares cauquenes diguillin itata punilla elqui limari choapa""".split())
STOP = set("de del la las el los y en a para por con al sin e o".split())
ROMANO = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}


def expandir(s):
    s = norm(s)
    s = PAL.sub(" ", s)
    s = re.sub(r"[^a-z0-9\- ]", " ", s)
    toks = []
    for t in s.replace("-", " - ").split():
        toks.extend(ABREV.get(t, t).split())
    return toks


def codigos(s):
    """Numeros de ruta: N-683, T345, Ruta 683 -> {'683'}. Se comparan solo por el numero."""
    n = norm(s)
    out = set(b for a, b in re.findall(r"\b([a-z])\s*-\s*(\d{1,4})\b", n))
    out |= set(b for a, b in re.findall(r"\b([a-z])(\d{2,4})\b", n))
    out |= set(re.findall(r"\bruta\s+(\d{1,4})\b", n))
    return out


def etapas(s):
    n = norm(s)
    out = set()
    for m in re.findall(r"etapa\s*([ivx]+|\d+)\b", n):
        out.add(ROMANO.get(m, m if not m.isdigit() else int(m)))
    m = re.search(r"\b([ivx]{1,4})\s*$", n.strip(" .,"))
    if m and m.group(1) in ROMANO:
        out.add(ROMANO[m.group(1)])
    return set(int(x) if str(x).isdigit() else x for x in out)


def texto(s):
    return " ".join(t for t in expandir(s) if t != "-" and t not in STOP)


def distintivas(s):
    return set(t for t in expandir(s) if t != "-" and t not in STOP and t not in GENERICAS and len(t) >= 3
               and not t.isdigit())


def fecha(s):
    try:
        y, m, d = s[:10].split("-")
        return date(int(y), int(m), int(d))
    except Exception:
        return None


def reg(s):
    return norm(s).strip()


for r in rows:
    r["MontoEstimado"] = float(r["MontoEstimado"]) if r["MontoEstimado"] not in ("", "None") else None
    r["monto_adjudicado"] = float(r["monto_adjudicado"])
    r["anio"] = r["FechaPublicacion"][:4]
    r["_cod"] = codigos(r["Nombre"]); r["_eta"] = etapas(r["Nombre"])
    r["_txt"] = texto(r["Nombre"]); r["_dis"] = distintivas(r["Nombre"])

orig = [r for r in rows if r["Estado"] == "Adjudicada" and "2019" <= r["anio"] <= "2024"]
seg = [r for r in rows if PAL.search(norm(r["Nombre"])) and not EXCLUIR.search(norm(r["Nombre"]))]
print("Originales adjudicadas 2019-2024:", len(orig), "| licitaciones de terminación 2019-2025:", len(seg),
      dict(collections.Counter(r["anio"] for r in seg)))

por_org = collections.defaultdict(list)
for o in orig:
    por_org[o["CodigoOrganismo"]].append(o)

cands = []
for s in seg:
    fs = fecha(s["FechaPublicacion"])
    for o in por_org[s["CodigoOrganismo"]]:
        if o["CodigoExterno"] == s["CodigoExterno"]:
            continue
        seq = difflib.SequenceMatcher(None, s["_txt"], o["_txt"]).ratio()
        inter = s["_dis"] & o["_dis"]
        ov = len(inter) / min(len(s["_dis"]), len(o["_dis"])) if s["_dis"] and o["_dis"] else 0.0
        cod_comun = s["_cod"] & o["_cod"]
        if seq < 0.45 and not cod_comun and ov < 0.5:
            continue  # ni parecido: no se guarda
        motivo = []
        fo = fecha(o["FechaAdjudicacion"]) or fecha(o["FechaPublicacion"])
        if not (fs and fo):
            motivo.append("sin fecha")
        elif (fs - fo).days < MIN_DIAS:
            motivo.append(f"terminacion {(fs - fo).days} dias despues de adjudicar")
        if reg(s["RegionUnidad"]) != reg(o["RegionUnidad"]):
            motivo.append("otra region")
        if s["_cod"] and o["_cod"] and not cod_comun:
            motivo.append("codigos de ruta distintos")
        if s["_eta"] and o["_eta"] and not (s["_eta"] & o["_eta"]):
            motivo.append("etapas distintas")
        if len(inter) < 2 and not cod_comun:
            motivo.append("menos de 2 palabras distintivas en comun y sin codigo de ruta comun")
        punt = 0.5 * seq + 0.5 * ov + (0.2 if cod_comun else 0.0)
        cands.append({"s": s, "o": o, "seq": seq, "ov": ov, "cod": cod_comun, "inter": inter, "punt": punt,
                      "motivo": "; ".join(motivo)})

# un original por terminacion: mejor puntaje entre los que pasan las reglas duras
mejor = {}
for c in cands:
    if c["motivo"] or c["punt"] < UMBRAL:
        continue
    k = c["s"]["CodigoExterno"]
    mejor.setdefault(k, []).append(c)
asignados = []
for k, cs in mejor.items():
    cs.sort(key=lambda c: -c["punt"])
    empate = len(cs) > 1 and cs[1]["punt"] >= cs[0]["punt"] - 0.02
    cs[0]["elegido"] = "si (empate con otro original)" if empate else "si"
    asignados.append(cs[0])
for c in cands:
    c.setdefault("elegido", "")
con = {}
for c in asignados:
    con.setdefault(c["o"]["CodigoExterno"], []).append(c)

with open(os.path.join(D, "paso4_v2_pares_para_revisar.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["elegido", "puntaje", "similitud_texto", "coincidencia_distintivas", "codigos_ruta_comunes",
                "palabras_comunes", "motivo_rechazo", "original_codigo", "original_fecha_adjudicacion", "region",
                "unidad", "original_nombre", "original_rut_adjudicados", "original_proveedores", "termino_codigo",
                "termino_fecha_publicacion", "termino_estado", "termino_nombre"])
    for c in sorted(cands, key=lambda c: (c["elegido"] == "", c["motivo"] != "", -c["punt"])):
        o, s = c["o"], c["s"]
        w.writerow([c["elegido"], round(c["punt"], 3), round(c["seq"], 3), round(c["ov"], 3), " ".join(sorted(c["cod"])),
                    " ".join(sorted(c["inter"])), c["motivo"], o["CodigoExterno"], o["FechaAdjudicacion"],
                    o["RegionUnidad"].strip(), o["NombreUnidad"], o["Nombre"], o["rut_adjudicados"],
                    o["nombre_adjudicados"], s["CodigoExterno"], s["FechaPublicacion"], s["Estado"], s["Nombre"]])
print("Pares candidatos guardados:", len(cands), "| terminaciones asignadas a un original:", len(asignados),
      "| con empate:", sum(1 for c in asignados if "empate" in c["elegido"]),
      "| originales con término:", len(con), "| terminaciones sin original encontrado:", len(seg) - len(asignados))
print("Motivos de rechazo (pares con puntaje >= umbral):",
      dict(collections.Counter(m for c in cands if c["punt"] >= UMBRAL for m in c["motivo"].split("; ") if m)))

# ---- Paso 5 v2
G = ["bajo 1", "entre 1 y 1,2", "sobre 1,2"]


def grupo(x):
    return "bajo 1" if x < 1 else ("entre 1 y 1,2" if x <= 1.2 else "sobre 1,2")


def cifras(v):
    s = ("%.15g" % v).replace(".", "").lstrip("0").rstrip("0")
    return len(s)


val = [r for r in orig if r["MontoEstimado"] and r["MontoEstimado"] > 0 and r["monto_adjudicado"] > 1]
for r in val:
    r["razon"] = r["monto_adjudicado"] / r["MontoEstimado"]; r["grupo"] = grupo(r["razon"])


def tabla(filas, titulo):
    out = [[titulo, "", "", "", ""]]
    cnt = {}
    for k in G:
        g = [r for r in filas if r["grupo"] == k]
        a = sum(1 for r in g if r["CodigoExterno"] in con); b = len(g) - a
        cnt[k] = (a, b)
        out.append([k, len(g), a, f"{a / len(g) * 100:.2f}%", round(a / b, 4) if b else ""])
    (a, b), (c, d) = cnt["sobre 1,2"], cnt["bajo 1"]
    if min(a, b, c, d) == 0:
        out.append(["odds ratio sobre 1,2 vs bajo 1", "no calculable (celda en cero)", "", "", f"celdas {a},{b},{c},{d}"])
    else:
        o = (a / b) / (c / d); se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
        out.append(["odds ratio sobre 1,2 vs bajo 1", round(o, 3), "IC95% Woolf (referencia)",
                    f"{math.exp(math.log(o) - 1.96 * se):.3f} a {math.exp(math.log(o) + 1.96 * se):.3f}",
                    f"celdas {a},{b},{c},{d}"])
    for x in out:
        print(x)
    return out


print("\nPaso 5 v2 (originales 2019-2024 con razón calculable):", len(val))
t1 = tabla(val, "Todas las originales con razón calculable")
limpias = [r for r in val if cifras(r["MontoEstimado"]) >= 3 and 0.3 <= r["razon"] <= 3]
print("\nSensibilidad: MontoEstimado con 3+ cifras significativas y razón entre 0,3 y 3:", len(limpias))
t2 = tabla(limpias, "Solo presupuesto no redondeado y razon 0,3-3")
sin_empate = {k for k, cs in con.items() if all("empate" not in c["elegido"] for c in cs)}
print("\nPor año de publicación del original: [año, originales con razón, con término]")
pa = []
for y in sorted(set(r["anio"] for r in val)):
    g = [r for r in val if r["anio"] == y]
    pa.append([y, len(g), sum(1 for r in g if r["CodigoExterno"] in con)]); print(pa[-1])
with open(os.path.join(D, "paso5_v2_resultado.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["grupo", "licitaciones", "con_termino", "tasa", "odds"]); w.writerows(t1 + t2)
    w.writerow([]); w.writerow(["anio_original", "originales_con_razon", "con_termino"]); w.writerows(pa)

# ---- Paso 6 v2
ruts = collections.OrderedDict()
for r in val:
    if r["CodigoExterno"] in con:
        for rut, nom in zip(r["rut_adjudicados"].split("|"), r["nombre_adjudicados"].split("|")):
            ruts.setdefault(rut, [nom, []])[1].append(f'{r["CodigoExterno"]} ({r["grupo"]})')
with open(os.path.join(D, "paso6_v2_rut_contratos_con_termino.csv"), "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(["rut", "nombre_proveedor", "n_licitaciones_con_termino", "licitaciones"])
    for k, v in sorted(ruts.items(), key=lambda kv: -len(kv[1][1])):
        w.writerow([k, v[0], len(v[1]), "|".join(v[1])])
print("\nPaso 6 v2: RUT adjudicados en originales con término:", len(ruts))
