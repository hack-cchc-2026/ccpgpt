"""Construye las bases locales de índices INE IPMIC y referencias de presupuestos MOP.

Lee los CSV oficiales ya descargados en ``mop-sobreprecio/datos/ine/`` y los resultados
históricos de ``mop-sobreprecio/salida/v2/`` y genera dos JSON compactos y auditables:

- ``agente/datos/ipmic_ine.json``: serie mensual IPMIC base 2019=100 (ene-2019 a oct-2026
  por índice general, 3 divisiones y 18 grupos de materiales; más empalme general
  ene-2017 a dic-2018 re-escalado a base 2019=100).
- ``agente/datos/presupuestos_mop_ref.json``: estadísticas reales extraídas de las 6.579
  licitaciones MOP tipo O1 con monto estimado > 0 (2019-2024): brechas mediana/P25/P75
  por dirección, tipo de obra, tramo de monto y año, sesgo histórico por unidad compradora,
  y tablas empíricas de desierta y atraso según brecha.

Uso:
    .venv/bin/python -m agente.datos.construir_bases
"""
from __future__ import annotations

import collections
import csv
import json
import statistics
from pathlib import Path

DIR_DATOS = Path(__file__).resolve().parent
RAIZ_REPO = DIR_DATOS.parent.parent
RAIZ_WORKSPACE = RAIZ_REPO.parent
DIR_INE = RAIZ_WORKSPACE / "mop-sobreprecio" / "datos" / "ine"
DIR_V2 = RAIZ_WORKSPACE / "mop-sobreprecio" / "salida" / "v2"

SALIDA_IPMIC = DIR_DATOS / "ipmic_ine.json"
SALIDA_MOP_REF = DIR_DATOS / "presupuestos_mop_ref.json"


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    limpio = str(s).strip().replace(",", ".")
    if not limpio:
        return None
    try:
        return float(limpio)
    except ValueError:
        return None


def _ym(anio: int, mes: int) -> str:
    return f"{anio:04d}-{mes:02d}"


def _clasificar_tipo_obra(nombre: str) -> str:
    n = (nombre or "").upper()
    if any(k in n for k in ("PUENTE", "VIADUCTO", "PASARELA")):
        return "puente"
    if any(k in n for k in ("CAMINO", "RUTA", "PAVIMENT", "CONSERVACION GLOBAL", "CONSERVACIÓN GLOBAL",
                            "CALZADA", "VIAL", "ASFALT", "CARRETERA", "BY PASS", "BYPASS")):
        return "vialidad"
    if any(k in n for k in ("APR", "AGUA POTABLE", "ALCANTARILL", "EMBALSE", "CANAL", "RIEGO",
                            "DEFENSA FLUVIAL", "CAUCE", "ESTERO", "HIDRAUL", "HIDRÁUL", "SSR")):
        return "hidraulica"
    if any(k in n for k in ("MUELLE", "CALETA", "BORDE COSTERO", "RAMPA", "PORTUARI", "DRAGADO")):
        return "portuaria"
    if any(k in n for k in ("AEROPUERTO", "AERODROMO", "AERÓDROMO", "PISTA DE ATERRIZAJE")):
        return "aeroportuaria"
    if any(k in n for k in ("ESCUELA", "LICEO", "HOSPITAL", "CESFAM", "EDIFICIO", "COMISARIA",
                            "COMISARÍA", "CUARTEL", "GIMNASIO", "ESTADIO", "MUSEO", "TEATRO",
                            "ARQUITECTURA", "JARDIN INFANTIL", "JARDÍN INFANTIL")):
        return "edificacion"
    return "otra"


def _clasificar_direccion(organismo: str, unidad: str) -> str:
    texto = f"{organismo or ''} {unidad or ''}".upper()
    if "VIALIDAD" in texto:
        return "Vialidad"
    if "HIDRAULIC" in texto or "HIDRÁULIC" in texto or "DOH" in texto:
        return "Obras Hidráulicas"
    if "ARQUITECTURA" in texto:
        return "Arquitectura"
    if "PORTUARI" in texto or "DOP" in texto:
        return "Obras Portuarias"
    if "AEROPUERTO" in texto or "DAP" in texto:
        return "Aeropuertos"
    return "Otra MOP"


def _tramo_monto(monto: float) -> str:
    if monto < 100_000_000:
        return "<100M"
    if monto < 500_000_000:
        return "100M-500M"
    if monto < 2_000_000_000:
        return "500M-2.000M"
    return ">2.000M"


def _percentiles(valores: list[float]) -> dict:
    if not valores:
        return {"n": 0, "mediana": None, "p25": None, "p75": None, "promedio": None}
    s = sorted(valores)
    n = len(s)
    med = statistics.median(s)
    p25 = s[int(0.25 * (n - 1))]
    p75 = s[int(0.75 * (n - 1))]
    return {
        "n": n,
        "mediana": round(med, 4),
        "p25": round(p25, 4),
        "p75": round(p75, 4),
        "promedio": round(sum(s) / n, 4),
    }


def _peor_ventana_12m(serie: dict[str, float]) -> dict | None:
    meses = sorted(serie)
    mejor: dict | None = None
    for ym_fin in meses:
        anio, mes = map(int, ym_fin.split("-"))
        ym_ini = _ym(anio - 1, mes)
        if ym_ini not in serie:
            continue
        v_ini, v_fin = serie[ym_ini], serie[ym_fin]
        if v_ini <= 0:
            continue
        var_pct = (v_fin / v_ini - 1.0) * 100.0
        if mejor is None or var_pct > mejor["variacion_pct"]:
            mejor = {
                "desde": ym_ini,
                "hasta": ym_fin,
                "indice_desde": round(v_ini, 2),
                "indice_hasta": round(v_fin, 2),
                "variacion_pct": round(var_pct, 2),
            }
    return mejor


def construir_ipmic(dir_ine: Path = DIR_INE) -> dict:
    general: dict[str, float] = {}
    divisiones: dict[str, dict] = {}
    grupos: dict[str, dict] = {}

    for fn, skip in [("ipmic_referencial_2019.csv", 3), ("ipmic_base2019.csv", 0)]:
        ruta = dir_ine / fn
        with ruta.open(encoding="latin-1") as fh:
            lineas = fh.read().splitlines()
        for r in csv.DictReader(lineas[skip:], delimiter=";"):
            a_txt, m_txt = (r.get("Año") or "").strip(), (r.get("Mes") or "").strip()
            if not (a_txt.isdigit() and m_txt.isdigit()):
                continue
            val = _num(r.get("Índice"))
            if val is None:
                continue
            ym = _ym(int(a_txt), int(m_txt))
            div = (r.get("División") or "").strip()
            grp = (r.get("Grupo") or "").strip()
            glosa = (r.get("Glosa") or "").strip()

            if not div and not grp:
                general[ym] = round(val, 2)
            elif div and not grp:
                info = divisiones.setdefault(div, {"glosa": glosa, "serie": {}})
                info["serie"][ym] = round(val, 2)
            elif grp:
                info = grupos.setdefault(grp, {"glosa": glosa, "serie": {}})
                info["serie"][ym] = round(val, 2)

    ruta_emp = dir_ine / "ipmic_empalmada_2019.csv"
    empalmada_raw: dict[str, float] = {}
    if ruta_emp.exists():
        with ruta_emp.open(encoding="latin-1") as fh:
            for r in csv.DictReader(fh, delimiter=";"):
                a_txt, m_txt = (r.get("Año") or "").strip(), (r.get("Mes") or "").strip()
                val = _num(r.get("Índice"))
                if a_txt.isdigit() and m_txt.isdigit() and val is not None:
                    empalmada_raw[_ym(int(a_txt), int(m_txt))] = val

    pre_2019_meses: list[str] = []
    if "2019-01" in general and "2019-01" in empalmada_raw and empalmada_raw["2019-01"] > 0:
        escala = general["2019-01"] / empalmada_raw["2019-01"]
        for ym, val in sorted(empalmada_raw.items()):
            if ym < "2019-01":
                general[ym] = round(val * escala, 2)
                pre_2019_meses.append(ym)

    general = dict(sorted(general.items()))
    for d in divisiones.values():
        d["serie"] = dict(sorted(d["serie"].items()))
        d["peor_12m"] = _peor_ventana_12m(d["serie"])
    for g in grupos.values():
        g["serie"] = dict(sorted(g["serie"].items()))
        g["peor_12m"] = _peor_ventana_12m(g["serie"])

    meses_desglose = sorted(divisiones["42"]["serie"]) if "42" in divisiones else []
    meses_general = sorted(general)

    return {
        "metadata": {
            "fuente": "INE Chile — Índice de Precios de Materiales e Insumos de Construcción (IPMIC)",
            "base": "Base Anual 2019 = 100",
            "archivos_fuente": [
                "ipmic_referencial_2019.csv (2019-01 a 2023-08)",
                "ipmic_base2019.csv (2023-09 a 2026-10)",
                "ipmic_empalmada_2019.csv (empalme general 2017-01 a 2018-12)",
            ],
            "rango_general": [meses_general[0], meses_general[-1]] if meses_general else [],
            "rango_desglose": [meses_desglose[0], meses_desglose[-1]] if meses_desglose else [],
            "ultimo_mes": meses_general[-1] if meses_general else None,
            "n_meses_general": len(meses_general),
            "n_meses_desglose": len(meses_desglose),
            "n_grupos": len(grupos),
            "meses_empalme_pre2019": [pre_2019_meses[0], pre_2019_meses[-1]] if pre_2019_meses else [],
        },
        "general": {
            "glosa": "Índice de Precios de Materiales e Insumos de Construcción (IPMIC)",
            "serie": general,
            "peor_12m": _peor_ventana_12m(general),
        },
        "divisiones": dict(sorted(divisiones.items())),
        "grupos": dict(sorted(grupos.items(), key=lambda kv: int(kv[0]))),
    }


def construir_referencia_mop(dir_v2: Path = DIR_V2) -> dict:
    ruta_lic = dir_v2 / "licitaciones_obras_mop.csv"
    ruta_ofe = dir_v2 / "ofertas_obras_mop.csv"

    ofertas_por_lic: dict[str, list[float]] = collections.defaultdict(list)
    if ruta_ofe.exists():
        with ruta_ofe.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ce = r.get("CodigoExterno")
                val = _num(r.get("valor_ofertado") or r.get("valor") or r.get("MontoTotal"))
                if ce and val is not None and val > 1000:
                    ofertas_por_lic[ce].append(val)

    n_o1_total = 0
    n_o1_con_monto = 0
    n_redondeadas = 0
    monto_estimado_adjudicadas = 0.0
    monto_adjudicado_total = 0.0

    por_anio: dict[str, list[float]] = collections.defaultdict(list)
    por_direccion: dict[str, list[float]] = collections.defaultdict(list)
    por_tipo_obra: dict[str, list[float]] = collections.defaultdict(list)
    por_tramo: dict[str, list[float]] = collections.defaultdict(list)
    por_dir_tipo: dict[str, list[float]] = collections.defaultdict(list)
    razon_adjudicado_global: list[float] = []
    razon_ofertas_global: list[float] = []

    with ruta_lic.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("Tipo") != "O1":
                continue
            n_o1_total += 1
            me = _num(r.get("MontoEstimado"))
            if me is None or me <= 0:
                continue
            n_o1_con_monto += 1

            sig = len(str(int(round(me))).strip("0"))
            if sig <= 2:
                n_redondeadas += 1

            ce = r.get("CodigoExterno", "")
            anio = (r.get("FechaPublicacion") or "")[:4]
            direccion = _clasificar_direccion(r.get("NombreOrganismo", ""), r.get("NombreUnidad", ""))
            tipo_obra = _clasificar_tipo_obra(r.get("Nombre", ""))
            tramo = _tramo_monto(me)

            ma = _num(r.get("monto_adjudicado"))
            if r.get("Estado") == "Adjudicada" and ma is not None and ma > 0:
                razon = ma / me
                if 0.2 <= razon <= 5.0:
                    monto_estimado_adjudicadas += me
                    monto_adjudicado_total += ma
                    razon_adjudicado_global.append(razon)
                    if anio.isdigit():
                        por_anio[anio].append(razon)
                    por_direccion[direccion].append(razon)
                    por_tipo_obra[tipo_obra].append(razon)
                    por_tramo[tramo].append(razon)
                    por_dir_tipo[f"{direccion}|{tipo_obra}"].append(razon)

            if ce in ofertas_por_lic:
                razon_of = statistics.median(ofertas_por_lic[ce]) / me
                if 0.2 <= razon_of <= 5.0:
                    razon_ofertas_global.append(razon_of)

    unidades_sesgo = []
    ruta_uni = dir_v2 / "causas_unidades_O1.csv"
    if ruta_uni.exists():
        with ruta_uni.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                unidades_sesgo.append({
                    "unidad": r["unidad"],
                    "n_2019_21": int(r["n_2019_21"]),
                    "n_2022_24": int(r["n_2022_24"]),
                    "sesgo_2019_21_pct": _num(r["sesgo_2019_21_pct"]),
                    "sesgo_2022_24_pct": _num(r["sesgo_2022_24_pct"]),
                })

    tramos_desierta = []
    ruta_des = dir_v2 / "impacto_desierta.csv"
    if ruta_des.exists():
        with ruta_des.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("muestra") == "todas":
                    tramos_desierta.append({
                        "tramo": r["tramo_oferta_mas_baja_sobre_presupuesto"],
                        "licitaciones": int(r["licitaciones"]),
                        "desiertas": int(r["desiertas"]),
                        "tasa_pct": _num(r["tasa_pct"]),
                    })

    tramos_atraso = []
    ruta_dias = dir_v2 / "impacto_dias.csv"
    if ruta_dias.exists():
        with ruta_dias.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                tramos_atraso.append({
                    "grupo_razon_adjudicada": r["grupo_razon_adjudicada"],
                    "n": int(r["n"]),
                    "mediana_dias": int(r["mediana_dias"]),
                    "p25_dias": int(r["p25"]),
                    "p75_dias": int(r["p75"]),
                    "promedio_dias": int(r["promedio"]),
                })

    return {
        "metadata": {
            "fuente": "ChileCompra lic-da 2019-2024 procesado en mop-sobreprecio/salida/v2/",
            "universo": "Licitaciones de obra pública MOP tipo O1",
            "advertencia_csv": (
                "En CSV masivos de ChileCompra, MontoEstimado puede reflejar el monto adjudicado "
                "en algunas adjudicadas; reemplazar con presupuestos_api_obras.csv cuando esté disponible."
            ),
            "n_o1_total": n_o1_total,
            "n_o1_con_monto_estimado": n_o1_con_monto,
            "pct_presupuesto_redondeado": round(100.0 * n_redondeadas / max(n_o1_con_monto, 1), 1),
            "monto_estimado_adjudicadas_mil_mm_clp": round(monto_estimado_adjudicadas / 1e9, 2),
            "monto_adjudicado_mil_mm_clp": round(monto_adjudicado_total / 1e9, 2),
            "sobrecosto_neto_adjudicadas_mil_mm_clp": round((monto_adjudicado_total - monto_estimado_adjudicadas) / 1e9, 2),
        },
        "razon_adjudicado_sobre_presupuesto": {
            "global": _percentiles(razon_adjudicado_global),
            "por_anio": {k: _percentiles(v) for k, v in sorted(por_anio.items())},
            "por_direccion": {k: _percentiles(v) for k, v in sorted(por_direccion.items())},
            "por_tipo_obra": {k: _percentiles(v) for k, v in sorted(por_tipo_obra.items())},
            "por_tramo_monto": {k: _percentiles(v) for k, v in sorted(por_tramo.items())},
            "por_direccion_y_tipo": {
                k: _percentiles(v) for k, v in sorted(por_dir_tipo.items()) if len(v) >= 10
            },
        },
        "razon_mediana_ofertas_sobre_presupuesto": _percentiles(razon_ofertas_global),
        "sesgo_unidades_o1": unidades_sesgo,
        "impacto_desierta_por_tramo": tramos_desierta,
        "impacto_atraso_por_razon": tramos_atraso,
    }


def main():
    ipmic = construir_ipmic()
    SALIDA_IPMIC.write_text(json.dumps(ipmic, ensure_ascii=False, indent=1), encoding="utf-8")
    mop_ref = construir_referencia_mop()
    SALIDA_MOP_REF.write_text(json.dumps(mop_ref, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Generado {SALIDA_IPMIC} ({SALIDA_IPMIC.stat().st_size:,} bytes): "
          f"{ipmic['metadata']['rango_general']} | {ipmic['metadata']['n_grupos']} grupos")
    print(f"Generado {SALIDA_MOP_REF} ({SALIDA_MOP_REF.stat().st_size:,} bytes): "
          f"{mop_ref['metadata']['n_o1_con_monto_estimado']} presupuestos O1 MOP")


if __name__ == "__main__":
    main()
