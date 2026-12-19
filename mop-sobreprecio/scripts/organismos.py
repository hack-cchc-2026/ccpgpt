"""Lista organismos del sector Obras Publicas (o con MOP/Direccion en el nombre) en un zip mensual."""
import sys, zipfile, io, csv, collections
for p in sys.argv[1:]:
    z = zipfile.ZipFile(p); f = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="")
    r = csv.reader(f, delimiter=";"); h = next(r); i = {name: k for k, name in enumerate(h)}
    c = collections.Counter(); seen = set()
    for row in r:
        if len(row) != len(h): continue
        org, sec, cod = row[i["NombreOrganismo"]], row[i["sector"]], row[i["CodigoExterno"]]
        if (sec == "Obras Públicas" or "MOP" in org.upper() or "OBRAS P" in org.upper()) and (cod, org) not in seen:
            seen.add((cod, org)); c[(row[i["CodigoOrganismo"]], org, sec, row[i["Obras"]], row[i["Tipo"]])] += 1
    print("==", p.split("/")[-1])
    agg = collections.Counter()
    for (co, org, sec, ob, ti), n in c.items(): agg[(co, org, sec)] += n
    for k, n in agg.most_common(40): print(n, k)
    tot = collections.Counter()
    for (co, org, sec, ob, ti), n in c.items(): tot[(ob, ti)] += n
    print("por Obras,Tipo:", tot.most_common(12))
