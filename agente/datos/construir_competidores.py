"""Construye la base local compacta de perfiles históricos de competidores en obra pública.

Lee ``estado/masivo/ofertas_obras.sqlite``, que arma ``extractor/ofertas.py`` desde los CSV mensuales de ChileCompra:
una fila por licitación y proveedor, de todos los organismos y con el mismo criterio para todos. Genera
``agente/datos/competidores_mop.json``.

- **Universo:** licitaciones marcadas como obra (``Obras = 2``). Entran las empresas con 2 ofertas o más.
- **Presupuesto oficial:** ``MontoEstimado`` solo si ``VisibilidadMonto = 1``. La excepción son las O1, que nunca lo marcan
  visible: se usa, salvo que sea igual a lo adjudicado.
- **Razón contra el presupuesto:** manda la de las O1 del MOP. En los demás organismos el presupuesto suele traer IVA y las
  ofertas no, así que ambas razones no se mezclan en una misma empresa.

El repositorio es público: antes de escribir, ``seudonimizar_personas`` reemplaza el RUT y el nombre de toda
persona natural por un código (Ley 19.628), y ``main`` se niega a escribir si quedara alguno.

Uso (``python -m extractor.ofertas`` baja los datos y llama a este paso):
    python -m agente.datos.construir_competidores
"""
from __future__ import annotations

import collections
import json
import math
import os
import re
import sqlite3
import statistics
import unicodedata
from pathlib import Path

DIR_DATOS = Path(__file__).resolve().parent
RAIZ_REPO = DIR_DATOS.parent.parent
SALIDA_COMPETIDORES = DIR_DATOS / "competidores_mop.json"
ARCHIVO_OFERTAS = "ofertas_obras.sqlite"

PRIOR_M = 5.0
MIN_OFERTAS = 2
MAX_RECIENTES = 3            # adjudicaciones por empresa que caben sin inflar el archivo
ANIOS_RECIENTES = 2
MONEDAS = {"Peso Chileno": "CLP", "Unidad de Fomento": "CLF", "Dolar": "USD", "Moneda revisar": "UTM", "Euro": "EUR"}
MIN_RATIO_OFICIAL = 0.40
MAX_RATIO_OFICIAL = 2.50
MIN_RATIO_MEDIANA = 0.30
MAX_RATIO_MEDIANA = 3.00


def normalizar_rut(rut: str | None) -> str | None:
    """Normaliza un RUT chileno al formato canónico ``12.345.678-K`` o ``None``."""
    if not rut:
        return None
    limpio = re.sub(r"[^0-9kK]", "", str(rut)).upper()
    if len(limpio) < 7 or len(limpio) > 9:
        return None
    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit():
        return None
    # Formato con puntos cada 3 dígitos desde la derecha
    partes = []
    while len(cuerpo) > 3:
        partes.append(cuerpo[-3:])
        cuerpo = cuerpo[:-3]
    partes.append(cuerpo)
    return ".".join(reversed(partes)) + f"-{dv}"


def _norm_texto(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def _percentil(ordenados: list[float], p: float) -> float:
    if not ordenados:
        return 0.0
    if len(ordenados) == 1:
        return ordenados[0]
    pos = (len(ordenados) - 1) * p
    lo = int(math.floor(pos))
    hi = min(len(ordenados) - 1, lo + 1)
    return ordenados[lo] + (pos - lo) * (ordenados[hi] - ordenados[lo])


RUT_PERSONA_JURIDICA = 50_000_000
_RE_CODIGO = re.compile(r"N-\d{4,}")
_RE_EIRL = re.compile(r"e\W*i\W*r\W*l\W*$|\be\W?i\W?r\W?l\b|individual de r|empresa individual", re.I)
_RE_FORMA = re.compile(
    r"\b(s\.?\s?a\.?|s\.?p\.?a\.?|ltda\.?|limitada|sociedad|compa[ñn][ií]a|cia\.?|consorcio|cooperativa)(?=\W|$)", re.I)

_RE_INSTITUCION = re.compile(r"fundaci[oó]n|corporaci[oó]n|universidad|agencia|s\.?l\.?p?\.?$", re.I)

_RE_GIRO = re.compile(
    r"constru|ingenier|servic|obras|empresa|comerc|montaj|transp|maquin|arquitect|proyect|inmob|inversi|ferret|contrat",
    re.I)


def es_persona_natural(rut: str) -> bool:
    return int(re.sub(r"\D", "", rut.split("-")[0]) or 0) < RUT_PERSONA_JURIDICA


# Nombres frecuentes que pueden no repetirse entre los proveedores personas naturales
_PILA_COMUNES = frozenset(
    "alberto alejandro alvaro andres carlos cesar claudia claudio cristian eduardo enrique esteban francisco gabriel "
    "gonzalo hector hugo jaime javier jorge jose juan luis manuel marcelo maria mario mauricio miguel pablo patricia "
    "patricio pedro ramon raul ricardo roberto rodrigo sergio victor "
    "ana andrea angel antonio basilio belarmino branco carla carmen cecilia cristobal daniel david diego doris egon elba "
    "elizabeth evelyn felipe fernanda fernando gloria gustavo hernan humberto ignacio ivette ivonne jane julia karen "
    "katherine leonardo lorena luisa marcela marco marilyn matias melissa neli nestor nicolas nilda orlando oscar paola "
    "paula rafael robinson rocio rosa sandra sebastian tomas vanessa vergara vicente victoria ximena yasmin".split())


def _nombres_de_pila(empresas: dict[str, dict]) -> set[str]:
    """Nombres que traen las personas naturales y que casi no usan las sociedades."""
    personas, sociedades = collections.Counter(), collections.Counter()
    for rut, f in empresas.items():
        palabras = re.findall(r"[a-z]{4,}", _norm_texto(f["nombre"]))
        if _RE_CODIGO.fullmatch(rut):
            continue
        if es_persona_natural(rut):
            if not _RE_GIRO.search(f["nombre"]):
                personas.update(palabras[:2])
        elif _RE_FORMA.search(f["nombre"]) or _RE_GIRO.search(f["nombre"]):
            sociedades.update(set(palabras))
    return _PILA_COMUNES | {p for p, n in personas.items() if n > sociedades[p]}


def seudonimizar_personas(empresas: dict[str, dict]) -> dict[str, dict]:
    """Deja sin RUT ni nombre a las personas naturales; conserva sus estadísticas. Quita «razones» de todas las fichas.

    Cuenta como persona: un RUT menor a 50 millones, una EIRL (por ley lleva el nombre de su dueño) y un nombre
    sin forma societaria que trae un nombre de pila. «razones» son todos sus nombres y razones sociales en el registro: el
    nombre habitual suele ser de fantasía y la mitad de las EIRL no se reconoce por él. Si ninguno trae forma societaria, se
    trata como persona. El código «N-0001» no se calcula desde el RUT, así que no hay
    clave que permita revertirlo. Queda también como nombre, y el buscador ignora a las empresas sin nombre propio.
    Tampoco llevan sus adjudicaciones: con el código de la licitación se llega al nombre en la ficha pública."""
    pila = _nombres_de_pila(empresas)

    def es_persona(rut: str, f: dict) -> bool:
        textos = [f["nombre"], *f.get("razones", ())]
        if es_persona_natural(rut) or any(_RE_EIRL.search(t) for t in textos):
            return True
        if any(_RE_FORMA.search(t) for t in textos):
            return False
        if f.get("razones"):            # ni la razón social dice qué sociedad es: ante la duda, se trata como persona
            return not any(_RE_INSTITUCION.search(t) for t in textos)
        return bool(set(_norm_texto(f["nombre"]).split()) & pila)

    salida, personas = {}, []
    for rut, f in empresas.items():
        if _RE_CODIGO.fullmatch(rut) or not es_persona(rut, f):
            salida[rut] = {k: v for k, v in f.items() if k != "razones"}
        else:
            personas.append({k: v for k, v in f.items() if k not in ("rut", "nombre", "razones", "adjudicadas_recientes")})
    # El orden depende solo de las estadísticas: el del RUT daría una pista.
    personas.sort(key=lambda f: json.dumps(f, ensure_ascii=False, sort_keys=True))
    usados = sum(bool(_RE_CODIGO.fullmatch(r)) for r in salida)
    for i, f in enumerate(personas, usados + 1):
        codigo = f"N-{i:04d}"
        salida[codigo] = {"rut": codigo, "nombre": codigo, **f}
    return dict(sorted(salida.items()))


def personas_expuestas(base: dict) -> list[str]:
    return [r for r, f in base["empresas"].items() if not _RE_CODIGO.fullmatch(r)
            and (es_persona_natural(r) or _RE_EIRL.search(f["nombre"]))] + [
        r for r, f in base["empresas"].items() if _RE_CODIGO.fullmatch(r)
        and (f["rut"] != r or f["nombre"] != r or "adjudicadas_recientes" in f)]


def _clasificar_perfil(eb_sesgo_pct: float | None, n_con_rivales: int) -> str:
    if n_con_rivales < 3 or eb_sesgo_pct is None:
        return "insuficiente"
    if eb_sesgo_pct <= -6.0:
        return "agresivo"
    if eb_sesgo_pct <= -1.0:
        return "competitivo"
    if eb_sesgo_pct <= 4.0:
        return "moderado"
    return "conservador"


def ruta_ofertas() -> Path:
    return Path(os.environ.get("CCPGPT_MASIVO") or RAIZ_REPO / "estado" / "masivo") / ARCHIVO_OFERTAS


def cargar(ruta: Path | None = None) -> tuple[dict[str, dict], list[dict]]:
    """(licitaciones por código, ofertas) de obras. Solo lectura."""
    ruta = Path(ruta or ruta_ofertas())
    if not ruta.exists():
        raise FileNotFoundError(f"No existe {ruta}. Ejecuta: python -m extractor.ofertas")
    db = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        lics = {}
        for r in db.execute("SELECT * FROM licitacion WHERE obras = 1 AND publicacion IS NOT NULL"):
            mop = "obras publicas" in _norm_texto(r["organismo"] or "")
            lics[r["codigo"]] = {
                "tipo": r["tipo"], "estado": r["estado"], "mop": mop, "anio": int(r["publicacion"][:4]),
                "region": r["region"] or "", "adjudicacion": r["adjudicacion"], "moneda": r["moneda"],
                # El MOP licita por unidades («Dirección de Vialidad - IX Región»): son ellas las que identifican
                "organismo": (r["unidad"] if mop else r["organismo"]) or r["organismo"] or "",
                "visible": bool(r["monto_visible"]), "monto_estimado": r["monto_estimado"], "n_items": r["n_items"]}
        ofertas = [dict(r) for r in db.execute("SELECT * FROM oferta ORDER BY codigo, rut") if r["codigo"] in lics]
    finally:
        db.close()
    adjudicado = collections.Counter()
    for o in ofertas:
        adjudicado[o["codigo"]] += o["monto_adjudicado"] or 0
    for cod, lic in lics.items():
        lic["presupuesto"] = _presupuesto(lic, adjudicado[cod])
    return lics, ofertas


def _presupuesto(lic: dict, adjudicado: float) -> float | None:
    """MontoEstimado, cuando es de verdad el presupuesto (ver el encabezado)."""
    est = lic["monto_estimado"]
    if not est or est <= 0:
        return None
    if lic["visible"]:
        return est
    return est if lic["tipo"] == "O1" and abs(adjudicado / est - 1) >= 0.001 else None


def ofertas_comparables(ofertas: list[dict]) -> dict[str, list[dict]]:
    """{código: ofertas que se pueden comparar entre sí}: misma moneda, mismos ítems y sin errores de escala."""
    por_lic: dict[str, list[dict]] = collections.defaultdict(list)
    for o in ofertas:
        if o["valor"] and o["valor"] > 0:
            por_lic[o["codigo"]].append(o)
    salida = {}
    for cod, lista in por_lic.items():
        moneda = collections.Counter(o["moneda"] for o in lista).most_common(1)[0][0]
        lista = [o for o in lista if o["moneda"] == moneda]
        # Quien ofertó por una parte de los ítems no es más barato: cotizó menos obra
        todos = max(o["n_items"] for o in lista)
        lista = [o for o in lista if o["n_items"] == todos]
        mediana = statistics.median(o["valor"] for o in lista)
        salida[cod] = [o for o in lista if MIN_RATIO_MEDIANA <= o["valor"] / mediana <= MAX_RATIO_MEDIANA]
    return salida


def _agregar_por_empresa(ofertas: list[dict], lics: dict[str, dict]) -> tuple[dict[str, dict], dict]:
    """Calcula estadísticas limpias por licitación y las agrega por RUT."""
    acum = collections.defaultdict(lambda: {
        "n_ofertas": 0, "n_o1": 0, "n_mop": 0, "log_rels": [], "ratios": collections.defaultdict(list), "mas_barato": 0,
        "aceptadas": 0, "seleccionadas": 0, "en_adjudicadas": 0, "anios": [], "recientes": [],
        "regiones": collections.Counter(), "organismos": collections.Counter()})
    todos_log_rels: list[float] = []
    for o in ofertas:                       # dónde y cuántas veces ofertó: cuentan todas sus ofertas
        lic, acc = lics[o["codigo"]], acum[o["rut"]]
        acc["n_ofertas"] += 1
        acc["n_mop"] += lic["mop"]
        acc["n_o1"] += lic["mop"] and lic["tipo"] == "O1"
        acc["aceptadas"] += bool(o["aceptada"])
        acc["anios"].append(lic["anio"])
        if lic["region"]:
            acc["regiones"][lic["region"]] += 1
        if lic["organismo"]:
            acc["organismos"][lic["organismo"]] += 1
        if lic["estado"] == "Adjudicada":
            acc["en_adjudicadas"] += 1
            if o["seleccionada"]:
                acc["seleccionadas"] += 1
                if lic["adjudicacion"]:
                    acc["recientes"].append({
                        "codigo": o["codigo"], "organismo": lic["organismo"], "fecha": lic["adjudicacion"],
                        "monto_clp": round(o["monto_adjudicado"]) if o["monto_adjudicado"] and lic["moneda"] == "CLP" else None})

    comparables = ofertas_comparables(ofertas)
    for cod, limpias in comparables.items():            # a qué precio: solo las comparables
        lic, n = lics[cod], len(limpias)
        o1 = lic["tipo"] == "O1"
        grupo = "mop_o1" if o1 and lic["mop"] else "o1_otros" if o1 else "chilecompra_obras"
        suma = sum(math.log(x["valor"]) for x in limpias)
        menor = min((x["valor"] for x in limpias), default=0)
        for x in limpias:
            acc = acum[x["rut"]]
            if n >= 2:
                log_v = math.log(x["valor"])
                log_rel = log_v - (suma - log_v) / (n - 1)
                acc["log_rels"].append(log_rel)
                todos_log_rels.append(log_rel)
                acc["mas_barato"] += x["valor"] <= menor * 1.0001
            if lic["presupuesto"] and MONEDAS.get(x["moneda"]) == lic["moneda"]:
                ratio = x["valor"] / lic["presupuesto"]
                if MIN_RATIO_OFICIAL <= ratio <= MAX_RATIO_OFICIAL:
                    acc["ratios"][grupo].append(ratio)

    ratios_o1 = [r for a in acum.values() for r in a["ratios"]["mop_o1"]]
    prior = statistics.median(ratios_o1) if ratios_o1 else 1.0
    return acum, {
        "n_licitaciones": sum(bool(x) for x in comparables.values()),
        "n_licitaciones_mop": sum(bool(x) and lics[c]["mop"] for c, x in comparables.items()),
        "prior_ratio_oficial": round(prior, 4),
        "prior_log_ratio": round(math.log(prior), 4),
        "prior_sigma_log_rel": round(statistics.pstdev(todos_log_rels) if len(todos_log_rels) > 10 else 0.16, 4)}


def _construir_ficha(
    rut: str,
    nombre: str,
    acc: dict,
    desde_recientes: str,
    prior_log_ratio: float,
    prior_sigma_log_rel: float,
    prior_sigma_oficial: float = 0.17,
) -> dict:
    log_rels = sorted(acc["log_rels"])
    n_riv = len(log_rels)
    if n_riv > 0:
        media_log_rel = sum(log_rels) / n_riv
        eb_log_rel = (n_riv * media_log_rel) / (n_riv + PRIOR_M)
        eb_sesgo_pct = (math.exp(eb_log_rel) - 1.0) * 100.0
        med_rel_pct = (math.exp(_percentil(log_rels, 0.50)) - 1.0) * 100.0
        p25_rel_pct = (math.exp(_percentil(log_rels, 0.25)) - 1.0) * 100.0
        p75_rel_pct = (math.exp(_percentil(log_rels, 0.75)) - 1.0) * 100.0
        if n_riv >= 2:
            sd_emp = statistics.stdev(log_rels)
            sigma_log_rel = math.sqrt((n_riv * sd_emp**2 + PRIOR_M * prior_sigma_log_rel**2) / (n_riv + PRIOR_M))
        else:
            sigma_log_rel = prior_sigma_log_rel
    else:
        eb_log_rel = 0.0
        eb_sesgo_pct = None
        med_rel_pct = p25_rel_pct = p75_rel_pct = None
        sigma_log_rel = prior_sigma_log_rel

    fuente_oficial = next((g for g in ("mop_o1", "o1_otros", "chilecompra_obras") if acc["ratios"][g]), None)
    ratios_of = sorted(acc["ratios"][fuente_oficial]) if fuente_oficial else []

    n_of = len(ratios_of)
    if n_of > 0:
        log_of = [math.log(r) for r in ratios_of]
        media_log_of = sum(log_of) / n_of
        eb_log_of = (n_of * media_log_of + PRIOR_M * prior_log_ratio) / (n_of + PRIOR_M)
        eb_ratio_of = math.exp(eb_log_of)
        med_of = _percentil(ratios_of, 0.50)
        p25_of = _percentil(ratios_of, 0.25)
        p75_of = _percentil(ratios_of, 0.75)
        if n_of >= 2:
            sd_of = statistics.stdev(log_of)
            sigma_log_of = math.sqrt((n_of * sd_of**2 + PRIOR_M * prior_sigma_oficial**2) / (n_of + PRIOR_M))
        else:
            sigma_log_of = prior_sigma_oficial
    else:
        # Si no tiene ratio contra oficial, se ancla al prior ajustado por su sesgo contra rivales
        eb_log_of = prior_log_ratio + eb_log_rel
        eb_ratio_of = math.exp(eb_log_of)
        med_of = p25_of = p75_of = None
        sigma_log_of = prior_sigma_oficial

    n_tot = acc["n_ofertas"]
    n_adj = acc["en_adjudicadas"]
    anios = [min(acc["anios"]), max(acc["anios"])] if acc["anios"] else []
    recientes = sorted((x for x in acc["recientes"] if x["fecha"] >= desde_recientes),
                       key=lambda x: (x["fecha"], x["codigo"]), reverse=True)[:MAX_RECIENTES]
    return {
        "rut": rut,
        "nombre": nombre or rut,
        "fuente": "mop_o1" if acc["n_o1"] >= 2 else "mop" if 2 * acc["n_mop"] > n_tot else "chilecompra_obras",
        "fuente_oficial": fuente_oficial,
        "n_ofertas": n_tot,
        "n_o1": acc["n_o1"],
        "n_con_rivales": n_riv,
        "n_oficial": n_of,
        "anios": anios,
        "perfil": _clasificar_perfil(eb_sesgo_pct, n_riv),
        "eb_sesgo_vs_rivales_pct": round(eb_sesgo_pct, 2) if eb_sesgo_pct is not None else None,
        "med_vs_rivales_pct": round(med_rel_pct, 2) if med_rel_pct is not None else None,
        "p25_vs_rivales_pct": round(p25_rel_pct, 2) if p25_rel_pct is not None else None,
        "p75_vs_rivales_pct": round(p75_rel_pct, 2) if p75_rel_pct is not None else None,
        "sigma_log_rel": round(sigma_log_rel, 4),
        "eb_ratio_oficial": round(eb_ratio_of, 4),
        "med_ratio_oficial": round(med_of, 4) if med_of is not None else None,
        "p25_ratio_oficial": round(p25_of, 4) if p25_of is not None else None,
        "p75_ratio_oficial": round(p75_of, 4) if p75_of is not None else None,
        "sigma_log_oficial": round(sigma_log_of, 4),
        "tasa_mas_barato": round(acc["mas_barato"] / n_riv, 4) if n_riv > 0 else None,
        "tasa_admisible": round(acc["aceptadas"] / n_tot, 4) if n_tot > 0 else None,
        "tasa_gana_adjudicadas": round(acc["seleccionadas"] / n_adj, 4) if n_adj > 0 else None,
        "regiones_top": [reg for reg, _ in acc["regiones"].most_common(3)],
        "organismos_top": [org for org, _ in acc["organismos"].most_common(3)],
        "adjudicadas_recientes": recientes,
    }


def construir_empresas(lics: dict[str, dict], ofertas: list[dict], hasta: int | None = None) -> tuple[dict[str, dict], dict]:
    """Fichas por RUT, todavía con personas naturales, y el resumen. ``hasta``: solo licitaciones publicadas hasta ese año."""
    ofertas = [o for o in ofertas if hasta is None or lics[o["codigo"]]["anio"] <= hasta]
    acum, res = _agregar_por_empresa(ofertas, lics)
    nombres: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    razones: dict[str, set] = collections.defaultdict(set)
    for o in ofertas:
        if o["nombre"]:
            nombres[o["rut"]][o["nombre"]] += 1
            razones[o["rut"]].add(o["nombre"])
        if o["razon"]:
            razones[o["rut"]].add(o["razon"])
    ultima = max((x["fecha"] for a in acum.values() for x in a["recientes"]), default="0000-01-01")
    desde = f"{int(ultima[:4]) - ANIOS_RECIENTES}{ultima[4:]}"
    return {rut: {**_construir_ficha(rut, nombres[rut].most_common(1)[0][0] if nombres[rut] else rut, acc, desde,
                                     res["prior_log_ratio"], res["prior_sigma_log_rel"]), "razones": sorted(razones[rut])}
            for rut, acc in acum.items() if acc["n_ofertas"] >= MIN_OFERTAS}, res


def construir_base_competidores(ruta: Path | None = None) -> dict:
    from agente.datos.validar_candidatos import medir_todo

    lics, ofertas = cargar(ruta)
    empresas, res = construir_empresas(lics, ofertas)
    eirl = {rut for rut, f in empresas.items() if any(_RE_EIRL.search(t) for t in f["razones"])}
    empresas = seudonimizar_personas(empresas)
    if eirl & set(empresas):                 # por el nombre no se notaría: personas_expuestas no ve la razón social
        raise SystemExit("La base trae EIRL identificables: no se escribió.")
    de_mop = sum(f["fuente"].startswith("mop") for f in empresas.values())
    fechas = [lics[o["codigo"]]["anio"] for o in ofertas]
    medido = medir_todo(lics, ofertas)
    return {
        "version": "2.0",
        "fuentes": {"chilecompra": "CSV mensuales de ChileCompra (obras de todos los organismos; una oferta por licitación y proveedor)"},
        "metadatos": {
            "anios": [min(fechas), max(fechas)],
            "n_empresas_total": len(empresas),
            "n_empresas_mop": de_mop,
            "n_empresas_chilecompra_extra": len(empresas) - de_mop,
            "n_licitaciones": res["n_licitaciones"],
            "n_licitaciones_mop": res["n_licitaciones_mop"],
            "prior_ratio_oficial_o1": res["prior_ratio_oficial"],
            "prior_log_ratio_o1": res["prior_log_ratio"],
            "prior_sigma_log_rel": res["prior_sigma_log_rel"],
            "prior_m_eb": PRIOR_M,
            **medido,
        },
        "empresas": empresas,
    }


def main(ruta: Path | None = None) -> None:
    base = construir_base_competidores(ruta)
    if personas_expuestas(base):
        raise SystemExit("La base trae personas naturales identificables: no se escribió.")
    parcial = SALIDA_COMPETIDORES.with_suffix(".part")
    parcial.write_text(json.dumps(base, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    parcial.replace(SALIDA_COMPETIDORES)
    meta = base["metadatos"]
    print(f"Base escrita en {SALIDA_COMPETIDORES} ({SALIDA_COMPETIDORES.stat().st_size / 2**20:.2f} MB): "
          f"{meta['n_empresas_total']} empresas, {meta['anios'][0]}-{meta['anios'][1]}.")


if __name__ == "__main__":
    main()
