"""Motor híbrido de riesgo y rentabilidad para constructoras en obra pública.

Combina cuatro capas deterministas y auditables (sin red y solo librería estándar):
1. Presupuesto al presente con índices oficiales INE IPMIC (agente.reglas.presupuesto).
2. Semáforo Logit M7 de licitación desierta (modelos.riesgo_desierta.predecir).
3. Simulación de Monte Carlo correlacionada por partida usando ventanas históricas reales
   de los 18 grupos y 3 divisiones del IPMIC (2019-2026) + supuestos editables de ejecución,
   tipo de contrato (suma alzada vs precios unitarios) y reajuste polinómico.
4. Curva de probabilidad de ganar P(ganar | no desierta, oferta) enchufable (modelo O1 con
   competencia esperada causal si existe modelo_ganar.json; si no, curva provisional marcada)
   y cálculo de Valor Esperado:

       VE(p) = (1 - P(desierta | p)) * P(ganar | no desierta, p) * E[Margen(p)] - Costo_ofertar

   P(desierta | p) usa la oferta MÍNIMA esperada = mín(p, mercado), con el mercado integrado
   sobre el error típico de estimación (±21 %): el logit se entrenó con la oferta más baja,
   no con la propia.
"""
from __future__ import annotations

import json
import math
import re
import random
import statistics
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from agente.reglas.presupuesto import (
    actualizar_presupuesto_caso,
    actualizar_presupuesto_global,
    cargar_ipmic,
)
from modelos.riesgo_desierta.predecir import INSTITUCIONES, predecir_riesgo, unidad_de

RAIZ_REPO = Path(__file__).resolve().parent.parent.parent
RUTA_MODELO_GANAR = RAIZ_REPO / "modelos" / "riesgo_ganar" / "modelo_ganar.json"
RUTA_MODELO_DESIERTA_O1 = (
    RAIZ_REPO / "modelos" / "riesgo_desierta" / "modelo" / "modelo_desierta_brecha_o1.json"
)

DEFINICIONES_DESIERTA = {
    "desierta_m7": (
        "Tasa base ~1%: licitaciones de obras de todos los mandantes 2020-2025 con al menos una "
        "oferta; desiertas / (adjudicadas + desiertas). Semáforo general, discrimina débil (AUC 0,64)."
    ),
    "desierta_brecha_o1": (
        "Tasa base 8-10%: obras MOP O1 2019-2025 con oferta valorada; sube de 5,7% a 36,8% según la "
        "oferta más baja / presupuesto oficial. Es la que respalda la tesis de precio."
    ),
    "no_comparar_con": (
        "18,3% vs 14,1% (licitaciones de terminación de obras 2024-2025 contra el resto) es otro universo."
    ),
}
TIPOS_CONTRATO = ("suma_alzada", "precios_unitarios")
# Error típico propio de cada proyecto en la razón mercado/presupuesto (±21 % medido por el
# equipo en obras MOP 2019-2024), como desviación del log de la razón.
SIGMA_LOG_BRECHA_MERCADO = math.log(1.21)
_N_CUADRATURA = 15
_Z_CUADRATURA = tuple(
    statistics.NormalDist().inv_cdf((i + 0.5) / _N_CUADRATURA) for i in range(_N_CUADRATURA)
)
GRILLA_RAZONES_DEFECTO = (0.88, 0.92, 0.96, 1.00, 1.05, 1.10, 1.15)
VARIACIONES_ARANA_DEFECTO = (-20, -10, 0, 10, 20, 30, 40)
GRILLA_EXIGENCIA_VAN_PCT = (8.0, 10.0, 12.0, 15.0, 18.0, 22.0, 25.0, 30.0)


# --- Utilidades estadísticas (biblioteca estándar) --------------------------------------

def _validar_finito(nombre: str, valor: int | float) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{nombre} debe ser numérico.")
    f = float(valor)
    if not math.isfinite(f):
        raise ValueError(f"{nombre} debe ser un número finito.")
    return f


def _dato_mercado(valor, minimo: float, maximo: float) -> float | None:
    """Un número que llega de datos externos: finito y en rango, o None (se usa el defecto)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    f = float(valor)
    return f if math.isfinite(f) and minimo <= f <= maximo else None


def _validar_positivo(nombre: str, valor: int | float) -> float:
    """Finito y > 0: un NaN o un cero no pueden volverse una probabilidad válida."""
    f = _validar_finito(nombre, valor)
    if f <= 0:
        raise ValueError(f"{nombre} debe ser mayor que cero.")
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
    if "UF" in txt or "FOMENTO" in txt or txt == "CLF":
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


# --- Capa P(desierta | brecha oficial) calibrada O1 MOP ---------------------------------

@lru_cache(maxsize=2)
def _cargar_modelo_desierta_o1(ruta: Path = RUTA_MODELO_DESIERTA_O1) -> dict | None:
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return None


def evaluar_desierta_brecha_o1(
    codigo: str,
    monto_oficial_clp: float,
    brecha_sobre_oficial: float,
    tipo_mandante: str | None = None,
    modelo: dict | None = None,
    tipo_licitacion: str | None = None,
) -> dict:
    """Estima P(desierta | brecha sobre presupuesto oficial) con el logit calibrado O1 MOP.

    Corrige la inversión de signo cuando el presupuesto oficial está desfasado: a mayor
    `brecha_sobre_oficial` (= oferta o mercado / presupuesto_oficial), mayor es P(desierta).
    """
    m = modelo if modelo is not None else _cargar_modelo_desierta_o1()
    if not m or "coeficientes" not in m:
        return {
            "disponible": False,
            "probabilidad": None,
            "nivel": None,
            "confianza": "no_disponible",
        }
    coef = m["coeficientes"]
    est = m["estandarizacion"]
    A = float(m["historial"]["A"])
    P0 = float(m["historial"]["P0"])
    hist = m.get("historial_unidades_o1", {})

    un = unidad_de(codigo)
    n_u, d_u = hist.get(un, [0, 0])
    brecha = max(0.25, min(3.0, _validar_positivo("brecha_sobre_oficial", brecha_sobre_oficial)))
    monto = max(1_000_000.0, _validar_positivo("monto_oficial_clp", monto_oficial_clp))
    feats = {
        "hist_tasa_unidad": (d_u + A * P0) / (n_u + A),
        "log_hist_n": math.log(n_u + 1),
        "log10_monto_clp": math.log10(monto),
        "log_brecha": math.log(brecha),
        "exceso_brecha": max(0.0, brecha - 1.0),
    }
    contrib: dict[str, float] = {}
    logit = float(coef.get("const", 0.0))
    for k, b in coef.items():
        if k == "const" or k not in feats:
            continue
        z = (feats[k] - est[k]["media"]) / est[k]["desv"] if est[k]["desv"] > 0 else feats[k]
        c = float(b) * z
        contrib[k] = round(c, 4)
        logit += c
    p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
    veces = p / P0 if P0 > 0 else 1.0
    nivel = "alto" if (p >= 0.18 or veces >= 2.0) else "medio" if (p >= 0.10 or veces >= 1.2) else "bajo"
    tm = (tipo_mandante or "").strip().upper()
    # Sufijo del código sin el año (6-36-LP26 -> LP), como extractor.normalizar.tipo_licitacion;
    # agente no importa extractor.
    m_tipo = re.search(r"-([A-Z][A-Z0-9])\d{2}$", codigo or "")
    tl = (tipo_licitacion or (m_tipo.group(1) if m_tipo else "")).strip().upper()
    # Alta confianza solo para MOP + O1, el universo de entrenamiento. Mandante desconocido o
    # licitación LP/L1/LE: es una referencia, con advertencia.
    en_alcance = tm == "MOP" and tl == "O1"
    if en_alcance:
        confianza, advertencia = "alta_o1_mop", None
    elif tm == "MOP" and not tl:
        confianza = "media_supone_o1"
        advertencia = ("Modelo calibrado con obras MOP O1; no se indicó el tipo de licitación y se "
                       "supuso O1. Confírmalo antes de usar la probabilidad.")
    else:
        confianza = "referencia_fuera_o1"
        fuera = [f"mandante '{tm or 'no indicado'}'" if tm != "MOP" else None,
                 f"licitación tipo {tl}" if tl and tl != "O1" else None]
        advertencia = ("Modelo calibrado con obras MOP O1 (ROC-AUC 0,75); "
                       + " y ".join(x for x in fuera if x) + " fuera del universo de entrenamiento.")
    return {
        "disponible": True,
        "version": m.get("version", "logit_desierta_brecha_o1_v1"),
        "probabilidad": round(p, 5),
        "tasa_base_o1": round(P0, 4),
        "veces_tasa_base": round(veces, 2),
        "nivel": nivel,
        "brecha_sobre_oficial": round(brecha, 4),
        "unidad": un,
        "unidad_conocida_o1": un in hist,
        "confianza": confianza,
        "contribuciones": contrib,
        "metricas_prueba": m.get("metricas_prueba"),
        "advertencia": advertencia,
    }


def evaluar_desierta_mercado_o1(
    codigo: str,
    monto_oficial_clp: float,
    brecha_mercado_esperada: float,
    razon_oferta_propia: float | None = None,
    tipo_mandante: str | None = None,
    sigma_log: float = SIGMA_LOG_BRECHA_MERCADO,
    modelo: dict | None = None,
    tipo_licitacion: str | None = None,
) -> dict:
    """P(desierta) para quien oferta, consistente con cómo se entrenó el logit O1.

    El logit O1 se entrenó con la oferta MÁS BAJA de cada licitación sobre el presupuesto
    oficial. Antes de ofertar esa cifra no se conoce: se integra la brecha de mercado esperada
    con error log-normal (cuadratura determinista de 15 cuantiles) y, si se indica la oferta
    propia, la oferta mínima es mín(propia, mercado). Así P(desierta) no depende de una oferta
    propia que nadie más ve, pero sí baja si yo oferto bajo un mercado caro.
    """
    base = max(0.25, min(3.0, _validar_positivo("brecha_mercado_esperada", brecha_mercado_esperada)))
    if razon_oferta_propia is not None:
        razon_oferta_propia = _validar_positivo("razon_oferta_propia", razon_oferta_propia)
    puntos = []
    ultimo = None
    for z in _Z_CUADRATURA:
        mercado = base * math.exp(sigma_log * z)
        minima = min(mercado, float(razon_oferta_propia)) if razon_oferta_propia else mercado
        ultimo = evaluar_desierta_brecha_o1(codigo, monto_oficial_clp, minima, tipo_mandante, modelo,
                                            tipo_licitacion=tipo_licitacion)
        if not ultimo.get("disponible"):
            return ultimo
        puntos.append(ultimo["probabilidad"])
    p = sum(puntos) / len(puntos)
    P0 = ultimo["tasa_base_o1"]
    veces = p / P0 if P0 > 0 else 1.0
    nivel = "alto" if (p >= 0.18 or veces >= 2.0) else "medio" if (p >= 0.10 or veces >= 1.2) else "bajo"
    return {
        **{k: v for k, v in ultimo.items() if k not in ("contribuciones", "brecha_sobre_oficial")},
        "probabilidad": round(p, 5),
        "veces_tasa_base": round(veces, 2),
        "nivel": nivel,
        "brecha_mercado_esperada": round(base, 4),
        "razon_oferta_propia": round(float(razon_oferta_propia), 4) if razon_oferta_propia else None,
        "sigma_log_brecha": round(sigma_log, 4),
        "metodo": (
            "Logit O1 entrenado con la oferta mínima / presupuesto oficial; se evalúa con la oferta "
            "mínima esperada = mín(oferta propia, mercado), integrando el mercado con error "
            "log-normal (±21 %) en 15 cuantiles."
        ),
    }


def competencia_esperada_unidad(codigo: str | None, modelo_ganar: dict | None = None) -> tuple[float, str]:
    """Competencia conocida antes de publicar: mediana histórica de la unidad o global O1."""
    modelo = modelo_ganar if modelo_ganar is not None else _cargar_modelo_ganar()
    comp = (modelo or {}).get("competencia_esperada") or {}
    un = unidad_de(codigo) if codigo else None
    if un and un in (comp.get("por_unidad") or {}):
        return float(comp["por_unidad"][un]), "historial_unidad_o1"
    if comp.get("global"):
        return float(comp["global"]), "mediana_global_o1"
    return 5.0, "defecto"


# --- Capa P(ganar | oferta) enchufable --------------------------------------------------

@lru_cache(maxsize=2)
def _cargar_modelo_ganar(ruta: Path = RUTA_MODELO_GANAR) -> dict | None:
    if ruta.exists():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return None


def estimar_prob_ganar(
    razon_oferta_presupuesto: float,
    n_competidores: float = 5,
    tipo_contrato: str = "suma_alzada",
    modelo_ganar: dict | None = None,
    monto_clp: float | None = None,
) -> dict:
    """Estima P(ganar | licitación no desierta, oferta / presupuesto_oficial).

    Usa ``modelos/riesgo_ganar/modelo_ganar.json`` (validado out-of-time con ofertas reales de
    licitaciones MOP O1 adjudicadas). `n_competidores` es la competencia ESPERADA antes de
    publicar (no la real, que solo se conoce tras la apertura). Si se pasa `modelo_ganar={}` o
    falta el JSON, cae a la curva logística provisional anclada a 1/n_competidores en 1,00.
    """
    n_comp = max(1.0, _validar_positivo("n_competidores", n_competidores))
    razon = max(0.05, _validar_positivo("razon_oferta_presupuesto", razon_oferta_presupuesto))
    if monto_clp is not None:
        monto_clp = _validar_positivo("monto_clp", monto_clp)
    modelo = modelo_ganar if modelo_ganar is not None else _cargar_modelo_ganar()

    if modelo and "coeficientes" in modelo:
        coef = modelo["coeficientes"]
        est = modelo.get("estandarizacion", {})
        log10_m = (
            math.log10(monto_clp)
            if (monto_clp is not None and monto_clp > 0)
            else float((est.get("log10_monto_clp") or {}).get("media", 8.97))
        )
        feats = {
            "razon_oferta_presupuesto": razon,
            "log_razon_oferta_presupuesto": math.log(razon),
            "exceso_sobre_presupuesto": max(0.0, razon - 1.0),
            "log_competencia_esperada": math.log(n_comp),
            "log10_monto_clp": log10_m,
            "es_suma_alzada": 1.0 if tipo_contrato == "suma_alzada" else 0.0,
        }
        logit = float(coef.get("const", 0.0))
        for k, b in coef.items():
            if k == "const" or k not in feats:
                continue
            val = feats[k]
            if k in est and est[k].get("desv", 0) > 0:
                val = (val - est[k]["media"]) / est[k]["desv"]
            logit += float(b) * val
        p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
        return {
            "prob_ganar": round(p, 4),
            "estado": "calibrado_o1_mop" if modelo_ganar is None else "calibrado_api",
            "version": modelo.get("version", "logit_ganar_o1_v1"),
            "metricas_prueba": modelo.get("metricas_prueba"),
            "advertencia": None,
        }

    # Curva logística provisional (fallback si no existe modelo_ganar.json)
    p_base = min(0.85, max(0.05, 1.0 / n_comp))
    intercepto = math.log(p_base / (1.0 - p_base))
    pendiente = -12.5
    logit = intercepto + pendiente * (razon - 1.0)
    p = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
    return {
        "prob_ganar": round(p, 4),
        "estado": "provisional_sin_presupuestos_api",
        "version": "curva_provisional_v0",
        "advertencia": (
            "Curva P(ganar) provisional (anclada a 1/n_competidores en 1,00x presupuesto). "
            "Ejecuta entrenar_modelos_o1.py o descargar_presupuestos_api.py para calibrarla."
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


# --- Motor Monte Carlo correlacionado con acoplamiento de colas -------------------------

def _inv_triangular(u: float, lo: float, mode: float, hi: float) -> float:
    """Inversa exacta de la distribución triangular en u ∈ [0, 1]."""
    if not lo <= mode <= hi:
        raise ValueError(f"Triangular inválida: se requiere mínimo ≤ moda ≤ máximo ({lo}, {mode}, {hi}).")
    if hi == lo:
        return lo
    u = max(0.0, min(1.0, u))
    fc = (mode - lo) / (hi - lo)
    if u < fc:
        return lo + math.sqrt(u * (hi - lo) * (mode - lo))
    return hi - math.sqrt((1.0 - u) * (hi - lo) * (hi - mode))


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
    acoplamiento_cola: float = 0.25,
) -> tuple[list[dict], dict[str, str]]:
    """Pre-genera N escenarios correlacionados (Common Random Numbers + acoplamiento de cola).

    En regímenes de shock de materiales (alza de mercado > mediana + 0,5 desv), los desvíos
    de ejecución y las extensiones de plazo se desplazan hacia la cola superior para evitar
    subestimar el CVaR10 durante crisis de abastecimiento (como 2021-2023).
    """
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

    # Referencia de mercado para detectar regímenes de estrés (independiente del reajuste)
    claves = list(pesos_canasta)
    alzas_vent = [sum(pesos_canasta[c] * v[c] for c in claves) for v in ventanas]
    mu_merc = sum(alzas_vent) / len(alzas_vent)
    sd_merc = math.sqrt(sum((a - mu_merc) ** 2 for a in alzas_vent) / len(alzas_vent)) or 0.05
    # El bloque de resto (plazo % 24 meses) también aporta media y varianza: sin él, 47 meses
    # se comparaba contra la media de 24 y la cola se activaba en la mitad de los escenarios.
    mu_resto, var_resto = 0.0, 0.0
    if ventanas_resto:
        alzas_resto = [sum(pesos_canasta[c] * v[c] for c in claves) for v in ventanas_resto]
        mu_resto = sum(alzas_resto) / len(alzas_resto)
        var_resto = sum((a - mu_resto) ** 2 for a in alzas_resto) / len(alzas_resto)

    # Parámetros editables por defecto de desvío de ejecución y extensión de plazo
    # Suma alzada asume mayor riesgo de cantidades/productividad que precios unitarios.
    if tipo_contrato == "suma_alzada":
        desvio_tri = (-0.03, 0.015, 0.13)   # min, moda, max sobre costo base
    else:
        desvio_tri = (-0.02, 0.005, 0.065)

    # Extensión de plazo no compensada (meses extra) × costo indirecto/financiero mensual.
    atraso_meses_tri = (0.0, 0.8, 4.0)
    tasa_gg_mensual = (
        0.005 + (_validar_finito("tasa_financiera_anual_pct", tasa_financiera_anual_pct) / 100.0) / 12.0
        if tasa_financiera_anual_pct is not None
        else 0.012
    )

    escenarios: list[dict] = []
    escala_bloques = math.sqrt(n_bloques_24 + var_resto / sd_merc ** 2)

    for _ in range(n_iteraciones):
        bloques = [ventanas[rng.randrange(n_ventanas)] for _ in range(n_bloques_24)]
        bloque_resto = ventanas_resto[rng.randrange(len(ventanas_resto))] if ventanas_resto else None
        alza_mat_total = 0.0
        alza_merc_total = 0.0
        contrib_mat: dict[str, float] = {}

        for clave in claves:
            w = pesos_canasta[clave]
            acum = 1.0
            for b in bloques:
                acum *= (1.0 + b[clave])
            if bloque_resto is not None:
                acum *= (1.0 + bloque_resto[clave])
            var_grupo = (acum - 1.0) + rng.gauss(0.0, 0.012)
            alza_merc_total += w * var_grupo
            # Exposición promedio durante ejecución (0,5 curva S) × peso materiales × parte no cubierta
            impacto_pct = w * peso_materiales * 0.5 * var_grupo * frac_no_cubierta
            contrib_mat[clave] = impacto_pct
            alza_mat_total += impacto_pct

        # Acoplamiento de cola: solo en crisis severas de materiales (z > 1,0, ~top 15% shocks)
        # usando la media compuesta exacta para no sesgar plazos multi-bloque (>24m).
        mu_comp = ((1.0 + mu_merc) ** n_bloques_24) * (1.0 + mu_resto) - 1.0
        z_merc = (alza_merc_total - mu_comp) / (sd_merc * escala_bloques)
        empuje_cola = (
            acoplamiento_cola * min(1.0, (z_merc - 1.0) / 1.5)
            if (acoplamiento_cola > 0 and z_merc > 1.0)
            else 0.0
        )
        u_desv = rng.random()
        u_atr = rng.random()
        if empuje_cola > 0.0:
            u_desv = min(0.9999, u_desv + empuje_cola * (1.0 - u_desv))
            u_atr = min(0.9999, u_atr + empuje_cola * (1.0 - u_atr))

        desvio_obra = _inv_triangular(u_desv, *desvio_tri)
        meses_extra = _inv_triangular(u_atr, *atraso_meses_tri)
        impacto_atraso = meses_extra * tasa_gg_mensual

        factor_costo = max(0.5, 1.0 + alza_mat_total + desvio_obra + impacto_atraso)
        escenarios.append({
            "factor_costo": factor_costo,
            "alza_mat_total": alza_mat_total,
            "contrib_mat": contrib_mat,
            "desvio_obra": desvio_obra,
            "impacto_atraso": impacto_atraso,
            "meses_extra": meses_extra,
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


# --- Flujo de caja mensual (Curva S) y VAN según exigencia del propietario --------------

def _pesos_curva_s(plazo_meses: int) -> list[float]:
    """Incrementos mensuales de Curva S suave S(t) = 0,5·(1 - cos(π·t/N)), suman exactamente 1."""
    n = max(1, int(plazo_meses))
    acum = [0.5 * (1.0 - math.cos(math.pi * t / n)) for t in range(n + 1)]
    return [acum[t] - acum[t - 1] for t in range(1, n + 1)]


def _tasa_mensual(tasa_anual_pct: float) -> float:
    return (1.0 + tasa_anual_pct / 100.0) ** (1.0 / 12.0) - 1.0


def _van_flujos(flujos: list[float], tasa_anual_pct: float) -> float:
    rm = _tasa_mensual(tasa_anual_pct)
    base = 1.0 + rm
    return sum(fc / (base ** t) for t, fc in enumerate(flujos))


def _calcular_tir_anual_pct(flujos: list[float]) -> float | None:
    """TIR anual equivalente (%) por bisección determinista si el VAN cruza cero en [-50%, 500%]."""
    if not flujos or not (any(f < 0 for f in flujos) and any(f > 0 for f in flujos)):
        return None
    lo, hi = -50.0, 500.0
    v_lo, v_hi = _van_flujos(flujos, lo), _van_flujos(flujos, hi)
    if v_lo == 0.0:
        return round(lo, 2)
    if v_hi == 0.0:
        return round(hi, 2)
    # En un proyecto normal (egresos iniciales, ingresos posteriores), VAN(lo) > 0 > VAN(hi).
    if v_lo * v_hi > 0:
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        v_mid = _van_flujos(flujos, mid)
        if abs(v_mid) < 1e-4:
            return round(mid, 2)
        if v_lo * v_mid <= 0:
            hi, v_hi = mid, v_mid
        else:
            lo, v_lo = mid, v_mid
    return round(0.5 * (lo + hi), 2)


def construir_flujo_caja_van(
    *,
    oferta_clp: float,
    costo_base: float,
    costo_ofertar_clp: float,
    plazo_meses: int,
    escenarios: list[dict],
    tasa_exigencia_anual_pct: float = 15.0,
    desfase_pago_meses: int = 1,
    retencion_pct: float = 0.05,
) -> dict:
    """Proyecta la caja mensual (Curva S + desfase de cobro EDP + retenciones) y calcula el VAN.

    Descuenta los flujos a la exigencia anual del propietario (`tasa_exigencia_anual_pct`),
    estima capital de trabajo máximo, TIR, distribución Monte Carlo del VAN (P10, P90,
    P(VAN < 0)) y sensibilidad del VAN ante distintas tasas de exigencia.
    """
    if oferta_clp <= 0 or costo_base <= 0:
        raise ValueError("oferta_clp y costo_base deben ser mayores a cero.")
    tasa_exig = _validar_finito("tasa_exigencia_anual_pct", tasa_exigencia_anual_pct)
    if not (0.0 <= tasa_exig <= 100.0):
        raise ValueError("tasa_exigencia_anual_pct debe estar entre 0 y 100%.")
    if isinstance(desfase_pago_meses, bool) or not (0 <= int(desfase_pago_meses) <= 6):
        raise ValueError("desfase_pago_meses debe estar entre 0 y 6 meses.")
    ret = _validar_finito("retencion_pct", retencion_pct)
    if not (0.0 <= ret <= 0.25):
        raise ValueError("retencion_pct debe estar entre 0 y 0,25.")

    n_meses = int(plazo_meses)
    desf = int(desfase_pago_meses)
    t_fin = n_meses + desf
    pesos = _pesos_curva_s(n_meses)
    rm = _tasa_mensual(tasa_exig)
    base_d = 1.0 + rm

    # Serie mensual determinista (escenario base)
    flujo_mensual: list[dict] = []
    flujos_netos_base: list[float] = []
    acum = 0.0
    cap_trabajo_max = 0.0
    mes_max_exp = 0
    vp_ingresos_edp = 0.0
    vp_retencion_base = 0.0
    vp_egresos_base = 0.0
    retencion_total_clp = oferta_clp * ret

    for t in range(0, t_fin + 1):
        ing_edp = 0.0
        ing_ret = 0.0
        egr = 0.0
        avance_pct = 0.0
        if t == 0:
            egr = float(costo_ofertar_clp)
        else:
            if 1 <= t <= n_meses:
                avance_pct = pesos[t - 1] * 100.0
                egr = costo_base * pesos[t - 1]
            t_avance = t - desf
            if 1 <= t_avance <= n_meses:
                ing_edp = oferta_clp * pesos[t_avance - 1] * (1.0 - ret)
            if t == t_fin:
                ing_ret = retencion_total_clp

        ing_total = ing_edp + ing_ret
        fc = ing_total - egr
        acum += fc
        if -acum > cap_trabajo_max:
            cap_trabajo_max = -acum
            mes_max_exp = t

        factor_desc = base_d ** t
        fc_desc = fc / factor_desc
        if t >= 1:
            vp_ingresos_edp += ing_edp / factor_desc
            vp_retencion_base += ing_ret / factor_desc
            vp_egresos_base += egr / factor_desc

        flujos_netos_base.append(fc)
        flujo_mensual.append({
            "mes": t,
            "avance_curva_s_pct": round(avance_pct, 2),
            "ingresos_edp_clp": round(ing_edp),
            "retencion_devuelta_clp": round(ing_ret),
            "egresos_clp": round(egr),
            "flujo_neto_clp": round(fc),
            "caja_acumulada_clp": round(acum),
            "flujo_descontado_clp": round(fc_desc),
        })

    # Mes de recuperación definitiva de caja (último cruce a positivo)
    mes_recup: int | None = None
    if flujo_mensual and flujo_mensual[-1]["caja_acumulada_clp"] >= 0:
        for row in reversed(flujo_mensual):
            if row["caja_acumulada_clp"] < 0:
                mes_recup = row["mes"] + 1
                break
        if mes_recup is None:
            mes_recup = 0

    vp_ingresos_total = vp_ingresos_edp + vp_retencion_base
    van_base = vp_ingresos_total - vp_egresos_base - costo_ofertar_clp
    tir_anual = _calcular_tir_anual_pct(flujos_netos_base)

    # Distribución Monte Carlo del VAN (incorporando sobrecosto y atraso en cobro de retención)
    vans_mc: list[float] = []
    for sc in escenarios:
        atraso_m = float(sc.get("meses_extra") or 0.0)
        vp_ret_sc = (
            retencion_total_clp / (base_d ** (t_fin + atraso_m))
            if retencion_total_clp > 0
            else 0.0
        )
        van_sc = (vp_ingresos_edp + vp_ret_sc) - (vp_egresos_base * sc["factor_costo"]) - costo_ofertar_clp
        vans_mc.append(van_sc)

    n_sc = max(1, len(vans_mc))
    vans_ord = sorted(vans_mc)
    van_esp = sum(vans_mc) / n_sc
    n_neg = sum(1 for v in vans_mc if v < 0.0)
    n_p10 = max(1, int(math.floor(0.10 * n_sc)))
    cvar10_van = sum(vans_ord[:n_p10]) / n_p10

    # Sensibilidad del VAN según distintas exigencias del propietario
    tasas_eval = sorted({*GRILLA_EXIGENCIA_VAN_PCT, round(tasa_exig, 1)})
    factor_costo_prom = sum(sc["factor_costo"] for sc in escenarios) / n_sc if escenarios else 1.0
    atraso_prom = sum(float(sc.get("meses_extra") or 0.0) for sc in escenarios) / n_sc if escenarios else 0.0

    sens_exigencia: list[dict] = []
    for r_anual in tasas_eval:
        rm_k = _tasa_mensual(r_anual)
        bd_k = 1.0 + rm_k
        v_base_k = _van_flujos(flujos_netos_base, r_anual)
        vp_edp_k = sum(
            (oferta_clp * pesos[t - desf - 1] * (1.0 - ret)) / (bd_k ** t)
            for t in range(1 + desf, t_fin + 1)
        )
        vp_ret_k = retencion_total_clp / (bd_k ** (t_fin + atraso_prom)) if retencion_total_clp > 0 else 0.0
        vp_egr_k = sum((costo_base * pesos[t - 1]) / (bd_k ** t) for t in range(1, n_meses + 1))
        v_esp_k = (vp_edp_k + vp_ret_k) - (vp_egr_k * factor_costo_prom) - costo_ofertar_clp
        sens_exigencia.append({
            "tasa_exigencia_anual_pct": round(r_anual, 1),
            "tasa_mensual_pct": round(rm_k * 100.0, 3),
            "van_base_clp": round(v_base_k),
            "van_esperado_clp": round(v_esp_k),
            "crea_valor": v_esp_k > 0.0,
            "es_actual": abs(r_anual - tasa_exig) < 0.05,
        })

    return {
        "metodo": (
            "Flujo de caja mensual con Curva S suave (egresos), Estados de Pago desfasados y "
            "retención devuelta al cierre, descontado a la exigencia anual del propietario."
        ),
        "parametros": {
            "tasa_exigencia_anual_pct": round(tasa_exig, 2),
            "tasa_mensual_equivalente_pct": round(rm * 100.0, 3),
            "desfase_pago_meses": desf,
            "retencion_pct": round(ret * 100.0, 1),
            "plazo_obra_meses": n_meses,
            "horizonte_caja_meses": t_fin,
        },
        "resumen": {
            "van_base_clp": round(van_base),
            "van_base_sobre_oferta_pct": round((van_base / oferta_clp) * 100.0, 2),
            "van_esperado_clp": round(van_esp),
            "van_esperado_sobre_oferta_pct": round((van_esp / oferta_clp) * 100.0, 2),
            "van_mediano_clp": round(_percentil(vans_ord, 0.50)),
            "van_p10_clp": round(_percentil(vans_ord, 0.10)),
            "van_p90_clp": round(_percentil(vans_ord, 0.90)),
            "cvar_10_van_clp": round(cvar10_van),
            "prob_van_negativo_pct": round(100.0 * n_neg / n_sc, 2),
            "vp_ingresos_clp": round(vp_ingresos_total),
            "vp_egresos_base_clp": round(vp_egresos_base),
            "capital_trabajo_max_clp": round(cap_trabajo_max),
            "mes_mayor_exposicion": mes_max_exp,
            "mes_recuperacion_caja": mes_recup,
            "tir_anual_base_pct": tir_anual,
            "crea_valor_esperado": van_esp > 0.0,
        },
        "sensibilidad_exigencia": sens_exigencia,
        "flujo_mensual": flujo_mensual,
    }


# --- Análisis de sensibilidad univariado (gráfico de araña y punto de quiebre) ----------

def construir_sensibilidad_arana(
    *,
    oferta_clp: float,
    costo_base: float,
    canasta: dict[str, float],
    glosas: dict[str, str],
    peso_materiales: float,
    reajuste_polinomico: bool,
    cobertura_reajuste: float,
    plazo_meses: int,
    tasa_financiera_anual_pct: float | None = None,
    variaciones_pct: tuple[int | float, ...] = VARIACIONES_ARANA_DEFECTO,
    vp_ingresos_netos_clp: float | None = None,
    vp_egresos_base_clp: float | None = None,
) -> dict:
    """Sensibilidad determinista tipo gráfico de araña (ceteris paribus) y punto de quiebre.

    Barre cada factor de costo de -20% a +40% (incluyendo +30%) manteniendo el resto en su
    valor base, y calcula el porcentaje exacto de alza que lleva el margen a 0% (quiebre).
    """
    if oferta_clp <= 0 or costo_base <= 0:
        raise ValueError("oferta_clp y costo_base deben ser mayores a cero.")

    frac_no_cubierta = (1.0 - cobertura_reajuste) if reajuste_polinomico else 1.0
    tasa_gg_mensual = (
        0.005 + (_validar_finito("tasa_financiera_anual_pct", tasa_financiera_anual_pct) / 100.0) / 12.0
        if tasa_financiera_anual_pct is not None
        else 0.012
    )
    margen_base_clp = oferta_clp - costo_base
    margen_base_pct = (margen_base_clp / oferta_clp) * 100.0

    # Definición de variables del gráfico de araña: (id, nombre, categoria, pendiente sobre costo_base, accion)
    especificaciones: list[tuple[str, str, str, float, str]] = [
        (
            "costo_directo_total",
            "Costo directo total / cubicaciones",
            "ejecucion",
            1.0,
            "Auditar cubicaciones contra planos y EETT antes de cerrar la oferta.",
        ),
    ]

    if peso_materiales > 0:
        etiqueta_mat = (
            f"Materiales e insumos (neto reajuste {int(round(cobertura_reajuste * 100))}%)"
            if reajuste_polinomico and cobertura_reajuste > 0
            else "Materiales e insumos (sin reajuste)"
        )
        accion_mat = (
            "Verificar cobertura de la fórmula polinómica y rezago de publicación INE."
            if reajuste_polinomico and cobertura_reajuste > 0
            else "Cerrar precios fijos o acopio anticipado con proveedores en insumos críticos."
        )
        especificaciones.append((
            "materiales_total",
            etiqueta_mat,
            "materiales",
            peso_materiales * frac_no_cubierta,
            accion_mat,
        ))

    peso_mo = max(0.0, 1.0 - peso_materiales)
    if peso_mo > 0:
        especificaciones.append((
            "mano_obra_y_equipos",
            "Mano de obra, sueldos y subcontratos",
            "mano_obra",
            peso_mo,
            "Cerrar cartas compromiso con subcontratos clave y validar rendimientos de cuadrillas.",
        ))

    especificaciones.append((
        "extension_plazo",
        f"Plazo de obra ({plazo_meses} meses → GG + financiero)",
        "plazo",
        plazo_meses * tasa_gg_mensual,
        "Asegurar línea de capital de trabajo y holgura en ruta crítica.",
    ))

    # Si hay desglose real por grupos IPMIC (itemizado), sumar los 3 insumos más pesados
    grupos_ordenados = sorted(
        ((k, w) for k, w in canasta.items() if k.startswith("grupo:") and w >= 0.05),
        key=lambda x: x[1],
        reverse=True,
    )[:3]
    for clave, w in grupos_ordenados:
        pend = peso_materiales * w * frac_no_cubierta
        if pend <= 1e-4:
            continue
        nombre_g = glosas.get(clave) or clave
        especificaciones.append((
            clave,
            f"Insumo: {nombre_g}",
            "insumo",
            pend,
            f"Negociar precio fijo con proveedor para {nombre_g} antes de presentar oferta.",
        ))

    variables: list[dict] = []
    for var_id, nombre, categoria, pendiente, accion in especificaciones:
        if pendiente <= 1e-6:
            continue
        puntos = []
        for dv in variaciones_pct:
            costo_esc = max(0.0, costo_base * (1.0 + pendiente * (dv / 100.0)))
            m_clp = oferta_clp - costo_esc
            m_pct = (m_clp / oferta_clp) * 100.0
            puntos.append({
                "variacion_pct": round(float(dv), 1),
                "margen_pct": round(m_pct, 2),
                "margen_clp": round(m_clp),
            })

        quiebre_pct = ((oferta_clp - costo_base) / (costo_base * pendiente)) * 100.0
        quiebre_van_pct: float | None = None
        if vp_ingresos_netos_clp is not None and vp_egresos_base_clp is not None and vp_egresos_base_clp > 0:
            quiebre_van_pct = round(
                ((vp_ingresos_netos_clp - vp_egresos_base_clp) / (vp_egresos_base_clp * pendiente)) * 100.0,
                1,
            )
        costo_mas_30 = max(0.0, costo_base * (1.0 + pendiente * 0.30))
        m_30_clp = oferta_clp - costo_mas_30
        m_30_pct = (m_30_clp / oferta_clp) * 100.0
        perdida_30 = m_30_clp < 0.0

        if quiebre_pct <= 0.0:
            quiebre_txt = "Ya en pérdida en el escenario base"
        elif quiebre_pct > 200.0:
            quiebre_txt = "> +200% (baja sensibilidad)"
        else:
            quiebre_txt = f"+{quiebre_pct:.1f}% lleva margen a 0%"

        variables.append({
            "id": var_id,
            "nombre": nombre,
            "categoria": categoria,
            "peso_efectivo_costo_pct": round(pendiente * 100.0, 1),
            "quiebre_margen_cero_pct": round(quiebre_pct, 1),
            "quiebre_van_cero_pct": quiebre_van_pct,
            "quiebre_texto": quiebre_txt,
            "margen_en_mas_30_pct": round(m_30_pct, 2),
            "margen_en_mas_30_clp": round(m_30_clp),
            "pierde_si_sube_30pct": perdida_30,
            "accion_sugerida": accion,
            "puntos": puntos,
        })

    variables.sort(key=lambda v: v["peso_efectivo_costo_pct"], reverse=True)
    alertas_30 = [
        {
            "id": v["id"],
            "nombre": v["nombre"],
            "quiebre_margen_cero_pct": v["quiebre_margen_cero_pct"],
            "margen_en_mas_30_pct": v["margen_en_mas_30_pct"],
            "margen_en_mas_30_clp": v["margen_en_mas_30_clp"],
            "accion_sugerida": v["accion_sugerida"],
        }
        for v in variables
        if v["pierde_si_sube_30pct"]
    ]
    mas_critica = next((v for v in variables if v["id"] != "costo_directo_total"), variables[0] if variables else None)

    return {
        "metodo": (
            "Sensibilidad determinista univariada (ceteris paribus): varía cada factor de costo "
            "manteniendo el resto constante para identificar el punto de quiebre (margen = 0%)."
        ),
        "variaciones_pct": [round(float(dv), 1) for dv in variaciones_pct],
        "margen_base_pct": round(margen_base_pct, 2),
        "margen_base_clp": round(margen_base_clp),
        "variable_critica_especifica": (
            {
                "id": mas_critica["id"],
                "nombre": mas_critica["nombre"],
                "quiebre_margen_cero_pct": mas_critica["quiebre_margen_cero_pct"],
                "accion_sugerida": mas_critica["accion_sugerida"],
            }
            if mas_critica
            else None
        ),
        "alertas_alza_30pct": alertas_30,
        "variables": variables,
    }


# --- Matriz de riesgo cuantitativa (Probabilidad × Impacto) -----------------------------

# Riesgos cuya magnitud sale de supuestos editables (sin datos de ejecución calibrados): se
# muestran en la matriz, pero por sí solos no ponen el semáforo en rojo.
RIESGOS_DE_SUPUESTO = frozenset({"desvio_ejecucion", "extension_plazo"})


def _nivel_prob(prob_pct: float) -> tuple[str, int]:
    if prob_pct >= 40.0:
        return "alta", 3
    if prob_pct >= 15.0:
        return "media", 2
    return "baja", 1


def _nivel_impacto(impacto_pp: float) -> tuple[str, int]:
    if impacto_pp >= 6.0:
        return "alto", 3
    if impacto_pp >= 2.0:
        return "medio", 2
    return "bajo", 1


def _severidad_celda(p_score: int, i_score: int) -> str:
    prod = p_score * i_score
    if prod >= 9:
        return "critico"
    if prod >= 6:
        return "alto"
    if prod >= 3:
        return "medio"
    return "bajo"


def _puntaje_riesgo(prob_norm: float, imp_pp: float) -> int:
    p = max(0.0, min(1.0, prob_norm))
    i = max(0.0, min(1.0, imp_pp / 10.0))
    return int(round(p * i * 100.0))


def construir_matriz_riesgo(
    *,
    escenarios: list[dict],
    oferta_clp: float,
    costo_base: float,
    costo_ofertar_clp: float,
    desierta_m7: dict,
    tornado: list[dict],
    tipo_contrato: str,
    reajuste_polinomico: bool,
    contexto_presupuesto: dict | None = None,
    desierta_o1: dict | None = None,
    mc_objetivo: dict | None = None,
) -> dict:
    """Construye una matriz de riesgo 3x3 cuantitativa (Probabilidad × Impacto en margen/CLP).

    Además de los riesgos de erosión, incluye P(desierta) del logit O1 cuando está disponible
    (el M7 solo mira la unidad) y la insuficiencia de margen: con P(pérdida) del 100% la matriz
    no puede quedar en riesgo bajo (A04-08)."""
    n = len(escenarios)
    escala_pp = (costo_base / oferta_clp) * 100.0

    # 1. Alza de materiales (INE IPMIC)
    erosion_mat = sorted(sc["alza_mat_total"] * escala_pp for sc in escenarios)
    p_mat_pct = round(100.0 * sum(1 for x in erosion_mat if x > 2.0) / n, 2)
    imp_mat_pp = round(max(0.0, _percentil(erosion_mat, 0.90)), 2)
    imp_mat_clp = round(oferta_clp * imp_mat_pp / 100.0)
    pn_mat, ps_mat = _nivel_prob(p_mat_pct)
    in_mat, is_mat = _nivel_impacto(imp_mat_pp)
    mat_top = next((t for t in tornado if t["factor"].startswith(("grupo:", "division:"))), None)
    mat_desc = mat_top["descripcion"] if mat_top else "Canasta de materiales de obra"

    # 2. Desvío de ejecución / productividad
    erosion_obra = sorted(sc["desvio_obra"] * escala_pp for sc in escenarios)
    p_obra_pct = round(100.0 * sum(1 for x in erosion_obra if x > 2.0) / n, 2)
    imp_obra_pp = round(max(0.0, _percentil(erosion_obra, 0.90)), 2)
    imp_obra_clp = round(oferta_clp * imp_obra_pp / 100.0)
    pn_obra, ps_obra = _nivel_prob(p_obra_pct)
    in_obra, is_obra = _nivel_impacto(imp_obra_pp)

    # 3. Extensión de plazo y costo financiero
    erosion_plazo = sorted(sc["impacto_atraso"] * escala_pp for sc in escenarios)
    p_plazo_pct = round(100.0 * sum(1 for x in erosion_plazo if x > 1.5) / n, 2)
    imp_plazo_pp = round(max(0.0, _percentil(erosion_plazo, 0.90)), 2)
    imp_plazo_clp = round(oferta_clp * imp_plazo_pp / 100.0)
    pn_plazo, ps_plazo = _nivel_prob(p_plazo_pct)
    in_plazo, is_plazo = _nivel_impacto(imp_plazo_pp)

    # 4. Licitación desierta (Logit M7: nivel relativo a tasa base ~1,08%)
    p_m7_pct = round(desierta_m7["probabilidad"] * 100.0, 2)
    mapa_m7 = {"bajo": ("baja", 1), "medio": ("media", 2), "alto": ("alta", 3)}
    pn_m7, ps_m7 = mapa_m7.get(desierta_m7["nivel"], ("baja", 1))
    imp_m7_clp = round(costo_ofertar_clp)
    imp_m7_pp = round((costo_ofertar_clp / oferta_clp) * 100.0, 2)
    in_m7, is_m7 = _nivel_impacto(imp_m7_pp)

    riesgos: list[dict] = [
        {
            "id": "alza_materiales",
            "nombre": "Alza de materiales e insumos (INE IPMIC)",
            "categoria": "mercado_costos",
            "probabilidad_pct": p_mat_pct,
            "probabilidad_nivel": pn_mat,
            "impacto_p90_margen_pp": imp_mat_pp,
            "impacto_p90_clp": imp_mat_clp,
            "impacto_nivel": in_mat,
            "severidad": _severidad_celda(ps_mat, is_mat),
            "puntaje_0_100": _puntaje_riesgo(p_mat_pct / 60.0, imp_mat_pp),
            "factor_dominante": mat_desc,
            "criterio_probabilidad": "Escenarios Monte Carlo donde el alza de materiales erosiona >2,0 pp de margen.",
            "mitigacion": (
                "Exigir o verificar reajuste polinómico y cerrar precios anticipados del insumo principal."
                if not reajuste_polinomico
                else "Revisar rezago de publicación INE y partidas fuera de la fórmula polinómica."
            ),
        },
        {
            "id": "desvio_ejecucion",
            "nombre": "Desvío de ejecución, cubicaciones y productividad",
            "categoria": "ejecucion",
            "probabilidad_pct": p_obra_pct,
            "probabilidad_nivel": pn_obra,
            "impacto_p90_margen_pp": imp_obra_pp,
            "impacto_p90_clp": imp_obra_clp,
            "impacto_nivel": in_obra,
            "severidad": _severidad_celda(ps_obra, is_obra),
            "puntaje_0_100": _puntaje_riesgo(p_obra_pct / 60.0, imp_obra_pp),
            "factor_dominante": f"Modalidad contractual: {tipo_contrato}",
            "criterio_probabilidad": "Escenarios Monte Carlo con sobrecosto de ejecución >2,0 pp de margen.",
            "mitigacion": (
                "Auditar cubicaciones vs EETT/láminas y cerrar cotizaciones de subcontratos críticos antes de ofertar."
                if tipo_contrato == "suma_alzada"
                else "Controlar rendimientos en obra y respaldo de estados de pago por partida."
            ),
        },
        {
            "id": "extension_plazo",
            "nombre": "Extensión de plazo y costo financiero de capital de trabajo",
            "categoria": "plazo_financiero",
            "probabilidad_pct": p_plazo_pct,
            "probabilidad_nivel": pn_plazo,
            "impacto_p90_margen_pp": imp_plazo_pp,
            "impacto_p90_clp": imp_plazo_clp,
            "impacto_nivel": in_plazo,
            "severidad": _severidad_celda(ps_plazo, is_plazo),
            "puntaje_0_100": _puntaje_riesgo(p_plazo_pct / 60.0, imp_plazo_pp),
            "factor_dominante": "Gastos generales extendidos + financiamiento de obra",
            "criterio_probabilidad": "Escenarios Monte Carlo con sobrecosto de plazo/financiamiento >1,5 pp de margen.",
            "mitigacion": "Asegurar línea de capital de trabajo y documentar oportunamente causas de aumento de plazo.",
        },
        {
            "id": "licitacion_desierta_m7",
            "nombre": "Riesgo de licitación desierta (pérdida de costo de estudio)",
            "categoria": "proceso_licitacion",
            "probabilidad_pct": p_m7_pct,
            "probabilidad_nivel": pn_m7,
            "impacto_p90_margen_pp": imp_m7_pp,
            "impacto_p90_clp": imp_m7_clp,
            "impacto_nivel": in_m7,
            "severidad": _severidad_celda(ps_m7, is_m7),
            "puntaje_0_100": _puntaje_riesgo(desierta_m7["veces_tasa_base"] / 3.0, imp_m7_pp),
            "factor_dominante": f"Unidad {desierta_m7['unidad']} ({desierta_m7['veces_tasa_base']}x tasa base M7)",
            "criterio_probabilidad": "Nivel relativo M7 frente a tasa base histórica (~1,08%).",
            "mitigacion": "Dosificar horas de estudio inicial hasta confirmar presupuesto actualizado y consultas en foro.",
        },
    ]

    # 4b. Licitación desierta según el logit O1 por brecha (el más informativo si está disponible)
    if desierta_o1 and desierta_o1.get("disponible") and desierta_o1.get("probabilidad") is not None:
        p_o1_pct = round(float(desierta_o1["probabilidad"]) * 100.0, 2)
        pn_o1, ps_o1 = _nivel_prob(p_o1_pct)
        if desierta_o1.get("nivel") == "alto":
            pn_o1, ps_o1 = max((pn_o1, ps_o1), ("media", 2), key=lambda x: x[1])
        riesgos.append({
            "id": "licitacion_desierta_o1",
            "nombre": "Riesgo de licitación desierta por brecha sobre el presupuesto oficial (logit O1)",
            "categoria": "proceso_licitacion",
            "probabilidad_pct": p_o1_pct,
            "probabilidad_nivel": pn_o1,
            "impacto_p90_margen_pp": imp_m7_pp,
            "impacto_p90_clp": imp_m7_clp,
            "impacto_nivel": in_m7,
            "severidad": _severidad_celda(ps_o1, max(is_m7, 2 if ps_o1 == 3 else is_m7)),
            "puntaje_0_100": _puntaje_riesgo(p_o1_pct / 40.0, max(imp_m7_pp, 2.0 if ps_o1 == 3 else imp_m7_pp)),
            "factor_dominante": (
                f"Brecha {desierta_o1.get('brecha_mercado_esperada') or desierta_o1.get('brecha_sobre_oficial')}x "
                f"sobre el oficial ({desierta_o1.get('veces_tasa_base')}x tasa base O1; "
                f"confianza {desierta_o1.get('confianza')})"),
            "criterio_probabilidad": "Logit O1 calibrado con la oferta mínima sobre el presupuesto oficial.",
            "mitigacion": "Consultar en el foro si el presupuesto oficial se actualizará antes de la apertura.",
        })

    # 4c. Insuficiencia estructural de margen (pérdida esperada aunque no haya shocks)
    if mc_objetivo and mc_objetivo.get("prob_perdida_pct") is not None:
        p_perd_pct = float(mc_objetivo["prob_perdida_pct"])
        margen_esp = float(mc_objetivo.get("margen_esperado_pct") or 0.0)
        margen_p10 = float(mc_objetivo.get("margen_p10_pct") or margen_esp)
        imp_perd_pp = round(max(0.0, -margen_p10), 2)
        pn_perd, ps_perd = _nivel_prob(p_perd_pct)
        in_perd, is_perd = _nivel_impacto(imp_perd_pp)
        riesgos.append({
            "id": "insuficiencia_margen",
            "nombre": "Insuficiencia de margen: la oferta no cubre el costo esperado",
            "categoria": "margen",
            "probabilidad_pct": round(p_perd_pct, 2),
            "probabilidad_nivel": pn_perd,
            "impacto_p90_margen_pp": imp_perd_pp,
            "impacto_p90_clp": round(oferta_clp * imp_perd_pp / 100.0),
            "impacto_nivel": in_perd,
            "severidad": _severidad_celda(ps_perd, is_perd),
            "puntaje_0_100": _puntaje_riesgo(p_perd_pct / 60.0, imp_perd_pp),
            "factor_dominante": f"Margen esperado {margen_esp}% y P10 {margen_p10}%",
            "criterio_probabilidad": "Escenarios Monte Carlo con margen negativo si se gana.",
            "mitigacion": "Revisar el costo base y el precio a ofertar antes de seguir con el estudio.",
        })

    # 5. Calidad y desfase de datos del presupuesto oficial
    ctx = contexto_presupuesto or {}
    banderas = ctx.get("banderas_calidad") or []
    codigos_bandera = {b.get("codigo") for b in banderas}
    origen_fb = (ctx.get("origen_fecha_base") or {}).get("tipo")
    cuad = ctx.get("cuadratura_ficha_itemizado") or {}
    sens = ctx.get("sensibilidad_rezago") or []

    causas_calidad: list[str] = []
    imp_cal_pp = 0.5
    p_cal_pct = 10.0
    if "posible_mezcla_iva" in codigos_bandera or cuad.get("nota_iva"):
        causas_calidad.append("posible mezcla neto/IVA (~19%)")
        imp_cal_pp = max(imp_cal_pp, 15.97)
        p_cal_pct = max(p_cal_pct, 50.0)
    if cuad.get("nota_brecha") or cuad.get("freno_aplicado"):
        causas_calidad.append("brecha fuera de cuadratura (<80% o >122%) entre ficha e itemizado")
        imp_cal_pp = max(imp_cal_pp, 8.0)
        p_cal_pct = max(p_cal_pct, 45.0)
    if origen_fb == "supuesto_rezago":
        rango_rez = 3.5
        if len(sens) >= 2:
            deltas = [float(x["delta_pct"]) for x in sens]
            rango_rez = max(1.5, round((max(deltas) - min(deltas)) / 2.0, 2))
        causas_calidad.append("fecha base del presupuesto no publicada (supuesto de rezago)")
        imp_cal_pp = max(imp_cal_pp, rango_rez)
        p_cal_pct = max(p_cal_pct, 35.0)
    if "monto_redondeado" in codigos_bandera:
        causas_calidad.append("monto estimado redondeado en ficha")
        imp_cal_pp = max(imp_cal_pp, 3.0)
        p_cal_pct = max(p_cal_pct, 25.0)
    if "discrepancia_fuentes" in codigos_bandera:
        causas_calidad.append("discrepancia entre ficha y OCDS")
        imp_cal_pp = max(imp_cal_pp, 2.5)
        p_cal_pct = max(p_cal_pct, 25.0)

    imp_cal_pp = round(imp_cal_pp, 2)
    imp_cal_clp = round(oferta_clp * imp_cal_pp / 100.0)
    pn_cal, ps_cal = _nivel_prob(p_cal_pct)
    in_cal, is_cal = _nivel_impacto(imp_cal_pp)
    riesgos.append({
        "id": "calidad_datos_presupuesto",
        "nombre": "Incertidumbre en presupuesto base (fecha, IVA o cuadratura)",
        "categoria": "calidad_datos",
        "probabilidad_pct": round(p_cal_pct, 2),
        "probabilidad_nivel": pn_cal,
        "impacto_p90_margen_pp": imp_cal_pp,
        "impacto_p90_clp": imp_cal_clp,
        "impacto_nivel": in_cal,
        "severidad": _severidad_celda(ps_cal, is_cal),
        "puntaje_0_100": _puntaje_riesgo(p_cal_pct / 60.0, imp_cal_pp),
        "factor_dominante": "; ".join(causas_calidad) if causas_calidad else "Sin alertas de calidad detectadas",
        "criterio_probabilidad": "Evaluación determinista de banderas de calidad, fecha base y cuadratura.",
        "mitigacion": (
            "Aclarar en el foro de Mercado Público fecha base, inclusión de IVA y partidas del itemizado."
            if causas_calidad
            else "Mantener verificación documental al cierre del foro de preguntas."
        ),
    })

    orden_sev = {"critico": 4, "alto": 3, "medio": 2, "bajo": 1}
    riesgos.sort(key=lambda r: (orden_sev[r["severidad"]], r["puntaje_0_100"], r["impacto_p90_clp"]), reverse=True)

    celdas: dict[str, dict[str, list[str]]] = {
        p: {i: [] for i in ("bajo", "medio", "alto")}
        for p in ("alta", "media", "baja")
    }
    conteo = {"critico": 0, "alto": 0, "medio": 0, "bajo": 0}
    conteo_con_datos = {"critico": 0, "alto": 0, "medio": 0, "bajo": 0}
    for r in riesgos:
        celdas[r["probabilidad_nivel"]][r["impacto_nivel"]].append(r["id"])
        conteo[r["severidad"]] += 1
        r["base"] = "supuesto_editable" if r["id"] in RIESGOS_DE_SUPUESTO else "datos"
        if r["base"] == "datos":
            conteo_con_datos[r["severidad"]] += 1

    # Puntaje global ponderado: 60% riesgo más severo + 40% promedio de los 3 principales (acotado 0-100)
    top3 = [r["puntaje_0_100"] for r in riesgos[:3]]
    puntaje_global = int(round(min(100.0, max(0.0, 0.6 * top3[0] + 0.4 * (sum(top3) / len(top3))))))
    principal = riesgos[0]

    return {
        "escala": {
            "probabilidad": {"baja": "<15%", "media": "15%-40%", "alta": ">=40% (o M7 alto)"},
            "impacto_margen": {"bajo": "<2 pp", "medio": "2-6 pp", "alto": ">=6 pp"},
        },
        "resumen": {
            "puntaje_riesgo_total_0_100": puntaje_global,
            "conteo_severidad": conteo,
            "conteo_severidad_con_datos": conteo_con_datos,
            "riesgo_principal": {
                "id": principal["id"],
                "nombre": principal["nombre"],
                "severidad": principal["severidad"],
                "puntaje_0_100": principal["puntaje_0_100"],
                "impacto_p90_margen_pp": principal["impacto_p90_margen_pp"],
                "impacto_p90_clp": principal["impacto_p90_clp"],
            },
        },
        "celdas_3x3": celdas,
        "riesgos": riesgos,
    }


# --- Reducción de incertidumbre (contrafactuales con Common Random Numbers) -------------

def _evaluar_amplitud_escenarios(
    escenarios: list[dict],
    oferta_clp: float,
    costo_base: float,
) -> dict:
    """Calcula amplitud P90-P10, P10, P90 y P(pérdida) para una lista de escenarios."""
    n = len(escenarios)
    m_pct = sorted(((oferta_clp - costo_base * sc["factor_costo"]) / oferta_clp) * 100.0 for sc in escenarios)
    p10 = _percentil(m_pct, 0.10)
    p90 = _percentil(m_pct, 0.90)
    p_perd = 100.0 * sum(1 for x in m_pct if x < 0.0) / n
    return {
        "amplitud_p90_p10_pp": round(max(0.0, p90 - p10), 2),
        "margen_p10_pct": round(p10, 2),
        "margen_p90_pct": round(p90, 2),
        "prob_perdida_pct": round(p_perd, 2),
    }


def _reconstruir_factor(alza_mat: float, desvio: float, atraso: float) -> float:
    return max(0.5, 1.0 + alza_mat + desvio + atraso)


def construir_reduccion_incertidumbre(
    *,
    escenarios: list[dict],
    glosas: dict[str, str],
    mc_objetivo: dict,
    tornado: list[dict],
    oferta_clp: float,
    costo_base: float,
    canasta: dict[str, float],
    plazo_meses: int,
    tipo_contrato: str,
    reajuste_polinomico: bool,
    cobertura_reajuste: float,
    peso_materiales: float,
    n_iteraciones: int,
    semilla: int,
    ipmic: dict,
    tasa_fin_anual: float | None,
    datos_mercado: dict | None,
    ganar_obj: dict,
    contexto_presupuesto: dict | None = None,
    acoplamiento_cola: float = 0.25,
) -> dict:
    """Cuantifica cuánto se achica el rango de incertidumbre (P90-P10) y P(pérdida) por palanca."""
    # La línea base se mide igual que cada contrafactual: restar percentiles ya redondeados
    # dejaba ±0,01 pp de "efecto" en palancas sin efecto (A04-07).
    res_base = _evaluar_amplitud_escenarios(escenarios, oferta_clp, costo_base)
    base_amp = res_base["amplitud_p90_p10_pp"]
    base_p10 = res_base["margen_p10_pct"]
    base_perd = res_base["prob_perdida_pct"]

    def _delta_palanca(nuevo: dict, ya_aplicada: bool) -> dict:
        if ya_aplicada:
            # Compara el contrafactual SIN esta palanca vs la línea base actual (que SÍ la tiene)
            amp_sin = nuevo["amplitud_p90_p10_pp"]
            ahorro_pp = round(amp_sin - base_amp, 2)
            ahorro_pct = round((ahorro_pp / amp_sin) * 100.0, 1) if amp_sin > 1e-6 else 0.0
            return {
                "ya_aplicada": True,
                "escenario_alternativo": nuevo,
                "reduccion_amplitud_pp": ahorro_pp,
                "reduccion_amplitud_pct": ahorro_pct,
                "mejora_p10_pp": round(base_p10 - nuevo["margen_p10_pct"], 2),
                "reduccion_prob_perdida_pp": round(nuevo["prob_perdida_pct"] - base_perd, 2),
            }
        red_pp = round(base_amp - nuevo["amplitud_p90_p10_pp"], 2)
        red_pct = round((red_pp / base_amp) * 100.0, 1) if base_amp > 1e-6 else 0.0
        return {
            "ya_aplicada": False,
            "escenario_objetivo": nuevo,
            "reduccion_amplitud_pp": red_pp,
            "reduccion_amplitud_pct": red_pct,
            "mejora_p10_pp": round(nuevo["margen_p10_pct"] - base_p10, 2),
            "reduccion_prob_perdida_pp": round(base_perd - nuevo["prob_perdida_pct"], 2),
        }

    palancas: list[dict] = []

    # Palanca 1: Mejor información interna de obra (cotizaciones firmes + cubicaciones -> 50% menos desvío)
    esc_apu = [
        {"factor_costo": _reconstruir_factor(sc["alza_mat_total"], sc["desvio_obra"] * 0.5, sc["impacto_atraso"])}
        for sc in escenarios
    ]
    res_apu = _evaluar_amplitud_escenarios(esc_apu, oferta_clp, costo_base)
    palancas.append({
        "id": "cotizaciones_y_apu_internos",
        "nombre": "Cerrar cotizaciones firmes y auditar cubicaciones (reduce desvío de obra al 50%)",
        "tipo": "informacion_interna",
        **_delta_palanca(res_apu, ya_aplicada=False),
    })

    # Palanca 2: Cobertura por reajuste polinómico (misma semilla, sin ruido)
    cob_ref = cobertura_reajuste if (reajuste_polinomico or cobertura_reajuste > 0) else 0.80
    esc_reaj_alt, _ = _generar_escenarios_base(
        pesos_canasta=canasta,
        plazo_meses=plazo_meses,
        tipo_contrato=tipo_contrato,
        reajuste_polinomico=not reajuste_polinomico,
        cobertura_reajuste=cob_ref,
        peso_materiales=peso_materiales,
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        ipmic=ipmic,
        tasa_financiera_anual_pct=tasa_fin_anual,
        acoplamiento_cola=acoplamiento_cola,
    )
    res_reaj_alt = _evaluar_amplitud_escenarios(esc_reaj_alt, oferta_clp, costo_base)
    if reajuste_polinomico and cob_ref <= 0:
        nombre_reaj = "Reajuste polinómico activo sin cobertura efectiva (0%)"
    elif reajuste_polinomico:
        nombre_reaj = f"Reajuste polinómico activo (cobertura {int(round(cob_ref * 100))}% de materiales)"
    else:
        nombre_reaj = f"Activar cobertura por reajuste polinómico ({int(round(cob_ref * 100))}% de materiales)"
    palancas.append({
        "id": "reajuste_polinomico",
        "nombre": nombre_reaj,
        "tipo": "condicion_contractual",
        **_delta_palanca(res_reaj_alt, ya_aplicada=reajuste_polinomico),
    })

    # Palanca 3: Modalidad precios unitarios vs suma alzada (misma semilla)
    es_pu = tipo_contrato == "precios_unitarios"
    esc_mod_alt, _ = _generar_escenarios_base(
        pesos_canasta=canasta,
        plazo_meses=plazo_meses,
        tipo_contrato="suma_alzada" if es_pu else "precios_unitarios",
        reajuste_polinomico=reajuste_polinomico,
        cobertura_reajuste=cobertura_reajuste,
        peso_materiales=peso_materiales,
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        ipmic=ipmic,
        tasa_financiera_anual_pct=tasa_fin_anual,
        acoplamiento_cola=acoplamiento_cola,
    )
    res_mod_alt = _evaluar_amplitud_escenarios(esc_mod_alt, oferta_clp, costo_base)
    palancas.append({
        "id": "modalidad_precios_unitarios",
        "nombre": (
            "Modalidad precios unitarios ya activa (menor riesgo de cubicaciones que suma alzada)"
            if es_pu
            else "Cambiar o preferir licitación a precios unitarios (reduce riesgo de cubicaciones)"
        ),
        "tipo": "condicion_contractual",
        **_delta_palanca(res_mod_alt, ya_aplicada=es_pu),
    })

    # Palanca 4: Fijar precio del insumo material #1 del Tornado con proveedor
    # Solo aplica a grupos específicos de material (ej. hormigón, acero, asfalto), no a divisiones genéricas.
    top_mat = next(
        (t for t in tornado if t["factor"].startswith("grupo:") and t["factor"] in glosas),
        None,
    )
    if top_mat is not None and peso_materiales > 0:
        clave_top = top_mat["factor"]
        esc_fijar = [
            {
                "factor_costo": _reconstruir_factor(
                    sc["alza_mat_total"] - sc["contrib_mat"][clave_top],
                    sc["desvio_obra"],
                    sc["impacto_atraso"],
                )
            }
            for sc in escenarios
        ]
        res_fijar = _evaluar_amplitud_escenarios(esc_fijar, oferta_clp, costo_base)
        palancas.append({
            "id": "cierre_precio_insumo_critico",
            "nombre": f"Fijar precio con proveedor para insumo crítico: {glosas[clave_top]}",
            "tipo": "cobertura_insumo",
            "insumo_objetivo": clave_top,
            **_delta_palanca(res_fijar, ya_aplicada=False),
        })

    # Palanca 5: Cobertura de datos reales (incertidumbre epistémica)
    ctx = contexto_presupuesto or {}
    tiene_itemizado = (ctx.get("resumen") or {}).get("metodo_principal") == "por_partida"
    tiene_fecha_real = (ctx.get("origen_fecha_base") or {}).get("tipo") in ("documento", "usuario")
    tiene_mercado_vivo = bool(datos_mercado and (datos_mercado.get("macro") or {}).get("estado") == "ok")
    tiene_logit_api = ganar_obj.get("estado") in ("calibrado_api", "calibrado_o1_mop")

    checklist = {
        "itemizado_por_partida": tiene_itemizado,
        "fecha_base_confirmada": tiene_fecha_real,
        "mercado_vivo_tpm_y_comparables": tiene_mercado_vivo,
        "modelo_ganar_calibrado_api": tiene_logit_api,
    }
    completitud_pct = round(100.0 * sum(checklist.values()) / len(checklist), 1)
    faltantes = [k for k, ok in checklist.items() if not ok]

    pendientes_accion = [p for p in palancas if not p["ya_aplicada"]]
    mejor_accion = (
        max(pendientes_accion, key=lambda p: (p["reduccion_amplitud_pp"], p["mejora_p10_pp"]))
        if pendientes_accion
        else None
    )

    return {
        "principio": (
            "Monte Carlo mide la incertidumbre, no la reduce. La incertidumbre se reduce "
            "con mejor información de entrada (APU, cotizaciones, mercado vivo) o cobertura contractual."
        ),
        "linea_base": {
            "amplitud_p90_p10_pp": base_amp,
            "margen_p10_pct": base_p10,
            "margen_p90_pct": mc_objetivo["margen_p90_pct"],
            "prob_perdida_pct": base_perd,
            "cvar_10_pct": mc_objetivo["cvar_10_pct"],
        },
        "accion_mayor_reduccion": (
            {
                "id": mejor_accion["id"],
                "nombre": mejor_accion["nombre"],
                "reduccion_amplitud_pp": mejor_accion["reduccion_amplitud_pp"],
                "reduccion_amplitud_pct": mejor_accion["reduccion_amplitud_pct"],
                "mejora_p10_pp": mejor_accion["mejora_p10_pp"],
                "reduccion_prob_perdida_pp": mejor_accion["reduccion_prob_perdida_pp"],
            }
            if mejor_accion
            else None
        ),
        "palancas": palancas,
        "completitud_informacion": {
            "indice_pct": completitud_pct,
            "fuentes_activas": checklist,
            "datos_faltantes_para_reducir_error": faltantes,
        },
    }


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
    tipo_licitacion: str | None = None,
    moneda: str = "CLP",
    n_iteraciones: int = 3000,
    semilla: int = 20261219,
    ipmic: dict | None = None,
    datos_mercado: dict | None = None,
    contexto_presupuesto: dict | None = None,
    presupuesto_oficial_clp: float | None = None,
    acoplamiento_cola: float = 0.25,
    tasa_exigencia_anual_pct: float = 15.0,
    desfase_pago_meses: int = 1,
    retencion_pct: float = 0.05,
    origen_costo_base: str | None = None,
) -> dict:
    """Combina M7 + Logit brecha O1 + Monte Carlo con acoplamiento de colas + P(ganar) calibrado."""
    presupuesto_actualizado_clp = _validar_finito("presupuesto_actualizado_clp", presupuesto_actualizado_clp)
    if presupuesto_oficial_clp is not None:
        presupuesto_oficial_clp = _validar_finito("presupuesto_oficial_clp", presupuesto_oficial_clp)
        if presupuesto_oficial_clp <= 0:
            raise ValueError("presupuesto_oficial_clp debe ser mayor a cero.")
    acoplamiento_cola = _validar_finito("acoplamiento_cola", acoplamiento_cola)
    if not (0.0 <= acoplamiento_cola <= 1.0):
        raise ValueError("acoplamiento_cola debe estar entre 0 y 1.")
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
    if n_competidores is not None and _validar_finito("n_competidores", n_competidores) < 1:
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
    avisos_mercado: list[str] = []
    if n_competidores is not None:
        n_comp_user = _validar_finito("n_competidores", n_competidores)
        if n_comp_user < 1:
            raise ValueError("n_competidores debe ser al menos 1.")
        n_comp_efectivo, origen_competencia = float(int(n_comp_user)), "parametro_usuario"
    else:
        n_comp_efectivo, origen_competencia = competencia_esperada_unidad(codigo)
    tasa_fin_anual = None
    if datos_mercado:
        comp_res = (datos_mercado.get("comparables_recientes") or {}).get("resumen") or {}
        if n_competidores is None and comp_res.get("competencia_mediana_oferentes") is not None:
            comp = _dato_mercado(comp_res["competencia_mediana_oferentes"], 1.0, 200.0)
            if comp is None:
                avisos_mercado.append("La competencia mediana de los comparables no es válida "
                                      "(debe ser ≥ 1); se usó la estimación por unidad compradora.")
            else:
                n_comp_efectivo = comp
                origen_competencia = "comparables_mercado_publico"
        fin_ref = (datos_mercado.get("macro") or {}).get("costo_financiero_referencia") or {}
        tasa = fin_ref.get("tasa_anual_estimada_pct")
        # Solo una tasa finita entre 0 y 100; con NaN, max(0.5, ...) fijaba factor_costo=0.5 y una
        # negativa hacía que el atraso abaratara la obra.
        if tasa is not None:
            tasa_fin_anual = _dato_mercado(tasa, 0.0, 100.0)
            if tasa_fin_anual is None:
                avisos_mercado.append("La tasa financiera de referencia no es válida (0 a 100 %); "
                                      "se usó la tasa por defecto.")

    costo_base = (
        float(costo_estimado_clp)
        if costo_estimado_clp is not None
        else float(presupuesto_actualizado_clp) * float(costo_sobre_presupuesto_ratio)
    )
    oferta_eval = float(oferta_clp) if oferta_clp is not None else float(presupuesto_actualizado_clp)
    costo_estudiar = (
        float(costo_ofertar_clp)
        if costo_ofertar_clp is not None
        else min(
            float(presupuesto_actualizado_clp) * 0.05,
            max(150_000.0, min(15_000_000.0, float(presupuesto_actualizado_clp) * 0.005)),
        )
    )

    monto_oficial_ref = (
        float(presupuesto_oficial_clp)
        if presupuesto_oficial_clp is not None
        else float(presupuesto_actualizado_clp)
    )
    brecha_desfase = float(presupuesto_actualizado_clp) / monto_oficial_ref

    # Brecha de mercado esperada (oferta mínima / presupuesto oficial) ANTES de ofertar:
    # comparables recientes si hay (adjudicado / presupuesto), si no el desfase IPMIC.
    brecha_mercado, origen_brecha = brecha_desfase, "desfase_ipmic_presupuesto_actualizado"
    if datos_mercado:
        comp_res_b = (datos_mercado.get("comparables_recientes") or {}).get("resumen") or {}
        if comp_res_b.get("brecha_mediana_adjudicado_sobre_presupuesto") and (comp_res_b.get("n_con_brecha") or 0) >= 3:
            b = _dato_mercado(comp_res_b["brecha_mediana_adjudicado_sobre_presupuesto"], 0.05, 10.0)
            if b is None:
                avisos_mercado.append("La brecha mediana de los comparables no es válida; se usó "
                                      "el desfase IPMIC del presupuesto.")
            else:
                brecha_mercado, origen_brecha = b, "comparables_mercado_publico"

    # 1. Semáforo de desierta:
    #    - M7 recibe el monto OFICIAL (nunca el inflado por IPMIC, evitando inversión de signo).
    #    - Logit O1 por brecha evalúa P(desierta | oferta mínima esperada / presupuesto_oficial):
    #      mín(oferta propia, mercado esperado), con el mercado integrado sobre su error típico.
    desierta_m7 = evaluar_desierta_m7(
        codigo=codigo,
        monto_clp=monto_oficial_ref,
        moneda=moneda,
        tipo_mandante=tipo_mandante,
        mandante=mandante,
    )
    brecha_obj = oferta_eval / monto_oficial_ref
    desierta_brecha = evaluar_desierta_mercado_o1(
        codigo=codigo,
        monto_oficial_clp=monto_oficial_ref,
        brecha_mercado_esperada=brecha_mercado,
        razon_oferta_propia=brecha_obj,
        tipo_mandante=tipo_mandante,
        tipo_licitacion=tipo_licitacion,
    )
    desierta_brecha["origen_brecha_mercado"] = origen_brecha
    p_desierta_obj = (
        desierta_brecha["probabilidad"]
        if desierta_brecha.get("disponible") and desierta_brecha.get("probabilidad") is not None
        else desierta_m7["probabilidad"]
    )

    # 2. Escenarios correlacionados de costos (Common Random Numbers + acoplamiento de cola)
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
        acoplamiento_cola=acoplamiento_cola,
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
    ganar_obj = estimar_prob_ganar(
        brecha_obj,
        n_competidores=n_comp_efectivo,
        tipo_contrato=tipo_contrato,
        monto_clp=monto_oficial_ref,
    )
    # P(ganar) está condicionada a que la licitación se adjudique: la desierta se descuenta una vez.
    ve_obj = (1.0 - p_desierta_obj) * ganar_obj["prob_ganar"] * mc_objetivo["margen_esperado_clp"] - costo_estudiar

    # 4. Curva de Valor Esperado sobre la grilla de precios candidatos
    #    P(ganar | no desierta) baja con el precio; P(desierta) sube solo si mi oferta pasa a ser
    #    la mínima (mín(propia, mercado)), no por el mero hecho de ofertar caro.
    # Con costo alto la grilla se extiende hasta cubrir el costo con margen (no se queda en 1,25×).
    ratio_costo = costo_base / presupuesto_actualizado_clp
    grilla_extra = (1.20, 1.25) if ratio_costo > 0.98 else ()
    if ratio_costo > 1.10:
        grilla_extra = (*grilla_extra, *(round(min(ratio_costo * f, 3.0), 4) for f in (1.05, 1.12, 1.20)))
    razones = sorted({*GRILLA_RAZONES_DEFECTO, *grilla_extra, round(razon_obj, 4)})
    curva: list[dict] = []
    for r in razones:
        p_of = presupuesto_actualizado_clp * r
        brecha_r = p_of / monto_oficial_ref
        mc = evaluar_escenarios_para_oferta(
            oferta_clp=p_of,
            costo_esperado_clp=costo_base,
            escenarios=escenarios,
            glosas=glosas,
            margen_meta_pct=margen_meta_pct,
            incluir_tornado=False,
        )
        pg = estimar_prob_ganar(
            brecha_r,
            n_competidores=n_comp_efectivo,
            tipo_contrato=tipo_contrato,
            monto_clp=monto_oficial_ref,
        )
        pd_r_obj = evaluar_desierta_mercado_o1(
            codigo=codigo,
            monto_oficial_clp=monto_oficial_ref,
            brecha_mercado_esperada=brecha_mercado,
            razon_oferta_propia=brecha_r,
            tipo_mandante=tipo_mandante,
            tipo_licitacion=tipo_licitacion,
        )
        p_des_r = (
            pd_r_obj["probabilidad"]
            if pd_r_obj.get("disponible") and pd_r_obj.get("probabilidad") is not None
            else desierta_m7["probabilidad"]
        )
        ve = (1.0 - p_des_r) * pg["prob_ganar"] * mc["margen_esperado_clp"] - costo_estudiar
        curva.append({
            "razon_sobre_presupuesto_actualizado": round(r, 4),
            "razon_sobre_presupuesto_oficial": round(brecha_r, 4),
            "oferta_clp": round(p_of),
            "prob_ganar_pct": round(pg["prob_ganar"] * 100.0, 2),
            "prob_desierta_pct": round(p_des_r * 100.0, 2),
            "margen_esperado_pct": mc["margen_esperado_pct"],
            "margen_esperado_clp": mc["margen_esperado_clp"],
            "margen_p10_pct": mc["margen_p10_pct"],
            "prob_perdida_si_gana_pct": mc["prob_perdida_pct"],
            "valor_esperado_clp": round(ve),
        })

    optimo_ve = dict(max(curva, key=lambda x: x["valor_esperado_clp"]))
    # Si el máximo cae en el extremo de la grilla, la curva no tiene óptimo interior: P(ganar)
    # baja poco con el precio (AUC 0,66) y el margen sube más rápido. No es un precio a recomendar.
    optimo_ve["en_borde_de_grilla"] = optimo_ve["oferta_clp"] in (curva[0]["oferta_clp"], curva[-1]["oferta_clp"])
    conservadores = [c for c in curva if c["prob_perdida_si_gana_pct"] <= 15.0]
    optimo_conservador = max(conservadores, key=lambda x: x["valor_esperado_clp"]) if conservadores else max(
        curva, key=lambda x: x["margen_p10_pct"]
    )

    # 5. Flujo de caja VAN (exigencia del propietario), Araña, Matriz de riesgo y Reducción de incertidumbre
    flujo_caja_van = construir_flujo_caja_van(
        oferta_clp=oferta_eval,
        costo_base=costo_base,
        costo_ofertar_clp=costo_estudiar,
        plazo_meses=plazo_meses,
        escenarios=escenarios,
        tasa_exigencia_anual_pct=tasa_exigencia_anual_pct,
        desfase_pago_meses=desfase_pago_meses,
        retencion_pct=retencion_pct,
    )
    sensibilidad_arana = construir_sensibilidad_arana(
        oferta_clp=oferta_eval,
        costo_base=costo_base,
        canasta=canasta,
        glosas=glosas,
        peso_materiales=peso_materiales,
        reajuste_polinomico=reajuste_polinomico,
        cobertura_reajuste=cobertura_reajuste,
        plazo_meses=plazo_meses,
        tasa_financiera_anual_pct=tasa_fin_anual,
        vp_ingresos_netos_clp=flujo_caja_van["resumen"]["vp_ingresos_clp"] - costo_estudiar,
        vp_egresos_base_clp=flujo_caja_van["resumen"]["vp_egresos_base_clp"],
    )
    matriz_riesgo = construir_matriz_riesgo(
        escenarios=escenarios,
        oferta_clp=oferta_eval,
        costo_base=costo_base,
        costo_ofertar_clp=costo_estudiar,
        desierta_m7=desierta_m7,
        tornado=mc_objetivo["tornado_spearman"],
        tipo_contrato=tipo_contrato,
        reajuste_polinomico=reajuste_polinomico,
        contexto_presupuesto=contexto_presupuesto,
        desierta_o1=desierta_brecha,
        mc_objetivo=mc_objetivo,
    )
    reduccion_incertidumbre = construir_reduccion_incertidumbre(
        escenarios=escenarios,
        glosas=glosas,
        mc_objetivo=mc_objetivo,
        tornado=mc_objetivo["tornado_spearman"],
        oferta_clp=oferta_eval,
        costo_base=costo_base,
        canasta=canasta,
        plazo_meses=plazo_meses,
        tipo_contrato=tipo_contrato,
        reajuste_polinomico=reajuste_polinomico,
        cobertura_reajuste=cobertura_reajuste,
        peso_materiales=peso_materiales,
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        ipmic=datos_ipmic,
        tasa_fin_anual=tasa_fin_anual,
        datos_mercado=datos_mercado,
        ganar_obj=ganar_obj,
        contexto_presupuesto=contexto_presupuesto,
        acoplamiento_cola=acoplamiento_cola,
    )

    # 6. Semáforo integrado para la oferta evaluada
    p_perd = mc_objetivo["prob_perdida_pct"]
    sev_datos = matriz_riesgo["resumen"]["conteo_severidad_con_datos"]
    criticos_supuesto = [r["id"] for r in matriz_riesgo["riesgos"]
                         if r.get("base") == "supuesto_editable" and r["severidad"] in ("critico", "alto")]
    motivos_rojo = [m for m, c in (
        (f"valor esperado no positivo ({round(ve_obj):,} CLP)".replace(",", "."), ve_obj <= 0),
        (f"probabilidad de pérdida si gana {p_perd}% (≥30%)", p_perd >= 30.0),
        (f"{sev_datos['critico']} riesgo(s) crítico(s) con base en datos", sev_datos["critico"] > 0),
    ) if c]
    motivos_ambar = [m for m, c in (
        (f"probabilidad de pérdida si gana {p_perd}% (≥15%)", p_perd >= 15.0),
        ("desierta M7 en nivel alto", desierta_m7["nivel"] == "alto"),
        (f"desierta O1 en nivel alto ({desierta_brecha.get('probabilidad')})",
         desierta_brecha.get("disponible") and desierta_brecha.get("nivel") == "alto"),
        (f"{sev_datos['alto']} riesgos altos con base en datos", sev_datos["alto"] >= 2),
        (f"riesgos altos o críticos que dependen de supuestos editables: {', '.join(criticos_supuesto)}",
         bool(criticos_supuesto)),
    ) if c]
    if motivos_rojo:
        nivel_global, motivos_semaforo = "alto_riesgo", motivos_rojo
    elif motivos_ambar:
        nivel_global, motivos_semaforo = "cautela", motivos_ambar
    else:
        nivel_global, motivos_semaforo = "favorable", ["ningún umbral de riesgo superado"]

    advertencias = [desierta_m7["advertencia_monto"], *avisos_mercado]
    if costo_estimado_clp is None:
        advertencias.append(
            f"El costo base es un supuesto: {costo_sobre_presupuesto_ratio:.0%} del presupuesto "
            "actualizado. Ingresa tu costo estimado (costo_estimado_clp) para que el margen y el "
            "valor esperado reflejen tu obra.")
    if desierta_brecha.get("advertencia"):
        advertencias.append(desierta_brecha["advertencia"])
    if ganar_obj["advertencia"]:
        advertencias.append(ganar_obj["advertencia"])
    if datos_mercado and origen_competencia == "comparables_mercado_publico":
        n_muestra = ((datos_mercado.get("comparables_recientes") or {}).get("resumen") or {}).get("n_con_competencia", 0)
        if 0 < n_muestra < 3:
            advertencias.append(
                f"Competencia estimada con pocos comparables recientes (n={n_muestra}); "
                "ajusta n_competidores si conoces mejor el mercado local."
            )
    if optimo_ve["en_borde_de_grilla"]:
        advertencias.append(
            "El máximo de valor esperado cae en el borde de la grilla de precios: el modelo de "
            "P(ganar) es poco sensible al precio y no identifica un precio óptimo. No presentes "
            "optimo_valor_esperado como precio recomendado; usa el conservador, el margen meta o "
            "precios de comparables."
        )
    advertencias.append(
        "Los desvíos de ejecución/productividad y extensión de plazo son supuestos editables "
        "hasta calibrar con datos reales de ejecución (modificaciones MOP o historial propio)."
    )

    return {
        "codigo": codigo,
        "semaforo_integrado": nivel_global,
        "motivos_semaforo": motivos_semaforo,
        "parametros_simulacion": {
            "presupuesto_oficial_clp": round(monto_oficial_ref),
            "presupuesto_actualizado_clp": round(presupuesto_actualizado_clp),
            "brecha_desfase_actualizado_sobre_oficial": round(brecha_desfase, 4),
            "oferta_evaluada_clp": round(oferta_eval),
            "razon_oferta_sobre_actualizado": round(razon_obj, 4),
            "razon_oferta_sobre_oficial": round(brecha_obj, 4),
            "costo_esperado_base_clp": round(costo_base),
            "costo_base_es_supuesto": costo_estimado_clp is None,
            "origen_costo_base": ("supuesto_ratio_presupuesto" if costo_estimado_clp is None
                                  else (origen_costo_base or "parametro_usuario")),
            "costo_ofertar_clp": round(costo_estudiar),
            "plazo_meses": plazo_meses,
            "tipo_contrato": tipo_contrato,
            "reajuste_polinomico": reajuste_polinomico,
            "cobertura_reajuste": cobertura_reajuste if reajuste_polinomico else 0.0,
            "peso_materiales": peso_materiales,
            "acoplamiento_cola": acoplamiento_cola,
            "n_competidores_esperados": n_comp_efectivo,
            "origen_competencia": origen_competencia,
            "brecha_mercado_esperada_sobre_oficial": round(brecha_mercado, 4),
            "origen_brecha_mercado": origen_brecha,
            "tasa_financiera_anual_pct": tasa_fin_anual,
            "tasa_exigencia_anual_pct": round(float(tasa_exigencia_anual_pct), 2),
            "desfase_pago_meses": int(desfase_pago_meses),
            "retencion_pct": round(float(retencion_pct) * 100.0, 1),
            "n_iteraciones": n_iteraciones,
            "semilla": semilla,
            "canasta_ine": canasta,
        },
        "mercado_vivo": datos_mercado,
        "desierta_m7": desierta_m7,
        "desierta_brecha_o1": desierta_brecha,
        "definiciones_desierta": DEFINICIONES_DESIERTA,
        "probabilidad_ganar": ganar_obj,
        "monte_carlo_oferta": mc_objetivo,
        "flujo_caja_van": flujo_caja_van,
        "sensibilidad_arana": sensibilidad_arana,
        "matriz_riesgo": matriz_riesgo,
        "reduccion_incertidumbre": reduccion_incertidumbre,
        "valor_esperado_oferta": {
            "valor_esperado_clp": round(ve_obj),
            "formula": "(1 - P(desierta | brecha de mercado)) * P(ganar | no desierta, oferta/oficial) * E[Margen] - Costo_ofertar",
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
    presupuesto: dict | None = None,
    tasa_exigencia_anual_pct: float = 15.0,
    desfase_pago_meses: int = 1,
    retencion_pct: float = 0.05,
    origen_costo_base: str | None = None,
) -> dict:
    """Pipeline completo sobre una licitación indexada: Presupuesto al Presente → M7 + Monte Carlo.

    `presupuesto`: resultado ya calculado de actualizar_presupuesto_caso con los mismos
    parámetros (diagnostico_armar lo reutiliza en vez de recalcularlo)."""
    pres = presupuesto or actualizar_presupuesto_caso(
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
        # El oficial es el publicado en la ficha (los modelos O1/M7 se calibraron sobre él); el
        # itemizado solo si la ficha no trae monto. Con itemizado con IVA y ficha neta (r≈1,19),
        # usar el itemizado inflaba la brecha contra el oficial.
        presupuesto_oficial_clp=(lic.get("monto_estimado_clp")
                                 or pres["resumen"]["monto_original_clp"]),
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
        tipo_licitacion=lic.get("tipo_licitacion"),
        moneda=lic.get("moneda") or "CLP",
        n_iteraciones=n_iteraciones,
        semilla=semilla,
        datos_mercado=datos_mercado,
        contexto_presupuesto=pres,
        tasa_exigencia_anual_pct=tasa_exigencia_anual_pct,
        desfase_pago_meses=desfase_pago_meses,
        retencion_pct=retencion_pct,
        origen_costo_base=origen_costo_base,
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
    resultado: dict | None = None,
    calculo_id: str | None = None,
    **kwargs,
):
    """Construye un `PuertosCondicion1` conectado para `agente.router.armar_salida_condicion_1`.

    Evalúa una sola vez (lazy) el pipeline Presupuesto al Presente + M7 + Monte Carlo y
    puebla los tres puertos (`analizar_presupuesto`, `predecir_riesgo`, `ponderar_riesgo`)
    con `estado='conectado'` y sus `calculo_id` si se entrega `registro`.
    """
    from agente.router import PuertosCondicion1
    from agente.tipos import ModuloDesconectado

    # Con `resultado` (y su calculo_id) ya evaluado no se vuelve a correr el Monte Carlo.
    cache: dict[str, dict | str | None] = (
        {"res": resultado, "cid": calculo_id} if resultado is not None else {})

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
        o1 = res.get("desierta_brecha_o1") or {}
        texto_o1 = (f"P(desierta|brecha) O1 {o1['probabilidad']:.4f} ({o1.get('confianza')}). "
                    if o1.get("probabilidad") is not None else "")
        return ModuloDesconectado(
            estado="conectado",
            calculo_id=cid,
            resumen=(
                f"Semáforo M7 desierta: {m7['nivel']} (p={m7['probabilidad']:.4f}, "
                f"{m7['veces_tasa_base']}x tasa base). {texto_o1}"
                f"Monte Carlo ({mc['n_iteraciones']} esc.): "
                f"margen esperado {mc['margen_esperado_pct']}%, P10 {mc['margen_p10_pct']}%, "
                f"P(pérdida) {mc['prob_perdida_pct']}%."
            ),
            nota="Combina Logit M7 (semáforo) + Monte Carlo correlacionado con INE IPMIC.",
        )

    def _p_matriz() -> ModuloDesconectado:
        res, cid = _correr()
        ve = res["valor_esperado_oferta"]
        opt = res["recomendaciones_precio"]["optimo_valor_esperado"]
        mr = res["matriz_riesgo"]["resumen"]
        ri = res["reduccion_incertidumbre"]
        accion = ri["accion_mayor_reduccion"]
        accion_txt = (
            f" Mayor reducción de incertidumbre: {accion['nombre']} "
            f"(-{accion['reduccion_amplitud_pct']}% amplitud P90-P10)."
            if accion else ""
        )
        return ModuloDesconectado(
            estado="conectado",
            calculo_id=cid,
            resumen=(
                f"Semáforo integrado: {res['semaforo_integrado']} "
                f"(puntaje matriz {mr['puntaje_riesgo_total_0_100']}/100, riesgo principal: "
                f"{mr['riesgo_principal']['nombre']} [{mr['riesgo_principal']['severidad']}]). "
                f"VE oferta evaluada: {ve['valor_esperado_clp']:,} CLP. "
                + (f"Sin óptimo VE interior (máximo en el borde de la grilla): no hay precio recomendado por VE."
                   if opt.get("en_borde_de_grilla") else
                   f"Óptimo VE en {opt['razon_sobre_presupuesto_actualizado']}x presupuesto actualizado.")
                + accion_txt
            ),
            nota="Matriz 3x3 y contrafactuales de reducción de incertidumbre generados con Common Random Numbers.",
        )

    return PuertosCondicion1(
        analizar_presupuesto=_p_presupuesto,
        predecir_riesgo=_p_predictivo,
        ponderar_riesgo=_p_matriz,
    )


def _cli(argv: list[str] | None = None):
    import argparse
    from agente.ingesta.fotos import indice_de_caso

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
    p.add_argument("--competidores", type=int, default=None,
                   help="Competidores esperados (por defecto, la competencia causal O1).")
    p.add_argument("--division", default="42", choices=["41", "42", "43"])
    p.add_argument("--iteraciones", type=int, default=3000)
    args = p.parse_args(argv)

    if args.caso:
        indice = indice_de_caso(args.caso)
        res = res = evaluar_riesgo_hibrido_caso(
            indice,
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
                presupuesto_oficial_clp=args.monto,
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
