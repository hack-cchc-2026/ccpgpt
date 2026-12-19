"""Motor híbrido de riesgo y rentabilidad para constructoras en obra pública.

Combina cuatro capas deterministas y auditables (sin red y solo librería estándar):
1. Presupuesto al presente con índices oficiales INE IPMIC (agente.reglas.presupuesto).
2. Semáforo Logit M7 de licitación desierta (modelos.riesgo_desierta.predecir).
3. Simulación de Monte Carlo correlacionada por partida usando ventanas históricas reales
   de los 18 grupos y 3 divisiones del IPMIC (2019-2026) + supuestos editables de ejecución,
   tipo de contrato (suma alzada vs precios unitarios) y reajuste polinómico.
4. Curva de probabilidad de ganar P(ganar | oferta) enchufable (usa modelo calibrado si
   existe modelo_ganar.json; mientras llega presupuestos_api_obras.csv, usa una curva
   logística provisional explícitamente marcada) y cálculo de Valor Esperado:

       VE(p) = P(ganar | p) * (1 - P(desierta)) * E[Margen(p)] - Costo_ofertar
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import asdict
from pathlib import Path

from agente.reglas.presupuesto import (
    actualizar_presupuesto_caso,
    actualizar_presupuesto_global,
    cargar_ipmic,
)
from modelos.riesgo_desierta.predecir import INSTITUCIONES, predecir_riesgo

RAIZ_REPO = Path(__file__).resolve().parent.parent.parent
RUTA_MODELO_GANAR = RAIZ_REPO / "modelos" / "riesgo_ganar" / "modelo_ganar.json"

TIPOS_CONTRATO = ("suma_alzada", "precios_unitarios")
GRILLA_RAZONES_DEFECTO = (0.88, 0.92, 0.96, 1.00, 1.05, 1.10, 1.15)


# --- Utilidades estadísticas (biblioteca estándar) --------------------------------------

def _validar_finito(nombre: str, valor: int | float) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{nombre} debe ser numérico.")
    f = float(valor)
    if not math.isfinite(f):
        raise ValueError(f"{nombre} debe ser un número finito.")
    return f


def _percentil(ordenados: list[float], p: float) -> float:
    if not ordenados:
        return 0.0
    if len(ordenados) == 1:
        return ordenados[0]
    pos = (len(ordenados) - 1) * p
    lo = int(math.floor(pos))
    hi = min(len(ordenados) - 1, lo + 1)
    frac = pos - lo
    return ordenados[lo] + frac * (ordenados[hi] - ordenados[lo])


def _rangos_con_empates(valores: list[float]) -> list[float]:
    """Asigna rangos promedio (midranks) para calcular correlación de Spearman exacta."""
    n = len(valores)
    pares = sorted(enumerate(valores), key=lambda x: x[1])
    rangos = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and pares[j + 1][1] == pares[i][1]:
            j += 1
        rango_prom = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            rangos[pares[k][0]] = rango_prom
        i = j + 1
    return rangos


def spearman(xs: list[float], ys: list[float]) -> float:
    """Correlación de Spearman (Pearson sobre midranks)."""
    n = len(xs)
    if n < 3 or n != len(ys):
        return 0.0
    rx = _rangos_con_empates(xs)
    ry = _rangos_con_empates(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0.0 or dy == 0.0:
        return 0.0
    return num / (dx * dy)


# --- Mapeo hacia M7 (semáforo de desierta) ----------------------------------------------

def _normalizar_institucion_m7(tipo_mandante: str | None, mandante: str | None = None) -> str:
    tm = (tipo_mandante or "").strip().upper()
    m = (mandante or "").strip().upper()
    if tm == "MOP" or "OBRAS PUBLICAS" in m or "OBRAS PÚBLICAS" in m or "VIALIDAD" in m:
        return "MOP"
    if tm == "SERVIU" or "SERVIU" in m or "VIVIENDA Y URBANIZ" in m:
        return "SERVIU"
    if "MINVU" in tm or "SUBSECRETARIA DE VIVIENDA" in m or "SUBSECRETARÍA DE VIVIENDA" in m:
        return "MINVU Subsecretaría"
    return "Otra"


def _normalizar_moneda_m7(moneda: str | None) -> str:
    txt = (moneda or "CLP").strip().upper()
    if txt in ("CLP", "PESO", "PESO CHILENO", "PESOS", "$"):
        return "CLP"
    if "UF" in txt or txt == "CLF":
        return "CLF"
    if "USD" in txt or "DOLAR" in txt or "DÓLAR" in txt:
        return "USD"
    return txt


def evaluar_desierta_m7(
    codigo: str,
    monto_clp: float | None,
    moneda: str = "CLP",
    tipo_mandante: str | None = None,
    mandante: str | None = None,
) -> dict:
    """Ejecuta el modelo Logit M7 (modelos.riesgo_desierta) y devuelve dict auditable."""
    inst = _normalizar_institucion_m7(tipo_mandante, mandante)
    mon = _normalizar_moneda_m7(moneda)
    if inst not in INSTITUCIONES:
        inst = "Otra"
    r = predecir_riesgo(codigo, monto=monto_clp, moneda=mon, institucion=inst)
    return {
        **asdict(r),
        "institucion_usada": inst,
        "moneda_usada": mon,
        "uso_recomendado": "Semáforo de riesgo (ROC-AUC prueba 0,64; tasa base ~1,08%). No es predicción exacta.",
        "advertencia_monto": (
            "Los coeficientes de monto de M7 provienen de CSV donde varias adjudicadas traían el "
            "monto adjudicado en vez del presupuesto oficial; reestimar tras correr "
            "descargar_presupuestos_api.py."
        ),
    }


# --- Capa P(ganar | oferta) enchufable --------------------------------------------------

def _cargar_modelo_ganar(ruta: Path = RUTA_MODELO_GANAR) -> dict | None:
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return None


def estimar_prob_ganar(
    razon_oferta_presupuesto: float,
    n_competidores: int = 5,
    tipo_contrato: str = "suma_alzada",
    modelo_ganar: dict | None = None,
) -> dict:
    """Estima P(ganar | oferta / presupuesto_actualizado).

    Si existe ``modelos/riesgo_ganar/modelo_ganar.json`` (entrenado con presupuestos_api_obras.csv),
    evalúa el logit calibrado. Mientras tanto, usa una curva logística provisional y transparente
    anclada a 1/n_competidores en razón=1,00.
    """
    n_comp = max(1, int(n_competidores))
    modelo = modelo_ganar if modelo_ganar is not None else _cargar_modelo_ganar()

    if modelo and "coeficientes" in modelo:
        coef = modelo["coeficientes"]
        est = modelo.get("estandarizacion", {})
        feats = {
            "razon_oferta_presupuesto": razon_oferta_presupuesto,
            "log_competencia_esperada": math.log(n_comp),
            "es_suma_alzada": 1.0 if tipo_contrato == "suma_alzada" else 0.0,
        }
        logit = coef.get("const", 0.0)
        for k, b in coef.items():
            if k == "const" or k not in feats:
                continue
            val = feats[k]
            if k in est and est[k].get("desv", 0) > 0:
                val = (val - est[k]["media"]) / est[k]["desv"]
            logit += b * val
        p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
        return {
            "prob_ganar": round(p, 4),
            "estado": "calibrado_api",
            "version": modelo.get("version", "logit_ganar_v1"),
            "advertencia": None,
        }

    # Curva logística provisional (en razón=1,00 produce ~1/n_comp; sensibilidad -12,5 por unidad de razón)
    # Con n=5: r=0,90 -> ~46%, r=1,00 -> 20%, r=1,10 -> ~6,7%, r=1,15 -> ~3,7%.
    p_base = min(0.85, max(0.05, 1.0 / n_comp))
    intercepto = math.log(p_base / (1.0 - p_base))
    pendiente = -12.5
    logit = intercepto + pendiente * (razon_oferta_presupuesto - 1.0)
    p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
    return {
        "prob_ganar": round(p, 4),
        "estado": "provisional_sin_presupuestos_api",
        "version": "curva_provisional_v0",
        "advertencia": (
            "Curva P(ganar) provisional (anclada a 1/n_competidores en 1,00x presupuesto). "
            "Ejecuta descargar_presupuestos_api.py y entrena el logit de ofertas para reemplazarla."
        ),
    }


# --- Ventanas históricas correlacionadas del INE IPMIC ----------------------------------

def _construir_ventanas_ine(
    pesos_canasta: dict[str, float],
    plazo_meses: int,
    ipmic: dict,
) -> tuple[list[dict[str, float]], dict[str, str]]:
    """Extrae ventanas reales de longitud h=min(plazo_meses, 24) desde ipmic_ine.json.

    Cada ventana conserva las variaciones simultáneas de todos los grupos presentes en la
    canasta del proyecto, preservando su correlación empírica real 2019-2026 sin supuestos
    gaussianos.
    """
    h = max(1, min(int(plazo_meses), 24))
    series_por_clave: dict[str, dict[str, float]] = {}
    glosas: dict[str, str] = {}

    for clave in pesos_canasta:
        nivel, cod = clave.split(":", 1)
        if nivel == "grupo" and cod in ipmic["grupos"]:
            obj = ipmic["grupos"][cod]
        elif nivel == "division" and cod in ipmic["divisiones"]:
            obj = ipmic["divisiones"][cod]
        else:
            obj = ipmic["general"]
        series_por_clave[clave] = obj["serie"]
        glosas[clave] = obj["glosa"]

    # Intersección de meses disponibles en todas las series de la canasta (2019-01..2026-10)
    meses_comunes = sorted(set.intersection(*(set(s) for s in series_por_clave.values())))
    ventanas: list[dict[str, float]] = []
    for i in range(0, len(meses_comunes) - h):
        m_ini = meses_comunes[i]
        m_fin = meses_comunes[i + h]
        fila: dict[str, float] = {}
        valida = True
        for clave, serie in series_por_clave.items():
            v0, v1 = serie.get(m_ini, 0.0), serie.get(m_fin, 0.0)
            if v0 <= 0 or v1 <= 0:
                valida = False
                break
            fila[clave] = (v1 / v0) - 1.0
        if valida:
            ventanas.append(fila)
    return ventanas, glosas


# --- Motor Monte Carlo correlacionado ---------------------------------------------------

def _generar_escenarios_base(
    pesos_canasta: dict[str, float],
    plazo_meses: int,
    tipo_contrato: str,
    reajuste_polinomico: bool,
    cobertura_reajuste: float,
    peso_materiales: float,
    n_iteraciones: int,
    semilla: int,
    ipmic: dict,
    tasa_financiera_anual_pct: float | None = None,
) -> tuple[list[dict], dict[str, str]]:
    """Pre-genera N escenarios correlacionados (Common Random Numbers para toda la grilla)."""
    if tipo_contrato not in TIPOS_CONTRATO:
        raise ValueError(f"tipo_contrato debe ser uno de {TIPOS_CONTRATO}, no '{tipo_contrato}'.")
    rng = random.Random(semilla)
    ventanas, glosas = _construir_ventanas_ine(pesos_canasta, plazo_meses, ipmic)
    if not ventanas:
        raise ValueError("No hay suficientes ventanas históricas del INE para simular el plazo indicado.")

    n_ventanas = len(ventanas)
    frac_no_cubierta = (1.0 - cobertura_reajuste) if reajuste_polinomico else 1.0

    # Para plazos > 24 meses, componer bloques históricos independientes (evita extrapolar
    # linealmente un único shock de 24m a 5-10 años y preserva correlación intra-bloque).
    n_bloques_24 = max(1, plazo_meses // 24) if plazo_meses > 24 else 1
    resto_meses = (plazo_meses % 24) if plazo_meses > 24 else 0
    ventanas_resto: list[dict[str, float]] = []
    if resto_meses > 0:
        ventanas_resto, _ = _construir_ventanas_ine(pesos_canasta, resto_meses, ipmic)

    # Parámetros editables por defecto de desvío de ejecución y extensión de plazo
    # Suma alzada asume mayor riesgo de cantidades/productividad que precios unitarios.
    if tipo_contrato == "suma_alzada":
        desvio_tri = (-0.03, 0.015, 0.13)   # min, moda, max sobre costo base
    else:
        desvio_tri = (-0.02, 0.005, 0.065)

    # Extensión de plazo no compensada (meses extra) × costo indirecto/financiero mensual.
    # Si llega tasa financiera real (TPM + spread), combina 0,5% GG + costo financiero mensual real.
    atraso_meses_tri = (0.0, 0.8, 4.0)
    tasa_gg_mensual = (
        0.005 + (float(tasa_financiera_anual_pct) / 100.0) / 12.0
        if tasa_financiera_anual_pct is not None
        else 0.012
    )

    escenarios: list[dict] = []
    claves = list(pesos_canasta)

    for _ in range(n_iteraciones):
        bloques = [ventanas[rng.randrange(n_ventanas)] for _ in range(n_bloques_24)]
        bloque_resto = ventanas_resto[rng.randrange(len(ventanas_resto))] if ventanas_resto else None
        alza_mat_total = 0.0
        contrib_mat: dict[str, float] = {}

        for clave in claves:
            w = pesos_canasta[clave]
            # Composición multiplicativa exacta entre bloques + pequeño ruido continuo
            acum = 1.0
            for b in bloques:
                acum *= (1.0 + b[clave])
            if bloque_resto is not None:
                acum *= (1.0 + bloque_resto[clave])
            var_grupo = (acum - 1.0) + rng.gauss(0.0, 0.012)
            # Exposición promedio durante ejecución (0,5 curva S) × peso materiales × parte no cubierta
            impacto_pct = w * peso_materiales * 0.5 * var_grupo * frac_no_cubierta
            contrib_mat[clave] = impacto_pct
            alza_mat_total += impacto_pct

        desvio_obra = rng.triangular(*desvio_tri)
        meses_extra = rng.triangular(*atraso_meses_tri)
        impacto_atraso = meses_extra * tasa_gg_mensual

        factor_costo = max(0.5, 1.0 + alza_mat_total + desvio_obra + impacto_atraso)
        escenarios.append({
            "factor_costo": factor_costo,
            "alza_mat_total": alza_mat_total,
            "contrib_mat": contrib_mat,
            "desvio_obra": desvio_obra,
            "impacto_atraso": impacto_atraso,
        })

    return escenarios, glosas


def evaluar_escenarios_para_oferta(
    oferta_clp: float,
    costo_esperado_clp: float,
    escenarios: list[dict],
    glosas: dict[str, str],
    margen_meta_pct: float = 8.0,
    incluir_tornado: bool = True,
) -> dict:
    """Evalúa la distribución de margen, P(pérdida), P10 y Tornado Spearman para una oferta."""
    if oferta_clp <= 0 or costo_esperado_clp <= 0:
        raise ValueError("oferta_clp y costo_esperado_clp deben ser mayores a cero.")

    n = len(escenarios)
    margenes_clp: list[float] = []
    margenes_pct: list[float] = []

    for sc in escenarios:
        costo_real = costo_esperado_clp * sc["factor_costo"]
        m_clp = oferta_clp - costo_real
        m_pct = (m_clp / oferta_clp) * 100.0
        margenes_clp.append(m_clp)
        margenes_pct.append(m_pct)

    m_clp_ord = sorted(margenes_clp)
    m_pct_ord = sorted(margenes_pct)

    n_peor_10 = max(1, int(math.floor(0.10 * n)))
    cvar_10_pct = sum(m_pct_ord[:n_peor_10]) / n_peor_10
    cvar_10_clp = sum(m_clp_ord[:n_peor_10]) / n_peor_10

    n_perdida = sum(1 for x in margenes_clp if x < 0.0)
    n_bajo_meta = sum(1 for x in margenes_pct if x < margen_meta_pct)

    salida = {
        "n_iteraciones": n,
        "oferta_clp": round(oferta_clp),
        "costo_esperado_base_clp": round(costo_esperado_clp),
        "margen_planificado_pct": round((oferta_clp - costo_esperado_clp) / oferta_clp * 100.0, 2),
        "margen_esperado_clp": round(sum(margenes_clp) / n),
        "margen_esperado_pct": round(sum(margenes_pct) / n, 2),
        "margen_mediano_pct": round(_percentil(m_pct_ord, 0.50), 2),
        "margen_p10_clp": round(_percentil(m_clp_ord, 0.10)),
        "margen_p10_pct": round(_percentil(m_pct_ord, 0.10), 2),
        "cvar_10_clp": round(cvar_10_clp),
        "cvar_10_pct": round(cvar_10_pct, 2),
        "margen_p90_pct": round(_percentil(m_pct_ord, 0.90), 2),
        "prob_perdida_pct": round(100.0 * n_perdida / n, 2),
        "prob_bajo_meta_pct": round(100.0 * n_bajo_meta / n, 2),
        "margen_meta_pct": margen_meta_pct,
    }

    if incluir_tornado:
        factores: list[tuple[str, str, list[float]]] = [
            ("desvio_ejecucion", "Desvío de ejecución / productividad de obra",
             [sc["desvio_obra"] for sc in escenarios]),
            ("extension_plazo", "Sobrecosto indirecto y financiero por extensión de plazo",
             [sc["impacto_atraso"] for sc in escenarios]),
        ]
        for clave, glosa in glosas.items():
            serie_f = [sc["contrib_mat"][clave] for sc in escenarios]
            if any(abs(x) > 1e-9 for x in serie_f):
                factores.append((clave, f"Alza materiales: {glosa}", serie_f))

        tornado = []
        for cod, etiqueta, xs in factores:
            rho = spearman(xs, margenes_pct)
            tornado.append({
                "factor": cod,
                "descripcion": etiqueta,
                "correlacion_spearman": round(rho, 4),
                "impacto_absoluto": round(abs(rho), 4),
            })
        tornado.sort(key=lambda x: x["impacto_absoluto"], reverse=True)
        salida["tornado_spearman"] = tornado

    return salida


# --- Orquestador híbrido principal ------------------------------------------------------

def evaluar_riesgo_hibrido(
    presupuesto_actualizado_clp: float,
    codigo: str = "SIN-CODIGO",
    division: str = "42",
    pesos_canasta: dict[str, float] | None = None,
    oferta_clp: float | None = None,
    costo_estimado_clp: float | None = None,
    costo_sobre_presupuesto_ratio: float = 0.88,
    costo_ofertar_clp: float | None = None,
    plazo_meses: int = 12,
    tipo_contrato: str = "suma_alzada",
    reajuste_polinomico: bool = False,
    cobertura_reajuste: float = 0.80,
    peso_materiales: float = 0.55,
    n_competidores: int | None = None,
    margen_meta_pct: float = 8.0,
    tipo_mandante: str | None = None,
    mandante: str | None = None,
    moneda: str = "CLP",
    n_iteraciones: int = 3000,
    semilla: int = 20261219,
    ipmic: dict | None = None,
    datos_mercado: dict | None = None,
) -> dict:
    """Combina M7 (desierta) + Monte Carlo correlacionado (INE) + P(ganar) -> Valor Esperado."""
    presupuesto_actualizado_clp = _validar_finito("presupuesto_actualizado_clp", presupuesto_actualizado_clp)
    costo_sobre_presupuesto_ratio = _validar_finito("costo_sobre_presupuesto_ratio", costo_sobre_presupuesto_ratio)
    peso_materiales = _validar_finito("peso_materiales", peso_materiales)
    cobertura_reajuste = _validar_finito("cobertura_reajuste", cobertura_reajuste)
    margen_meta_pct = _validar_finito("margen_meta_pct", margen_meta_pct)
    if oferta_clp is not None:
        oferta_clp = _validar_finito("oferta_clp", oferta_clp)
    if costo_estimado_clp is not None:
        costo_estimado_clp = _validar_finito("costo_estimado_clp", costo_estimado_clp)
    if costo_ofertar_clp is not None:
        costo_ofertar_clp = _validar_finito("costo_ofertar_clp", costo_ofertar_clp)
    if isinstance(plazo_meses, bool) or not (1 <= int(plazo_meses) <= 120):
        raise ValueError("plazo_meses debe estar entre 1 y 120 meses.")
    if isinstance(n_iteraciones, bool) or not (100 <= int(n_iteraciones) <= 20_000):
        raise ValueError("n_iteraciones debe estar entre 100 y 20.000.")
    if presupuesto_actualizado_clp <= 0:
        raise ValueError("presupuesto_actualizado_clp debe ser mayor a cero.")
    if not (0.0 <= peso_materiales <= 1.0):
        raise ValueError("peso_materiales debe estar entre 0 y 1.")
    if not (0.0 <= cobertura_reajuste <= 1.0):
        raise ValueError("cobertura_reajuste debe estar entre 0 y 1.")
    if costo_sobre_presupuesto_ratio <= 0:
        raise ValueError("costo_sobre_presupuesto_ratio debe ser mayor a cero.")
    if oferta_clp is not None and oferta_clp <= 0:
        raise ValueError("oferta_clp debe ser mayor a cero.")
    if costo_estimado_clp is not None and costo_estimado_clp <= 0:
        raise ValueError("costo_estimado_clp debe ser mayor a cero.")
    if costo_ofertar_clp is not None and costo_ofertar_clp < 0:
        raise ValueError("costo_ofertar_clp no puede ser negativo.")
    if n_competidores is not None and (isinstance(n_competidores, bool) or int(n_competidores) < 1):
        raise ValueError("n_competidores debe ser al menos 1.")

    datos_ipmic = ipmic or cargar_ipmic()
    canasta_raw = pesos_canasta or {f"division:{division}": 1.0}
    if any(float(v) < 0 for v in canasta_raw.values()):
        raise ValueError("Los pesos de pesos_canasta no pueden ser negativos.")
    suma_pesos = sum(float(v) for v in canasta_raw.values())
    if suma_pesos <= 0:
        raise ValueError("La suma de pesos de pesos_canasta debe ser mayor a cero.")
    canasta = {k: round(float(v) / suma_pesos, 6) for k, v in canasta_raw.items() if float(v) > 0}

    # Si llegan datos de mercado en vivo, aprovechar competencia mediana real y TPM real
    origen_competencia = "parametro_usuario" if n_competidores is not None else "defecto"
    n_comp_efectivo = int(n_competidores) if n_competidores is not None else 5
    tasa_fin_anual = None
    if datos_mercado:
        comp_res = (datos_mercado.get("comparables_recientes") or {}).get("resumen") or {}
        if n_competidores is None and comp_res.get("competencia_mediana_oferentes"):
            n_comp_efectivo = int(comp_res["competencia_mediana_oferentes"])
            origen_competencia = "comparables_mercado_publico"
        fin_ref = (datos_mercado.get("macro") or {}).get("costo_financiero_referencia") or {}
        if fin_ref.get("tasa_anual_estimada_pct") is not None:
            tasa_fin_anual = float(fin_ref["tasa_anual_estimada_pct"])

    costo_base = (
        float(costo_estimado_clp)
        if costo_estimado_clp is not None
        else float(presupuesto_actualizado_clp) * float(costo_sobre_presupuesto_ratio)
    )
    oferta_eval = float(oferta_clp) if oferta_clp is not None else float(presupuesto_actualizado_clp)
    costo_estudiar = (
        float(costo_ofertar_clp)
        if costo_ofertar_clp is not None
        else max(150_000.0, min(15_000_000.0, float(presupuesto_actualizado_clp) * 0.005))
    )

    # 1. Semáforo de desierta (M7 real)
    desierta_m7 = evaluar_desierta_m7(
        codigo=codigo,
        monto_clp=presupuesto_actualizado_clp,
        moneda=moneda,
        tipo_mandante=tipo_mandante,
        mandante=mandante,
    )
    p_desierta = desierta_m7["probabilidad"]

    # 2. Escenarios correlacionados de costos (Common Random Numbers)
    escenarios, glosas = _generar_escenarios_base(
        pesos_canasta=canasta,
        plazo_meses=plazo_meses,
        tipo_contrato=tipo_contrato,
        reajuste_polinomico=reajuste_polinomico,
        cobertura_reajuste=cobertura_reajuste,
        peso_materiales=peso_materiales,
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        ipmic=datos_ipmic,
        tasa_financiera_anual_pct=tasa_fin_anual,
    )

    # 3. Evaluación detallada en la oferta objetivo (con Tornado Spearman completo)
    mc_objetivo = evaluar_escenarios_para_oferta(
        oferta_clp=oferta_eval,
        costo_esperado_clp=costo_base,
        escenarios=escenarios,
        glosas=glosas,
        margen_meta_pct=margen_meta_pct,
        incluir_tornado=True,
    )
    razon_obj = oferta_eval / presupuesto_actualizado_clp
    ganar_obj = estimar_prob_ganar(razon_obj, n_competidores=n_comp_efectivo, tipo_contrato=tipo_contrato)
    ve_obj = ganar_obj["prob_ganar"] * (1.0 - p_desierta) * mc_objetivo["margen_esperado_clp"] - costo_estudiar

    # 4. Curva de Valor Esperado sobre la grilla de precios candidatos
    grilla_extra = (1.20, 1.25) if (costo_base / presupuesto_actualizado_clp) > 0.98 else ()
    razones = sorted({*GRILLA_RAZONES_DEFECTO, *grilla_extra, round(razon_obj, 4)})
    curva: list[dict] = []
    for r in razones:
        p_of = presupuesto_actualizado_clp * r
        mc = evaluar_escenarios_para_oferta(
            oferta_clp=p_of,
            costo_esperado_clp=costo_base,
            escenarios=escenarios,
            glosas=glosas,
            margen_meta_pct=margen_meta_pct,
            incluir_tornado=False,
        )
        pg = estimar_prob_ganar(r, n_competidores=n_comp_efectivo, tipo_contrato=tipo_contrato)
        ve = pg["prob_ganar"] * (1.0 - p_desierta) * mc["margen_esperado_clp"] - costo_estudiar
        curva.append({
            "razon_sobre_presupuesto_actualizado": round(r, 4),
            "oferta_clp": round(p_of),
            "prob_ganar_pct": round(pg["prob_ganar"] * 100.0, 2),
            "margen_esperado_pct": mc["margen_esperado_pct"],
            "margen_esperado_clp": mc["margen_esperado_clp"],
            "margen_p10_pct": mc["margen_p10_pct"],
            "prob_perdida_si_gana_pct": mc["prob_perdida_pct"],
            "valor_esperado_clp": round(ve),
        })

    optimo_ve = max(curva, key=lambda x: x["valor_esperado_clp"])
    conservadores = [c for c in curva if c["prob_perdida_si_gana_pct"] <= 15.0]
    optimo_conservador = max(conservadores, key=lambda x: x["valor_esperado_clp"]) if conservadores else max(
        curva, key=lambda x: x["margen_p10_pct"]
    )

    # 5. Semáforo integrado para la oferta evaluada
    p_perd = mc_objetivo["prob_perdida_pct"]
    if ve_obj <= 0 or p_perd >= 30.0:
        nivel_global = "alto_riesgo"
    elif p_perd >= 15.0 or desierta_m7["nivel"] == "alto":
        nivel_global = "cautela"
    else:
        nivel_global = "favorable"

    advertencias = [desierta_m7["advertencia_monto"]]
    if ganar_obj["advertencia"]:
        advertencias.append(ganar_obj["advertencia"])
    if datos_mercado and origen_competencia == "comparables_mercado_publico":
        n_muestra = ((datos_mercado.get("comparables_recientes") or {}).get("resumen") or {}).get("n_con_competencia", 0)
        if 0 < n_muestra < 3:
            advertencias.append(
                f"Competencia estimada con pocos comparables recientes (n={n_muestra}); "
                "ajusta n_competidores si conoces mejor el mercado local."
            )
    advertencias.append(
        "Los desvíos de ejecución/productividad y extensión de plazo son supuestos editables "
        "hasta calibrar con datos reales de ejecución (modificaciones MOP o historial propio)."
    )

    return {
        "codigo": codigo,
        "semaforo_integrado": nivel_global,
        "parametros_simulacion": {
            "presupuesto_actualizado_clp": round(presupuesto_actualizado_clp),
            "oferta_evaluada_clp": round(oferta_eval),
            "razon_oferta_sobre_actualizado": round(razon_obj, 4),
            "costo_esperado_base_clp": round(costo_base),
            "costo_ofertar_clp": round(costo_estudiar),
            "plazo_meses": plazo_meses,
            "tipo_contrato": tipo_contrato,
            "reajuste_polinomico": reajuste_polinomico,
            "cobertura_reajuste": cobertura_reajuste if reajuste_polinomico else 0.0,
            "peso_materiales": peso_materiales,
            "n_competidores_esperados": n_comp_efectivo,
            "origen_competencia": origen_competencia,
            "tasa_financiera_anual_pct": tasa_fin_anual,
            "n_iteraciones": n_iteraciones,
            "semilla": semilla,
            "canasta_ine": canasta,
        },
        "mercado_vivo": datos_mercado,
        "desierta_m7": desierta_m7,
        "probabilidad_ganar": ganar_obj,
        "monte_carlo_oferta": mc_objetivo,
        "valor_esperado_oferta": {
            "valor_esperado_clp": round(ve_obj),
            "formula": "P(ganar) * (1 - P(desierta_M7)) * E[Margen] - Costo_ofertar",
            "conviene_ofertar_por_ve": ve_obj > 0,
        },
        "recomendaciones_precio": {
            "optimo_valor_esperado": optimo_ve,
            "conservador_max_15pct_perdida": optimo_conservador,
        },
        "curva_valor_esperado": curva,
        "advertencias": advertencias,
    }


def evaluar_riesgo_hibrido_caso(
    indice,
    caso_id: str,
    fecha_base: str | None = None,
    fecha_destino: str | None = None,
    rezago_meses_defecto: int = 12,
    plazo_meses: int = 12,
    oferta_clp: float | None = None,
    costo_estimado_clp: float | None = None,
    costo_sobre_presupuesto_ratio: float = 0.88,
    costo_ofertar_clp: float | None = None,
    tipo_contrato: str = "suma_alzada",
    reajuste_polinomico: bool = False,
    cobertura_reajuste: float = 0.80,
    peso_materiales: float = 0.55,
    n_competidores: int | None = None,
    margen_meta_pct: float = 8.0,
    n_iteraciones: int = 3000,
    semilla: int = 20261219,
    datos_mercado: dict | None = None,
) -> dict:
    """Pipeline completo sobre una licitación indexada: Presupuesto al Presente → M7 + Monte Carlo."""
    pres = actualizar_presupuesto_caso(
        indice,
        caso_id,
        fecha_base=fecha_base,
        fecha_destino=fecha_destino,
        rezago_meses_defecto=rezago_meses_defecto,
        plazo_meses=plazo_meses,
    )
    lic = indice.licitacion(caso_id) or {}
    div = pres["division_ipmic"]["codigo"]
    canasta = (
        pres["actualizacion_por_partida"]["cobertura_clasificacion"]["pesos_canasta"]
        if pres["actualizacion_por_partida"]
        else {f"division:{div}": 1.0}
    )

    hibrido = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=pres["resumen"]["monto_actualizado_clp"],
        codigo=pres["codigo"],
        division=div,
        pesos_canasta=canasta,
        oferta_clp=oferta_clp,
        costo_estimado_clp=costo_estimado_clp,
        costo_sobre_presupuesto_ratio=costo_sobre_presupuesto_ratio,
        costo_ofertar_clp=costo_ofertar_clp,
        plazo_meses=plazo_meses,
        tipo_contrato=tipo_contrato,
        reajuste_polinomico=reajuste_polinomico,
        cobertura_reajuste=cobertura_reajuste,
        peso_materiales=peso_materiales,
        n_competidores=n_competidores,
        margen_meta_pct=margen_meta_pct,
        tipo_mandante=lic.get("tipo_mandante"),
        mandante=lic.get("mandante"),
        moneda=lic.get("moneda") or "CLP",
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        datos_mercado=datos_mercado,
    )

    return {
        "codigo": pres["codigo"],
        "nombre": pres["nombre"],
        "mandante": pres["mandante"],
        "presupuesto_al_presente": {
            "origen_fecha_base": pres["origen_fecha_base"],
            "resumen": pres["resumen"],
            "cuadratura_ficha_itemizado": pres["cuadratura_ficha_itemizado"],
            "top_impulsores_desfase": (
                pres["actualizacion_por_partida"]["top_impulsores_desfase"]
                if pres["actualizacion_por_partida"]
                else []
            ),
            "banderas_calidad": pres["banderas_calidad"],
        },
        **{k: v for k, v in hibrido.items() if k != "codigo"},
    }


def puertos_hibridos_para_caso(
    indice,
    caso_id: str,
    registro=None,
    **kwargs,
):
    """Construye un `PuertosCondicion1` conectado para `agente.router.armar_salida_condicion_1`.

    Evalúa una sola vez (lazy) el pipeline Presupuesto al Presente + M7 + Monte Carlo y
    puebla los tres puertos (`analizar_presupuesto`, `predecir_riesgo`, `ponderar_riesgo`)
    con `estado='conectado'` y sus `calculo_id` si se entrega `registro`.
    """
    from agente.router import PuertosCondicion1
    from agente.tipos import ModuloDesconectado

    cache: dict[str, dict | str | None] = {}

    def _correr() -> tuple[dict, str | None]:
        if "res" not in cache:
            res = evaluar_riesgo_hibrido_caso(indice, caso_id, **kwargs)
            cid = (
                registro.guardar_calculo(caso_id, "riesgo_hibrido_evaluar", kwargs, res, "hib")
                if registro is not None
                else None
            )
            cache["res"] = res
            cache["cid"] = cid
        return cache["res"], cache["cid"]  # type: ignore[return-value]

    def _p_presupuesto() -> ModuloDesconectado:
        res, cid = _correr()
        r = res["presupuesto_al_presente"]["resumen"]
        return ModuloDesconectado(
            estado="conectado",
            calculo_id=cid,
            resumen=(
                f"Presupuesto actualizado ({r['metodo_principal']}): "
                f"{r['monto_original_clp']:,} → {r['monto_actualizado_clp']:,} CLP "
                f"({r['delta_pct']:+.2f}%, {r['fecha_base_usada']} a {r['fecha_destino_usada']})."
            ),
            nota="Actualizado con INE IPMIC base 2019=100.",
        )

    def _p_predictivo() -> ModuloDesconectado:
        res, cid = _correr()
        m7 = res["desierta_m7"]
        mc = res["monte_carlo_oferta"]
        return ModuloDesconectado(
            estado="conectado",
            calculo_id=cid,
            resumen=(
                f"Semáforo M7 desierta: {m7['nivel']} (p={m7['probabilidad']:.4f}, "
                f"{m7['veces_tasa_base']}x tasa base). Monte Carlo ({mc['n_iteraciones']} esc.): "
                f"margen esperado {mc['margen_esperado_pct']}%, P10 {mc['margen_p10_pct']}%, "
                f"P(pérdida) {mc['prob_perdida_pct']}%."
            ),
            nota="Combina Logit M7 (semáforo) + Monte Carlo correlacionado con INE IPMIC.",
        )

    def _p_matriz() -> ModuloDesconectado:
        res, cid = _correr()
        ve = res["valor_esperado_oferta"]
        opt = res["recomendaciones_precio"]["optimo_valor_esperado"]
        return ModuloDesconectado(
            estado="conectado",
            calculo_id=cid,
            resumen=(
                f"Semáforo integrado: {res['semaforo_integrado']}. "
                f"VE oferta evaluada: {ve['valor_esperado_clp']:,} CLP. "
                f"Óptimo VE en {opt['razon_sobre_presupuesto_actualizado']}x presupuesto actualizado "
                f"(P(pérdida) {opt['prob_perdida_si_gana_pct']}%)."
            ),
            nota="Curva P(ganar) provisional hasta cargar presupuestos_api_obras.csv.",
        )

    return PuertosCondicion1(
        analizar_presupuesto=_p_presupuesto,
        predecir_riesgo=_p_predictivo,
        ponderar_riesgo=_p_matriz,
    )


def _cli():
    import argparse
    from conector.sesion import Sesion

    p = argparse.ArgumentParser(
        description="Motor híbrido de riesgo y rentabilidad (Presupuesto al Presente + M7 + Monte Carlo)."
    )
    p.add_argument("--caso", help="Código de licitación descargada (ej. C01, 6-36-LP26).")
    p.add_argument("--monto", type=float, help="Monto original en CLP (modo directo sin --caso).")
    p.add_argument("--fecha-base", help="Mes base del presupuesto (ej. 2023-06).")
    p.add_argument("--fecha-destino", help="Mes destino (por defecto último mes INE).")
    p.add_argument("--rezago", type=int, default=12, help="Rezago supuesto en meses si no hay fecha base.")
    p.add_argument("--oferta", type=float, help="Precio a ofertar en CLP (default = presupuesto actualizado).")
    p.add_argument("--costo", type=float, help="Costo base estimado por la constructora en CLP.")
    p.add_argument("--plazo", type=int, default=12, help="Plazo de ejecución en meses.")
    p.add_argument("--contrato", default="suma_alzada", choices=list(TIPOS_CONTRATO))
    p.add_argument("--reajuste", action="store_true", help="Activa cobertura por reajuste polinómico.")
    p.add_argument("--competidores", type=int, default=5, help="Competidores esperados.")
    p.add_argument("--division", default="42", choices=["41", "42", "43"])
    p.add_argument("--iteraciones", type=int, default=3000)
    args = p.parse_args()

    if args.caso:
        sesion = Sesion(":memory:", ocr=(None, None))
        fotos = sesion.fotos()
        if args.caso not in fotos:
            raise SystemExit(f"Caso {args.caso} no encontrado. Disponibles: {', '.join(sorted(fotos))}")
        sesion.indice.ingerir_foto(args.caso, fotos[args.caso])
        res = evaluar_riesgo_hibrido_caso(
            sesion.indice,
            args.caso,
            fecha_base=args.fecha_base,
            fecha_destino=args.fecha_destino,
            rezago_meses_defecto=args.rezago,
            plazo_meses=args.plazo,
            oferta_clp=args.oferta,
            costo_estimado_clp=args.costo,
            tipo_contrato=args.contrato,
            reajuste_polinomico=args.reajuste,
            n_competidores=args.competidores,
            n_iteraciones=args.iteraciones,
        )
    elif args.monto:
        if args.fecha_base:
            act = actualizar_presupuesto_global(
                args.monto, args.fecha_base, fecha_destino=args.fecha_destino, division=args.division
            )
            pres_act = act["monto_actualizado_clp"]
        else:
            act = None
            pres_act = args.monto
        res = {
            "presupuesto_al_presente": act,
            **evaluar_riesgo_hibrido(
                presupuesto_actualizado_clp=pres_act,
                division=args.division,
                oferta_clp=args.oferta,
                costo_estimado_clp=args.costo,
                plazo_meses=args.plazo,
                tipo_contrato=args.contrato,
                reajuste_polinomico=args.reajuste,
                n_competidores=args.competidores,
                n_iteraciones=args.iteraciones,
            ),
        }
    else:
        raise SystemExit("Indica --caso <CODIGO> o --monto <CLP>.")

    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
