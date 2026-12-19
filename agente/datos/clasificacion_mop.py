"""Clasificación de licitaciones MOP por dirección y tipo de obra.

Una sola definición para construir_bases.py (que arma las estadísticas de referencia) y para
presupuesto.py (que las consulta): si difieren, se consulta un grupo distinto del que se midió.
"""
import re


def clasificar_tipo_obra(nombre: str) -> str:
    n = (nombre or "").upper()
    if any(k in n for k in ("PUENTE", "VIADUCTO", "PASARELA")):
        return "puente"
    if any(k in n for k in ("CAMINO", "RUTA", "PAVIMENT", "CONSERVACION GLOBAL", "CONSERVACIÓN GLOBAL",
                            "CALZADA", "VIAL", "ASFALT", "CARRETERA", "BY PASS", "BYPASS")):
        return "vialidad"
    if any(k in n for k in ("APR", "AGUA POTABLE", "ALCANTARILL", "EMBALSE", "CANAL", "RIEGO",
                            "DEFENSA FLUVIAL", "CAUCE", "ESTERO", "HIDRAUL", "HIDRÁUL", "SSR")):
        return "hidraulica"
    if any(k in n for k in ("MUELLE", "CALETA", "BORDE COSTERO", "RAMPA", "PORTUARI", "DRAGADO")):
        return "portuaria"
    if any(k in n for k in ("AEROPUERTO", "AERODROMO", "AERÓDROMO", "PISTA DE ATERRIZAJE")):
        return "aeroportuaria"
    if any(k in n for k in ("ESCUELA", "LICEO", "HOSPITAL", "CESFAM", "EDIFICIO", "COMISARIA",
                            "COMISARÍA", "CUARTEL", "GIMNASIO", "ESTADIO", "MUSEO", "TEATRO",
                            "ARQUITECTURA", "JARDIN INFANTIL", "JARDÍN INFANTIL")):
        return "edificacion"
    return "otra"


def _sigla(texto: str, sigla: str) -> bool:
    """Sigla como palabra («DOH Biobío»), no dentro de otra («ADAPTACIÓN» no es DAP)."""
    return re.search(rf"\b{sigla}\b", texto) is not None


def clasificar_direccion(organismo: str, unidad: str) -> str:
    texto = f"{organismo or ''} {unidad or ''}".upper()
    if "VIALIDAD" in texto:
        return "Vialidad"
    if "HIDRAULIC" in texto or "HIDRÁULIC" in texto or _sigla(texto, "DOH"):
        return "Obras Hidráulicas"
    if "ARQUITECTURA" in texto:
        return "Arquitectura"
    if "PORTUARI" in texto or _sigla(texto, "DOP"):
        return "Obras Portuarias"
    if "AEROPUERTO" in texto or _sigla(texto, "DAP"):
        return "Aeropuertos"
    return "Otra MOP"
