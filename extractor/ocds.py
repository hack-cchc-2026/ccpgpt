"""API OCDS de ChileCompra: no pide ticket. Llamado (tender) y adjudicación (award).

Solo se guardan datos del proceso. No se guardan nombres de contactos, nombres de
proveedores ni RUT: las personas naturales también ofertan.
"""
import json

from extractor.normalizar import fecha_iso, nombre_organismo

BASE = "https://api.mercadopublico.cl/APISOCDS/OCDS"


def url_tender(codigo: str) -> str:
    return f"{BASE}/tender/{codigo}"


def url_award(codigo: str) -> str:
    return f"{BASE}/award/{codigo}"


def _release(cuerpo: bytes) -> dict | None:
    """Devuelve el primer release, o None si la API dice que no existe."""
    try:
        datos = json.loads(cuerpo)
    except ValueError:
        return None
    if not isinstance(datos, dict) or datos.get("status") == 404:
        return None
    releases = datos.get("releases") or []
    return releases[0] if releases else None


def leer_tender(cuerpo: bytes) -> dict | None:
    rel = _release(cuerpo)
    if not rel or "tender" not in rel:
        return None
    t = rel["tender"]
    valor = t.get("value") or {}
    entidad = t.get("procuringEntity") or {}
    periodo = lambda k: t.get(k) or {}                                   # noqa: E731
    return {
        "codigo": t.get("id"),
        "nombre": t.get("title"),
        "descripcion": t.get("description"),
        # «active» de OCDS es genérico (abarca publicada y adjudicada): solo vale el detalle.
        "estado": t.get("statusDetails"),
        "metodo": t.get("procurementMethodDetails"),
        "monto_estimado_clp": (round(valor["amount"]) if valor.get("amount") is not None
                               and valor.get("currency", "CLP") == "CLP" else None),
        "moneda": valor.get("currency"),
        "mandante": nombre_organismo(entidad.get("name")),
        "mandante_id": entidad.get("id"),
        "items": [{"descripcion": i.get("description"), "cantidad": i.get("quantity"),
                   "unidad": (i.get("unit") or {}).get("name"),
                   "codigo_onu": (i.get("classification") or {}).get("id")}
                  for i in t.get("items") or []],
        "fechas": {
            "publicacion": fecha_iso(periodo("tenderPeriod").get("startDate")),
            "cierre_ofertas": fecha_iso(periodo("tenderPeriod").get("endDate")),
            "inicio_preguntas": fecha_iso(periodo("enquiryPeriod").get("startDate")),
            "cierre_foro": fecha_iso(periodo("enquiryPeriod").get("endDate")),
            "adjudicacion": fecha_iso(periodo("awardPeriod").get("endDate")),
        },
    }


def leer_award(cuerpo: bytes) -> dict | None:
    rel = _release(cuerpo)
    if not rel or not rel.get("awards"):
        return None
    adjudicaciones = []
    for a in rel["awards"]:
        valor = a.get("value") or {}
        adjudicaciones.append({"estado": a.get("statusDetails") or a.get("status"),
                               "fecha": fecha_iso(a.get("date")),
                               "monto_clp": (round(valor["amount"])
                                             if valor.get("amount") is not None else None),
                               "n_proveedores": len(a.get("suppliers") or [])})
    oferentes = sum("tenderer" in (p.get("roles") or []) for p in rel.get("parties") or [])
    return {"adjudicaciones": adjudicaciones, "n_oferentes": oferentes}
