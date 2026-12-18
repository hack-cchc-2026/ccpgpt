"""Arma tools → system común → system del modo (punto de caché) → messages (§4).

El prefijo (tools + system) depende solo del modo. Todo lo que cambia por caso
(tarea, ficha, perfil, candidatos) va en el primer mensaje user, después del punto
de caché. Nada de fechas, ids ni conjuntos sin orden en el prefijo.
"""
import json
from pathlib import Path

from agente.herramientas.catalogo import CATALOGO
from agente.tipos import Modo, Perfil, Tarea

_DIR = Path(__file__).parent


def _leer(nombre: str) -> str:
    return (_DIR / nombre).read_text(encoding="utf-8")


SYSTEM_COMUN = _leer("system_comun.md")
SYSTEM_MODO = {"mandante": _leer("system_mandante.md"),
               "ofertante": _leer("system_ofertante.md")}


def armar_system(modo: Modo) -> list[dict]:
    return [
        {"type": "text", "text": SYSTEM_COMUN},
        {"type": "text", "text": SYSTEM_MODO[modo], "cache_control": {"type": "ephemeral"}},
    ]


def primer_mensaje(tarea: Tarea, perfil: Perfil | None, ficha: dict | None,
                   candidatos: list[dict]) -> dict:
    datos = {
        "tarea": tarea.model_dump(mode="json"),
        "perfil_empresa": perfil.model_dump(mode="json") if perfil else None,
        "ficha": ficha,
        "candidatos": candidatos,
    }
    texto = ("Datos del caso (JSON):\n" + json.dumps(datos, ensure_ascii=False, sort_keys=True)
             + "\n\nRevisa los candidatos y busca otros problemas del módulo indicado. "
               "Registra cada hallazgo con hallazgo_registrar o descarta cada candidato con "
               "candidato_descartar. Cuando termines, responde con un resumen de una línea.")
    return {"role": "user", "content": [{"type": "text", "text": texto}]}


def armar_request(tarea: Tarea, perfil: Perfil | None, ficha: dict | None = None,
                  candidatos: list[dict] | None = None) -> dict:
    return {
        "tools": CATALOGO,
        "system": armar_system(tarea.modo),
        "messages": [primer_mensaje(tarea, perfil, ficha, candidatos or [])],
    }
