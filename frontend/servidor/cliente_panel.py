"""Análisis del cliente para el expediente (paso 4). Lee un JSON por stdin.

    {"accion": "panel" | "documento" | "planilla", "codigo": "...", "organismo": "..."}   → un JSON
    {"accion": "competidores", "codigo": "...", "organismo": "...", "region", "presupuesto", "rut"}          → un JSON
    {"accion": "analizar", "codigo": "...", "organismo": "...", "comprador_id": null}     → un JSON por línea

«analizar» corre el mismo cliente_analizar del conector, sin IA, hasta completarlo. Apenas hay métricas, baja
además el cronograma detallado de una muestra: los archivos masivos no traen las ampliaciones del cierre.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import memoria  # noqa: E402
from agente.reglas import panel_cliente  # noqa: E402

MUESTRA_DETALLE = 60       # licitaciones revisadas una por una (~4,6 s cada una)
LIMITE_S = 90 * 60


def leer(accion: str, codigo: str, organismo: str | None) -> dict:
    x = memoria.cliente_completo(codigo, organismo)
    if not x or not x["datos"].get("metricas"):
        return {"cliente": None}
    cab = {"cliente": x["resumen"]}
    if accion == "panel":
        return {**cab, "panel": panel_cliente.panel(x["datos"], x["licitaciones"], x["patrones"])}
    if accion == "planilla":
        return {**cab, "texto": panel_cliente.planilla(x["licitaciones"])}
    return {**cab, "texto": panel_cliente.documento(x["nombre"], x["resumen"]["fecha"], x["datos"], x["licitaciones"],
                                                    x["patrones"])}


def muestra_detalle(licitaciones: list[dict], n: int = MUESTRA_DETALLE) -> list[str]:
    """Terminadas sin cronograma detallado, repartidas entre los años, hasta juntar n con el dato."""
    from extractor.historial import orden_de_descarga
    con = sum(((x["historial"] or {}).get("dias") or {}).get("prorroga_cierre") is not None for x in licitaciones)
    faltan = [x["universo"] for x in licitaciones if (x["historial"] or {}).get("final")
              and x["historial"]["dias"].get("prorroga_cierre") is None
              and x["historial"].get("origen_foto") == "base_masiva"]
    return orden_de_descarga(faltan)[:max(0, n - con)]


def analizar(codigo: str, organismo: str | None, comprador_id: str | None, emitir, sesion=None, limite_s: float = LIMITE_S) -> None:
    from conector.sesion import ErrorConector, Sesion
    from extractor.historial import Descargador, leer_registro
    s = sesion or Sesion()
    fin = time.monotonic() + limite_s
    args = {"nombre": organismo} if organismo else {"codigo_mp": codigo}
    detalle, pendientes = None, []
    while True:
        try:
            r = s.cliente_analizar({**args, **({"comprador_id": comprador_id} if comprador_id else {})})
        except ErrorConector as e:
            return emitir({"estado": "error", "mensaje": str(e)})
        if r["estado"] == "ambiguo":
            return emitir({"estado": "ambiguo", "candidatos": [
                {"id": c["ids"][0], "nombre": c["nombre"], "region": c.get("region")} for c in r["candidatos"]]})
        if r["estado"] != "identificado":
            return emitir({"estado": "no_encontrado", "mensaje": "No encontramos ese organismo en Mercado Público."})
        ids, nombre = r["identidad"]["ids"], r["identidad"]["nombre"]
        u, h = r["universo"]["avance"], (r.get("historial") or {}).get("avance")
        con_metricas = bool(r.get("metricas"))
        if h:
            if (r.get("guardado") or {}).get("estado") != "ok":
                return emitir({"estado": "error", "mensaje": (r.get("guardado") or {}).get("aviso") or "No se pudo guardar el análisis."})
            # quien pidió el análisis desde este proyecto lo ve aquí, aunque el mandante esté escrito de otra forma
            memoria.cliente_vincular(codigo, ids)
        if con_metricas and detalle is None:
            x = memoria.cliente_completo(codigo, organismo)
            pendientes = muestra_detalle(x["licitaciones"])
            detalle = Descargador(s.dir_historial, obtener=s._get)
            if pendientes:
                detalle.pedir("detalle", pendientes)
        hechas = sum(leer_registro(s.dir_historial, c) is not None for c in pendientes)
        bajando = detalle is not None and detalle.activo("detalle")
        emitir({"estado": "corriendo", "nombre": nombre, "con_metricas": con_metricas,
                "universo": {"licitaciones": u["licitaciones"], "completo": u["completo"]},
                "historial": h and {"listas": h["listas"], "total": h["total"]},
                "detalle": {"listas": hechas, "total": len(pendientes)} if pendientes else None})
        error = (r.get("historial") or {}).get("error") or (detalle and detalle.error)
        if error and not bajando:
            return emitir({"estado": "error", "con_metricas": con_metricas, "mensaje": error})
        if h and h["completo"] and not bajando:
            if pendientes and hechas:              # la última pasada suma lo que trajo el detalle
                s.cliente_analizar({**args, "comprador_id": ids[0]})
            if not con_metricas:
                return emitir({"estado": "error", "mensaje": "Este organismo no tiene licitaciones de obras suficientes para analizar."})
            return emitir({"estado": "listo", "nombre": nombre, "con_metricas": True})
        if time.monotonic() > fin:
            return emitir({"estado": "error", "con_metricas": con_metricas,
                           "mensaje": "El análisis tardó demasiado y se detuvo. Lo avanzado quedó guardado: puedes continuarlo."})
        comprador_id = ids[0]
        if bajando:
            detalle.esperar(15)


def main() -> None:
    e = json.load(sys.stdin)
    codigo, organismo = str(e.get("codigo") or "").strip().upper(), (e.get("organismo") or "").strip()
    organismo = None if organismo in ("", "—") else organismo

    def emitir(x: dict) -> None:
        print(json.dumps(x, ensure_ascii=False, default=str), flush=True)
    try:
        if e.get("accion") == "analizar":
            analizar(codigo, organismo, e.get("comprador_id"), emitir)
        elif e.get("accion") == "competidores":
            from conector.candidatos import posibles
            from conector.sesion import Sesion
            monto = e.get("presupuesto")
            emitir(posibles(Sesion(":memory:"), codigo, organismo, e.get("region") or None,
                            monto if isinstance(monto, (int, float)) and monto > 0 else None, e.get("rut") or None))
        else:
            emitir(leer(str(e.get("accion")), codigo, organismo))
    except Exception as err:  # noqa: BLE001 — el panel muestra el motivo en vez de quedarse esperando
        print(f"{type(err).__name__}: {err}", file=sys.stderr)
        emitir({"estado": "error", "mensaje": "El análisis se detuvo por un error inesperado."})
        sys.exit(1 if e.get("accion") != "analizar" else 0)


if __name__ == "__main__":
    main()
