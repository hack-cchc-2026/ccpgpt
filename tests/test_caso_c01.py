"""C01 de punta a punta con un agente de guion: F0 → F2 → F3 con herramientas reales → F4 → métricas."""
import hashlib
import json

from agente.cliente import ClienteFalso, ClienteGrabador, ClienteRepetidor
from agente.cliente import bloque_herramienta as h, bloque_texto as tx, paso
from evals.correr_caso import correr


def _calculo_id(entrada):
    base = json.dumps(["C01", "itemizado_ver", entrada], sort_keys=True, ensure_ascii=False)
    return "it-" + hashlib.sha256(base.encode()).hexdigest()[:6]


IT = {"codigo": "4.2.1", "capitulo": None}


def _hallazgo(id, **kw):
    base = {"modulo": "C", "tipo": "inconsistencia_itemizado_eett", "severidad": "alta",
            "calculo_ids": [], "candidato_id": None}
    return h(id, "hallazgo_registrar", {**base, **kw})


def _descartar(id, cand, motivo):
    return h(id, "candidato_descartar", {"candidato_id": cand, "motivo": motivo})


GUION = [
    paso([h("a1", "itemizado_ver", IT),
          h("a2", "docs_leer_pagina", {"doc_id": "ET-01", "paginas": [5, 6, 7]}),
          h("a3", "docs_leer_pagina", {"doc_id": "LA-01", "paginas": [2]})], "tool_use"),
    paso([_hallazgo("b1", doc_id="ET-01", pagina=6, candidato_id="K3",
                    cita_textual="El volumen total de hormigón G25 para la partida 4.2.1 es de 150 m3",
                    explicacion="El itemizado indica 120 m3 y las EETT 150 m3.",
                    calculo_ids=[_calculo_id(IT)]),
          _hallazgo("b2", doc_id="ET-01", pagina=7, candidato_id="K5", severidad="media",
                    cita_textual="5.3 Malla ACMA C-139 en losa de aproximación",
                    explicacion="La partida está especificada pero no tiene línea en el itemizado."),
          # Primer intento con un número sin respaldo: F4 lo rechaza.
          _hallazgo("b3", doc_id="LA-01", pagina=2, tipo="inconsistencia_laminas",
                    cita_textual="Espesor de losa: 15 cm. Hormigón G25.",
                    explicacion="La lámina dice 15 cm y las EETT 20 cm.")], "tool_use"),
    # Segundo intento: la cifra de las EETT llega con su propia cita y F4 la acepta.
    paso([_hallazgo("c1", doc_id="LA-01", pagina=2, tipo="inconsistencia_laminas",
                    cita_textual="Espesor de losa: 15 cm. Hormigón G25.",
                    citas_adicionales=[{"doc_id": "ET-01", "pagina": 5, "cita_textual":
                                        "La losa tendrá un espesor de 20 cm en toda su"}],
                    explicacion="La lámina dice 15 cm y las EETT 20 cm."),
          _descartar("c2", "K1", "85,5 y 85.50 son la misma cantidad con distinto formato."),
          _descartar("c3", "K2", "m2 y m² son la misma unidad y la cantidad coincide."),
          _descartar("c4", "K4", "18.000 y 18000 kg son la misma cantidad.")], "tool_use"),
    paso([tx("Revisión del módulo C terminada: 3 hallazgos y 3 descartes.")], "end_turn"),
]


def test_c01_con_guion_da_metricas_perfectas():
    r = correr("C01", "C", ClienteFalso(GUION))
    assert r["estado_ciclo"] == "completa" and r["iteraciones"] == 4
    assert r["precision"] == 1.0 and r["cobertura"] == 1.0
    assert {e["defecto"] for e in r["emparejados"]} == {"D1", "D2", "D3"}
    assert r["casi_defectos_marcados"] == [] and r["falsos_positivos"] == []
    assert r["citas_validas"] == 1.0 and r["numeros_huerfanos_detectados"] == 1
    assert r["candidatos"] == {"abierto": 0, "hallazgo": 2, "descartado": 3}
    assert r["prefijos_distintos"] == 1


def test_c01_grabar_y_repetir_dan_lo_mismo(tmp_path):
    r1 = correr("C01", "C", ClienteGrabador(ClienteFalso(GUION), tmp_path))
    r2 = correr("C01", "C", ClienteRepetidor(tmp_path))
    for k in ("precision", "cobertura", "citas_validas", "candidatos", "emparejados"):
        assert r1[k] == r2[k]


def test_hallazgo_falso_baja_la_precision():
    guion = [paso([h("x1", "docs_leer_pagina", {"doc_id": "ET-01", "paginas": [3]})], "tool_use"),
             paso([_hallazgo("x2", doc_id="ET-01", pagina=3,
                             cita_textual="Se ejecutarán 450 m² de pavimento de hormigón",
                             explicacion="La unidad difiere del itemizado.")], "tool_use"),
             paso([tx("Listo.")], "end_turn")]
    r = correr("C01", "C", ClienteFalso(guion))
    assert r["precision"] == 0.0 and r["cobertura"] == 0.0
    assert r["casi_defectos_marcados"] == ["H-001"]
