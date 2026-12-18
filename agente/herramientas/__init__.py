"""Herramientas del agente. Solo leen datos locales o escriben en SQLite local."""
from agente.ciclo import ErrorHerramienta
from agente.herramientas.catalogo import CATALOGO

NOMBRES = [h["name"] for h in CATALOGO]


def ejecutar_pendiente(nombre: str, entrada: dict) -> str:
    """Ejecutor sin caso cargado: útil en tests del ciclo y del contexto."""
    if nombre not in NOMBRES:
        raise ErrorHerramienta(f"La herramienta {nombre} no existe. Usa una de: {', '.join(NOMBRES)}.")
    raise ErrorHerramienta(f"{nombre} aún no está implementada en esta versión del harness. "
                           "Continúa con otra herramienta o termina la fase.")
