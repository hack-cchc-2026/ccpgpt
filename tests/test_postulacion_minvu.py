"""Pruebas sin red del cruce DS 127 (Registro Nacional de Contratistas MINVU)."""
from datetime import date

from agente.reglas import postulacion_mop
from agente.reglas.postulacion_minvu import (
    aplica_ds127,
    evaluar_ds127,
    monto_en_uf,
    normalizar_declaracion,
    parse_ds127_from_text,
    tope_uf,
)

HOY = date(2026, 12, 19)
DECL = {
    "razon_social": "Constructora Prueba SpA",
    "emitido": "2026-12-01",
    "inscripciones": [
        {"registro": "A1", "categoria": "2ª", "especialidades": []},
        {"registro": "B1", "categoria": "3ª", "especialidades": ["x"]},
    ],
}


def test_tope_art15():
    assert tope_uf("A1", "2ª") == 56_000
    assert tope_uf("B1", "3ª") == 16_000
    assert tope_uf("C3", "4ª") == 2_500
    assert tope_uf("A2", "1ª") is None


def test_normalizar_descarta_lo_invalido():
    d = normalizar_declaracion({"inscripciones": [{"registro": "Z9", "categoria": "2ª"}, {"registro": "b1", "categoria": "3ª", "especialidades": ["a"]}]})
    assert d["inscripciones"] == [{"registro": "B1", "categoria": "3ª", "especialidades": []}]
    assert normalizar_declaracion({"inscripciones": []}) is None
    assert normalizar_declaracion("x") is None


def test_aplica_ds127():
    assert aplica_ds127("SERVIU Región de Tarapacá")
    assert aplica_ds127("Servicio de Vivienda y Urbanización Región del Biobío")
    assert not aplica_ds127("Dirección de Vialidad - Ministerio de Obras Públicas", "pide registro MOP")
    assert not aplica_ds127("Municipalidad de Arica", "obras de pavimentación")
    assert aplica_ds127("", "Los oferentes deben estar inscritos en el Registro Nacional de Contratistas del MINVU")


def test_parse_ds127():
    req = parse_ds127_from_text("Inscritos en el Registro de Viviendas (A-1) del MINVU, en 2ª categoría o superior.")
    assert req["registros"] == ["A1"] and req["categoria"] == "2ª"
    req = parse_ds127_from_text("Registro B.2 Obras Sanitarias, tercera categoría")
    assert req["registros"] == ["B2"] and req["categoria"] == "3ª"
    req = parse_ds127_from_text("Construcción de 40 viviendas sociales")
    assert req["registros"] == [] and req["categoria"] is None


def test_evaluar_ds127_casos():
    pide = lambda t: parse_ds127_from_text(t)  # noqa: E731
    assert evaluar_ds127(DECL, pide("registro A1, 2ª categoría"), hoy=HOY)["clasificacion"] == "elegible"
    assert evaluar_ds127(DECL, pide("registro A1, 1ª categoría"), hoy=HOY)["clasificacion"] == "brecha_categoria"
    assert evaluar_ds127(DECL, pide("registro A2, 3ª categoría"), hoy=HOY)["clasificacion"] == "brecha_registro"
    # Monto sobre el tope de la categoría (A1 2ª = 56.000 UF)
    ev = evaluar_ds127(DECL, pide("registro A1"), monto_uf=60_000, hoy=HOY)
    assert ev["clasificacion"] == "brecha_categoria" and ev["tope_uf"] == 56_000
    assert evaluar_ds127(DECL, pide("registro A1"), monto_uf=30_000, hoy=HOY)["clasificacion"] == "elegible"
    # Pide dos registros y tiene uno: no se descarta, se manda a revisar
    assert evaluar_ds127(DECL, pide("registros A1 y A2, 3ª categoría"), hoy=HOY)["clasificacion"] == "revisar_bases"
    assert evaluar_ds127(DECL, pide("viviendas sociales"), hoy=HOY)["clasificacion"] == "revisar_bases"
    assert evaluar_ds127(None, pide("registro A1"), hoy=HOY)["clasificacion"] == "sin_inscripcion"
    vencida = {**DECL, "emitido": "2026-09-01"}
    assert evaluar_ds127(vencida, pide("registro A1"), hoy=HOY)["clasificacion"] == "no_habilitada"
    assert evaluar_ds127(DECL, None, hoy=HOY)["regimen"] == "DS 127"


def test_monto_en_uf():
    assert monto_en_uf(None, "CLF", 12_000) == 12_000
    assert monto_en_uf(400_000_000, "CLP", None, lambda: {"valor_uf_clp": 40_000}) == 10_000
    assert monto_en_uf(400_000_000, "CLP", None, lambda: None) is None
    assert monto_en_uf(400_000_000, "CLP") is None


def test_cruce_masivo_usa_ds127_para_serviu(monkeypatch):
    perfil = {"rut": "11111111-1", "estado": "sin_inscripcion", "inscripciones": []}
    monkeypatch.setattr(postulacion_mop, "verificar_vigencia_mop", lambda rut, forzar_recarga=False: perfil)
    monkeypatch.setattr(postulacion_mop, "_obtener_requisitos_ds75_ficha", lambda c, n, obtener_get=None: (
        {"registro": "Obras Mayores", "especialidades": [], "categoria": None}, "test"))
    monkeypatch.setattr(postulacion_mop, "_ficha_publica", lambda codigo, obtener_get=None: {
        "nombre": "Conservación de viviendas",
        "descripcion": "Oferentes inscritos en el registro A1 del MINVU, 2ª categoría",
        "mandante": "SERVIU Región de Tarapacá",
        "monto_estimado_clp": 800_000_000,
    })
    import extractor.busqueda as busqueda

    monkeypatch.setattr(busqueda, "buscar", lambda **kw: {"resultados": [
        {"codigo": "6-36-LP26", "nombre": "Conservación de viviendas", "organismo": "SERVIU Región de Tarapacá",
         "monto_clp": 800_000_000},
        {"codigo": "5048-94-O126", "nombre": "Mejoramiento ruta", "organismo": "Dirección de Vialidad"},
    ]})
    res = postulacion_mop.evaluar_licitaciones_para_ofertante(
        "11.111.111-1", minvu=DECL, obtener_uf=lambda: {"valor_uf_clp": 40_000}
    )
    serviu, mop = res["licitaciones"]
    assert serviu["regimen"] == "DS 127" and serviu["clasificacion"] in ("elegible", "no_habilitada")
    assert serviu["monto_uf"] == 20_000
    assert mop["regimen"] == "DS 75" and mop["clasificacion"] == "sin_inscripcion"
