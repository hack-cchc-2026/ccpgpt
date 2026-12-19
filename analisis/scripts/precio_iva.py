"""Recalcula la comparación de precio (oferta más barata / presupuesto) corrigiendo el IVA.

- El MOP fija el presupuesto sin IVA (DS MOP 75, definiciones 23 y 24).
- JUNJI y los municipios lo fijan con IVA (actas y fichas leídas en Mercado Público).
- Las ofertas se registran casi siempre netas; las que dicen "con IVA" en su texto se pasan a neto.

Uso: python3 scripts/precio_iva.py salida/   (necesita salida/iva_ofertas.csv de scripts/iva.py)
Escribe salida/precio_iva.json.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

from cuello import cargar, estandarizar

IVA = 1.19


def grupo(r):
    o = str(r.NombreOrganismo)
    if "JARDINES" in o:
        return "JUNJI"
    if "MINISTERIO DE OBRAS PUBLICAS" in o:
        return "MOP"
    if r.sector == "Obras Públicas":
        return "Serviu y Minvu"
    if "Municip" in str(r.sector):
        return "Municipios"
    return "Resto"


def ratios(lic, of, io, serviu_con_iva):
    o = of.merge(io, on=["CodigoExterno", "RutProveedor"], how="left")
    o = o[(o.estado_oferta == "Aceptada") & (o.valor_ofertado > 0)].copy()
    o["neto"] = np.where(o.iva_oferta == "con_iva", o.valor_ofertado / IVA, o.valor_ofertado)
    lic = lic.merge(o.groupby("CodigoExterno").neto.min().rename("min_neto").reset_index(), on="CodigoExterno",
                    how="left")
    con_iva = lic.g.isin(["JUNJI", "Municipios", "Resto"]) | ((lic.g == "Serviu y Minvu") & serviu_con_iva)
    lic["presupuesto_neto"] = np.where(con_iva, lic.MontoEstimado / IVA, lic.MontoEstimado)
    r = lic.min_neto / lic.presupuesto_neto
    lic["ratio"] = r.where(r.between(0.2, 5))
    lic["sobre"] = (lic.ratio > 1).where(lic.ratio.notna()) * 100.0
    return lic


def ic90(x, n=2000, seed=1):
    x = x.dropna().to_numpy()
    rng = np.random.default_rng(seed)
    b = [rng.choice(x, len(x)).mean() for _ in range(n)]
    return [round(float(np.percentile(b, 5)), 1), round(float(np.percentile(b, 95)), 1)]


def main(d):
    lic, of = cargar(d)
    io = pd.read_csv(os.path.join(d, "iva_ofertas.csv"))
    lic["g"] = lic.apply(grupo, axis=1)
    res = {}
    for esc, serviu in [("serviu_sin_iva", False), ("serviu_con_iva", True)]:
        x = ratios(lic, of, io, serviu)
        r = {"todas": {"pct_sobre": estandarizar(x, "sobre"), "mediana": estandarizar(x, "ratio", "median"),
                       "ic90_pct_sobre_terminacion": ic90(x[x.term].sobre)}}
        for g, y in x.groupby("g"):
            if y.term.sum() >= 5:
                r[g] = {"pct_sobre": estandarizar(y, "sobre"), "mediana": estandarizar(y, "ratio", "median")}
        res[esc] = r
    res["casos_terminacion_por_grupo"] = lic[lic.term].g.value_counts().to_dict()
    with open(os.path.join(d, "precio_iva.json"), "w") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
