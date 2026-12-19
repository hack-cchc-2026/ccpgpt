"""Emparejamiento de hallazgos con la verdad cuando el hallazgo trae varias citas."""
from evals.metricas import evaluar

TRAZAS = {"costo_usd": 0, "tasa_acierto_cache": 0, "llamadas": 0, "prefijos_distintos": 1,
          "latencia_ms": 0, "input_tokens": 0, "output_tokens": 0,
          "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
VERDAD = {"defectos": [{"id": "D3", "modulo": "C", "tipo": "inconsistencia_laminas",
                        "dificultad": "dificil", "clave": "espesor de 20 cm",
                        "ubicaciones": [{"doc_id": "ET-01", "pagina": 5}]}],
          "casi_defectos": []}


def _hallazgo(**kw):
    base = {"hallazgo_id": "H-001", "modulo": "C", "tipo": "inconsistencia_laminas",
            "doc_id": "LA-01", "pagina": 2, "cita_textual": "Espesor de losa: 15 cm.",
            "citas_adicionales": []}
    return {**base, **kw}


def test_defecto_se_empareja_por_la_cita_adicional():
    h = _hallazgo(citas_adicionales=[{"doc_id": "ET-01", "pagina": 5, "cita_textual":
                                      "La losa tendrá un espesor de 20 cm en toda su"}])
    r = evaluar(VERDAD, [h], [], [], TRAZAS)
    assert r["emparejados"] == [{"hallazgo": "H-001", "defecto": "D3"}]


def test_sin_la_cita_adicional_no_empareja():
    r = evaluar(VERDAD, [_hallazgo()], [], [], TRAZAS)
    assert r["emparejados"] == [] and r["falsos_positivos"] == ["H-001"]


def test_hallazgos_viejos_sin_campo_siguen_funcionando():
    h = _hallazgo(doc_id="ET-01", pagina=5, cita_textual="un espesor de 20 cm en toda su")
    del h["citas_adicionales"]
    assert evaluar(VERDAD, [h], [], [], TRAZAS)["emparejados"][0]["defecto"] == "D3"
