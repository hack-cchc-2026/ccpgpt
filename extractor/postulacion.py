"""Cruce del perfil MOP/MINVU de una empresa contra licitaciones activas de Mercado Público.

Descarga búsqueda y fichas públicas (sin ticket) por `extractor.red` y aplica las reglas DS 75 de
`agente.reglas.postulacion_mop` y DS 127 de `agente.reglas.postulacion_minvu`. Cada licitación se
etiqueta sin excluir ninguna (`elegible`, `brecha_*`, `revisar_bases`, `sin_inscripcion`).
Vive aquí y no en `agente/` porque el agente no dispara descargas.
"""
from __future__ import annotations

from typing import Any

from agente.reglas.postulacion_mop import (
    _ds75_cache_get,
    _ds75_cache_put,
    _texto_ficha_para_ds75,
    evaluar_ds75,
    parse_ds75_from_text,
    verificar_vigencia_mop,
)


def _ficha_publica(codigo: str, obtener_get: Any = None) -> dict | None:
    """Lee la ficha pública de Mercado Público sin ticket; None si no está disponible."""
    from extractor import ficha as ficha_mod
    from extractor.red import get as get_real

    try:
        return ficha_mod.leer((obtener_get or get_real)(ficha_mod.URL.format(codigo)), codigo)
    except Exception:
        return None


def _evaluar_ds127_licitacion(
    item: dict, minvu: Any, obtener_get: Any = None, obtener_uf: Any = None
) -> tuple[dict, str] | None:
    """Si la licitación es SERVIU/MINVU, la cruza contra el registro MINVU (DS 127); si no, None."""
    from agente.reglas.postulacion_minvu import aplica_ds127, evaluar_ds127, monto_en_uf, parse_ds127_from_text

    codigo = str(item.get("codigo") or "")
    nombre = str(item.get("nombre") or "")
    organismo = str(item.get("organismo") or item.get("comprador") or "")
    if not aplica_ds127(organismo, nombre):
        return None
    f = _ficha_publica(codigo, obtener_get)
    texto = _texto_ficha_para_ds75(f) if f else nombre
    if f and not aplica_ds127(organismo or f.get("mandante"), texto):
        return None
    if callable(minvu):  # declaración perezosa: se consulta el RENAC solo si hay obras MINVU
        minvu = minvu()
    monto_clp = item.get("monto_clp") if isinstance(item.get("monto_clp"), (int, float)) else (f or {}).get("monto_estimado_clp")
    monto_uf = monto_en_uf(
        monto_clp, (f or {}).get("moneda_codigo"), (f or {}).get("monto_estimado_original"), obtener_uf
    )
    origen = "ficha pública MP" if f else "nombre licitación (ficha no disponible)"
    return evaluar_ds127(minvu, parse_ds127_from_text(texto), monto_uf), origen


def _uf_del_dia(obtener_get: Any = None) -> Any:
    """Función perezosa que consulta la UF una sola vez (mindicador.cl)."""
    memo: dict[str, Any] = {}

    def _f() -> dict | None:
        if "uf" not in memo:
            from extractor.moneda import obtener_uf

            try:
                memo["uf"] = obtener_uf(obtener=obtener_get) if obtener_get else obtener_uf()
            except Exception:
                memo["uf"] = None
        return memo["uf"]

    return _f


def _obtener_requisitos_ds75_ficha(codigo: str, nombre: str, obtener_get: Any = None) -> tuple[dict, str]:
    """Obtiene requisitos DS 75 desde caché SQLite o leyendo la ficha pública sin ticket."""
    cacheado = _ds75_cache_get(codigo)
    if cacheado is not None:
        return cacheado, "caché"

    from extractor import ficha as ficha_mod
    from extractor.red import ErrorRed, get as get_real

    get_fn = obtener_get or get_real
    try:
        html = get_fn(ficha_mod.URL.format(codigo))
        f = ficha_mod.leer(html, codigo)
        texto = _texto_ficha_para_ds75(f) if f else nombre
        origen = "ficha pública MP" if f else "nombre licitación"
    except (ErrorRed, Exception):
        texto = nombre
        origen = "nombre licitación (ficha no disponible)"

    req = parse_ds75_from_text(texto)
    _ds75_cache_put(codigo, nombre, req)
    return req, origen


def evaluar_licitaciones_para_ofertante(
    rut: str,
    palabra_clave: str = "obra",
    region: str | None = None,
    limite: int = 8,
    forzar_recarga_mop: bool = False,
    obtener_post: Any = None,
    obtener_get: Any = None,
    minvu: Any = None,
    obtener_uf: Any = None,
) -> dict:
    """Cruza el perfil del RUT contra licitaciones activas en Mercado Público (sin ticket).

    Las obras SERVIU/MINVU se cruzan contra la inscripción MINVU declarada (`minvu`, DS 127);
    el resto, contra el certificado MOP (DS 75).
    """
    from extractor.busqueda import ErrorBusqueda, buscar
    from extractor.red import ErrorRed, get as get_real, post_buscador

    limite_seguro = max(1, min(int(limite or 8), 20))
    perfil = verificar_vigencia_mop(rut, forzar_recarga=forzar_recarga_mop)

    kw = (palabra_clave or "").strip()
    palabras = [kw] if kw and kw.lower() not in ("obra", "obras", "todas") else None
    kwargs: dict[str, Any] = {
        "estado": "publicada",
        "categoria": "obras",
        "max_resultados": limite_seguro,
    }
    if palabras:
        kwargs["palabras"] = palabras
    if region and region.strip():
        kwargs["region"] = region.strip()

    try:
        busq = buscar(**kwargs, obtener=obtener_post or post_buscador, obtener_get=obtener_get or get_real)
    except (ErrorRed, ErrorBusqueda) as exc:
        return {
            "perfil_mop": perfil,
            "filtros": {"palabra_clave": kw, "region": region, "limite": limite_seguro},
            "error_mercado_publico": str(exc),
            "resumen": {"total": 0, "elegibles": 0, "con_brecha": 0, "revisar_bases": 0},
            "licitaciones": [],
            "advertencia_ds75": "No se pudo consultar Mercado Público en este momento.",
        }

    resultados = (busq.get("resultados") or [])[:limite_seguro]
    uf_fn = obtener_uf or _uf_del_dia(obtener_get)
    renac: dict[str, Any] = {}
    if minvu is None:
        # Sin registro MINVU declarado: se consulta el RENAC por RUT la primera vez que aparece una obra SERVIU/MINVU.
        def minvu() -> dict | None:  # noqa: F811
            if "perfil" not in renac:
                from agente.reglas.renac_minvu import verificar_renac

                try:
                    renac["perfil"] = verificar_renac(rut)
                except ValueError:
                    renac["perfil"] = None
            return (renac["perfil"] or {}).get("declaracion")
    evaluadas: list[dict[str, Any]] = []
    elegibles = 0
    con_brecha = 0
    revisar_bases = 0

    for item in resultados:
        codigo = str(item.get("codigo") or "")
        nombre = str(item.get("nombre") or "")
        ds127 = _evaluar_ds127_licitacion(item, minvu, obtener_get=obtener_get, obtener_uf=uf_fn)
        if ds127 is not None:
            ev, origen = ds127
        else:
            req, origen = _obtener_requisitos_ds75_ficha(codigo, nombre, obtener_get=obtener_get)
            ev = {"regimen": "DS 75", **evaluar_ds75(perfil, req)}
        cl = ev["clasificacion"]
        if cl == "elegible":
            elegibles += 1
        elif cl == "revisar_bases":
            revisar_bases += 1
        else:
            con_brecha += 1

        fechas = item.get("fechas") if isinstance(item.get("fechas"), dict) else {}
        evaluadas.append(
            {
                "codigo": codigo,
                "nombre": nombre,
                "organismo": item.get("organismo") or item.get("comprador"),
                "region": item.get("region"),
                "estado": item.get("estado") or "Publicada",
                "monto_estimado_clp": (
                    item.get("monto_clp")
                    if isinstance(item.get("monto_clp"), (int, float))
                    else item.get("monto_estimado_clp")
                    if isinstance(item.get("monto_estimado_clp"), (int, float))
                    else item.get("monto")
                    if isinstance(item.get("monto"), (int, float))
                    else None
                ),
                "monto_texto": item.get("monto") if isinstance(item.get("monto"), str) else None,
                "moneda": item.get("moneda") or "CLP",
                "fecha_cierre": fechas.get("cierre") or item.get("fecha_cierre"),
                "reclamos_pago_12m": item.get("reclamos_pago_12m"),
                "origen_ds75": origen,
                **ev,
            }
        )

    return {
        "perfil_mop": perfil,
        "perfil_renac": renac.get("perfil"),
        "filtros": {"palabra_clave": kw or "obras", "region": region or None, "limite": limite_seguro},
        "resumen": {
            "total": len(evaluadas),
            "elegibles": elegibles,
            "con_brecha": con_brecha,
            "revisar_bases": revisar_bases,
        },
        "licitaciones": evaluadas,
        "advertencia_ds75": (
            "Requisitos DS 75 (MOP) y DS 127 (SERVIU/MINVU) detectados por regex sobre la ficha pública de "
            "Mercado Público; el registro MINVU es el que declaró la empresa. No se excluye ninguna licitación. "
            "Confirmar siempre en las bases administrativas."
        ),
    }
