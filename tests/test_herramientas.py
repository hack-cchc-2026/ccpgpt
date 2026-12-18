import json
import sqlite3
from pathlib import Path

import pytest

from agente.ciclo import ErrorHerramienta
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.consistencia import candidatos_itemizado_eett

FOTO_C01 = Path(__file__).resolve().parent.parent / "evals" / "casos" / "C01" / "foto"
CITA_D1 = "El volumen total de hormigón G25 para la partida 4.2.1 es de 150 m3"


@pytest.fixture
def h():
    db = sqlite3.connect(":memory:")
    ix, reg = Indice(db), Registro(db)
    ix.ingerir_foto("C01", FOTO_C01)
    reg.guardar_candidatos("C01", candidatos_itemizado_eett(ix, "C01"))
    return Herramientas("C01", "mandante", ix, reg)


def hallazgo(**kw):
    base = {"modulo": "C", "tipo": "inconsistencia_itemizado_eett", "severidad": "alta",
            "doc_id": "ET-01", "pagina": 6, "cita_textual": CITA_D1,
            "explicacion": "Las EETT fijan 150 m3 para la partida 4.2.1.",
            "calculo_ids": [], "candidato_id": None}
    return {**base, **kw}


def test_candidatos_c01(h):
    cands = candidatos_itemizado_eett(h.indice, "C01")
    assert {(c["regla"], c["codigo"]) for c in cands} == {
        ("cantidad_o_unidad", "2.4"), ("cantidad_o_unidad", "3.1"),
        ("cantidad_o_unidad", "4.2.1"), ("cantidad_o_unidad", "5.1"),
        ("partida_sin_itemizado", "5.3")}


def test_herramienta_desconocida_o_pendiente(h):
    with pytest.raises(ErrorHerramienta, match="no existe"):
        h("borrar_todo", {})
    with pytest.raises(ErrorHerramienta, match="no está disponible"):
        h("riesgo_predecir", {"indicadores": ["desierta"]})


def test_docs_buscar_y_leer(h):
    r = json.loads(h("docs_buscar", {"consulta": "malla ACMA", "doc_id": None,
                                     "max_resultados": 5}))
    assert r["resultados"][0]["doc_id"] == "ET-01"
    pags = json.loads(h("docs_leer_pagina", {"doc_id": "ET-01", "paginas": [6]}))
    assert pags[0]["origen"] == "eett" and "150 m3" in pags[0]["texto"]


@pytest.mark.parametrize("entrada,mensaje", [
    ({"doc_id": "ET-01", "paginas": [48]}, "no existen en ET-01 \\(tiene 8\\)"),
    ({"doc_id": "XX-99", "paginas": [1]}, "No existe el documento"),
    ({"doc_id": "ET-01", "paginas": list(range(1, 12))}, "como máximo 10"),
])
def test_leer_pagina_errores_accionables(h, entrada, mensaje):
    with pytest.raises(ErrorHerramienta, match=mensaje):
        h("docs_leer_pagina", entrada)


def test_itemizado_ver_calcula_totales(h):
    r = json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))
    assert r["calculo_id"].startswith("it-")
    assert r["partidas"][0]["total"] == "37200000" and r["subtotal"] == "37200000"
    # El id es determinista: la misma consulta da el mismo calculo_id.
    assert json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))["calculo_id"] \
        == r["calculo_id"]
    caps = json.loads(h("itemizado_ver", {"codigo": None, "capitulo": None}))["capitulos"]
    assert [c["codigo"] for c in caps] == ["1", "2", "3", "4", "5", "6"]


def test_licitacion_ver(h):
    r = json.loads(h("licitacion_ver", {"seccion": "montos"}))
    assert r["montos"]["monto_estimado_clp"] == 450000000 and r["fecha_descarga"]


def test_hallazgo_valido_queda_pendiente_y_cierra_candidato(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(candidato_id="K3")))
    assert r == {"hallazgo_id": "H-001", "estado": "pendiente"}
    assert h.registro.candidato("C01", "K3")["estado"] == "hallazgo"


def test_cita_inventada_se_rechaza(h):
    with pytest.raises(ErrorHerramienta, match="La cita no está en ET-01 p.6"):
        h("hallazgo_registrar", hallazgo(cita_textual="El hormigón de la losa es de 120 m3 según planos"))
    assert h.registro.hallazgos("C01") == []
    assert h.registro.intentos("C01")[0]["motivo"] == "cita"


def test_pagina_vecina_se_corrige(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(pagina=7)))
    assert "nota" in r and h.registro.hallazgos("C01")[0]["pagina"] == 6


def test_numero_huerfano_se_rechaza_y_pasa_con_calculo(h):
    expl = "El itemizado indica 120 m3 y las EETT 150 m3 para la partida 4.2.1."
    with pytest.raises(ErrorHerramienta, match="números que no están.*120"):
        h("hallazgo_registrar", hallazgo(explicacion=expl))
    cid = json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))["calculo_id"]
    r = json.loads(h("hallazgo_registrar", hallazgo(explicacion=expl, calculo_ids=[cid])))
    assert r["estado"] == "pendiente"


def test_calculo_inexistente_y_duplicado(h):
    with pytest.raises(ErrorHerramienta, match="no existen"):
        h("hallazgo_registrar", hallazgo(calculo_ids=["it-falso"]))
    h("hallazgo_registrar", hallazgo())
    with pytest.raises(ErrorHerramienta, match="Ya registraste"):
        h("hallazgo_registrar", hallazgo())


def test_enums_sin_distinguir_mayusculas(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(modulo="c", tipo="Inconsistencia_Itemizado_EETT",
                                                    severidad="ALTA")))
    assert r["estado"] == "pendiente"


def test_candidato_descartar(h):
    r = json.loads(h("candidato_descartar", {"candidato_id": "K2",
                                             "motivo": "m2 y m² son la misma unidad y la cantidad es igual."}))
    assert r["estado"] == "descartado"
    with pytest.raises(ErrorHerramienta, match="ya está cerrado"):
        h("candidato_descartar", {"candidato_id": "K2", "motivo": "otra vez el mismo motivo"})
    with pytest.raises(ErrorHerramienta, match="No existe"):
        h("candidato_descartar", {"candidato_id": "K99", "motivo": "no existe este candidato"})
