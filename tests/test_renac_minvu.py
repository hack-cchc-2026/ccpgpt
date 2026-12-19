"""Pruebas sin red de la consulta RENAC (Registro Nacional de Contratistas MINVU, DS 127).

Las filas imitan lo que devolvió appregistrostecnicos.minvu.cl el 19-dic-2026.
"""
from datetime import date

import pytest

from agente.reglas import renac_minvu
from agente.reglas.postulacion_minvu import evaluar_ds127, parse_ds127_from_text
from agente.reglas.renac_minvu import armar_perfil, declaracion_desde_inscripciones, parse_inscripcion, verificar_renac

LISTADO_VIGENTE = [{
    "celdas": ["4019", "13", "CONSTRUCTORA EJEMPLO LIMITADA", "REGISTRO NACIONAL DE CONTRATISTAS", "VIGENTE"],
    "detalle": "PortalProveedores/muestra_registros.aspx?id=1",
}]
RUBROS = [
    ["A-1 VIVIENDAS", "4", "1004", "31/07/2026", "VIGENTE"],
    ["A-2 EDIFICIOS QUE NO CONSTITUYEN VIVIENDAS", "4", "1004", "31/07/2026", "VIGENTE"],
    ["B-1 OBRAS VIALES", "1", "1004", "31/07/2026", "VIGENTE"],
    ["B-2 OBRAS SANITARIAS", "3", "1004", "31/07/2026", "NO VIGENTE"],
    ["C-3 d) ESTRUCTURAS METALICAS", "2", "1004", "31/07/2026", "VIGENTE"],
]


@pytest.fixture(autouse=True)
def _cache_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("CCPGPT_RENAC_DB", str(tmp_path / "renac.sqlite"))


def test_parse_inscripcion():
    ins = parse_inscripcion(["A-1 VIVIENDAS", "4", "1004", "31/07/2026", "VIGENTE"])
    assert (ins["registro"], ins["categoria"], ins["vigente"]) == ("A1", "4ª", True)
    assert parse_inscripcion(["B-2 OBRAS SANITARIAS", "3", "", "", "NO VIGENTE"])["vigente"] is False
    assert parse_inscripcion(["C-3 d) ESTRUCTURAS METALICAS", "2", "", "", "VIGENTE"])["especialidades"] == ["d"]
    otro = parse_inscripcion(["1801 PLANOS SECCIONALES", "3", "1764", "06/09/2011", "CADUCADO"])
    assert otro["registro"] is None and otro["vigente"] is False


def test_declaracion_solo_vigentes():
    decl = declaracion_desde_inscripciones([parse_inscripcion(f) for f in RUBROS], "X", hoy=date(2026, 12, 19))
    regs = {(i["registro"], i["categoria"]) for i in decl["inscripciones"]}
    assert regs == {("A1", "4ª"), ("A2", "4ª"), ("B1", "1ª"), ("C3", "2ª")}
    assert decl["fuente"] == "renac" and decl["emitido"] == "2026-12-19"


def test_armar_perfil_estados():
    vigente = armar_perfil("76113645-3", LISTADO_VIGENTE, {0: RUBROS})
    assert vigente["estado"] == "vigente" and vigente["rol"] == "4019" and vigente["declaracion"]
    assert vigente["nombre"] == "CONSTRUCTORA EJEMPLO LIMITADA"

    pendiente = armar_perfil("99579630-9", [{
        "celdas": ["Sin Rol", "1", "CONSTRUCTORA X", "REGISTRO NACIONAL DE CONTRATISTAS", "INSCRIPCION PENDIENTE"],
        "detalle": None}], {})
    assert pendiente["estado"] == "no_vigente" and pendiente["declaracion"] is None
    assert "INSCRIPCION PENDIENTE" in pendiente["mensaje"]

    assert armar_perfil("11111111-1", [], {})["estado"] == "sin_inscripcion"
    consultor = armar_perfil("11111111-1", [{
        "celdas": ["12", "8", "CONSULTORA Y", "REGISTRO DE CONSULTORES", "VIGENTE"], "detalle": None}], {})
    assert consultor["estado"] == "sin_inscripcion"


def test_verificar_renac_usa_cache_y_valida_rut():
    llamadas = []

    def falso(rut_sin_dv):
        llamadas.append(rut_sin_dv)
        return LISTADO_VIGENTE, {0: RUBROS}

    r1 = verificar_renac("76.113.645-3", consultar=falso)
    r2 = verificar_renac("76113645-3", consultar=falso)
    assert llamadas == ["76113645"]
    assert r1["desde_cache"] is False and r2["desde_cache"] is True
    with pytest.raises(ValueError):
        verificar_renac("76.113.645-0", consultar=falso)

    def roto(_):
        raise RuntimeError("timeout")

    err = verificar_renac("11.111.111-1", consultar=roto)
    assert err["estado"] == "error" and "timeout" in err["mensaje"]
    # los errores no se cachean
    assert verificar_renac("11.111.111-1", consultar=falso)["estado"] == "vigente"


def test_declaracion_renac_alimenta_ds127():
    decl = armar_perfil("76113645-3", LISTADO_VIGENTE, {0: RUBROS})["declaracion"]
    req = parse_ds127_from_text("Inscritos en el registro B-1 Obras Viales del MINVU, 2ª categoría")
    assert evaluar_ds127(decl, req, hoy=date.fromisoformat(decl["emitido"]))["clasificacion"] == "elegible"
    vieja = {**decl, "emitido": "2026-01-01"}
    assert evaluar_ds127(vieja, req, hoy=date(2026, 12, 19))["clasificacion"] == "no_verificado"
    assert renac_minvu.REGISTRO_RENAC == "REGISTRO NACIONAL DE CONTRATISTAS"
