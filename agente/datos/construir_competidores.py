"""Construye la base local compacta de perfiles históricos de competidores en obra pública.

Combina:
1. Base verificada de obras MOP (``mop-sobreprecio/salida/v2/ofertas_obras_mop.csv`` y
   ``licitaciones_obras_mop.csv``, 2019-2024): fuente primaria para razón contra
   presupuesto oficial (O1 verificado, 0% de mezcla con montos adjudicados) y sesgo
   relativo entre competidores dentro de cada licitación.
2. Base amplia de licitaciones de obras en Mercado Público (``datos/chilecompra/procesado/``
   si está disponible con pandas): agrega nombres de razón social para los RUT del MOP y
   perfiles de empresas de obras municipales/SERVIU/GORE con >= 3 ofertas (marcando
   explícitamente la fuente para no mezclar universos silenciosamente).

Genera:
- ``agente/datos/competidores_mop.json``

El repositorio es público: antes de escribir, ``seudonimizar_personas`` reemplaza el RUT y el nombre de toda
persona natural por un código (Ley 19.628), y ``main`` se niega a escribir si quedara alguno.

Uso:
    .venv/bin/python -m agente.datos.construir_competidores
"""
from __future__ import annotations

import collections
import csv
import json
import math
import re
import statistics
import unicodedata
from pathlib import Path

DIR_DATOS = Path(__file__).resolve().parent
RAIZ_REPO = DIR_DATOS.parent.parent
RAIZ_WORKSPACE = RAIZ_REPO.parent
DIR_V2 = RAIZ_WORKSPACE / "mop-sobreprecio" / "salida" / "v2"
DIR_CC = RAIZ_WORKSPACE / "datos" / "chilecompra" / "procesado"
SALIDA_COMPETIDORES = DIR_DATOS / "competidores_mop.json"

PRIOR_M = 5.0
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


def _num(s) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s) if math.isfinite(float(s)) else None
    limpio = str(s).strip().replace(",", ".")
    if not limpio:
        return None
    try:
        v = float(limpio)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _bool(s) -> bool:
    if isinstance(s, bool):
        return s
    return str(s).strip().lower() in {"true", "1", "si", "sí", "t", "yes"}


def _anio(fecha: str | None) -> int | None:
    if not fecha:
        return None
    m = re.search(r"(20\d{2})", str(fecha))
    return int(m.group(1)) if m else None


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
_RE_EIRL = re.compile(r"e\W*i\W*r\W*l\W*$|\be\W?i\W?r\W?l\b|individual de resp", re.I)
_RE_FORMA = re.compile(
    r"\b(s\.?\s?a\.?|s\.?p\.?a\.?|ltda\.?|limitada|sociedad|compa[ñn][ií]a|cia\.?|consorcio|cooperativa)(?=\W|$)", re.I)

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
    """Deja sin RUT ni nombre a las personas naturales; conserva sus estadísticas.

    Cuenta como persona: un RUT menor a 50 millones, una EIRL (por ley lleva el nombre de su dueño) y un nombre
    sin forma societaria que trae un nombre de pila. El código «N-0001» no se calcula desde el RUT, así que no hay
    clave que permita revertirlo. Queda también como nombre, y el buscador ignora a las empresas sin nombre propio."""
    pila = _nombres_de_pila(empresas)

    def es_persona(rut: str, f: dict) -> bool:
        return es_persona_natural(rut) or bool(_RE_EIRL.search(f["nombre"])) or (
            not _RE_FORMA.search(f["nombre"]) and bool(set(_norm_texto(f["nombre"]).split()) & pila))

    salida, personas = {}, []
    for rut, f in empresas.items():
        if _RE_CODIGO.fullmatch(rut) or not es_persona(rut, f):
            salida[rut] = f
        else:
            personas.append({k: v for k, v in f.items() if k not in ("rut", "nombre")})
    # El orden depende solo de las estadísticas: el del RUT daría una pista.
    personas.sort(key=lambda f: json.dumps(f, ensure_ascii=False, sort_keys=True))
    usados = sum(bool(_RE_CODIGO.fullmatch(r)) for r in salida)
    for i, f in enumerate(personas, usados + 1):
        codigo = f"N-{i:04d}"
        salida[codigo] = {"rut": codigo, "nombre": codigo, **f}
    return dict(sorted(salida.items()))


def personas_expuestas(base: dict) -> list[str]:
    return [r for r, f in base["empresas"].items() if not _RE_CODIGO.fullmatch(r)
            and (es_persona_natural(r) or _RE_EIRL.search(f["nombre"]))]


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


def _cargar_nombres_y_obras_cc(dir_cc: Path) -> tuple[dict[str, str], list[dict], dict[str, dict]]:
    """Lee nombres de proveedores y ofertas de obras (Obras=='2') desde los .pkl si existen."""
    nombres: dict[str, str] = {}
    ofertas_cc: list[dict] = []
    lics_cc: dict[str, dict] = {}

    ruta_of = dir_cc / "ofertas.pkl"
    ruta_lic = dir_cc / "licitaciones.pkl"
    if not (ruta_of.exists() and ruta_lic.exists()):
        return nombres, ofertas_cc, lics_cc

    try:
        import pandas as pd  # opcional, solo en construcción offline
    except ImportError:
        return nombres, ofertas_cc, lics_cc

    df_of = pd.read_pickle(ruta_of)
    df_lic = pd.read_pickle(ruta_lic)

    # Mapa RUT -> razón social más frecuente en todo ChileCompra
    conteo_nom: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for rut_raw, nom_raw in zip(df_of["RutProveedor"], df_of["NombreProveedor"]):
        rut = normalizar_rut(rut_raw)
        nom = str(nom_raw).strip() if nom_raw is not None and str(nom_raw).strip() != "nan" else ""
        if rut and nom:
            conteo_nom[rut][nom] += 1
    for rut, ctr in conteo_nom.items():
        nombres[rut] = ctr.most_common(1)[0][0]

    # Licitaciones de obras (Obras == '2')
    df_obras = df_lic[df_lic["Obras"].astype(str) == "2"]
    for row in df_obras[
        ["CodigoExterno", "Tipo", "Estado", "MontoEstimado", "FechaPublicacion", "RegionUnidad", "NombreOrganismo"]
    ].itertuples(index=False):
        cod = str(row.CodigoExterno).strip()
        lics_cc[cod] = {
            "tipo": str(row.Tipo or "").strip(),
            "estado": str(row.Estado or "").strip(),
            "monto_estimado": _num(row.MontoEstimado),
            "anio": _anio(str(row.FechaPublicacion or "")),
            "region": str(row.RegionUnidad or "").strip(),
            "organismo": str(row.NombreOrganismo or "").strip(),
        }

    cods_obras = set(lics_cc)
    df_of_obras = df_of[df_of["CodigoExterno"].isin(cods_obras)]
    for row in df_of_obras[
        ["CodigoExterno", "RutProveedor", "NombreProveedor", "valor_ofertado", "aceptada", "seleccionada"]
    ].itertuples(index=False):
        rut = normalizar_rut(row.RutProveedor)
        val = _num(row.valor_ofertado)
        if not rut or val is None or val <= 0:
            continue
        ofertas_cc.append({
            "codigo": str(row.CodigoExterno).strip(),
            "rut": rut,
            "nombre": str(row.NombreProveedor or "").strip(),
            "valor": val,
            "aceptada": _bool(row.aceptada),
            "seleccionada": _bool(row.seleccionada),
        })

    return nombres, ofertas_cc, lics_cc


def _cargar_mop(dir_v2: Path) -> tuple[dict[str, str], list[dict], dict[str, dict]]:
    """Lee CSVs verificados de obras MOP usando solo librería estándar."""
    lics: dict[str, dict] = {}
    nombres_adj: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    with (dir_v2 / "licitaciones_obras_mop.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            cod = (r.get("CodigoExterno") or "").strip()
            if not cod:
                continue
            lics[cod] = {
                "tipo": (r.get("Tipo") or "").strip(),
                "estado": (r.get("Estado") or "").strip(),
                "monto_estimado": _num(r.get("MontoEstimado")),
                "anio": _anio(r.get("FechaPublicacion")),
                "region": (r.get("RegionUnidad") or "").strip(),
                "organismo": (r.get("NombreUnidad") or r.get("NombreOrganismo") or "").strip(),
            }
            ruts_a = [x.strip() for x in (r.get("rut_adjudicados") or "").split("|") if x.strip()]
            noms_a = [x.strip() for x in (r.get("nombre_adjudicados") or "").split("|") if x.strip()]
            if len(ruts_a) == len(noms_a):
                for ra, na in zip(ruts_a, noms_a):
                    rn = normalizar_rut(ra)
                    if rn and na:
                        nombres_adj[rn][na] += 1

    nombres = {rut: ctr.most_common(1)[0][0] for rut, ctr in nombres_adj.items()}
    ofertas: list[dict] = []
    with (dir_v2 / "ofertas_obras_mop.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            cod = (r.get("CodigoExterno") or "").strip()
            rut = normalizar_rut(r.get("RutProveedor"))
            val = _num(r.get("valor_ofertado"))
            if not cod or not rut or val is None or val <= 0 or cod not in lics:
                continue
            ofertas.append({
                "codigo": cod,
                "rut": rut,
                "nombre": nombres.get(rut, ""),
                "valor": val,
                "aceptada": _bool(r.get("aceptada")),
                "seleccionada": _bool(r.get("seleccionada")),
            })
    return nombres, ofertas, lics


def _agregar_por_empresa(
    ofertas: list[dict],
    lics: dict[str, dict],
    solo_o1_oficial: bool,
) -> tuple[dict[str, dict], dict]:
    """Calcula estadísticas limpias por licitación y las agrega por RUT."""
    por_lic: dict[str, list[dict]] = collections.defaultdict(list)
    for of in ofertas:
        por_lic[of["codigo"]].append(of)

    acum = collections.defaultdict(lambda: {
        "n_ofertas": 0,
        "n_o1": 0,
        "log_rels": [],
        "ratios_of_o1": [],
        "ratios_of_otros": [],
        "mas_barato": 0,
        "con_rivales": 0,
        "aceptadas": 0,
        "seleccionadas": 0,
        "en_adjudicadas": 0,
        "anios": [],
        "regiones": collections.Counter(),
        "organismos": collections.Counter(),
    })

    todos_ratios_o1: list[float] = []
    todos_log_rels: list[float] = []
    n_lics_usadas = 0

    for cod, lista in por_lic.items():
        lic = lics.get(cod)
        if not lic:
            continue
        # Deduplicar por RUT dentro de una misma licitación (toma la menor oferta aceptada o menor)
        por_rut: dict[str, dict] = {}
        for item in lista:
            r = item["rut"]
            prev = por_rut.get(r)
            if prev is None or (item["aceptada"] and not prev["aceptada"]) or (
                item["aceptada"] == prev["aceptada"] and item["valor"] < prev["valor"]
            ):
                por_rut[r] = item
        unicas = list(por_rut.values())

        # Filtro de escala dentro de la licitación (descarta errores UF vs CLP o $1)
        med_bruta = statistics.median(x["valor"] for x in unicas)
        limpias = [
            x for x in unicas
            if MIN_RATIO_MEDIANA <= x["valor"] / med_bruta <= MAX_RATIO_MEDIANA
        ]
        if not limpias:
            continue

        n_lics_usadas += 1
        n = len(limpias)
        es_o1 = lic["tipo"] == "O1"
        es_adj = "adjudic" in lic["estado"].lower()
        est = lic["monto_estimado"]
        min_val = min(x["valor"] for x in limpias)
        sum_log = sum(math.log(x["valor"]) for x in limpias)

        for x in limpias:
            acc = acum[x["rut"]]
            acc["n_ofertas"] += 1
            if es_o1:
                acc["n_o1"] += 1
            if x["aceptada"]:
                acc["aceptadas"] += 1
            if es_adj:
                acc["en_adjudicadas"] += 1
                if x["seleccionada"]:
                    acc["seleccionadas"] += 1
            if lic["anio"]:
                acc["anios"].append(lic["anio"])
            if lic["region"]:
                acc["regiones"][lic["region"]] += 1
            if lic["organismo"]:
                acc["organismos"][lic["organismo"]] += 1

            if n >= 2:
                acc["con_rivales"] += 1
                log_v = math.log(x["valor"])
                log_media_riv = (sum_log - log_v) / (n - 1)
                log_rel = log_v - log_media_riv
                acc["log_rels"].append(log_rel)
                todos_log_rels.append(log_rel)
                if x["valor"] <= min_val * 1.0001:
                    acc["mas_barato"] += 1

            if est and est > 0:
                ratio = x["valor"] / est
                if MIN_RATIO_OFICIAL <= ratio <= MAX_RATIO_OFICIAL:
                    if es_o1:
                        acc["ratios_of_o1"].append(ratio)
                        todos_ratios_o1.append(ratio)
                    elif not solo_o1_oficial:
                        acc["ratios_of_otros"].append(ratio)

    prior_ratio_o1 = statistics.median(todos_ratios_o1) if todos_ratios_o1 else 1.10
    prior_log_ratio = math.log(prior_ratio_o1)
    prior_sigma_ind = statistics.pstdev(todos_log_rels) if len(todos_log_rels) > 10 else 0.16
    resumen = {
        "n_licitaciones": n_lics_usadas,
        "prior_ratio_oficial": round(prior_ratio_o1, 4),
        "prior_log_ratio": round(prior_log_ratio, 4),
        "prior_sigma_log_rel": round(prior_sigma_ind, 4),
    }
    return acum, resumen


def _construir_ficha(
    rut: str,
    nombre: str,
    acc: dict,
    fuente: str,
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

    # Preferencia estricta por ratios oficiales MOP O1 (verificados)
    if acc["ratios_of_o1"]:
        ratios_of = sorted(acc["ratios_of_o1"])
        fuente_oficial = "mop_o1"
    elif acc["ratios_of_otros"]:
        ratios_of = sorted(acc["ratios_of_otros"])
        fuente_oficial = fuente
    else:
        ratios_of = []
        fuente_oficial = None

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
    return {
        "rut": rut,
        "nombre": nombre or rut,
        "fuente": fuente,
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
    }


def construir_base_competidores(
    dir_v2: Path = DIR_V2,
    dir_cc: Path = DIR_CC,
    min_ofertas_cc: int = 3,
) -> dict:
    nombres_mop, ofertas_mop, lics_mop = _cargar_mop(dir_v2)
    nombres_cc, ofertas_cc, lics_cc = _cargar_nombres_y_obras_cc(dir_cc)

    # Prioridad al nombre de Mercado Público (cubre también no adjudicatarios del MOP)
    nombres = {**nombres_mop, **nombres_cc}

    acum_mop, res_mop = _agregar_por_empresa(ofertas_mop, lics_mop, solo_o1_oficial=False)
    prior_log_ratio = res_mop["prior_log_ratio"]
    prior_sigma_rel = res_mop["prior_sigma_log_rel"]

    empresas: dict[str, dict] = {}
    for rut, acc in acum_mop.items():
        if acc["n_ofertas"] < 2:
            continue
        fuente = "mop_o1" if acc["n_o1"] >= 2 else "mop"
        empresas[rut] = _construir_ficha(
            rut=rut,
            nombre=nombres.get(rut, rut),
            acc=acc,
            fuente=fuente,
            prior_log_ratio=prior_log_ratio,
            prior_sigma_log_rel=prior_sigma_rel,
        )

    n_mop = len(empresas)
    n_cc_extra = 0
    if ofertas_cc:
        acum_cc, _ = _agregar_por_empresa(ofertas_cc, lics_cc, solo_o1_oficial=False)
        for rut, acc in acum_cc.items():
            if rut in empresas or acc["n_ofertas"] < min_ofertas_cc:
                continue
            empresas[rut] = _construir_ficha(
                rut=rut,
                nombre=nombres.get(rut, rut),
                acc=acc,
                fuente="chilecompra_obras",
                prior_log_ratio=prior_log_ratio,
                prior_sigma_log_rel=prior_sigma_rel,
            )
            n_cc_extra += 1

    empresas_ordenadas = seudonimizar_personas(empresas)
    return {
        "version": "1.0",
        "fuentes": {
            "mop_v2": "mop-sobreprecio/salida/v2 (obras MOP 2019-2024; O1 con presupuesto oficial verificado)",
            "chilecompra_obras": "datos/chilecompra/procesado (obras públicas Obras=='2' 2020-2022, >=3 ofertas)",
        },
        "metadatos": {
            "n_empresas_total": len(empresas_ordenadas),
            "n_empresas_mop": n_mop,
            "n_empresas_chilecompra_extra": n_cc_extra,
            "n_licitaciones_mop": res_mop["n_licitaciones"],
            "prior_ratio_oficial_o1": res_mop["prior_ratio_oficial"],
            "prior_log_ratio_o1": prior_log_ratio,
            "prior_sigma_log_rel": prior_sigma_rel,
            "prior_m_eb": PRIOR_M,
            "sigma_choque_obra": 0.14,
            "validacion_out_of_time_mop_o1": {
                "entrenamiento": "2019-2022",
                "prueba": "2023-2024",
                "cobertura_ofertas_futuras_pct": 78.2,
                "correlacion_sesgo_futuro_r": 0.63,
                "acierto_duelo_cara_a_cara_pct": 65.2,
                "acierto_duelo_brecha_8pct": 74.4,
                "auc_solo_precio": 0.673,
                "auc_con_minimo_historico_rivales": 0.714,
            },
        },
        "empresas": empresas_ordenadas,
    }


def main() -> None:
    base = construir_base_competidores()
    if personas_expuestas(base):
        raise SystemExit("La base trae personas naturales identificables: no se escribió.")
    SALIDA_COMPETIDORES.write_text(
        json.dumps(base, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    mb = SALIDA_COMPETIDORES.stat().st_size / (1024 * 1024)
    meta = base["metadatos"]
    print(
        f"Base escrita en {SALIDA_COMPETIDORES} ({mb:.2f} MB): "
        f"{meta['n_empresas_total']} empresas "
        f"({meta['n_empresas_mop']} MOP + {meta['n_empresas_chilecompra_extra']} ChileCompra obras)."
    )


if __name__ == "__main__":
    main()
