"""Reglas deterministas de calidad de datos de la licitación (motor de dato_validar).

Separa la lógica verificable del ejecutor para poder testearla y reutilizarla sin LLM.
Detecta:
- Monto estimado ausente o redondeado a 1–2 cifras significativas (30% en MOP).
- Posible mezcla de montos con y sin IVA (ofertas ~0,84 del presupuesto).
- Mandante o tipo de licitación fuera del rango de entrenamiento (MOP / O1).
- Fechas del cronograma fuera de orden y discrepancias ficha vs OCDS.
"""
from datetime import datetime

CAMPOS_VALIDOS = ("monto_estimado", "iva", "tipo_mandante", "fechas", "todo")


def _cifras_significativas(n: int) -> int:
    s = str(abs(int(n))).strip("0")
    return len(s)


def _fecha_dt(valor: str | None) -> datetime | None:
    if not valor or not isinstance(valor, str):
        return None
    limpio = valor.replace("Z", "+00:00").strip()
    try:
        return datetime.fromisoformat(limpio).replace(tzinfo=None)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(limpio[:10], fmt)
            except ValueError:
                continue
    return None


def validar_datos(licitacion: dict, campo: str = "todo",
                  razones_oferta_presupuesto: list[float] | None = None) -> dict:
    """Devuelve {campo, ok, banderas: [{codigo, campo, severidad, mensaje}]}."""
    if campo not in CAMPOS_VALIDOS:
        raise ValueError(f"Campo inválido: {campo}. Usa uno de: {', '.join(CAMPOS_VALIDOS)}.")

    banderas: list[dict] = []

    def revisar(nombre: str) -> bool:
        return campo in ("todo", nombre)

    if revisar("monto_estimado"):
        monto = licitacion.get("monto_estimado_clp")
        monto_orig = licitacion.get("monto_estimado_original")
        moneda_cod = licitacion.get("moneda_codigo") or licitacion.get("moneda")
        if monto is None and monto_orig is not None:
            banderas.append({
                "codigo": "moneda_no_convertida",
                "campo": "monto_estimado",
                "severidad": "media",
                "mensaje": (f"El monto estimado está publicado en {moneda_cod} ({monto_orig}) "
                            "y no se pudo convertir a CLP; no mezclar con montos en pesos."),
            })
        elif monto is None:
            banderas.append({
                "codigo": "monto_no_publicado",
                "campo": "monto_estimado",
                "severidad": "media",
                "mensaje": "No hay monto estimado publicado en la foto; no usar brecha hasta apertura económica.",
            })
        elif isinstance(monto, (int, float)) and monto > 0:
            sig = _cifras_significativas(int(monto))
            if sig <= 2:
                banderas.append({
                    "codigo": "monto_redondeado",
                    "campo": "monto_estimado",
                    "severidad": "media",
                    "mensaje": f"El monto estimado ({int(monto)}) tiene solo {sig} cifra(s) significativa(s); puede ser una estimación aproximada.",
                })

    if revisar("iva"):
        razones = razones_oferta_presupuesto or []
        cerca_neto = [r for r in razones if 0.82 <= r <= 0.86]
        if cerca_neto:
            banderas.append({
                "codigo": "posible_mezcla_iva",
                "campo": "iva",
                "severidad": "alta",
                "mensaje": f"Hay {len(cerca_neto)} oferta(s) cerca de 0,84 del presupuesto (compatible con 1/1,19: posible mezcla neto vs IVA incluido).",
            })

    if revisar("tipo_mandante"):
        tipo_m = (licitacion.get("tipo_mandante") or "").upper()
        tipo_l = (licitacion.get("tipo_licitacion") or "").upper()
        if tipo_m != "MOP":
            banderas.append({
                "codigo": "mandante_fuera_entrenamiento",
                "campo": "tipo_mandante",
                "severidad": "media",
                "mensaje": f"Mandante '{tipo_m or 'desconocido'}' está fuera del entrenamiento principal (MOP); bajar confianza de predicciones de riesgo.",
            })
        if tipo_l and tipo_l != "O1":
            banderas.append({
                "codigo": "tipo_licitacion_fuera_entrenamiento",
                "campo": "tipo_mandante",
                "severidad": "media",
                "mensaje": f"Tipo de licitación '{tipo_l}' no es O1; las tablas históricas de brecha son válidas solo para O1.",
            })

    if revisar("fechas"):
        fechas = licitacion.get("fechas") or {}
        orden = [
            ("publicacion", "cierre_foro"),
            ("cierre_foro", "cierre_ofertas"),
            ("cierre_ofertas", "adjudicacion"),
        ]
        for a, b in orden:
            da, db = _fecha_dt(fechas.get(a)), _fecha_dt(fechas.get(b))
            if da and db and da > db:
                banderas.append({
                    "codigo": "fechas_fuera_de_orden",
                    "campo": "fechas",
                    "severidad": "alta",
                    "mensaje": f"La fecha '{a}' ({fechas.get(a)}) es posterior a '{b}' ({fechas.get(b)}).",
                })
        for disc in licitacion.get("discrepancias") or []:
            banderas.append({
                "codigo": "discrepancia_fuentes",
                "campo": "fechas" if "fecha" in disc.get("campo", "").lower() or "adjudic" in disc.get("campo", "").lower() else disc.get("campo", "general"),
                "severidad": "media",
                "mensaje": f"Discrepancia en '{disc.get('campo')}': ficha={disc.get('ficha')} vs OCDS={disc.get('ocds')}.",
            })

    return {
        "campo": campo,
        "ok": not banderas,
        "banderas": banderas,
    }
