"""Propuesta de posibles competidores y resguardo de personas naturales en la base."""
import json
import re

import pytest

from agente.datos.construir_competidores import (
    SALIDA_COMPETIDORES, es_persona_natural, personas_expuestas, seudonimizar_personas)
from agente.reglas.candidatos_competencia import interes, proponer, validacion
from agente.reglas.competidores import analizar_competidores, buscar_competidor
from conector.candidatos import nota
from conector.sesion import ErrorConector, Sesion

BASE = json.loads(SALIDA_COMPETIDORES.read_text(encoding="utf-8"))


def test_la_base_publicada_no_identifica_personas_naturales():
    assert personas_expuestas(BASE) == []
    codigos = [r for r in BASE["empresas"] if r.startswith("N-")]
    assert len(codigos) > 700
    for r in codigos:
        f = BASE["empresas"][r]
        assert f["rut"] == f["nombre"] == r
    resto = [r for r in BASE["empresas"] if r not in set(codigos)]
    assert all(re.fullmatch(r"\d{2}\.\d{3}\.\d{3}-[\dK]", r) and not es_persona_natural(r) for r in resto)


def test_seudonimizar_conserva_estadisticas_y_no_depende_del_rut():
    f = lambda rut, nombre, n: {"rut": rut, "nombre": nombre, "n_ofertas": n}  # noqa: E731
    originales = {x["rut"]: x for x in (
        f("9.999.999-9", "Persona Inventada Uno", 3), f("8.888.888-8", "Persona Inventada Dos", 2),
        f("76.000.001-1", "Inventada Construcciones E.I.R.L.", 5), f("76.000.002-2", "Juan Carlos", 7),
        f("76.000.003-3", "Constructora Ejemplo SpA", 9), f("76.000.004-4", "Hydroejemplo", 4))}
    salida = seudonimizar_personas(originales)
    assert {"76.000.003-3", "76.000.004-4"} < set(salida) and sum(r.startswith("N-") for r in salida) == 4
    texto = json.dumps(salida, ensure_ascii=False)
    assert "Inventada" not in texto and "Juan" not in texto and "9.999.999" not in texto
    assert sorted(x["n_ofertas"] for x in salida.values()) == [2, 3, 4, 5, 7, 9]
    assert seudonimizar_personas(salida) == salida
    assert list(seudonimizar_personas(dict(reversed(originales.items())))) == list(salida)


def test_propone_a_quienes_ofertan_a_ese_organismo_y_la_herramienta_los_reconoce():
    lista = proponer(["I MUNICIPALIDAD DE LOTA DEPTO SALUD"], "Biobío")
    assert lista and lista[0]["organismo"] == "I MUNICIPALIDAD DE LOTA"
    assert all(x["organismo"] or x["region"] for x in lista) and not any(x["rut"].startswith("N-") for x in lista)
    r = analizar_competidores(competidores=[x["rut"] for x in lista])
    assert {x["rut"] for x in r["competidores"]} == {x["rut"] for x in lista}
    assert lista[0]["rut"] not in {x["rut"] for x in proponer(["I MUNICIPALIDAD DE LOTA"], "Biobío", excluir_rut=lista[0]["rut"])}
    assert proponer([], None) == [] and proponer(["Organismo Inexistente"], None) == []


def test_interes_de_una_empresa_puntual():
    unidad = "Dirección de Obras Hidráulicas  - III Región"
    assert interes("Hydroproject", [unidad], "Atacama")["senal"] == "fuerte"
    assert interes("Hydroproject", ["Otro organismo"], "Región de Atacama")["senal"] == "media"
    assert interes("Hydroproject", ["I MUNICIPALIDAD DE LOTA"], "Biobío")["senal"] == "sin_senal"
    assert interes("Hydroproject", [], None)["senal"] is None
    assert interes("Empresa Inexistente ZZZ 999", [unidad], None)["encontrada"] is False
    assert buscar_competidor("N-0001") == []


def test_herramienta_por_codigo_y_por_empresa():
    s = Sesion(":memory:", ocr=(None, None))
    r = s.competidores_posibles({"organismo": "I MUNICIPALIDAD DE CASTRO", "region": "Los Lagos"})
    assert 0 < len(r["competidores"]) <= 8 and "No es un pronóstico" in r["nota"]
    assert {"perfil", "n_ofertas", "tasa_gana_adjudicadas_pct"} <= set(r["competidores"][0])
    assert s.competidores_posibles({"empresa": "Hydroproject"})["regiones_habituales"]
    with pytest.raises(ErrorConector):
        s.competidores_posibles({})


def test_la_nota_dice_la_precision_medida_y_los_anios_de_la_base():
    """Las ofertas tienen RUT y no se publican, así que aquí no se puede repetir la medición: se revisa lo que guardó."""
    v = validacion()
    meta = BASE["metadatos"]
    assert v["mop_o1"] == meta["validacion_candidatos"]["mop_o1"] and v["municipalidades"]["licitaciones"] > 1000
    assert (v["entrenamiento"], v["prueba"]) == ("2019-2024", "2025-2026") and v["anios"] == [2019, 2026]
    texto = nota()
    for grupo in ("mop_o1", "municipalidades"):
        for k in ("acierto_pct", "con_alguna_pct"):
            assert f"{v[grupo][k]:n}".replace(".", ",") + "%" in texto
    assert "2019 a 2026" in texto and meta["sigma_choque_obra"] and meta["validacion_out_of_time_mop_o1"]["prueba"] == "2025-2026"


def test_adjudicadas_recientes_solo_de_empresas_identificadas():
    con = [f for f in BASE["empresas"].values() if f.get("adjudicadas_recientes")]
    assert len(con) > 1000 and not any(f["rut"].startswith("N-") for f in con)
    for f in con:
        assert len(f["adjudicadas_recientes"]) <= 3
        assert all(set(x) == {"codigo", "organismo", "fecha", "monto_clp"} for x in f["adjudicadas_recientes"])
    assert not any("razones" in f for f in BASE["empresas"].values())
    assert interes(con[0]["rut"], [], None)["adjudicadas_recientes"] == con[0]["adjudicadas_recientes"]
