"""Extractor de información de mercado para actualización de presupuestos y modelo híbrido.

Pasa siempre por ``extractor.red`` (única puerta de red del proyecto, solo HTTPS a dominios
fijos) y permite inyectar ``obtener`` y ``obtener_post`` para pruebas 100% offline.

Reúne tres fuentes de mercado sin ticket ni CAPTCHA:
1. Indicadores macroeconómicos chilenos en vivo (``mindicador.cl/api``): UF, UTM, dólar,
   IPC, TPM (tasa de política monetaria para costo financiero real) y cobre.
2. Actualizador del índice INE IPMIC (``www.ine.gob.cl``): descarga los CSV oficiales base
   2019=100, reconstruye ``agente/datos/ipmic_ine.json`` y limpia la caché en memoria.
3. Comparables adjudicados recientes de Mercado Público (``busqueda.py`` + ``OCDS``):
   obtiene competencia real (mediana de ``n_oferentes``) y brecha reciente
   (``adjudicado / presupuesto``) sin guardar datos personales ni RUT de proveedores.
"""
from __future__ import annotations

import csv
import json
import math
import os
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

from agente.datos.construir_bases import SALIDA_IPMIC, _num, _peor_ventana_12m, _ym
from agente.reglas.presupuesto import cargar_ipmic
from extractor import ocds
from extractor.busqueda import ErrorBusqueda, buscar
from extractor.moneda import obtener_uf
from extractor.red import ErrorRed, get, post_buscador

URL_MINDICADOR = "https://mindicador.cl/api"

# URLs oficiales del INE (misma fuente registrada en mop-sobreprecio/datos/ine/ine_fuentes.json)
URLS_INE_IPMIC = {
    "base2019": (
        "https://www.ine.gob.cl/docs/default-source/indice-de-precios-de-productor/"
        "cuadros-estadisticos/base-anual-2019-100/"
        "ipp_materiales_sep235602f22bc69c4781b32d16061f4647e3.csv"
        "?sfvrsn=c1a65c09_121&download=true"
    ),
    "referencial2019": (
        "https://www.ine.gob.cl/docs/default-source/indice-de-precios-de-productor/"
        "cuadros-estadisticos/base-anual-2019-100-series-referenciales/"
        "ipp_materiales_referencial18f15ec207cf4e18891e22dfefb3abef.csv"
        "?sfvrsn=e3f0e5ee_8&download=true"
    ),
    "empalmada2019": (
        "https://www.ine.gob.cl/docs/default-source/indice-de-precios-de-productor/"
        "cuadros-estadisticos/series-empalmadas-base-2019/"
        "serie-empalmada-materialesc15f56f21bf84bda8b29ad52b6af7c2d.csv"
        "?sfvrsn=511b5dbe_121&download=true"
    ),
}

_CACHE_MACRO: tuple[float, dict] | None = None
_CACHE_TTL_S = 3600.0


class ErrorMercado(Exception):
    """Error controlado al consultar fuentes de mercado."""


# --- 1. Indicadores macroeconómicos en vivo (mindicador.cl) -----------------------------

def _extraer_indicador(datos: dict, clave: str) -> dict | None:
    obj = datos.get(clave)
    if not isinstance(obj, dict):
        return None
    val = obj.get("valor")
    # bool es int en Python y json.loads acepta NaN/Infinity: ninguno es un indicador válido.
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        return None
    fecha = str(obj.get("fecha") or "")[:10] or None
    return {
        "valor": float(val),
        "unidad": obj.get("unidad_medida"),
        "fecha": fecha,
    }


def obtener_indicadores_macro(obtener=get, usar_cache: bool = True) -> dict:
    """Consulta UF, UTM, dólar, IPC, TPM y cobre en 1 llamada a mindicador.cl/api."""
    global _CACHE_MACRO
    if (usar_cache and obtener is get and _CACHE_MACRO is not None
            and (time.monotonic() - _CACHE_MACRO[0]) < _CACHE_TTL_S):
        return _CACHE_MACRO[1]

    try:
        r = obtener(URL_MINDICADOR)
    except ErrorRed as e:
        return {
            "estado": "error",
            "fuente": URL_MINDICADOR,
            "error": str(e),
            "indicadores": {},
        }

    if r.estado != 200:
        return {
            "estado": "error",
            "fuente": URL_MINDICADOR,
            "http": r.estado,
            "error": f"mindicador.cl respondió HTTP {r.estado}",
            "indicadores": {},
        }

    try:
        crudo = json.loads(r.cuerpo)
    except ValueError as e:
        return {
            "estado": "error",
            "fuente": URL_MINDICADOR,
            "error": f"JSON inválido desde mindicador.cl: {e}",
            "indicadores": {},
        }

    if not isinstance(crudo, dict):
        return {
            "estado": "error",
            "fuente": URL_MINDICADOR,
            "error": f"mindicador.cl devolvió {type(crudo).__name__} en vez de un objeto JSON",
            "indicadores": {},
        }

    claves = ("uf", "utm", "dolar", "ipc", "tpm", "libra_cobre")
    indicadores = {}
    for k in claves:
        item = _extraer_indicador(crudo, k)
        if item is not None:
            indicadores[k] = item

    # Tasa financiera mensual estimada para capital de trabajo (TPM anual + 4 pp spread constructora)
    tpm_anual = (indicadores.get("tpm") or {}).get("valor")
    tasa_financiamiento = None
    if tpm_anual is not None:
        tasa_anual_obra = tpm_anual + 4.0
        tasa_financiamiento = {
            "tpm_anual_pct": round(tpm_anual, 2),
            "spread_constructora_pp": 4.0,
            "tasa_anual_estimada_pct": round(tasa_anual_obra, 2),
            "tasa_mensual_estimada_pct": round(tasa_anual_obra / 12.0, 3),
        }

    salida = {
        "estado": "ok",
        "fuente": "mindicador.cl",
        "fecha_consulta": str(crudo.get("fecha") or "")[:10] or date.today().isoformat(),
        "ms": r.ms,
        "indicadores": indicadores,
        "costo_financiero_referencia": tasa_financiamiento,
    }
    if usar_cache and obtener is get:
        _CACHE_MACRO = (time.monotonic(), salida)
    return salida


# --- 2. Actualización del índice INE IPMIC desde ine.gob.cl -----------------------------

def _fila_ipmic_valida(a_txt: str, m_txt: str, val) -> bool:
    return (a_txt.isdigit() and m_txt.isdigit() and 2000 <= int(a_txt) <= 2100
            and 1 <= int(m_txt) <= 12 and val is not None and math.isfinite(val) and val > 0)


def _decodificar_csv(cuerpo: bytes) -> str:
    """El INE publica en latin-1, pero a veces en UTF-8 (con o sin BOM)."""
    try:
        return cuerpo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return cuerpo.decode("latin-1", errors="replace")


def _orden_grupo(kv):
    return (0, int(kv[0]), "") if kv[0].isdigit() else (1, 0, kv[0])


def _parsear_csv_ipmic(texto: str, saltar_lineas: int = 0) -> tuple[dict, dict, dict]:
    lineas = texto.splitlines()
    general: dict[str, float] = {}
    divisiones: dict[str, dict] = {}
    grupos: dict[str, dict] = {}

    for r in csv.DictReader(lineas[saltar_lineas:], delimiter=";"):
        a_txt = (r.get("Año") or "").strip()
        m_txt = (r.get("Mes") or "").strip()
        val = _num(r.get("Índice"))
        if not _fila_ipmic_valida(a_txt, m_txt, val):     # mes 13 o índice ≤ 0 no entran (A03-13)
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
    return general, divisiones, grupos


def actualizar_ipmic_ine(
    obtener=get,
    ruta_salida: Path = SALIDA_IPMIC,
    solo_serie_oficial: bool = True,
) -> dict:
    """Descarga el CSV oficial vigente del INE IPMIC y fusiona los nuevos meses en ipmic_ine.json.

    Por defecto (``solo_serie_oficial=True``) descarga únicamente ``ipmic_base2019.csv``
    (sep-2023 al último mes publicado) y lo fusiona sobre la base local existente para ahorrar
    ancho de banda y mantener la serie histórica 2017-2023 intacta.
    """
    try:
        base_actual = json.loads(ruta_salida.read_text(encoding="utf-8")) if ruta_salida.exists() else None
        ultimo_antes = base_actual["metadata"]["ultimo_mes"] if base_actual else None
    except (ValueError, KeyError, TypeError) as e:
        return {"estado": "error", "ultimo_mes_actual": None,
                "error": f"La base local {ruta_salida.name} está corrupta ({e}); no se modificó."}

    a_descargar = ["base2019"] if (solo_serie_oficial and base_actual) else [
        "referencial2019", "base2019", "empalmada2019"
    ]

    general = dict(base_actual["general"]["serie"]) if base_actual else {}
    divisiones = (
        {k: {"glosa": v["glosa"], "serie": dict(v["serie"])} for k, v in base_actual["divisiones"].items()}
        if base_actual else {}
    )
    grupos = (
        {k: {"glosa": v["glosa"], "serie": dict(v["serie"])} for k, v in base_actual["grupos"].items()}
        if base_actual else {}
    )

    descargados: list[dict] = []
    empalmada_raw: dict[str, float] = {}

    for clave in a_descargar:
        url = URLS_INE_IPMIC[clave]
        try:
            r = obtener(url)
        except ErrorRed as e:
            return {
                "estado": "error",
                "error": f"No se pudo descargar {clave} desde INE: {e}",
                "ultimo_mes_actual": ultimo_antes,
            }
        if r.estado != 200 or not r.cuerpo:
            return {
                "estado": "error",
                "error": f"INE respondió HTTP {r.estado} para {clave}",
                "ultimo_mes_actual": ultimo_antes,
            }

        texto = _decodificar_csv(r.cuerpo)
        if clave == "empalmada2019":
            for row in csv.DictReader(texto.splitlines(), delimiter=";"):
                a_txt, m_txt = (row.get("Año") or "").strip(), (row.get("Mes") or "").strip()
                val = _num(row.get("Índice"))
                if _fila_ipmic_valida(a_txt, m_txt, val):
                    empalmada_raw[_ym(int(a_txt), int(m_txt))] = val
        else:
            skip = 3 if clave == "referencial2019" else 0
            g_new, d_new, gr_new = _parsear_csv_ipmic(texto, saltar_lineas=skip)
            if not g_new:
                return {
                    "estado": "error",
                    "error": f"El archivo {clave} del INE no contenía filas IPMIC reconocibles.",
                    "ultimo_mes_actual": ultimo_antes,
                }
            general.update(g_new)
            for dk, dv in d_new.items():
                dest = divisiones.setdefault(dk, {"glosa": dv["glosa"], "serie": {}})
                dest["serie"].update(dv["serie"])
            for gk, gv in gr_new.items():
                dest = grupos.setdefault(gk, {"glosa": gv["glosa"], "serie": {}})
                dest["serie"].update(gv["serie"])
        descargados.append({"serie": clave, "bytes": len(r.cuerpo), "ms": r.ms, "sha256": r.sha256[:12]})

    if empalmada_raw and "2019-01" in general and "2019-01" in empalmada_raw and empalmada_raw["2019-01"] > 0:
        escala = general["2019-01"] / empalmada_raw["2019-01"]
        for ym, val in empalmada_raw.items():
            if ym < "2019-01":
                general[ym] = round(val * escala, 2)

    general = dict(sorted(general.items()))
    for d in divisiones.values():
        d["serie"] = dict(sorted(d["serie"].items()))
        d["peor_12m"] = _peor_ventana_12m(d["serie"])
    for g in grupos.values():
        g["serie"] = dict(sorted(g["serie"].items()))
        g["peor_12m"] = _peor_ventana_12m(g["serie"])

    meses_gen = sorted(general)
    meses_des = sorted(divisiones["42"]["serie"]) if "42" in divisiones else []
    ultimo_nuevo = meses_gen[-1] if meses_gen else None
    nuevos_meses = [m for m in meses_gen if ultimo_antes is None or m > ultimo_antes]

    nuevo_json = {
        "metadata": {
            "fuente": "INE Chile — Índice de Precios de Materiales e Insumos de Construcción (IPMIC)",
            "base": "Base Anual 2019 = 100",
            "actualizado_via": "extractor.mercado.actualizar_ipmic_ine",
            "fecha_actualizacion": date.today().isoformat(),
            "rango_general": [meses_gen[0], meses_gen[-1]] if meses_gen else [],
            "rango_desglose": [meses_des[0], meses_des[-1]] if meses_des else [],
            "ultimo_mes": ultimo_nuevo,
            "n_meses_general": len(meses_gen),
            "n_meses_desglose": len(meses_des),
            "n_grupos": len(grupos),
        },
        "general": {
            "glosa": "Índice de Precios de Materiales e Insumos de Construcción (IPMIC)",
            "serie": general,
            "peor_12m": _peor_ventana_12m(general),
        },
        "divisiones": dict(sorted(divisiones.items())),
        "grupos": dict(sorted(grupos.items(), key=_orden_grupo)),
    }

    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta_salida.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(nuevo_json, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta_salida)
    cargar_ipmic.cache_clear()

    return {
        "estado": "ok",
        "ultimo_mes_anterior": ultimo_antes,
        "ultimo_mes_nuevo": ultimo_nuevo,
        "meses_agregados": nuevos_meses,
        "n_grupos": len(grupos),
        "descargados": descargados,
    }


def resumen_ipmic_local() -> dict:
    """Resumen compacto del estado actual de ipmic_ine.json y variaciones 12m recientes."""
    datos = cargar_ipmic()
    meta = datos["metadata"]
    ult = meta["ultimo_mes"]
    a, m = map(int, ult.split("-"))
    hace_12m = f"{a - 1:04d}-{m:02d}"

    def _var_12m(serie: dict[str, float]) -> float | None:
        v0, v1 = serie.get(hace_12m), serie.get(ult)
        if v0 and v1 and v0 > 0:
            return round((v1 / v0 - 1.0) * 100.0, 2)
        return None

    return {
        "fuente": meta["fuente"],
        "ultimo_mes": ult,
        "rango_desglose": meta["rango_desglose"],
        "indice_general_actual": datos["general"]["serie"].get(ult),
        "variacion_12m_general_pct": _var_12m(datos["general"]["serie"]),
        "divisiones": {
            cod: {
                "glosa": d["glosa"],
                "indice_actual": d["serie"].get(ult),
                "variacion_12m_pct": _var_12m(d["serie"]),
                "peor_12m": d["peor_12m"],
            }
            for cod, d in datos["divisiones"].items()
        },
    }


# --- 3. Comparables adjudicados recientes de Mercado Público (sin ticket) ---------------

def _monto_en_clp(monto_orig: float | None, mon_cod: str | None, fecha_iso: str | None,
                  obtener=get) -> int | None:
    if monto_orig is None or monto_orig <= 0:
        return None
    if mon_cod in (None, "CLP"):
        return round(monto_orig)
    if mon_cod == "CLF":
        uf = obtener_uf(fecha_iso, obtener=obtener)
        if uf and uf.get("valor_uf_clp"):
            return round(monto_orig * uf["valor_uf_clp"])
    return None


def extraer_comparables_mercado(
    region: str | None = None,
    comprador: str | None = None,
    tipo: str | None = None,
    palabras: list[str] | None = None,
    meses_atras: int = 12,
    max_comparables: int = 6,
    obtener=get,
    obtener_post=post_buscador,
) -> dict:
    """Busca licitaciones de obra adjudicadas recientes y extrae competencia y brechas vía OCDS.

    No guarda nombres de proveedores ni RUT. Usa el buscador público + API OCDS (sin ticket).
    """
    limite = max(1, min(int(max_comparables), 15))
    hoy = date.today()
    desde = (hoy - timedelta(days=max(30, int(meses_atras) * 30))).isoformat()

    filtros = {
        "estado": "adjudicada",
        "categoria": "obras",
        "desde": desde,
        "hasta": hoy.isoformat(),
        "orden": "recientes",
        "max_resultados": min(25, limite * 3),
    }
    if region:
        filtros["region"] = region
    if comprador:
        filtros["comprador"] = comprador
    if tipo:
        filtros["tipo"] = tipo
    if palabras:
        filtros["palabras"] = palabras

    candidatas = []
    ampliado = False
    busq = {"total": 0, "resultados": []}
    try:
        busq = buscar(**filtros, obtener=obtener_post, obtener_get=obtener)
        candidatas = busq.get("resultados") or []
    except (ErrorBusqueda, ErrorRed) as e:
        if not comprador:
            return {
                "estado": "error",
                "error": str(e),
                "filtros": filtros,
                "comparables": [],
                "resumen": None,
            }

    # Si con comprador específico falló o no hubo resultados, reintentar ampliando a toda la región/tipo
    if not candidatas and comprador:
        filtros_amp = {k: v for k, v in filtros.items() if k != "comprador"}
        try:
            busq = buscar(**filtros_amp, obtener=obtener_post, obtener_get=obtener)
            candidatas = busq.get("resultados") or []
            ampliado = True
            filtros = filtros_amp           # lo que se reporta es lo que de verdad se usó
        except (ErrorBusqueda, ErrorRed) as e:
            return {
                "estado": "error",
                "error": str(e),
                "filtros": filtros_amp,
                "comparables": [],
                "resumen": None,
            }

    comparables: list[dict] = []
    oferentes_lista: list[int] = []
    razones_lista: list[float] = []
    n_sospecha_iva = 0

    for item in candidatas[:limite]:
        cod = item.get("codigo")
        if not cod:
            continue

        presupuesto_clp = item.get("monto_clp") or item.get("monto_estimado_clp")
        adjudicado_clp = None
        n_oferentes = None
        fecha_adj = None

        # Consultar OCDS tender (si falta presupuesto) y OCDS award (monto adjudicado + n_oferentes)
        try:
            if presupuesto_clp is None:
                rt = obtener(ocds.url_tender(cod))
                if rt.estado == 200:
                    t_info = ocds.leer_tender(rt.cuerpo)
                    if t_info:
                        presupuesto_clp = t_info.get("monto_estimado_clp") or _monto_en_clp(
                            t_info.get("monto_estimado_original"),
                            t_info.get("moneda_codigo"),
                            (t_info.get("fechas") or {}).get("publicacion"),
                            obtener=obtener,
                        )
            ra = obtener(ocds.url_award(cod))
            if ra.estado == 200:
                aw = ocds.leer_award(ra.cuerpo)
                if aw:
                    n_oferentes = aw.get("n_oferentes") or None
                    adjs = aw.get("adjudicaciones") or []
                    if adjs:
                        fecha_adj = adjs[0].get("fecha")
                        montos = []
                        for a in adjs:
                            m_clp = a.get("monto_clp") or _monto_en_clp(
                                a.get("monto_original"),
                                a.get("moneda_codigo"),
                                a.get("fecha"),
                                obtener=obtener,
                            )
                            if m_clp:
                                montos.append(m_clp)
                        if montos:
                            adjudicado_clp = sum(montos)
        except ErrorRed:
            pass

        razon = None
        aviso_iva = False
        if presupuesto_clp and adjudicado_clp and presupuesto_clp > 0:
            r_val = adjudicado_clp / presupuesto_clp
            if 0.2 <= r_val <= 5.0:
                razon = round(r_val, 4)
                razones_lista.append(razon)
                if 0.82 <= r_val <= 0.86:
                    aviso_iva = True
                    n_sospecha_iva += 1

        if n_oferentes and n_oferentes > 0:
            oferentes_lista.append(int(n_oferentes))

        comparables.append({
            "codigo": cod,
            "nombre": item.get("nombre"),
            "organismo": item.get("organismo"),
            "fecha_adjudicacion": fecha_adj,
            "presupuesto_clp": presupuesto_clp,
            "adjudicado_clp": adjudicado_clp,
            "razon_adjudicado_sobre_presupuesto": razon,
            "posible_mezcla_iva": aviso_iva,
            "n_oferentes": n_oferentes,
        })

    comp_med = round(statistics.median(oferentes_lista)) if oferentes_lista else None
    brecha_med = round(statistics.median(razones_lista), 4) if razones_lista else None
    sobre_pres = (
        round(100.0 * sum(1 for r in razones_lista if r > 1.0) / len(razones_lista), 1)
        if razones_lista else None
    )

    total_busq = sum((busq.get("total_por_consulta") or {}).values()) or None
    return {
        "estado": "ok",
        "fuente": "Mercado Público buscador público + API OCDS (sin ticket)",
        "filtros_usados": filtros,
        "ampliado_sin_comprador": ampliado,
        "total_encontradas_buscador": total_busq,
        "n_consultadas": len(comparables),
        "resumen": {
            "n_con_competencia": len(oferentes_lista),
            "competencia_mediana_oferentes": comp_med,
            "competencia_rango": [min(oferentes_lista), max(oferentes_lista)] if oferentes_lista else None,
            "n_con_brecha": len(razones_lista),
            "brecha_mediana_adjudicado_sobre_presupuesto": brecha_med,
            "pct_adjudicadas_sobre_presupuesto": sobre_pres,
            "n_posible_mezcla_iva": n_sospecha_iva,
        },
        "comparables": comparables,
    }


# --- 4. Orquestador único de información de mercado -------------------------------------

def consultar_mercado(
    *,
    region: str | None = None,
    comprador: str | None = None,
    tipo: str | None = None,
    palabras: list[str] | None = None,
    refrescar_ine: bool = False,
    incluir_comparables: bool = True,
    max_comparables: int = 5,
    meses_atras: int = 12,
    obtener=get,
    obtener_post=post_buscador,
) -> dict:
    """Consulta en un solo paquete: macro (mindicador) + INE IPMIC + comparables adjudicados."""
    actualizacion_ine = None
    if refrescar_ine:
        actualizacion_ine = actualizar_ipmic_ine(obtener=obtener)

    macro = obtener_indicadores_macro(obtener=obtener)
    ipmic = resumen_ipmic_local()

    comparables = None
    if incluir_comparables:
        comparables = extraer_comparables_mercado(
            region=region,
            comprador=comprador,
            tipo=tipo,
            palabras=palabras,
            meses_atras=meses_atras,
            max_comparables=max_comparables,
            obtener=obtener,
            obtener_post=obtener_post,
        )

    return {
        "macro": macro,
        "ipmic_ine": ipmic,
        "actualizacion_ine": actualizacion_ine,
        "comparables_recientes": comparables,
    }
