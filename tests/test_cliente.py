import json
import socket

import pytest

from agente.cliente import (ClienteFalso, ClienteGrabador, ClienteRepetidor,
                            GrabacionFaltante, GuionAgotado, bloque_herramienta,
                            bloque_texto, clave_request, paso)
from agente.ingesta.pii import ErrorPII

KW = {"model": "claude-opus-5-5", "max_tokens": 100,
      "messages": [{"role": "user", "content": "hola"}]}


def test_red_bloqueada():
    with pytest.raises(Exception):
        socket.create_connection(("api.anthropic.com", 443))


def test_falso_sigue_guion_y_se_agota():
    c = ClienteFalso([paso([bloque_texto("Listo.")], "end_turn")])
    r = c.messages.create(**KW)
    assert r.stop_reason == "end_turn" and r.content[0].text == "Listo."
    assert r.usage.cache_read_input_tokens == 0
    with pytest.raises(GuionAgotado):
        c.messages.create(**KW)


def test_clave_estable_con_orden_distinto():
    a = {"model": "m", "max_tokens": 1, "messages": []}
    b = {"messages": [], "max_tokens": 1, "model": "m"}
    assert clave_request(a) == clave_request(b)


def test_grabar_y_repetir_ida_y_vuelta(tmp_path):
    interno = ClienteFalso([paso([bloque_herramienta("t1", "docs_buscar", {"consulta": "x"})],
                                 "tool_use", usage={"input_tokens": 10})])
    original = ClienteGrabador(interno, tmp_path).messages.create(**KW)
    archivos = list(tmp_path.glob("*.json"))
    assert len(archivos) == 1
    assert set(json.loads(archivos[0].read_text())) == {"request", "response"}

    repetido = ClienteRepetidor(tmp_path).messages.create(**KW)
    assert repetido.model_dump() == original.model_dump()


def test_repetir_falla_si_falta_la_clave(tmp_path):
    with pytest.raises(GrabacionFaltante):
        ClienteRepetidor(tmp_path).messages.create(**KW)


def test_grabar_rechaza_rut_y_no_guarda(tmp_path):
    interno = ClienteFalso([paso([bloque_texto("ok")], "end_turn")])
    kw = {**KW, "messages": [{"role": "user", "content": "Residente RUT 12.345.678-9"}]}
    with pytest.raises(ErrorPII):
        ClienteGrabador(interno, tmp_path).messages.create(**kw)
    assert list(tmp_path.glob("*.json")) == []
