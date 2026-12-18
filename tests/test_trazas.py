from types import SimpleNamespace as NS

import pytest

from agente.trazas import Ctx, Trazas, costo_usd, hash_prefijo, tasa_acierto_cache


def _usage(i=0, o=0, w=0, r=0):
    return NS(input_tokens=i, output_tokens=o, cache_creation_input_tokens=w,
              cache_read_input_tokens=r)


def test_costo_opus_5_5():
    # 1M de cada tipo: 4 + 20 + 5 + 0,20
    assert costo_usd(_usage(1_000_000, 1_000_000, 1_000_000, 1_000_000)) == pytest.approx(29.2)
    assert costo_usd(_usage(r=10_000)) == pytest.approx(0.002)


def test_costo_tolera_campos_none():
    assert costo_usd(_usage(i=1000, w=None, r=None)) == pytest.approx(0.004)


def test_tasa_acierto_cache():
    assert tasa_acierto_cache(900, 50, 50) == pytest.approx(0.9)
    assert tasa_acierto_cache(0, 0, 0) == 0.0


def test_hash_prefijo_ignora_mensajes():
    a = {"tools": [{"name": "x"}], "system": [{"type": "text", "text": "s"}],
         "messages": [{"role": "user", "content": "1"}]}
    b = {**a, "messages": [{"role": "user", "content": "2"}]}
    assert hash_prefijo(a) == hash_prefijo(b)
    assert hash_prefijo(a) != hash_prefijo({**a, "tools": [{"name": "y"}]})


def test_registrar_y_resumir():
    t = Trazas()
    ctx = Ctx("C01", "F3", "C")
    resp = NS(usage=_usage(100, 50, 1000, 0), model="claude-opus-5-5",
              stop_reason="tool_use", stop_details=None)
    t.registrar_llamada(ctx, 0, resp, ts_inicio=0, latencia_ms=10, modelo_pedido="claude-opus-5-5",
                        effort="medium", hash_prefijo="h")
    resp2 = NS(usage=_usage(100, 50, 0, 1000), model="claude-opus-5-5",
               stop_reason="end_turn", stop_details=None)
    t.registrar_llamada(ctx, 1, resp2, ts_inicio=0, latencia_ms=10, modelo_pedido="claude-opus-5-5",
                        effort="medium", hash_prefijo="h")
    t.registrar_herramienta(ctx, 0, "docs_buscar", {"consulta": "x"}, is_error=False,
                            error_msg=None, duracion_ms=1)
    r = t.resumen("C01")
    assert r["llamadas"] == 2 and r["prefijos_distintos"] == 1
    assert r["tasa_acierto_cache"] == pytest.approx(1000 / 2200)
    assert t.costo_caso("C01") == pytest.approx(r["costo_usd"])


def test_estado_ida_y_vuelta():
    t = Trazas()
    ctx = Ctx("C01", "F3", "C")
    assert t.cargar_estado(ctx) is None
    t.guardar_estado(ctx, 3, [{"role": "user", "content": "hola"}])
    assert t.cargar_estado(ctx) == [{"role": "user", "content": "hola"}]
