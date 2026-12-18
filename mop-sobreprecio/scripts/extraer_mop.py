"""Paso 2: extrae licitaciones de obras del MOP desde los zip mensuales de ChileCompra (lic-da).

Uso: python3 -I extraer_mop.py CARPETA_DATOS CARPETA_SALIDA

Lee los CSV directamente desde cada zip (no los descomprime en disco). Una fila del CSV es
licitacion x item x oferta. Columnas usadas, verificadas en lic_2021-3.csv:
  CodigoExterno, CodigoOrganismo, NombreOrganismo, NombreUnidad, RegionUnidad, Nombre, Tipo, Obras,
  CodigoProductoONU, MontoEstimado, Estado, FechaPublicacion, FechaAdjudicacion, RutProveedor,
  NombreProveedor, Oferta seleccionada, MontoLineaAdjudica.

MOP: NombreOrganismo que empieza con "MINISTERIO DE OBRAS PUBLICAS" o "MOP " (se excluye la
Direccion General de Concesiones). Obras: Obras = 2 o CodigoProductoONU que empieza con 72.
Guarda TODAS las licitaciones de obra MOP (cualquier estado), porque una licitacion de termino puede
quedar desierta; el universo de originales (adjudicadas) se filtra en el analisis.
"""
import sys, os, glob, zipfile, io, csv, re

COLS = ["CodigoExterno", "CodigoOrganismo", "NombreOrganismo", "NombreUnidad", "RegionUnidad", "Nombre", "Tipo",
        "Obras", "CodigoProductoONU", "MontoEstimado", "Estado", "FechaPublicacion", "FechaAdjudicacion",
        "RutProveedor", "NombreProveedor", "Oferta seleccionada", "MontoLineaAdjudica", "Correlativo"]


def es_mop(nombre_org):
    n = nombre_org.upper().strip()
    if "CONCESIONES" in n:
        return False
    return n.startswith("MINISTERIO DE OBRAS PUBLICAS") or n.startswith("MOP ")


def num(s):
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def main(ddir, out):
    lic = {}
    orgs = {}
    malas = 0
    files = sorted(glob.glob(os.path.join(ddir, "*.zip")))
    for p in files:
        z = zipfile.ZipFile(p)
        f = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="")
        r = csv.reader(f, delimiter=";")
        h = next(r)
        ix = {c: h.index(c) for c in COLS}
        nmop = 0
        for row in r:
            if len(row) != len(h):
                malas += 1
                continue
            org = row[ix["NombreOrganismo"]]
            if not es_mop(org):
                continue
            obras = row[ix["Obras"]] == "2"
            r72 = row[ix["CodigoProductoONU"]].startswith("72")
            if not (obras or r72):
                continue
            cod = row[ix["CodigoExterno"]]
            orgs[(row[ix["CodigoOrganismo"]], org)] = orgs.get((row[ix["CodigoOrganismo"]], org), 0) + 1
            d = lic.get(cod)
            if d is None:
                nmop += 1
                d = lic[cod] = {c: row[ix[c]] for c in ["CodigoExterno", "CodigoOrganismo", "NombreOrganismo",
                                                         "NombreUnidad", "RegionUnidad", "Nombre", "Tipo", "Estado",
                                                         "FechaPublicacion", "FechaAdjudicacion"]}
                d["MontoEstimado_txt"] = row[ix["MontoEstimado"]]
                d["MontoEstimado"] = num(row[ix["MontoEstimado"]])
                d["obras2"] = False; d["rubro72"] = False
                d["monto_adjudicado"] = 0.0; d["lineas_sel"] = set(); d["adj"] = {}; d["oferentes"] = set()
                d["archivo"] = os.path.basename(p)
            d["obras2"] |= obras; d["rubro72"] |= r72
            rut = row[ix["RutProveedor"]]
            if rut:
                d["oferentes"].add(rut)
            if row[ix["Oferta seleccionada"]] == "Seleccionada":
                key = (row[ix["Correlativo"]], rut)
                if key not in d["lineas_sel"]:
                    d["lineas_sel"].add(key)
                    d["monto_adjudicado"] += num(row[ix["MontoLineaAdjudica"]]) or 0.0
                    d["adj"][rut] = row[ix["NombreProveedor"]]
        print(os.path.basename(p), "licitaciones de obra MOP nuevas:", nmop, flush=True)
    os.makedirs(out, exist_ok=True)
    campos = ["CodigoExterno", "CodigoOrganismo", "NombreOrganismo", "NombreUnidad", "RegionUnidad", "Nombre", "Tipo",
              "Estado", "FechaPublicacion", "FechaAdjudicacion", "MontoEstimado_txt", "MontoEstimado",
              "monto_adjudicado", "n_lineas_adjudicadas", "n_oferentes", "obras2", "rubro72",
              "rut_adjudicados", "nombre_adjudicados", "archivo"]
    with open(os.path.join(out, "licitaciones_obras_mop.csv"), "w", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(campos)
        for d in lic.values():
            w.writerow([d["CodigoExterno"], d["CodigoOrganismo"], d["NombreOrganismo"], d["NombreUnidad"],
                        d["RegionUnidad"], d["Nombre"], d["Tipo"], d["Estado"], d["FechaPublicacion"],
                        d["FechaAdjudicacion"], d["MontoEstimado_txt"], d["MontoEstimado"], d["monto_adjudicado"],
                        len(d["lineas_sel"]), len(d["oferentes"]), d["obras2"], d["rubro72"],
                        "|".join(d["adj"].keys()), "|".join(d["adj"].values()), d["archivo"]])
    with open(os.path.join(out, "organismos_mop.csv"), "w", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo); w.writerow(["CodigoOrganismo", "NombreOrganismo", "filas"])
        for (c, n), k in sorted(orgs.items()):
            w.writerow([c, n, k])
    print("archivos", len(files), "licitaciones de obra MOP", len(lic), "filas con columnas mal formadas", malas)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
