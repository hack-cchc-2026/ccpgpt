"""Reglas deterministas de calidad de datos de la licitación (motor de dato_validar).

Separa la lógica verificable del ejecutor para poder testearla y reutilizarla sin LLM.
Detecta:
- Monto estimado ausente o redondeado a 1–2 cifras significativas (30% en MOP).
- Posible mezcla de montos con y sin IVA (ofertas ~0,84 del presupuesto).
- Mandante o tipo de licitación fuera del rango de entrenamiento (MOP / O1).
- Fechas del cronograma fuera de orden y discrepancias ficha vs OCDS.
"""
import math
import re
from datetime import datetime, timezone

CAMPOS_VALIDOS = ("monto_estimado", "iva", "tipo_mandante", "fechas", "todo")


def _cifras_significativas(n: int) -> int:
    s = str(abs(int(n))).strip("0")
    return len(s)


def _hora_chile(dt: datetime) -> datetime:
    """Una fecha con zona se pasa a hora de Chile sin zona: así se compara con las de la ficha,
    que vienen sin zona en hora local. Sin esto, 23:00Z y 21:00-03:00 quedaban al revés."""
    if dt.tzinfo is None:
        return dt
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/Santiago")).replace(tzinfo=None)
    except Exception:                      # sin base de zonas: al menos todo en UTC
        return dt.astimezone(timezone.utc).replace(tzinfo=None)


_FORMATOS_CL = ("%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M",
                "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")


def _fecha_dt(valor: str | None) -> datetime | None:
    if not valor or not isinstance(valor, str):
        return None
    limpio = valor.replace("Z", "+00:00").strip()
    try:
        return _hora_chile(datetime.fromisoformat(limpio))
    except ValueError:
        for fmt in _FORMATOS_CL:
            try:
                return datetime.strptime(limpio, fmt)
            except ValueError:
                continue
    return None


def _razones_adjudicacion(licitacion: dict) -> list[float]:
    """Montos adjudicados en CLP divididos por el presupuesto publicado (para detectar IVA)."""
    presupuesto = licitacion.get("monto_estimado_clp")
    if not isinstance(presupuesto, (int, float)) or isinstance(presupuesto, bool) or presupuesto <= 0:
        return []
    adj = licitacion.get("adjudicacion") or {}
    montos = [adj.get("monto_adjudicado_clp")]
    montos += [a.get("monto_clp") for a in adj.get("adjudicaciones") or [] if isinstance(a, dict)]
    return [m / presupuesto for m in montos
            if isinstance(m, (int, float)) and not isinstance(m, bool) and m > 0]


ORDEN_CRONOGRAMA = ("publicacion", "inicio_preguntas", "cierre_foro", "respuestas", "cierre_ofertas",
                    "apertura_tecnica", "adjudicacion")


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
        else:
            if isinstance(monto, str):
                try:
                    monto = float(monto.replace("$", "").replace(".", "").replace(",", ".").strip())
                except ValueError:
                    monto = None
            if isinstance(monto, bool) or not isinstance(monto, (int, float)) \
                    or not math.isfinite(monto) or monto <= 0:
                banderas.append({
                    "codigo": "monto_invalido",
                    "campo": "monto_estimado",
                    "severidad": "alta",
                    "mensaje": (f"El monto estimado ({licitacion.get('monto_estimado_clp')!r}) no es un "
                                "número positivo; no usarlo como presupuesto oficial."),
                })
                monto = None
            elif licitacion.get("monto_publicado") is False:
                banderas.append({
                    "codigo": "monto_no_publicado",
                    "campo": "monto_estimado",
                    "severidad": "media",
                    "mensaje": ("La ficha marca el monto como no publicado: la cifra disponible es "
                                "referencial; no usar brecha hasta la apertura económica."),
                })
        if isinstance(monto, (int, float)) and not isinstance(monto, bool) and monto > 0:
            sig = _cifras_significativas(int(monto))
            if sig <= 2:
                banderas.append({
                    "codigo": "monto_redondeado",
                    "campo": "monto_estimado",
                    "severidad": "media",
                    "mensaje": f"El monto estimado ({int(monto)}) tiene solo {sig} cifra(s) significativa(s); puede ser una estimación aproximada.",
                })

    if revisar("iva"):
        razones = list(razones_oferta_presupuesto or []) + _razones_adjudicacion(licitacion)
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
        # Cadena completa: cada hito presente se compara con el último presente antes que él,
        # así un hito ausente (p. ej. cierre_foro) no rompe la transitividad (A05-10).
        previo: tuple[str, object] | None = None
        for nombre in ORDEN_CRONOGRAMA:
            d = _fecha_dt(fechas.get(nombre))
            if not d:
                continue
            if previo and previo[1] > d:
                banderas.append({
                    "codigo": "fechas_fuera_de_orden",
                    "campo": "fechas",
                    "severidad": "alta",
                    "mensaje": (f"La fecha '{previo[0]}' ({fechas.get(previo[0])}) es posterior a "
                                f"'{nombre}' ({fechas.get(nombre)})."),
                })
            if not previo or d >= previo[1]:
                previo = (nombre, d)
        d_pub, d_cierre = _fecha_dt(fechas.get("publicacion")), _fecha_dt(fechas.get("cierre_ofertas"))
        d_ape_eco = _fecha_dt(fechas.get("apertura_economica"))
        if d_ape_eco and d_cierre and d_ape_eco < d_cierre:
            banderas.append({
                "codigo": "fechas_fuera_de_orden", "campo": "fechas", "severidad": "alta",
                "mensaje": f"La apertura económica ({fechas.get('apertura_economica')}) es anterior al cierre de ofertas.",
            })
        for otra in licitacion.get("fechas_otras") or []:
            if not isinstance(otra, dict):
                continue
            d = _fecha_dt(otra.get("fecha"))
            nombre = str(otra.get("nombre") or "hito")
            antes_del_cierre = re.search(r"visita|terreno|garant|consulta|pregunta", nombre, re.I)
            if d and d_pub and d < d_pub:
                banderas.append({
                    "codigo": "fechas_fuera_de_orden", "campo": "fechas", "severidad": "alta",
                    "mensaje": f"'{nombre}' ({otra.get('fecha')}) es anterior a la publicación.",
                })
            elif d and d_cierre and antes_del_cierre and d > d_cierre:
                banderas.append({
                    "codigo": "fechas_fuera_de_orden", "campo": "fechas", "severidad": "alta",
                    "mensaje": f"'{nombre}' ({otra.get('fecha')}) es posterior al cierre de ofertas.",
                })

    # Discrepancias ficha vs OCDS: cada una en su campo (antes solo salían al pedir "fechas").
    for disc in licitacion.get("discrepancias") or []:
        nombre = str(disc.get("campo") or "").lower()
        campo_disc = ("fechas" if "fecha" in nombre or "adjudic" in nombre
                      else "monto_estimado" if "monto" in nombre or "moneda" in nombre
                      else "tipo_mandante" if "mandante" in nombre or "tipo" in nombre
                      else "general")
        if campo in ("todo", campo_disc):
            banderas.append({
                "codigo": "discrepancia_fuentes",
                "campo": campo_disc,
                "severidad": "media",
                "mensaje": f"Discrepancia en '{disc.get('campo')}': ficha={disc.get('ficha')} vs OCDS={disc.get('ocds')}.",
            })

    return {
        "campo": campo,
        "ok": not banderas,
        "banderas": banderas,
    }
