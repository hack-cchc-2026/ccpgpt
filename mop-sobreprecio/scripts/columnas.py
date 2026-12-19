"""Muestra las columnas de un zip mensual de ChileCompra y valores de ejemplo de las pedidas."""
import sys, zipfile, io, csv, collections
z = zipfile.ZipFile(sys.argv[1]); name = z.namelist()[0]
f = io.TextIOWrapper(z.open(name), encoding="latin-1", newline="")
r = csv.reader(f, delimiter=";")
hdr = next(r)
print(name, "-", len(hdr), "columnas:"); print(", ".join(hdr))
idx = {c: i for i, c in enumerate(hdr)}
want = ["CodigoExterno","CodigoOrganismo","NombreOrganismo","sector","Nombre","Tipo","Tipo de Adquisicion","Obras",
        "CodigoProductoONU","Rubro1","MontoEstimado","Estado","MontoLineaAdjudica","RutProveedor","NombreProveedor",
        "Oferta seleccionada","FechaAdjudicacion"]
print("\nfaltan:", [c for c in want if c not in idx])
ex = {c: collections.Counter() for c in want}
for n, row in enumerate(r):
    if len(row) != len(hdr): continue
    for c in want: ex[c][row[idx[c]][:60]] += 1
    if n > 60000: break
for c in want: print(f"\n{c}: {ex[c].most_common(4)}")
