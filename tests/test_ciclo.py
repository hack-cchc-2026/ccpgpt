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
