import pytest

from agente.ciclo import ErrorHerramienta, ciclo
from agente.cliente import (ClienteFalso, ClienteGrabador, ClienteRepetidor,
                            bloque_herramienta as h, bloque_texto as tx, paso)
from agente.ingesta.pii import ErrorPII
from agente.trazas import Ctx, Trazas

SYSTEM = [{"type": "text", "text": "system común"},
          {"type": "text", "text": "modo mandante", "cache_control": {"type": "ephemeral"}}]
TOOLS = [{"name": "docs_leer_pagina", "description": "d", "strict": True,
          "input_schema": {"type": "object", "properties": {}, "required": [],
                           "additionalProperties": False}}]
INICIO = [{"role": "user", "content": [{"type": "text", "text": "Revisa el caso C01"}]}]
CTX = Ctx("C01", "F3", "C")


def ok(nombre, entrada):
    return f'{{"origen": "{nombre}", "texto": "página"}}'


def correr(guion, ejecutar=ok, trazas=None, mensajes=INICIO, **kw):
    cliente = guion if not isinstance(guion, list) else ClienteFalso(guion)
    trazas = trazas or Trazas()
    params = dict(system=SYSTEM, herramientas=TOOLS, mensajes=mensajes, ejecutar=ejecutar,
                  ctx=CTX, trazas=trazas, esfuerzo="medium", max_iter=5, max_tokens=1000)
    params.update(kw)
    return ciclo(cliente, **params), cliente, trazas


def test_flujo_normal():
    r, c, t = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Listo.")], "end_turn")])
    assert r.estado == "completa" and r.iteraciones == 2
    assert [m["role"] for m in r.mensajes] == ["user", "assistant", "user", "assistant"]
    res = r.mensajes[2]["content"]
    assert res[0]["tool_use_id"] == "t1" and "is_error" not in res[0]
    # Cada request lleva el mismo prefijo, effort y caché automática.
    assert len({str((p["tools"], p["system"])) for p in c.pedidos}) == 1
    assert all(p["output_config"] == {"effort": "medium"} for p in c.pedidos)
    assert all(p["cache_control"] == {"type": "ephemeral"} for p in c.pedidos)
    assert t.resumen("C01")["prefijos_distintos"] == 1


def test_historial_solo_crece():
    r, c, _ = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                      paso([h("t2", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Listo.")], "end_turn")])
    for anterior, siguiente in zip(c.pedidos, c.pedidos[1:]):
        n = len(anterior["messages"])
        assert siguiente["messages"][:n] == anterior["messages"]


def test_paralelo_un_solo_mensaje_user():
    r, _, _ = correr([paso([tx("Leo dos páginas."), h("a", "docs_leer_pagina", {}),
                            h("b", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Listo.")], "end_turn")])
    res = r.mensajes[2]["content"]
    assert [x["tool_use_id"] for x in res] == ["a", "b"]
    assert all(x["type"] == "tool_result" for x in res)


def test_error_de_herramienta_vuelve_con_is_error():
    def falla(nombre, entrada):
        raise ErrorHerramienta("Página 48 no existe en BA-01 (tiene 42). Usa docs_buscar.")
    r, _, t = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Listo.")], "end_turn")], ejecutar=falla)
    res = r.mensajes[2]["content"][0]
    assert res["is_error"] is True and "docs_buscar" in res["content"]
    fila = t.db.execute("SELECT is_error FROM pasos WHERE tipo='herramienta'").fetchone()
    assert fila == (1,)


def test_herramienta_se_bloquea_tras_reintentos():
    llamadas = []
    def falla(nombre, entrada):
        llamadas.append(nombre)
        raise ErrorHerramienta("no")
    guion = [paso([h(f"t{i}", "docs_leer_pagina", {})], "tool_use") for i in range(4)]
    r, _, _ = correr(guion + [paso([tx("Listo.")], "end_turn")], ejecutar=falla, max_iter=6)
    assert len(llamadas) == 3                          # la cuarta no se ejecuta
    assert "bloqueada" in r.mensajes[-2]["content"][0]["content"]


def test_max_iter_termina_incompleta():
    guion = [paso([h(f"t{i}", "docs_leer_pagina", {})], "tool_use") for i in range(10)]
    r, c, _ = correr(guion, max_iter=3)
    assert r.estado == "incompleta" and "max_iter" in r.motivo and len(c.pedidos) == 3


def test_refusal_descarta_salida_y_registra_categoria():
    r, _, t = correr([paso([tx("parcial")], "refusal",
                           stop_details={"type": "refusal", "category": "reasoning_extraction",
                                         "explanation": "x"})])
    assert r.estado == "rechazada" and "reasoning_extraction" in r.motivo
    assert r.mensajes == INICIO                         # sin la salida parcial
    cat = t.db.execute("SELECT stop_details_category FROM pasos").fetchone()[0]
    assert cat == "reasoning_extraction"


def test_max_tokens_con_tool_use_cortado_reintenta_con_mas_tokens():
    r, c, _ = correr([paso([tx("pienso"), h("t1", "docs_leer_pagina", {})], "max_tokens"),
                      paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Listo.")], "end_turn")], max_tokens_reintento=4000)
    assert r.estado == "completa"
    assert [p["max_tokens"] for p in c.pedidos] == [1000, 4000, 1000]
    # La respuesta cortada no entró al historial.
    assert c.pedidos[1]["messages"] == c.pedidos[0]["messages"]


def test_max_tokens_sin_tool_use_queda_incompleta():
    r, c, _ = correr([paso([tx("texto largo")], "max_tokens")])
    assert r.estado == "incompleta" and len(c.pedidos) == 1


@pytest.mark.parametrize("stop,estado", [("model_context_window_exceeded", "truncada"),
                                         ("pause_turn", "incompleta")])
def test_stop_reasons_anomalos(stop, estado):
    r, _, _ = correr([paso([tx("x")], stop)])
    assert r.estado == estado and r.motivo


def test_tope_de_costo():
    caro = {"input_tokens": 1_000_000}                  # 4 USD > tope de 3
    r, _, _ = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use", usage=caro),
                      paso([tx("Listo.")], "end_turn")])
    assert r.estado == "incompleta" and "tope de costo" in r.motivo


def test_modelo_distinto_queda_como_anomalia():
    r, _, _ = correr([paso([tx("ok")], "end_turn", model="claude-opus-5")])
    assert r.anomalias and "claude-opus-5" in r.anomalias[0]


def test_retoma_tras_caida():
    t = Trazas()
    falla = RuntimeError("se cayó la red")
    with pytest.raises(RuntimeError):
        correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"), falla], trazas=t)
    # Segunda corrida: parte desde el estado guardado, no desde INICIO.
    r2, c2, _ = correr([paso([tx("Listo.")], "end_turn")], trazas=t)
    assert r2.estado == "completa"
    assert len(c2.pedidos[0]["messages"]) == 3        # user, assistant(tool_use), user(result)
    # Una fase terminada no vuelve a llamar a la API.
    r3, c3, _ = correr([], trazas=t)
    assert r3.estado == "completa" and c3.pedidos == []


def test_rut_en_el_request_bloquea_antes_de_llamar():
    msgs = [{"role": "user", "content": "Inspector Fiscal RUT 9.876.543-2"}]
    with pytest.raises(ErrorPII):
        r, c, _ = correr([paso([tx("x")], "end_turn")], mensajes=msgs)


def test_grabar_y_repetir_un_ciclo_completo(tmp_path):
    guion = [paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
             paso([tx("Listo.")], "end_turn")]
    r1, _, _ = correr(ClienteGrabador(ClienteFalso(guion), tmp_path))
    r2, _, _ = correr(ClienteRepetidor(tmp_path))
    assert r1.estado == r2.estado == "completa"
    assert len(list(tmp_path.glob("*.json"))) == 2


# --- Fallas que no deben tumbar la revisión ---------------------------------------------
import anthropic  # noqa: E402  (solo los tests simulan errores del SDK)
import httpx2  # noqa: E402

_REQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def _api_529():
    return anthropic.APIStatusError("Overloaded", response=httpx2.Response(529, request=_REQ),
                                    body=None)


def test_bug_interno_de_herramienta_vuelve_como_error_y_sigue():
    def con_bug(nombre, entrada):
        raise KeyError("capitulo")
    r, _, t = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                      paso([tx("Sigo con lo que tengo.")], "end_turn")], ejecutar=con_bug)
    assert r.estado == "completa"
    res = r.mensajes[2]["content"][0]
    assert res["is_error"] and "error interno" in res["content"] and "KeyError" not in res["content"]
    fila = t.db.execute("SELECT error_msg FROM pasos WHERE tipo='herramienta'").fetchone()
    assert "KeyError" in fila[0]                         # el detalle queda en la traza


def test_bug_repetido_bloquea_la_herramienta():
    def con_bug(nombre, entrada):
        raise ValueError("x")
    guion = [paso([h(f"t{i}", "docs_leer_pagina", {})], "tool_use") for i in range(4)]
    r, _, _ = correr(guion + [paso([tx("Listo.")], "end_turn")], ejecutar=con_bug,
                     max_iter=6)
    assert "quedó bloqueada" in r.mensajes[-2]["content"][0]["content"]


@pytest.mark.parametrize("error", [
    _api_529(), anthropic.APIConnectionError(request=_REQ), anthropic.APITimeoutError(request=_REQ)])
def test_error_de_api_termina_incompleta_y_se_retoma(error):
    t = Trazas()
    r, _, _ = correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"), error], trazas=t)
    assert r.estado == "incompleta" and r.motivo.startswith("API:") and "retomar" in r.motivo
    r2, c2, _ = correr([paso([tx("Listo.")], "end_turn")], trazas=t)
    assert r2.estado == "completa" and len(c2.pedidos[0]["messages"]) == 3


def test_error_de_api_en_la_primera_llamada():
    r, _, _ = correr([_api_529()])
    assert r.estado == "incompleta" and r.iteraciones == 0


def test_error_que_no_es_de_api_se_propaga():
    with pytest.raises(RuntimeError):
        correr([RuntimeError("bug del harness")])


# --- Regresiones de la auditoría 10×10 (A10-01, A06-07) --------------------------------------
@pytest.mark.parametrize("stop", ["max_tokens", "model_context_window_exceeded"])
def test_fase_cortada_no_queda_como_completa_al_retomar(stop):
    """Regresión A10-01: al retomar, una fase cortada se daba por terminada sin llamar a la API."""
    t = Trazas()
    r1, _, _ = correr([paso([tx("parcial")], stop)], trazas=t)
    assert r1.estado != "completa"
    r2, c2, _ = correr([paso([tx("fin")], "end_turn")], trazas=t)
    assert r2.estado == "completa" and len(c2.pedidos) == 1


def test_resultado_con_pii_no_se_guarda_en_trazas():
    """Regresión A06-07 / A10-03: el estado con RUT y correo quedaba en trazas antes de bloquear."""
    t = Trazas()

    def con_pii(nombre, entrada):
        return '{"texto": "RUT 12.345.678-5 maria@empresa.cl"}'

    with pytest.raises(ErrorPII):
        correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use"),
                paso([tx("x")], "end_turn")], ejecutar=con_pii, trazas=t)
    guardado = " ".join(f[0] or "" for f in t.db.execute("SELECT mensajes_json FROM estado"))
    assert "12.345.678-5" not in guardado and "maria@empresa.cl" not in guardado


def test_error_msg_de_herramienta_se_guarda_sin_pii():
    t = Trazas()
    t.registrar_herramienta(CTX, 0, "docs_leer_pagina", {}, is_error=True,
                            error_msg="falló con RUT 12.345.678-5", duracion_ms=1.0)
    (msg,) = t.db.execute("SELECT error_msg FROM pasos").fetchone()
    assert "12.345.678-5" not in msg


def test_registro_no_guarda_pii_en_claro():
    import sqlite3

    from agente.herramientas.registro import Registro
    r = Registro(sqlite3.connect(":memory:"))
    r.guardar_calculo("C01", "oferta_revisar_admisibilidad",
                      {"oferta": {"garantia_seriedad": {"glosa": "RUT 12.345.678-5 maria@empresa.cl"}}},
                      {"ok": True}, "adm")
    r.guardar_candidatos("C01", [{"id": "K1", "modulo": "F2", "tipo": "t"}])
    r.cerrar_candidato("C01", "K1", "descartado", "lo dijo maria@empresa.cl")
    r.intento("C01", "candidato_descartar", "aceptado", None, {"motivo": "fono +56 9 8765 4321"})
    volcado = " ".join(" ".join(map(str, f)) for tabla in ("calculos", "candidatos", "intentos")
                       for f in r.db.execute(f"SELECT * FROM {tabla}"))
    assert "12.345.678-5" not in volcado and "maria@empresa.cl" not in volcado and "8765 4321" not in volcado


def test_tope_de_costo_se_revisa_antes_de_la_primera_llamada_de_otra_fase():
    """A10-02: si la fase A ya pasó el tope, la fase B del mismo caso no llama a la API."""
    t = Trazas()
    caro = {"input_tokens": 1_000_000, "output_tokens": 0}       # 4 USD > tope de 3
    correr([paso([h("t1", "docs_leer_pagina", {})], "tool_use", usage=caro)], trazas=t, tope_costo_usd=3.0)
    r, c, _ = correr([paso([tx("ok")], "end_turn")], trazas=t, ctx=Ctx("C01", "F3", "B"), tope_costo_usd=3.0)
    assert r.estado == "incompleta" and "tope de costo" in r.motivo and c.pedidos == []
