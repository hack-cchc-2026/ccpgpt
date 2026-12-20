"""Mide, con licitaciones que los perfiles no vieron, la propuesta de competidores y los perfiles de precio.

Aprende hasta ``CORTE`` y prueba con las publicadas después. Necesita las ofertas individuales, que no se publican
(``python -m extractor.ofertas``). ``construir_competidores`` guarda el resultado en los metadatos de la base, y de ahí lo
leen la herramienta y las pruebas. Los pesos de ``puntaje`` se fijaron antes, con 2019-2024: no se ajustan con esta prueba.

Uso: python -m agente.datos.validar_candidatos
"""
import bisect
import collections
import itertools
import json
import math
import statistics

from agente.datos.construir_competidores import _norm_texto, cargar, construir_empresas, ofertas_comparables, seudonimizar_personas
from agente.reglas.candidatos_competencia import LIMITE, proponer_entre

CORTE = 2024
MIN_PREVIAS = 3              # ofertas previas con rivales para considerar conocida a una empresa


def medir(lics: dict, ofertas: list[dict], corte: int = CORTE, limite: int = LIMITE, hasta: int | None = None) -> dict[str, dict]:
    """{grupo: {licitaciones, acierto_pct, con_alguna_pct}} con las mismas fichas y la misma función que usa la herramienta."""
    fichas = seudonimizar_personas(construir_empresas(lics, ofertas, corte)[0])
    oferentes = collections.defaultdict(set)
    for o in ofertas:
        oferentes[o["codigo"]].add(o["rut"])
    memo: dict[tuple, set] = {}
    cuenta = collections.defaultdict(collections.Counter)
    for cod, reales in oferentes.items():
        lic = lics[cod]
        if lic["anio"] <= corte or (hasta and lic["anio"] > hasta):
            continue
        grupo = "mop_o1" if lic["mop"] and lic["tipo"] == "O1" else \
            "municipalidades" if not lic["mop"] and "municipalidad" in _norm_texto(lic["organismo"]) else None
        if not grupo:
            continue
        clave = lic["organismo"], lic["region"]
        if clave not in memo:
            memo[clave] = {x["rut"] for x in proponer_entre(fichas, [clave[0]], clave[1], limite=limite)}
        aciertos = len(reales & memo[clave])
        cuenta[grupo].update(licitaciones=1, aciertos=aciertos, propuestas=len(memo[clave]), con_alguna=aciertos > 0)
    return {g: {"licitaciones": c["licitaciones"], "acierto_pct": round(100 * c["aciertos"] / max(1, c["propuestas"]), 1),
                "con_alguna_pct": round(100 * c["con_alguna"] / c["licitaciones"], 1)} for g, c in sorted(cuenta.items())}


def _auc(positivos: list[float], negativos: list[float]) -> float | None:
    if not positivos or not negativos:
        return None
    orden = sorted(negativos)
    suma = sum((bisect.bisect_left(orden, x) + bisect.bisect_right(orden, x)) / 2 for x in positivos)
    return round(suma / len(positivos) / len(negativos), 3)


def medir_precios(lics: dict, ofertas: list[dict], corte: int = CORTE, hasta: int | None = None) -> dict:
    """Cuánto anticipa el historial de precios de cada empresa lo que ofertó después en obras O1 del MOP."""
    fichas, _ = construir_empresas(lics, ofertas, corte)
    conocida = {r: f for r, f in fichas.items() if f["n_con_rivales"] >= MIN_PREVIAS}
    total = conocidas = 0
    duelos, duelos_8 = [0, 0], [0, 0]
    futuros = collections.defaultdict(list)
    auc: dict[tuple[str, int], list[float]] = collections.defaultdict(list)
    for cod, lista in ofertas_comparables(ofertas).items():
        lic = lics[cod]
        if lic["anio"] <= corte or (hasta and lic["anio"] > hasta) or not lic["mop"] or lic["tipo"] != "O1":
            continue
        total += len(lista)
        conocidas += sum(o["rut"] in conocida for o in lista)
        if len(lista) < 2:
            continue
        logs = {o["rut"]: math.log(o["valor"]) for o in lista}
        suma = sum(logs.values())
        for rut, v in logs.items():
            futuros[rut].append(v - (suma - v) / (len(logs) - 1))
        for a, b in itertools.combinations([r for r in logs if r in conocida], 2):
            brecha = conocida[a]["eb_sesgo_vs_rivales_pct"] - conocida[b]["eb_sesgo_vs_rivales_pct"]
            if brecha and logs[a] != logs[b]:
                acierta = (brecha < 0) == (logs[a] < logs[b])
                duelos[0] += acierta
                duelos[1] += 1
                if abs(brecha) >= 8:
                    duelos_8[0] += acierta
                    duelos_8[1] += 1
        if lic["estado"] == "Adjudicada" and lic["presupuesto"]:
            for o in lista:
                rivales = [fichas[r]["eb_ratio_oficial"] for r in logs if r != o["rut"] and r in conocida]
                if rivales:
                    propia, gana = logs[o["rut"]] - math.log(lic["presupuesto"]), int(o["seleccionada"])
                    auc["precio", gana].append(-propia)
                    auc["minimo", gana].append(math.log(min(rivales)) - propia)
    # Solo empresas frecuentes en ambos períodos: con pocas ofertas, la correlación mide azar
    pares = [(conocida[r]["eb_sesgo_vs_rivales_pct"], statistics.fmean(v)) for r, v in futuros.items()
             if r in conocida and conocida[r]["n_con_rivales"] >= 10 and len(v) >= 5]
    pct = lambda x: round(100 * x[0] / x[1], 1) if x[1] else None  # noqa: E731
    return {"cobertura_ofertas_futuras_pct": pct((conocidas, total)),
            "correlacion_sesgo_futuro_r": round(statistics.correlation(*zip(*pares)), 2) if len(pares) > 2 else None,
            "acierto_duelo_cara_a_cara_pct": pct(duelos), "acierto_duelo_brecha_8pct": pct(duelos_8),
            "auc_solo_precio": _auc(auc["precio", 1], auc["precio", 0]),
            "auc_con_minimo_historico_rivales": _auc(auc["minimo", 1], auc["minimo", 0]),
            "n_ofertas_prueba": total, "n_duelos": duelos[1], "n_empresas_correlacion": len(pares)}


def sigma_choque_obra(lics: dict, ofertas: list[dict]) -> float | None:
    """Cuánto se mueven juntas las ofertas de una misma obra O1 del MOP respecto de su presupuesto.

    A cada razón (en logaritmo) se le resta la habitual de la empresa; lo que comparten las ofertas de una misma obra
    sale de un análisis de varianza de un factor."""
    fichas, _ = construir_empresas(lics, ofertas)
    grupos = []
    for cod, lista in ofertas_comparables(ofertas).items():
        lic = lics[cod]
        if not lic["mop"] or lic["tipo"] != "O1" or not lic["presupuesto"]:
            continue
        g = [math.log(o["valor"] / lic["presupuesto"]) - math.log(fichas[o["rut"]]["eb_ratio_oficial"]) for o in lista
             if o["rut"] in fichas and fichas[o["rut"]]["n_oficial"] >= MIN_PREVIAS
             and 0.4 <= o["valor"] / lic["presupuesto"] <= 2.5]
        if len(g) >= 2:
            grupos.append(g)
    n, k = sum(map(len, grupos)), len(grupos)
    if k < 30:
        return None
    media = sum(map(sum, grupos)) / n
    dentro = sum((x - statistics.fmean(g)) ** 2 for g in grupos for x in g) / (n - k)
    entre = sum(len(g) * (statistics.fmean(g) - media) ** 2 for g in grupos) / (k - 1)
    return round(math.sqrt(max(0.0, (entre - dentro) / ((n - sum(len(g) ** 2 for g in grupos) / n) / (k - 1)))), 4)


def medir_todo(lics: dict, ofertas: list[dict]) -> dict:
    """Lo que va a los metadatos de la base."""
    anios = [lic["anio"] for lic in lics.values()]
    periodos = {"entrenamiento": f"{min(anios)}-{CORTE}", "prueba": f"{CORTE + 1}-{max(anios)}"}
    return {"sigma_choque_obra": sigma_choque_obra(lics, ofertas),
            "validacion_out_of_time_mop_o1": {**periodos, **medir_precios(lics, ofertas)},
            "validacion_candidatos": {**periodos, **medir(lics, ofertas)}}


if __name__ == "__main__":
    print(json.dumps(medir_todo(*cargar()), ensure_ascii=False, indent=1))
