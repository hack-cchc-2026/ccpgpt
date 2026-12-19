"""F2 del módulo C: cruza el itemizado con las EETT por código de partida (código, sin LLM).

Es una regla de alta cobertura: marca toda diferencia textual de cantidad o unidad y
toda partida que esté en un documento y no en el otro. El agente decide cuáles son
problemas reales y descarta el resto (por ejemplo, m2 contra m², o 85,5 contra 85.50).
"""
import re

UNIDADES = r"m3|m2|m²|m³|ml|kg|gl|un|ha|km|ton|m"
PAT_UNIDAD = re.compile(rf"(?<![\w-])(\d[\d.,]*)\s*({UNIDADES})(?!\w)", re.I)
PAT_ESPACIOS = re.compile(r"\s+")
CODIGO_LINEA = re.compile(r"^(\d+\.\d+(?:\.\d+)*)\s", re.M)


# Encabezado de partida: código al inicio de línea seguido de una palabra con mayúscula.
# "4.2.1 es de 150 m3" (una línea cortada) no es encabezado.
ENCABEZADO = re.compile(r"\n\d+(?:\.\d+)+\s+[A-ZÁÉÍÓÚÑ]")


def _segmentos_con_codigo(texto: str, pat: re.Pattern) -> list[str]:
    """Texto desde cada mención del código hasta el siguiente encabezado de partida."""
    segmentos = []
    for m in pat.finditer(texto):
        sig = ENCABEZADO.search(texto, m.end())
        segmentos.append(PAT_ESPACIOS.sub(" ", texto[m.end():sig.start() if sig else None]))
    return segmentos


def candidatos_itemizado_eett(indice, caso_id: str) -> list[dict]:
    docs = indice.documentos(caso_id)
    eett = [d["doc_id"] for d in docs if d["tipo"] == "eett"]
    if not eett:
        return []
    partidas = [p for p in indice.partidas(caso_id, None, None) if not p["es_titulo"]]
    paginas = [(doc, n, indice.pagina(caso_id, doc, n) or "")
               for doc in eett for n in range(1, (indice.n_paginas(caso_id, doc) or 0) + 1)]
    if not any(t.strip() for _, _, t in paginas):
        return []

    salida: list[dict] = []

    def agregar(**c):
        salida.append({"id": f"K{len(salida) + 1}", "modulo": "C", **c})

    codigos_itemizado = {p["codigo"] for p in partidas}
    for p in partidas:
        pat = re.compile(rf"(?<![\d.]){re.escape(p['codigo'])}(?![\d]|\.\d)")
        menciones = [(doc, n, o) for doc, n, t in paginas
                     for o in _segmentos_con_codigo(t, pat)]
        if not menciones:
            agregar(tipo="inconsistencia_itemizado_eett", regla="partida_sin_especificacion",
                    codigo=p["codigo"], itemizado={"doc_id": p["doc_id"], "unidad": p["unidad"],
                                                   "cantidad": p["cantidad"]}, eett=None)
            continue
        vistos = set()
        unidad_item = (p["unidad"] or "").strip().lower()
        for doc, n, segmento in menciones:
            for cant, unidad in PAT_UNIDAD.findall(segmento):
                unidad_norm = unidad.strip().lower()
                if (cant, unidad_norm) in vistos:
                    break
                vistos.add((cant, unidad_norm))
                if cant != p["cantidad"] or unidad_norm != unidad_item:
                    agregar(tipo="inconsistencia_itemizado_eett", regla="cantidad_o_unidad",
                            codigo=p["codigo"],
                            itemizado={"doc_id": p["doc_id"], "unidad": p["unidad"],
                                       "cantidad": p["cantidad"]},
                            eett={"doc_id": doc, "pagina": n, "unidad": unidad,
                                  "cantidad": cant})
                break                      # la primera cantidad del segmento es la de la partida

    for doc, n, t in paginas:
        for codigo in CODIGO_LINEA.findall(t):
            if codigo not in codigos_itemizado and not any(
                    c.startswith(codigo + ".") for c in codigos_itemizado):
                agregar(tipo="inconsistencia_itemizado_eett", regla="partida_sin_itemizado",
                        codigo=codigo, itemizado=None, eett={"doc_id": doc, "pagina": n})
    return salida
