"""Métricas de §12 para un caso: precisión, cobertura, citas válidas, números huérfanos,
casi defectos marcados, costo y caché."""


def _citas(h: dict) -> list[dict]:
    """Cita principal más las adicionales (hallazgos con conflicto entre documentos)."""
    return [{"doc_id": h["doc_id"], "pagina": h["pagina"], "cita_textual": h["cita_textual"]},
            *(h.get("citas_adicionales") or [])]


def _calza(h: dict, d: dict) -> bool:
    """Alguna cita del hallazgo trae la clave del defecto y cae en una de sus ubicaciones."""
    return any(d["clave"].lower() in c["cita_textual"].lower() and
               any(u["doc_id"] == c["doc_id"] and abs(u["pagina"] - c["pagina"]) <= 1
                   for u in d["ubicaciones"])
               for c in _citas(h))


def _empareja(h: dict, d: dict) -> bool:
    if h["modulo"].upper() != d["modulo"].upper() or h["tipo"].lower() != d["tipo"].lower():
        return False
    return _calza(h, d)


def evaluar(verdad: dict, hallazgos: list[dict], intentos: list[dict],
            candidatos: list[dict], trazas: dict, modulo: str | None = None) -> dict:
    defectos = [d for d in verdad["defectos"] if modulo is None or d["modulo"] == modulo]
    libres = list(defectos)
    emparejados, sobrantes = [], []
    for h in hallazgos:
        d = next((d for d in libres if _empareja(h, d)), None)
        if d:
            libres.remove(d)
            emparejados.append({"hallazgo": h["hallazgo_id"], "defecto": d["id"]})
        else:
            sobrantes.append(h)

    por_dificultad: dict[str, list[int]] = {}
    for d in defectos:
        enc = d not in libres
        por_dificultad.setdefault(d["dificultad"], [0, 0])
        por_dificultad[d["dificultad"]][0] += enc
        por_dificultad[d["dificultad"]][1] += 1

    casi = verdad.get("casi_defectos", [])
    casi_marcados = [h["hallazgo_id"] for h in sobrantes if any(_calza(h, c) for c in casi)]

    revisados = [i for i in intentos if i["herramienta"] == "hallazgo_registrar"
                 and not (i["motivo"] or "").startswith("previo:")]
    citas_ok = [i for i in revisados if i["motivo"] != "cita"]

    return {
        "hallazgos": len(hallazgos),
        "defectos": len(defectos),
        "emparejados": emparejados,
        "precision": len(emparejados) / len(hallazgos) if hallazgos else None,
        "cobertura": len(emparejados) / len(defectos) if defectos else None,
        "cobertura_por_dificultad": {k: f"{v[0]}/{v[1]}" for k, v in por_dificultad.items()},
        "defectos_no_encontrados": [d["id"] for d in libres],
        "falsos_positivos": [h["hallazgo_id"] for h in sobrantes],
        "casi_defectos_marcados": casi_marcados,
        "citas_validas": len(citas_ok) / len(revisados) if revisados else None,
        "citas_propuestas": len(revisados),
        "numeros_huerfanos_detectados": sum(i["motivo"] == "numeros" for i in intentos),
        "candidatos": {e: sum(c["estado"] == e for c in candidatos)
                       for e in ("abierto", "hallazgo", "descartado")},
        "costo_usd": round(trazas["costo_usd"], 4),
        "tasa_acierto_cache": round(trazas["tasa_acierto_cache"], 3),
        "llamadas_api": trazas["llamadas"],
        "prefijos_distintos": trazas["prefijos_distintos"],
        "latencia_s": round(trazas["latencia_ms"] / 1000, 1),
        "tokens": {k: trazas[k] for k in ("input_tokens", "output_tokens",
                                          "cache_creation_input_tokens",
                                          "cache_read_input_tokens")},
    }
