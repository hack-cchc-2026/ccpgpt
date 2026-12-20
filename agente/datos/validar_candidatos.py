"""Mide cuánto acierta la propuesta de competidores: aprende con 2019-2022 y prueba con 2023-2024 (obras MOP O1).

Uso: .venv/bin/python -m agente.datos.validar_candidatos     (usa las salidas seudonimizadas del repositorio)
"""
import collections
import csv
import heapq
from pathlib import Path

from agente.reglas.candidatos_competencia import LIMITE, puntaje, sector

DIR = Path(__file__).resolve().parents[2] / "mop-sobreprecio" / "salida" / "v2"
CORTE = 2022


def medir(limite: int = LIMITE) -> dict:
    with (DIR / "licitaciones_obras_mop.csv").open(encoding="utf-8", newline="") as f:
        lics = {r["CodigoExterno"]: (r["NombreUnidad"].strip(), r["RegionUnidad"].strip(), int(r["FechaPublicacion"][:4]), r["Tipo"])
                for r in csv.DictReader(f)}
    oferentes = collections.defaultdict(set)
    with (DIR / "ofertas_obras_mop.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["CodigoExterno"] in lics:
                oferentes[r["CodigoExterno"]].add(r["RutProveedor"])
    hist = {}
    for cod, empresas in oferentes.items():
        unidad, region, anio, _ = lics[cod]
        if anio > CORTE:
            continue
        for e in empresas:
            h = hist.setdefault(e, {"n": 0, "u": collections.Counter(), "r": collections.Counter(), "a": 0})
            h["n"] += 1
            h["u"][unidad] += 1
            h["r"][region] += 1
            h["a"] = max(h["a"], anio)
    # como en la base: al menos 2 ofertas, y sin personas naturales
    fichas = [(e, [x for x, _ in h["u"].most_common(3)], [x for x, _ in h["r"].most_common(3)], h["n"], h["a"])
              for e, h in hist.items() if h["n"] >= 2 and not e.startswith("N-")]
    pos = lambda x, lista: lista.index(x) if x in lista else None  # noqa: E731
    afin = lambda u, propias: sum(sector(x) == sector(u) for x in propias) / len(propias) if sector(u) else 1.0  # noqa: E731
    memo, n, aciertos, propuestas, con_alguna = {}, 0, 0, 0, 0
    for cod, reales in oferentes.items():
        unidad, region, anio, tipo = lics[cod]
        if anio <= CORTE or anio > 2024 or tipo != "O1":
            continue
        if (unidad, region) not in memo:
            memo[unidad, region] = [e for p, e in heapq.nlargest(limite, (
                (puntaje(pos(unidad, u), pos(region, r), afin(unidad, u), k, CORTE - a), e) for e, u, r, k, a in fichas)) if p]
        lista = memo[unidad, region]
        a = len(reales.intersection(lista))
        n, aciertos, propuestas, con_alguna = n + 1, aciertos + a, propuestas + len(lista), con_alguna + (a > 0)
    return {"licitaciones": n, "acierto_pct": round(100 * aciertos / propuestas, 1), "con_alguna_pct": round(100 * con_alguna / n, 1)}


if __name__ == "__main__":
    print(medir())
