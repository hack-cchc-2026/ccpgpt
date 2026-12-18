"""El prefijo (tools + system) es idéntico byte a byte entre casos del mismo modo.

Para actualizar el golden a propósito: ACTUALIZAR_GOLDEN=1 pytest tests/test_prefijo.py
"""
import difflib
import json
import os
from pathlib import Path

import pytest

from agente.cliente import normalizar
from agente.contexto.armado import armar_request
from agente.herramientas.catalogo import CATALOGO
from agente.tipos import ExperienciaObra, Perfil, Tarea
from agente.trazas import hash_prefijo

GOLDEN = Path(__file__).parent / "golden"

PERFILES = [
    Perfil(modo="ofertante", razon_social="Constructora Sintética Uno SpA", capital_uf=20000,
           registros=["MOP Obras Mayores 2a categoría"],
           experiencia=[ExperienciaObra(tipo_obra="puente", monto_uf=50000, anio=2023)]),
    Perfil(modo="ofertante", razon_social="Constructora Sintética Dos Ltda", capital_uf=None,
           registros=[], experiencia=[]),
]


def _casos(modo):
    return [armar_request(Tarea(caso_id=f"C0{i}", modo=modo, descripcion=f"caso {i}"),
                          PERFILES[i % 2] if modo == "ofertante" else None,
                          ficha={"plazo_dias": 100 + i}, candidatos=[{"id": f"K{i}"}])
            for i in range(3)]


def _prefijo_json(req) -> str:
    return json.dumps({"tools": normalizar(req["tools"]), "system": normalizar(req["system"])},
                      ensure_ascii=False, indent=1)


@pytest.mark.parametrize("modo", ["mandante", "ofertante"])
def test_un_prefijo_por_modo(modo):
    assert len({hash_prefijo(r) for r in _casos(modo)}) == 1


def test_los_modos_tienen_prefijos_distintos():
    assert hash_prefijo(_casos("mandante")[0]) != hash_prefijo(_casos("ofertante")[0])


def test_mismas_herramientas_en_ambos_modos():
    assert _casos("mandante")[0]["tools"] == _casos("ofertante")[0]["tools"]


def test_datos_del_caso_van_despues_del_punto_de_cache():
    req = _casos("ofertante")[0]
    prefijo = _prefijo_json(req)
    assert "Sintética" not in prefijo and "C00" not in prefijo
    assert "Sintética" in json.dumps(req["messages"], ensure_ascii=False)
    assert req["system"][-1]["cache_control"] == {"type": "ephemeral"}


def test_prefijo_supera_minimo_cacheable():
    # Aproximación sin red: unos 4 caracteres por token. Mínimo de Opus 5.5: 512 tokens.
    # Se confirma con cache_creation_input_tokens en la primera corrida en vivo.
    assert len(_prefijo_json(_casos("mandante")[0])) / 4 > 512 * 2


@pytest.mark.parametrize("modo", ["mandante", "ofertante"])
def test_golden(modo):
    actual = _prefijo_json(_casos(modo)[0])
    ruta = GOLDEN / f"prefijo_{modo}.json"
    if os.environ.get("ACTUALIZAR_GOLDEN") == "1" or not ruta.exists():
        ruta.write_text(actual, encoding="utf-8")
        if os.environ.get("ACTUALIZAR_GOLDEN") != "1":
            pytest.fail(f"Golden creado en {ruta}; revísalo y vuelve a correr")
    esperado = ruta.read_text(encoding="utf-8")
    if actual != esperado:
        diff = "\n".join(difflib.unified_diff(esperado.splitlines(), actual.splitlines(),
                                              "golden", "actual", lineterm="", n=1))
        pytest.fail("El prefijo cambió y eso invalida la caché. Si es a propósito, "
                    "corre con ACTUALIZAR_GOLDEN=1.\n" + diff[:4000])


def test_catalogo_cumple_reglas_de_strict():
    prohibidas = {"minimum", "maximum", "minLength", "maxLength", "oneOf", "anyOf"}
    uniones = 0

    def revisar(esquema):
        nonlocal uniones
        assert not prohibidas & set(esquema)
        if isinstance(esquema.get("type"), list):
            uniones += 1
        if esquema.get("type") == "object":
            assert esquema["additionalProperties"] is False
            assert sorted(esquema["required"]) == sorted(esquema["properties"])
            for p in esquema["properties"].values():
                revisar(p)
        if "items" in esquema:
            revisar(esquema["items"])

    assert len(CATALOGO) == 13
    assert len({h["name"] for h in CATALOGO}) == 13
    for h in CATALOGO:
        assert h["strict"] is True
        assert len(h["description"].split(". ")) >= 3      # descripciones detalladas
        revisar(h["input_schema"])
    assert uniones <= 16
