"""Carpeta de licitaciones que elige la persona (herramienta carpeta_licitaciones del conector)."""
import json
from pathlib import Path

import pytest

from conector import servidor
from conector.sesion import Sesion
from extractor import carpeta


@pytest.fixture
def sesion(tmp_path, monkeypatch):
    monkeypatch.delenv("CCPGPT_FOTOS", raising=False)
    s = Sesion(":memory:")
    yield s
    s.db.close()


def test_sin_carpeta_pide_preguntar_a_la_persona(sesion):
    r = sesion.carpeta({})
    assert r["elegida_por_la_persona"] is False
    assert "pregunta a la persona" in r["siguiente_paso"]
    assert Path(r["carpeta"]).name == "fotos"


def test_definir_crea_la_carpeta_y_las_descargas_van_ahi(sesion, tmp_path):
    destino = tmp_path / "Licitaciones" / "2026"
    r = sesion.carpeta({"accion": "definir", "ruta": str(destino)})
    assert destino.is_dir() and r["elegida_por_la_persona"] is True
    assert sesion.dir_descargas == destino.resolve()
    assert carpeta.principal() == destino.resolve()
    # Una licitación guardada ahí aparece en la carpeta y la lee el conector.
    lic = destino / "1-2-LE26"
    lic.mkdir()
    (lic / "licitacion.json").write_text(json.dumps({"codigo": "1-2-LE26", "nombre": "Obra"}), encoding="utf-8")
    (lic / "BA-01.pdf").write_bytes(b"%PDF")
    assert sesion.carpeta({})["licitaciones"] == [{"codigo": "1-2-LE26", "carpeta": str(lic.resolve()), "archivos": ["BA-01.pdf"]}]
    assert sesion.fotos()["1-2-LE26"] == lic.resolve()
    # Una sesión nueva (otro proceso del conector) recuerda la carpeta elegida.
    otra = Sesion(":memory:")
    assert otra.dir_descargas == destino.resolve()
    otra.db.close()


def test_ccpgpt_fotos_manda_sobre_la_elegida(sesion, tmp_path, monkeypatch):
    sesion.carpeta({"accion": "definir", "ruta": str(tmp_path / "elegida")})
    monkeypatch.setenv("CCPGPT_FOTOS", str(tmp_path / "manual"))
    assert carpeta.principal() == tmp_path / "manual"


@pytest.mark.parametrize("ruta", ["", "Licitaciones", "~"])
def test_rutas_que_no_se_aceptan(sesion, ruta):
    texto, es_error = servidor.ejecutar(sesion, "carpeta_licitaciones", {"accion": "definir", "ruta": ruta})
    assert es_error and texto


def test_un_archivo_no_es_carpeta(sesion, tmp_path):
    f = tmp_path / "nota.txt"
    f.write_text("x")
    texto, es_error = servidor.ejecutar(sesion, "carpeta_licitaciones", {"accion": "definir", "ruta": str(f)})
    assert es_error and "archivo" in texto


def test_la_herramienta_esta_en_el_catalogo():
    assert "carpeta_licitaciones" in {t.name for t in servidor.catalogo()}
