"""Puente entre el panel web y el motor de riesgo (M7 + Monte Carlo).

Lee un JSON por stdin y escribe otro por stdout. No modifica el motor: solo lo llama.

    {"accion": "semaforo", "items": [{codigo, monto, moneda, organismo}, ...]}
    {"accion": "evaluar", codigo, monto, moneda, organismo, publicacion, nombre, ...supuestos}
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

from agente.reglas.presupuesto import actualizar_presupuesto_global
from agente.reglas.riesgo_hibrido import evaluar_desierta_m7, evaluar_riesgo_hibrido

EDIFICACION = re.compile(
    r"ESCUELA|LICEO|COLEGIO|JARD[IÍ]N|SALA CUNA|CESFAM|CECOSF|HOSPITAL|CONSULTORIO|EDIFICIO|"
    r"VIVIENDA|GIMNASIO|SEDE|CUARTEL|COMISAR[IÍ]A|BIBLIOTECA|CENTRO COMUNITARIO|MUSEO",
    re.I,
)


def _semaforo(items: list[dict]) -> list[dict]:
    salida = []
    for it in items:
        try:
            r = evaluar_desierta_m7(it["codigo"], it.get("monto"), it.get("moneda") or "CLP", None, it.get("organismo"))
            salida.append({"codigo": it["codigo"], "probabilidad": r["probabilidad"],
                           "veces": r["veces_tasa_base"], "nivel": r["nivel"]})
        except Exception as e:  # una ficha mala no tumba la lista
            salida.append({"codigo": it.get("codigo"), "error": str(e)})
    return salida


def _mes_menos(mes: str, n: int) -> str:
    a, m = int(mes[:4]), int(mes[5:7])
    total = a * 12 + (m - 1) - n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _evaluar(e: dict) -> dict:
    monto = e.get("monto")
    if not monto or monto <= 0:
        raise ValueError("El mandante no publicó el monto: sin presupuesto no se puede simular.")
    if (e.get("moneda") or "CLP").upper() != "CLP":
        raise ValueError("El monto no está en pesos; conviértelo antes de simular.")

    division = e.get("division") or ("41" if EDIFICACION.search(e.get("nombre") or "") else "42")
    rezago = int(e.get("rezago_meses") or 12)
    publicacion = (e.get("publicacion") or "")[:7] or date.today().strftime("%Y-%m")  # sin fecha: se publica hoy
    presente = None
    if re.fullmatch(r"\d{4}-\d{2}", publicacion):
        try:
            presente = actualizar_presupuesto_global(monto, _mes_menos(publicacion, rezago), None, division=division)
        except ValueError:
            presente = None
    base = presente["monto_actualizado_clp"] if presente else monto

    oferta_pct = e.get("oferta_pct")
    res = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=base,
        codigo=e["codigo"],
        division=division,
        oferta_clp=base * oferta_pct if oferta_pct else None,
        costo_sobre_presupuesto_ratio=float(e.get("costo_pct") or 0.88),
        plazo_meses=int(e.get("plazo_meses") or 12),
        tipo_contrato=e.get("tipo_contrato") or "suma_alzada",
        reajuste_polinomico=bool(e.get("reajuste")),
        n_competidores=int(e["competidores"]) if e.get("competidores") else None,
        margen_meta_pct=float(e.get("margen_meta") or 8.0),
        mandante=e.get("organismo"),
        n_iteraciones=2000,
    )
    res.pop("mercado_vivo", None)
    return {
        "monto_publicado_clp": monto,
        "division": division,
        "rezago_meses": rezago,
        "presupuesto_al_presente": presente,
        **res,
    }


def main() -> None:
    e = json.load(sys.stdin)
    try:
        if e.get("accion") == "semaforo":
            out = _semaforo(e.get("items") or [])
        else:
            out = _evaluar(e)
        print(json.dumps(out, ensure_ascii=False))
    except ValueError as err:
        print(json.dumps({"error": str(err)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
