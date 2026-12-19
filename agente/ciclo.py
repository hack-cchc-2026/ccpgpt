"""Ciclo manual de herramientas (§1 y §7).

Reglas que respeta:
- El contenido del asistente se agrega sin modificar (bloques de pensamiento incluidos).
  El historial solo crece: nunca se edita un turno ya enviado.
- Un tool_result por cada tool_use, en UN mensaje user, aunque la herramienta falle.
- tools, system y effort no cambian dentro del ciclo (no romper la caché).
- Antes de cada llamada se bloquea el request si lleva datos personales.
"""
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from agente import config
from agente.ingesta.pii import ErrorPII, encontrar_pii_en
from agente.trazas import Ctx, Trazas, hash_prefijo

EstadoCiclo = Literal["completa", "incompleta", "rechazada", "truncada"]


class ErrorHerramienta(Exception):
    """Error esperado de una herramienta. El mensaje dice qué falló y qué intentar."""


@dataclass
class ResultadoCiclo:
    estado: EstadoCiclo
    mensajes: list
    iteraciones: int
    stop_reason: str | None = None
    motivo: str | None = None
    respuesta: object = None
    anomalias: list[str] = field(default_factory=list)


def _verificar_sin_pii_obj(obj):
    from agente.cliente import normalizar
    hallazgos = encontrar_pii_en(normalizar(obj))
    if hallazgos:
        raise ErrorPII(hallazgos)


def _verificar_sin_pii(kwargs: dict):
    _verificar_sin_pii_obj(kwargs["messages"])
    _verificar_sin_pii_obj(kwargs["system"])


def _corta_tool_use(resp) -> bool:
    return bool(resp.content) and resp.content[-1].type == "tool_use"


def _ejecutar_herramientas(resp, ejecutar, errores: dict, trazas, ctx, i) -> list[dict]:
    resultados = []
    for b in resp.content:
        if b.type != "tool_use":
            continue
        t0 = time.perf_counter()
        if errores.get(b.name, 0) >= config.MAX_REINTENTOS_HERRAMIENTA:
            msg = (f"{b.name} falló {errores[b.name]} veces seguidas y quedó bloqueada en esta "
                   "fase. No la vuelvas a llamar: sigue con lo que tienes o usa otra herramienta.")
            resultados.append({"type": "tool_result", "tool_use_id": b.id,
                               "content": msg, "is_error": True})
            trazas.registrar_herramienta(ctx, i, b.name, b.input, is_error=True,
                                         error_msg="bloqueada", duracion_ms=0)
            continue
        try:
            salida = ejecutar(b.name, b.input)
            errores[b.name] = 0
            resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": salida})
            err = None
        except ErrorHerramienta as e:
            errores[b.name] = errores.get(b.name, 0) + 1
            err = str(e)
            resultados.append({"type": "tool_result", "tool_use_id": b.id,
                               "content": err, "is_error": True})
        except Exception as e:                 # bug de la herramienta: no tumba la revisión
            errores[b.name] = errores.get(b.name, 0) + 1
            err = f"interno: {type(e).__name__}: {e}"
            resultados.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                               "content": f"{b.name} tuvo un error interno y no respondió. No es "
                                          "un problema de tu llamada: no la repitas igual; sigue "
                                          "con otra herramienta o con lo que ya tienes."})
        trazas.registrar_herramienta(ctx, i, b.name, b.input, is_error=err is not None,
                                     error_msg=err,
                                     duracion_ms=(time.perf_counter() - t0) * 1000)
    return resultados


def ciclo(cliente, *, system: list, herramientas: list, mensajes: list,
          ejecutar: Callable[[str, dict], str], ctx: Ctx, trazas: Trazas,
          esfuerzo: str, max_iter: int, max_tokens: int,
          modelo: str = config.MODELO,
          max_tokens_reintento: int = config.MAX_TOKENS_REINTENTO,
          tope_costo_usd: float = config.TOPE_COSTO_CASO_USD) -> ResultadoCiclo:
    """Corre una fase. Si hay estado guardado para ctx, retoma desde ahí."""
    guardado = trazas.cargar_estado(ctx)
    estado_previo = trazas.estado_guardado(ctx)
    mensajes = list(guardado) if guardado is not None else list(mensajes)
    if estado_previo == "completa" or (estado_previo is None and mensajes and mensajes[-1]["role"] == "assistant"):
        return ResultadoCiclo("completa", mensajes, 0, motivo="ya terminada (estado guardado)")

    errores: dict[str, int] = {}
    anomalias: list[str] = []
    # system, tools y el prefijo no cambian dentro del ciclo: escanear y hashear 1 sola vez.
    _verificar_sin_pii_obj(system)
    hp = hash_prefijo({"tools": herramientas, "system": system})
    mensajes_revisados = 0
    resp = None
    for i in range(max_iter):
        if trazas.costo_caso(ctx.caso_id) > tope_costo_usd:
            return ResultadoCiclo("incompleta", mensajes, i, None,
                                  f"tope de costo del caso ({tope_costo_usd} USD)", resp, anomalias)
        if len(mensajes) > mensajes_revisados:
            _verificar_sin_pii_obj(mensajes[mensajes_revisados:])
            mensajes_revisados = len(mensajes)
        kwargs = dict(model=modelo, max_tokens=max_tokens, system=system, tools=herramientas,
                      messages=mensajes, output_config={"effort": esfuerzo},
                      cache_control={"type": "ephemeral"})

        resp = None
        for intento in range(2):
            ts, t0 = time.time(), time.perf_counter()
            try:
                resp = cliente.messages.create(**kwargs)
            except Exception as e:
                from agente.cliente import es_error_api
                if not es_error_api(e):
                    raise
                # Ya se agotaron los reintentos del SDK. El estado quedó guardado en la
                # vuelta anterior: correr de nuevo la fase retoma desde ahí.
                return ResultadoCiclo("incompleta", mensajes, i, None,
                                      f"API: {type(e).__name__}: {str(e)[:200]}. Se puede "
                                      "retomar: el estado quedó guardado.", None, anomalias)
            trazas.registrar_llamada(ctx, i, resp, ts_inicio=ts,
                                     latencia_ms=(time.perf_counter() - t0) * 1000,
                                     modelo_pedido=modelo, effort=esfuerzo, hash_prefijo=hp)
            # max_tokens cortó una llamada a herramienta: un reintento con más espacio.
            # La respuesta cortada no se agrega, así el historial sigue intacto.
            if resp.stop_reason == "max_tokens" and _corta_tool_use(resp) and intento == 0:
                kwargs = {**kwargs, "max_tokens": max_tokens_reintento}
                continue
            break

        if resp.model != modelo:
            anomalias.append(f"respondió {resp.model} en vez de {modelo}")

        if resp.stop_reason == "refusal":
            # Se descarta la salida parcial; la categoría queda en la traza.
            cat = getattr(resp.stop_details, "category", None)
            return ResultadoCiclo("rechazada", mensajes, i + 1, "refusal",
                                  motivo=f"refusal: {cat}", respuesta=resp, anomalias=anomalias)

        mensajes.append({"role": "assistant", "content": resp.content})

        if resp.stop_reason != "tool_use":
            estado, motivo = {
                "end_turn": ("completa", None),
                "stop_sequence": ("completa", None),
                "max_tokens": ("incompleta", "max_tokens"),
                "model_context_window_exceeded": ("truncada", "contexto lleno: revisar lecturas"),
                "pause_turn": ("incompleta", "pause_turn inesperado: no usamos herramientas del servidor"),
            }.get(resp.stop_reason, ("incompleta", f"stop_reason desconocido: {resp.stop_reason}"))
            if resp.stop_reason == "max_tokens" and _corta_tool_use(resp):
                motivo = "max_tokens cortó un tool_use también en el reintento"
            if estado == "completa":
                trazas.guardar_estado(ctx, i, mensajes, estado=estado)
            return ResultadoCiclo(estado, mensajes, i + 1, resp.stop_reason, motivo, resp, anomalias)

        resultados = _ejecutar_herramientas(resp, ejecutar, errores, trazas, ctx, i)
        if not resultados:
            return ResultadoCiclo("incompleta", mensajes, i + 1, "tool_use",
                                  "stop_reason=tool_use sin bloques tool_use", resp, anomalias)
        _verificar_sin_pii_obj(resultados)
        mensajes.append({"role": "user", "content": resultados})
        mensajes_revisados = len(mensajes)
        trazas.guardar_estado(ctx, i, mensajes, estado="en_curso")

        if trazas.costo_caso(ctx.caso_id) > tope_costo_usd:
            return ResultadoCiclo("incompleta", mensajes, i + 1, "tool_use",
                                  f"tope de costo del caso ({tope_costo_usd} USD)", resp, anomalias)

    return ResultadoCiclo("incompleta", mensajes, max_iter, "tool_use",
                          f"max_iter ({max_iter})", resp, anomalias)
