"""Fábrica del cliente: vivo | grabar | repetir | falso (§11).

Todos exponen client.messages.create(**kwargs) y devuelven anthropic.types.Message,
así el ciclo no distingue el modo.
"""
import hashlib
import json
import os
from pathlib import Path

from anthropic.types import Message
from pydantic import BaseModel

from agente.config import DIR_GRABACIONES, REINTENTOS_API, TIMEOUT_API_S
from agente.ingesta.pii import ErrorPII, encontrar_pii_en


# --- Normalización y clave ------------------------------------------------------

def normalizar(obj):
    """Convierte objetos del SDK a dicts JSON estables. exclude_none para que un bloque
    vivo y uno rehidratado desde la grabación den el mismo resultado."""
    if isinstance(obj, BaseModel):
        return normalizar(obj.model_dump(mode="json", exclude_none=True))
    if isinstance(obj, dict):
        return {k: normalizar(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [normalizar(v) for v in obj]
    return obj


def clave_request(kwargs: dict) -> str:
    texto = json.dumps(normalizar(kwargs), sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"))
    return hashlib.sha256(texto.encode()).hexdigest()


# --- Cliente falso --------------------------------------------------------------

def bloque_herramienta(id: str, name: str, input: dict) -> dict:
    return {"type": "tool_use", "id": id, "name": name, "input": input}


def bloque_texto(texto: str) -> dict:
    return {"type": "text", "text": texto}


def paso(contenido: list[dict], stop_reason: str, *, usage: dict | None = None,
         stop_details: dict | None = None, model: str | None = None) -> dict:
    """Un paso del guion del cliente falso."""
    return {"content": contenido, "stop_reason": stop_reason, "usage": usage or {},
            "stop_details": stop_details, "model": model}


class GuionAgotado(Exception):
    pass


class _Messages:
    def __init__(self, crear):
        self.create = crear


class ClienteFalso:
    """Sigue un guion. Guarda cada request normalizado en self.pedidos."""

    def __init__(self, guion: list[dict]):
        self.guion = list(guion)
        self.pedidos: list[dict] = []
        self.messages = _Messages(self._crear)

    def _crear(self, **kwargs) -> Message:
        self.pedidos.append(normalizar(kwargs))
        if not self.guion:
            raise GuionAgotado(f"El guion se acabó en la llamada {len(self.pedidos)}")
        p = self.guion.pop(0)
        if isinstance(p, Exception):
            raise p
        usage = {"input_tokens": 0, "output_tokens": 0,
                 "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, **p["usage"]}
        return Message.model_validate({
            "id": f"msg_falso_{len(self.pedidos)}", "type": "message", "role": "assistant",
            "model": p["model"] or kwargs["model"], "content": p["content"],
            "stop_reason": p["stop_reason"], "stop_sequence": None,
            "stop_details": p["stop_details"], "usage": usage,
        })


# --- Grabar y repetir -----------------------------------------------------------

class GrabacionFaltante(Exception):
    """En modo repetir, el request no está grabado: el contexto cambió."""


class ClienteGrabador:
    """Envuelve otro cliente y guarda {request, response} por clave SHA-256."""

    def __init__(self, interno, directorio: Path = DIR_GRABACIONES):
        self.interno = interno
        self.directorio = Path(directorio)
        self.messages = _Messages(self._crear)

    def _crear(self, **kwargs) -> Message:
        resp = self.interno.messages.create(**kwargs)
        registro = {"request": normalizar(kwargs), "response": resp.model_dump(mode="json")}
        hallazgos = encontrar_pii_en(registro)
        if hallazgos:
            raise ErrorPII(hallazgos)          # no se guarda nada
        self.directorio.mkdir(parents=True, exist_ok=True)
        ruta = self.directorio / f"{clave_request(kwargs)}.json"
        ruta.write_text(json.dumps(registro, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        return resp


class ClienteRepetidor:
    def __init__(self, directorio: Path = DIR_GRABACIONES):
        self.directorio = Path(directorio)
        self.messages = _Messages(self._crear)

    def _crear(self, **kwargs) -> Message:
        clave = clave_request(kwargs)
        ruta = self.directorio / f"{clave}.json"
        if not ruta.exists():
            raise GrabacionFaltante(f"No hay grabación para {clave[:12]}: el contexto cambió")
        return Message.model_validate(json.loads(ruta.read_text(encoding="utf-8"))["response"])


# --- Fábrica --------------------------------------------------------------------

def _cliente_vivo():
    import anthropic
    from dotenv import load_dotenv

    # .env manda sobre una variable heredada del entorno; la clave nunca se imprime.
    load_dotenv(override=True)
    return anthropic.Anthropic(max_retries=REINTENTOS_API, timeout=TIMEOUT_API_S)


def es_error_api(exc: BaseException) -> bool:
    """Error de la API o de la red hacia ella, que sigue después de los reintentos del SDK."""
    import anthropic
    return isinstance(exc, anthropic.APIError)


def crear_cliente(modo: str | None = None, *, guion: list | None = None,
                  directorio: Path = DIR_GRABACIONES):
    modo = modo or os.environ.get("AGENTE_MODO_CLIENTE", "repetir")
    if modo == "vivo":
        return _cliente_vivo()
    if modo == "grabar":
        return ClienteGrabador(_cliente_vivo(), directorio)
    if modo == "repetir":
        return ClienteRepetidor(directorio)
    if modo == "falso":
        return ClienteFalso(guion or [])
    raise ValueError(f"Modo de cliente desconocido: {modo}")
