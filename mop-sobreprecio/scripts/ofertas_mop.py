"""Ofertas de las licitaciones de obra MOP (para probar si las desiertas tenian ofertas sobre el presupuesto).

Uso: python3 -I ofertas_mop.py CARPETA_DATOS LICITACIONES_CSV SALIDA_CSV
Lee los zip mensuales de ChileCompra (solo 2019-2024) y, para las licitaciones de LICITACIONES_CSV,
guarda una fila por licitacion x proveedor: monto ofertado (suma de "Valor Total Ofertado" de sus lineas),
si la oferta fue aceptada (Estado Oferta) y si fue seleccionada.
"""
import sys, os, glob, zipfile, io, csv

ddir, lic_csv, out = sys.argv[1:4]
cods = {r["CodigoExterno"] for r in csv.DictReader(open(lic_csv, encoding="utf-8"))}
acc = {}
for p in sorted(glob.glob(os.path.join(ddir, "*.zip"))):
    if not ("2019" <= os.path.basename(p)[:4] <= "2024"):
        continue
    z = zipfile.ZipFile(p)
    f = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="")
    r = csv.reader(f, delimiter=";"); h = next(r)
    ix = {c: h.index(c) for c in ["CodigoExterno", "RutProveedor", "Valor Total Ofertado", "Estado Oferta",
                                  "Oferta seleccionada", "Correlativo"]}
    for row in r:
        if len(row) != len(h) or row[ix["CodigoExterno"]] not in cods or not row[ix["RutProveedor"]]:
            continue
        k = (row[ix["CodigoExterno"]], row[ix["RutProveedor"]])
        d = acc.setdefault(k, {"valor": 0.0, "lineas": set(), "aceptada": False, "seleccionada": False})
        lin = row[ix["Correlativo"]]
        if lin not in d["lineas"]:
            d["lineas"].add(lin)
            try:
                d["valor"] += float(row[ix["Valor Total Ofertado"]].replace(",", "."))
            except ValueError:
                pass
        d["aceptada"] |= row[ix["Estado Oferta"]] == "Aceptada"
        d["seleccionada"] |= row[ix["Oferta seleccionada"]] == "Seleccionada"
    print(os.path.basename(p), len(acc), flush=True)
with open(out, "w", encoding="utf-8", newline="") as fo:
    w = csv.writer(fo); w.writerow(["CodigoExterno", "RutProveedor", "valor_ofertado", "n_lineas", "aceptada", "seleccionada"])
    for (c, rut), d in acc.items():
        w.writerow([c, rut, d["valor"], len(d["lineas"]), d["aceptada"], d["seleccionada"]])
print("ofertas:", len(acc))
