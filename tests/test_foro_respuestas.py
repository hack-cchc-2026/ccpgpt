"""Respuestas del foro para el agente (foro_respuestas) y nombres de los adjuntos en licitacion_ver."""
import json

import pytest

from agente.herramientas.ejecutor import _nombre_doc
from conector import servidor
from conector.sesion import Sesion


@pytest.fixture
def sesion(tmp_path, monkeypatch):
    foto = tmp_path / "fotos" / "1-1-LE26"
    (foto / "crudo").mkdir(parents=True)
    (foto / "licitacion.json").write_text(json.dumps({"codigo": "1-1-LE26", "documentos": []}), encoding="utf-8")
    (foto / "crudo" / "ocds_tender.json").write_text(json.dumps({"releases": [{"tender": {"enquiries": [
        {"id": "2", "date": "2026-11-21T10:00:00Z", "description": "¿La garantía de fiel cumplimiento es 5% o 10%?",
         "answer": "Rige el 5% de las bases especiales.", "dateAnswered": "2026-11-24T17:00:00Z"},
        {"id": "1", "date": "2026-11-20T16:00:00Z", "description": "¿La multa del art. 3.11 es de $51.000.000?",
         "answer": "La multa es de $1.000.000. Consultas a soporte@municipio.example", "dateAnswered": "2026-11-24T17:00:00Z"},
        {"id": "3", "date": "2026-11-22T09:00:00Z", "description": "¿Hay visita a terreno?"},
    ]}}]}), encoding="utf-8")
    monkeypatch.setenv("CCPGPT_FOTOS", str(tmp_path / "fotos"))
    s = Sesion(":memory:")
    yield s
    s.db.close()


def test_entrega_el_foro_en_orden_con_respuestas(sesion):
    texto, es_error = servidor.ejecutar(sesion, "foro_respuestas", {"codigo": "1-1-LE26"})
    r = json.loads(texto)
    assert not es_error
    assert (r["total_preguntas"], r["respondidas"]) == (3, 2)
    assert [p["n"] for p in r["preguntas"]] == [1, 2, 3]
    assert "multa" in r["preguntas"][0]["pregunta"] and r["preguntas"][0]["fecha_respuesta"] == "2026-11-24"
    assert r["preguntas"][2]["respuesta"] is None
    assert "soporte@municipio.example" not in texto          # sin datos personales


def test_buscar_filtra_sin_tildes(sesion):
    r = json.loads(servidor.ejecutar(sesion, "foro_respuestas", {"codigo": "1-1-LE26", "buscar": "garantia"})[0])
    assert r["mostradas"] == 1 and "5%" in r["preguntas"][0]["respuesta"]


def test_codigo_desconocido_es_error(sesion):
    texto, es_error = servidor.ejecutar(sesion, "foro_respuestas", {"codigo": "9-9-LE26"})
    assert es_error and "licitacion_descargar" in texto


def test_esta_en_el_catalogo():
    assert "foro_respuestas" in {t.name for t in servidor.catalogo()}


def test_nombre_del_adjunto_sin_prefijo_del_zip():
    assert _nombre_doc({"nombre_original": "7-Presupuesto_Detallado.xlsx"}) == "Presupuesto Detallado.xlsx"
    assert _nombre_doc({"nombre_original": "L1 CÁMARAS.pdf"}) == "L1 CÁMARAS.pdf"
    assert _nombre_doc({}) is None


def test_oportunidad_guardar_deja_la_licitacion_en_la_cartera(sesion, tmp_path, monkeypatch):
    import importlib.util
    from conector.sesion import RAIZ
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path / "memoria.sqlite"))
    texto, es_error = servidor.ejecutar(sesion, "oportunidad_guardar", {"codigo": "1-1-LE26"})
    assert not es_error and "Seguimiento" in json.loads(texto)["mensaje"]
    spec = importlib.util.spec_from_file_location("m", RAIZ / "frontend" / "servidor" / "memoria.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.seguimientos()["1-1-LE26"]["decision"] == "en_estudio"
    assert m.proyectos_seguidos()[0]["etapa"] == "estudio"
    texto, es_error = servidor.ejecutar(sesion, "oportunidad_guardar", {"codigo": "no-es-codigo"})
    assert es_error
