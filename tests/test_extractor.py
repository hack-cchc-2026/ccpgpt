"""Extractor de Mercado Público sin red: respuestas reales guardadas y saneadas en fixtures.

Fixtures (18-dic-2026): 6-36-LP26 (SERVIU, publicada), 5048-94-O126 (MOP O1, sin monto
publicado), 5061-55-L125 (municipio, adjudicada) y 9-9-XX26 (no existe). Nombres de
funcionarios y proveedores reemplazados por valores sintéticos.
"""
import ast
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from extractor import red
from extractor.foto import ErrorExtraccion, adjuntar, extraer
from extractor.red import ErrorRed, Respuesta

RAIZ = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "mercadopublico"
HOY = date(2026, 12, 18)


def falso_get(url: str) -> Respuesta:
    codigo = re.search(r"(?:idlicitacion=|/)([\w-]+)$", url).group(1)
    tipo = ("ficha.html" if "DetailsAcquisition" in url else
            "ocds_tender.json" if "/tender/" in url else "ocds_award.json")
    ruta = FIX / f"{codigo}_{tipo}"
    cuerpo = ruta.read_bytes() if ruta.exists() else b'{"status": 404}'
    return Respuesta(url, url, 200, cuerpo, 5)


@pytest.fixture
def fotos(tmp_path):
    return tmp_path / "fotos"


def _extraer(codigo, fotos):
    return extraer(codigo, fotos, obtener=falso_get, hoy=HOY)


def test_licitacion_publicada_trae_lo_que_la_ficha_publica(fotos):
    f = _extraer("6-36-LP26", fotos)
    assert (f["tipo_mandante"], f["tipo_licitacion"], f["estado"]) == ("SERVIU", "LP", "Publicada")
    assert f["monto_estimado_clp"] == 90_000_000 and f["monto_publicado"] is True
    assert f["fechas"]["cierre_ofertas"] == "2026-12-31T09:00"
    assert f["fechas"]["cierre_foro"] == "2026-12-21T12:00"
    assert len(f["criterios_evaluacion"]) == 6
    assert sum(c["ponderacion_pct"] for c in f["criterios_evaluacion"]) == 100
    assert f["garantias"][0]["monto"] == "5" and f["garantias"][0]["unidad"] == "%"
    assert f["condiciones"]["financiamiento"] == "FNDR"
    assert f["reclamos_pago_12m"] == 61
    assert f["fecha_descarga"] == "2026-12-18"


def test_discrepancia_entre_fuentes_queda_con_ambos_valores(fotos):
    f = _extraer("6-36-LP26", fotos)
    assert f["discrepancias"] == [{"campo": "fechas.adjudicacion", "ficha": "2027-03-31T18:00",
                                   "ocds": "2027-02-01T18:00", "se_usa": "ficha",
                                   "nota": "Las fuentes oficiales no coinciden."}]
    assert f["fechas"]["adjudicacion"] == "2027-03-31T18:00"


def test_no_guarda_datos_de_funcionarios(fotos):
    f = _extraer("6-36-LP26", fotos)
    texto = json.dumps(f, ensure_ascii=False)
    assert "SINTÉTICA" not in texto and "@" not in texto
    assert not any("Responsable" in c["etiqueta"] or "R.U.T" in c["etiqueta"]
                   for c in f["campos_ficha"])


def test_fuentes_con_hash_y_crudo(fotos):
    f = _extraer("6-36-LP26", fotos)
    estados = {x["fuente"]: x["estado"] for x in f["fuentes"]}
    assert estados == {"ficha_publica": "ok", "ocds_tender": "ok", "ocds_award": "no_encontrada"}
    for x in f["fuentes"]:
        assert len(x["sha256"]) == 64 and (fotos / "6-36-LP26" / x["archivo_crudo"]).exists()
    assert f["adjuntos"]["estado"] == "pendiente_humano"


def test_mop_o1_sin_monto_publicado(fotos):
    f = _extraer("5048-94-o126", fotos)                   # el código se normaliza
    assert (f["codigo"], f["tipo_mandante"], f["tipo_licitacion"]) == ("5048-94-O126", "MOP", "O1")
    assert f["monto_estimado_clp"] is None and f["monto_publicado"] is False
    assert f["condiciones"]["tipo_contratacion"] == "Suma alzada y Precios Unitarios"
    assert f["condiciones"]["codigo_safi"] == "441156"
    assert f["fechas_otras"] == [{"nombre": "ACLARACIONES", "fecha": "2027-02-02T20:00"}]
    assert f["unidad_compra"].startswith("Dirección de Vialidad")


def test_adjudicada_trae_adjudicacion_de_ocds(fotos):
    f = _extraer("5061-55-L125", fotos)
    assert f["tipo_mandante"] == "municipio" and f["estado"] == "Adjudicada"
    assert f["adjudicacion"]["adjudicaciones"][0]["monto_clp"] == 4_550_000
    assert f["adjudicacion"]["n_oferentes"] == 5
    # El «active» genérico de OCDS no se compara con el estado de la ficha.
    assert [d["campo"] for d in f["discrepancias"]] == ["fechas.adjudicacion"]
    assert "Proveedor" not in json.dumps(f["adjudicacion"], ensure_ascii=False)


def test_codigo_inexistente_no_deja_foto(fotos):
    with pytest.raises(ErrorExtraccion, match="no_encontrada"):
        _extraer("9-9-XX26", fotos)
    assert not (fotos / "9-9-XX26" / "licitacion.json").exists()


@pytest.mark.parametrize("codigo", ["", "6-36", "abc", "6-36-LP26; rm"])
def test_codigo_mal_formado(fotos, codigo):
    with pytest.raises(ValueError, match="formato"):
        _extraer(codigo, fotos)


def test_solo_dominios_fijos_y_https():
    for url in ["http://api.mercadopublico.cl/x", "https://evil.example/x",
                "https://api.mercadopublico.cl.evil.example/x", "file:///etc/passwd"]:
        with pytest.raises(ErrorRed, match="no permitida"):
            red.get(url)
    with pytest.raises(ErrorRed, match="no permitido"):
        red._RedireccionSoloDominiosFijos().redirect_request(
            None, None, 302, "", {}, "https://evil.example/robado")


def test_adjuntar_registra_con_hash_y_no_duplica(fotos):
    _extraer("6-36-LP26", fotos)
    pdf = RAIZ / "evals" / "casos" / "C01" / "foto" / "BA-01.pdf"
    doc = adjuntar("6-36-LP26", pdf, "bases_administrativas", fotos)
    assert doc["doc_id"] == "BA-01" and (fotos / "6-36-LP26" / "BA-01.pdf").exists()
    assert adjuntar("6-36-LP26", pdf, "bases_administrativas", fotos) == doc
    with pytest.raises(ValueError, match=".csv"):
        adjuntar("6-36-LP26", pdf, "itemizado", fotos)
    # Volver a extraer no borra lo que registró una persona.
    assert _extraer("6-36-LP26", fotos)["documentos"] == [doc]


def test_de_codigo_a_lo_que_lee_el_llm(fotos):
    """Extractor → foto → F0 → licitacion_ver: el modelo recibe lo extraído, sin red."""
    _extraer("6-36-LP26", fotos)
    adjuntar("6-36-LP26", RAIZ / "evals" / "casos" / "C01" / "foto" / "ET-01.pdf", "eett", fotos)
    db = sqlite3.connect(":memory:")
    indice, registro = Indice(db), Registro(db)
    indice.ingerir_foto("6-36-LP26", fotos / "6-36-LP26")
    h = Herramientas("6-36-LP26", "ofertante", indice, registro)

    todo = json.loads(h("licitacion_ver", {"seccion": "todo"}))
    assert set(todo) >= {"resumen", "fechas", "montos", "evaluacion", "condiciones",
                         "documentos", "fuentes", "avisos"}
    assert todo["avisos"] == ["fechas.adjudicacion: ficha 2027-03-31T18:00 / OCDS 2027-02-01T18:00"]
    assert todo["evaluacion"]["criterios"][4]["nombre"] == "OFERTA ECONÓMICA"
    assert todo["documentos"]["documentos"] == [{"doc_id": "ET-01", "tipo": "eett"}]
    solo = json.loads(h("licitacion_ver", {"seccion": "evaluacion"}))
    assert set(solo) == {"codigo", "fecha_descarga", "fuente", "evaluacion", "avisos"}
    assert json.loads(h("docs_buscar", {"consulta": "hormigón", "doc_id": None,
                                        "max_resultados": 3}))["resultados"]


def _importes(ruta: Path) -> set[str]:
    nombres = set()
    for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def test_la_red_vive_solo_en_extractor_red():
    red_libs = {"urllib", "http", "httpx", "requests", "socket", "ssl", "aiohttp"}
    for ruta in (RAIZ / "extractor").rglob("*.py"):
        if ruta.name != "red.py":
            assert not _importes(ruta) & red_libs, ruta
    for ruta in (RAIZ / "agente").rglob("*.py"):
        assert "extractor" not in _importes(ruta), ruta       # el agente no dispara descargas
