"""Panel de control: la cartera de la empresa y lo que tiene que hacer hoy, en una sola respuesta.

Junta lo que ya existe repartido, sin red y sin modelo:
- las licitaciones descargadas (carpeta que eligió la persona y fotos/ del repo; los casos de ejemplo no entran),
- los hallazgos del conector (estado/conector.sqlite, solo lectura),
- la memoria del agente (revisiones, decisiones, riesgo, preguntas al foro, conversaciones, seguimiento),
- y el estado del sistema (carpeta, vigencia MOP consultada).

Lo llama puente_motor.py con {"accion": "panel"}.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import memoria

RAIZ = Path(__file__).resolve().parents[2]
ETAPAS = ("descargada", "bases", "revisada", "riesgo", "decidida", "postulada")


def _fecha(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        f = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    # el navegador guarda en UTC («…Z») y el servidor en hora local: todo se compara en hora local
    return f.astimezone().replace(tzinfo=None) if f.tzinfo else f


def _dias(s: str | None, hoy: date) -> int | None:
    """Días de calendario hasta la fecha (el mismo cálculo que el navegador); -1 si es hoy y la hora ya pasó."""
    f = _fecha(s)
    if not f:
        return None
    dias = (f.date() - hoy).days
    if dias == 0 and len(str(s)) > 10 and hoy == date.today() and f < datetime.now():
        return -1
    return dias


def _carpetas() -> list[Path]:
    """Donde hay licitaciones reales: CCPGPT_FOTOS, la carpeta elegida y fotos/ (sin los casos de evals/)."""
    from conector.sesion import _carpetas_fotos
    return [p for p in dict.fromkeys(_carpetas_fotos()) if p != RAIZ / "evals" / "casos"]


def _descargadas() -> dict[str, dict]:
    salida: dict[str, dict] = {}
    for base in _carpetas():
        if not base.is_dir():
            continue
        for lic in sorted(base.glob("*/licitacion.json")):
            codigo = lic.parent.name.upper()
            if codigo in salida:
                continue
            try:
                salida[codigo] = json.loads(lic.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
    return salida


def _hallazgos() -> dict[str, list[dict]]:
    ruta = Path(os.environ.get("CCPGPT_DB") or RAIZ / "estado" / "conector.sqlite")
    if not ruta.exists():
        return {}
    salida: dict[str, list[dict]] = {}
    with closing(sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=10)) as c:
        try:
            filas = c.execute("SELECT caso_id, hallazgo_id, severidad FROM hallazgos").fetchall()
        except sqlite3.Error:
            return {}
    for caso, hid, sev in filas:
        salida.setdefault(str(caso).upper(), []).append({"id": hid, "severidad": sev})
    return salida


def _mop() -> dict | None:
    """Última vigencia MOP consultada en Postulación (sin el RUT)."""
    ruta = Path(os.environ.get("CCPGPT_MOP_DB") or RAIZ / "estado" / "mop_vigencia.sqlite")
    if not ruta.exists():
        return None
    with closing(sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=10)) as c:
        try:
            fila = c.execute("SELECT fecha_consulta, perfil FROM perfiles_mop ORDER BY fecha_consulta DESC LIMIT 1").fetchone()
        except sqlite3.Error:
            return None
    if not fila:
        return None
    try:
        perfil = json.loads(fila[1])
    except ValueError:
        perfil = {}
    return {"consultada": fila[0], "estado": perfil.get("estado"), "inscripciones": len(perfil.get("inscripciones") or [])}


def _memoria_por_codigo() -> dict[str, dict]:
    m: dict[str, dict] = {}
    with closing(memoria.conectar()) as c:
        for r in c.execute("SELECT codigo_mp, estado, con_bases, iniciada_en FROM revision ORDER BY iniciada_en"):
            m.setdefault(r["codigo_mp"], {})["revision"] = {"estado": r["estado"], "con_bases": bool(r["con_bases"]),
                                                            "fecha": r["iniciada_en"]}
        for r in c.execute("SELECT codigo_mp, semaforo, precio_recomendado_clp, prob_desierta, creado_en"
                           " FROM analisis_riesgo ORDER BY creado_en"):
            m.setdefault(r["codigo_mp"], {})["riesgo"] = {"semaforo": r["semaforo"], "precio_recomendado_clp":
                                                          r["precio_recomendado_clp"], "prob_desierta": r["prob_desierta"],
                                                          "fecha": r["creado_en"]}
        for r in c.execute("SELECT codigo_mp, hallazgo_id, tipo, decidida_en FROM decision"):
            m.setdefault(r["codigo_mp"], {}).setdefault("decisiones", {})[r["hallazgo_id"]] = r["tipo"]
            m[r["codigo_mp"]]["ultima_decision"] = max(m[r["codigo_mp"]].get("ultima_decision") or "", r["decidida_en"])
        for r in c.execute("SELECT codigo_mp, COUNT(*) AS n FROM pregunta_foro GROUP BY codigo_mp"):
            m.setdefault(r["codigo_mp"], {})["preguntas_foro"] = r["n"]
        for r in c.execute("SELECT l.codigo_mp, MAX(s.actualizada_en) AS f FROM chat_licitacion l"
                           " JOIN chat_sesion s ON s.sesion_id = l.sesion_id GROUP BY l.codigo_mp"):
            m.setdefault(r["codigo_mp"], {})["ultima_charla"] = r["f"]
    return m


def _etapa(fila: dict) -> str:
    seg = (fila.get("seguimiento") or {}).get("decision")
    if seg == "postulada":
        return "postulada"
    if seg in ("postular", "no_postular"):
        return "decidida"
    if fila["riesgo"]:
        return "riesgo"
    if fila["hallazgos"]["total"] or (fila["revision"] or {}).get("estado") == "listo":
        return "revisada"
    if fila["documentos"]:
        return "bases"
    return "descargada"


def armar(hoy: date | None = None) -> dict:
    hoy = hoy or date.today()
    lics, halls, mem, segs = _descargadas(), _hallazgos(), _memoria_por_codigo(), memoria.seguimientos()
    cartera = []
    for codigo in sorted(set(lics) | set(segs)):
        lic, m, hs = lics.get(codigo) or {}, mem.get(codigo) or {}, halls.get(codigo) or []
        seg = segs.get(codigo)
        # un proyecto seguido que aún no se descarga trae sus datos de la ficha (vista Seguimiento)
        pro = (seg or {}).get("proyecto") or {}
        if not lic and pro:
            lic = {"nombre": pro.get("nombre"), "mandante": pro.get("organismo"), "region": pro.get("region"),
                   "monto_estimado_clp": pro.get("monto"),
                   "fechas": {"cierre_ofertas": (pro.get("fechas") or {}).get("cierre_ofertas"),
                              "cierre_foro": (pro.get("fechas") or {}).get("cierre_foro")}}
        decididos = m.get("decisiones") or {}
        fechas = lic.get("fechas") or {}
        docs = [d for d in lic.get("documentos") or [] if d.get("tipo") != "ficha"]
        fila = {
            "codigo": codigo,
            "nombre": lic.get("nombre"),
            "mandante": lic.get("mandante"),
            "region": lic.get("region"),
            "monto_clp": lic.get("monto_estimado_clp"),
            "estado_mp": lic.get("estado"),
            "cierre": fechas.get("cierre_ofertas"),
            "dias_cierre": _dias(fechas.get("cierre_ofertas"), hoy),
            "cierre_foro": fechas.get("cierre_foro"),
            "dias_foro": _dias(fechas.get("cierre_foro"), hoy),
            "descargada": codigo in lics,
            "documentos": len(docs),
            "hallazgos": {"total": len(hs), "alta": sum(h["severidad"] == "alta" for h in hs),
                          "sin_decidir": sum(h["id"] not in decididos for h in hs)},
            "preguntas_foro": m.get("preguntas_foro") or 0,
            "revision": m.get("revision"),
            "riesgo": m.get("riesgo"),
            "seguimiento": {k: v for k, v in seg.items() if k != "proyecto"} if seg else None,
        }
        fila["etapa"] = _etapa(fila)
        fechas_actividad = [lic.get("fecha_descarga"), (m.get("revision") or {}).get("fecha"),
                            (m.get("riesgo") or {}).get("fecha"), m.get("ultima_decision"), m.get("ultima_charla"),
                            (segs.get(codigo) or {}).get("fecha")]
        fila["ultima_actividad"] = max((f for f in fechas_actividad if f), default=None)
        cartera.append(fila)

    # Abiertas primero (por cierre más próximo), después las cerradas o descartadas por actividad reciente.
    def orden(f: dict):
        abierta = f["dias_cierre"] is not None and f["dias_cierre"] >= 0 and (f["seguimiento"] or {}).get("decision") != "no_postular"
        return (0, f["dias_cierre"]) if abierta else (1, -(_fecha(f["ultima_actividad"]) or datetime.min).timestamp())
    cartera.sort(key=orden)

    por_hacer = _por_hacer(cartera)
    carpeta = _estado_carpeta()
    mop = _mop()
    if not carpeta["elegida"]:
        por_hacer.append({"tipo": "carpeta", "prioridad": 3, "codigo": None,
                          "texto": "Elige la carpeta de tu computador donde se guardan las bases de cada licitación.",
                          "accion": {"etiqueta": "Elegir con el copiloto", "ruta": "/consulta",
                                     "prompt": "Quiero elegir la carpeta donde se guardan los archivos de las licitaciones."}})
    if not mop:
        por_hacer.append({"tipo": "mop", "prioridad": 3, "codigo": None,
                          "texto": "Revisa la vigencia de tu inscripción en el Registro de Contratistas MOP.",
                          "accion": {"etiqueta": "Ir a Postulación", "ruta": "/postulacion"}})
    por_hacer.sort(key=lambda t: (t["prioridad"], t.get("dias") if t.get("dias") is not None else 99))

    return {
        "generado": datetime.now().isoformat(timespec="seconds"),
        "resumen": {
            "en_cartera": len(cartera),
            "abiertas": sum(1 for f in cartera if f["dias_cierre"] is not None and f["dias_cierre"] >= 0),
            "cierran_7_dias": sum(1 for f in cartera if f["dias_cierre"] is not None and 0 <= f["dias_cierre"] <= 7),
            "hallazgos_sin_decidir": sum(f["hallazgos"]["sin_decidir"] for f in cartera),
            "por_postular": sum(1 for f in cartera if (f["seguimiento"] or {}).get("decision") == "postular"),
        },
        "por_hacer": por_hacer[:12],
        "cartera": cartera,
        "actividad": _actividad({f["codigo"] for f in cartera}),
        "sistema": {"carpeta": carpeta, "mop": mop},
    }


def _por_hacer(cartera: list[dict]) -> list[dict]:
    tareas = []
    for f in cartera:
        codigo, d, seg = f["codigo"], f["dias_cierre"], (f["seguimiento"] or {}).get("decision")
        if seg in ("no_postular", "postulada") or d is None or d < 0:
            continue  # descartada, ya enviada o cerrada: no pide nada
        cuando = "hoy" if d == 0 else f"en {d} día{'s' if d != 1 else ''}"
        urgente = d <= 7
        if f["hallazgos"]["sin_decidir"]:
            n = f["hallazgos"]["sin_decidir"]
            tareas.append({"tipo": "hallazgos", "prioridad": 1 if urgente else 2, "codigo": codigo, "dias": d,
                           "texto": f"{n} hallazgo{'s' if n != 1 else ''} de {codigo} esperan tu decisión (cierra {cuando}).",
                           "accion": {"etiqueta": "Decidir", "ruta": f"/caso/{codigo}"}})
        if not f["documentos"] and urgente:
            tareas.append({"tipo": "bases", "prioridad": 1, "codigo": codigo, "dias": d,
                           "texto": f"{codigo} cierra {cuando} y aún no tiene las bases.",
                           "accion": {"etiqueta": "Traer las bases", "ruta": "/consulta",
                                      "prompt": f"Quiero traer las bases de {codigo}."}})
        elif f["documentos"] and not f["hallazgos"]["total"] and (f["revision"] or {}).get("estado") != "listo" and urgente:
            tareas.append({"tipo": "revision", "prioridad": 1, "codigo": codigo, "dias": d,
                           "texto": f"{codigo} tiene las bases pero nadie las ha revisado (cierra {cuando}).",
                           "accion": {"etiqueta": "Revisar con el copiloto", "ruta": "/consulta",
                                      "prompt": f"Revisa las bases de {codigo} y registra los riesgos con su cita."}})
        df = f["dias_foro"]
        if df is not None and 0 <= df <= 3 and f["hallazgos"]["total"] and not f["preguntas_foro"]:
            tareas.append({"tipo": "foro", "prioridad": 1, "codigo": codigo, "dias": df,
                           "texto": f"El foro de {codigo} cierra {'hoy' if df == 0 else f'en {df} días'} y no hay preguntas redactadas.",
                           "accion": {"etiqueta": "Preparar preguntas", "ruta": f"/caso/{codigo}/oferta"}})
        if seg not in ("postular",) and urgente:
            tareas.append({"tipo": "decidir", "prioridad": 2, "codigo": codigo, "dias": d,
                           "texto": f"Decide si postulas a {codigo} (cierra {cuando}).",
                           "accion": {"etiqueta": "Ver la licitación", "ruta": f"/caso/{codigo}"}})
    return tareas


def _estado_carpeta() -> dict:
    from extractor import carpeta
    elegida = carpeta.elegida()
    return {"ruta": str(carpeta.principal()), "elegida": elegida is not None}


# los mismos nombres que la etapa en Seguimiento y en el expediente
TITULOS_ETAPA = {"radar": "En radar", "estudio": "En estudio", "foro": "Foro abierto", "oferta": "Preparando oferta"}


def _titulo_etapa(p: dict) -> str:
    if p.get("etapa") == "cerrada":
        return "Descartada" if p.get("resultado") == "descartada" else "Oferta presentada"
    return TITULOS_ETAPA.get(p.get("etapa"), "En estudio")


def _actividad(cartera: set[str], limite: int = 8) -> list[dict]:
    """Lo último que pasó en la cartera (las simulaciones sin licitación no entran) y las charlas."""
    eventos = []
    with closing(memoria.conectar()) as c:
        for r in c.execute("SELECT codigo_mp, estado, con_bases, iniciada_en, ia_cliente FROM revision"
                           " ORDER BY iniciada_en DESC LIMIT ?", (limite,)):
            eventos.append({"tipo": "revision", "fecha": r["iniciada_en"], "codigo": r["codigo_mp"],
                            "texto": f"Revisión {'con bases' if r['con_bases'] else 'de la ficha'} de {r['codigo_mp']}"
                                     f" ({ {'listo': 'terminada', 'error': 'con error', 'corriendo': 'en curso'}.get(r['estado'], r['estado'])})"})
        for r in c.execute("SELECT codigo_mp, semaforo, MAX(creado_en) AS creado_en FROM analisis_riesgo"
                           " GROUP BY codigo_mp ORDER BY creado_en DESC LIMIT ?", (limite,)):
            eventos.append({"tipo": "riesgo", "fecha": r["creado_en"], "codigo": r["codigo_mp"],
                            "texto": f"Riesgo calculado para {r['codigo_mp']}" + (f": {r['semaforo']}" if r["semaforo"] else "")})
        for r in c.execute("SELECT datos, actualizado_en FROM proyecto_seguido ORDER BY actualizado_en DESC LIMIT ?", (limite,)):
            p = json.loads(r["datos"])
            if p.get("ficticia"):
                continue
            eventos.append({"tipo": "seguimiento", "fecha": r["actualizado_en"], "codigo": p.get("codigo"),
                            "texto": f"{p.get('codigo')} pasó a «{_titulo_etapa(p)}»"})
    for ch in memoria.chat_listar(limite):
        eventos.append({"tipo": "charla", "fecha": ch["actualizada_en"], "codigo": (ch["codigos"] or [None])[0],
                        "sesion_id": ch["sesion_id"], "texto": f"Charla: {ch['titulo'] or 'sin título'}"})
    eventos = [e for e in eventos if e["tipo"] == "charla" or e["codigo"] in cartera]
    eventos.sort(key=lambda e: _fecha(e["fecha"]) or datetime.min, reverse=True)
    return eventos[:limite]
