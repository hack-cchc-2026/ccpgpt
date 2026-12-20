"""Revisión del corte mensual del BIP: sin red (el catálogo se inyecta) y sobre una carpeta temporal."""
import datetime
import json

import pytest

pytest.importorskip("polars")
from bip import bip_tool as b  # noqa: E402

AHORA = datetime.datetime(2026, 12, 19, 10, 0)


def _catalogo(*cortes):
    def obtener():
        llamadas.append(1)
        return {"result": {"resources": [{"url": "https://x/diccionario.csv"}] +
                           [{"url": f"https://x/download/inversiones_{c}.rdata"} for c in cortes]}}
    llamadas: list[int] = []
    obtener.llamadas = llamadas
    return obtener


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "DATOS", tmp_path)
    (tmp_path / "bip").mkdir()
    return tmp_path / "bip"


def _local(carpeta, corte):
    (carpeta / "corte.json").write_text(json.dumps({"corte": corte}))


def test_al_dia_y_revisa_una_vez_por_dia(datos):
    _local(datos, "202611")
    cat = _catalogo("202609", "202611", "202610")
    r = b.revisar_corte(obtener=cat, ahora=AHORA)
    assert r["al_dia"] and not r["hay_corte_nuevo"] and r["aviso"] is None
    assert r["corte_publicado"] == "202611" and r["edad_dias"] == 19
    b.revisar_corte(obtener=cat, ahora=AHORA + datetime.timedelta(hours=23))
    assert len(cat.llamadas) == 1                       # dentro de las 24 h no vuelve a preguntar
    b.revisar_corte(obtener=cat, ahora=AHORA + datetime.timedelta(hours=25))
    assert len(cat.llamadas) == 2


def test_avisa_corte_nuevo_sin_descargar(datos):
    _local(datos, "202611")
    r = b.revisar_corte(obtener=_catalogo("202611", "202612"), ahora=AHORA + datetime.timedelta(days=17))
    assert r["hay_corte_nuevo"] and not r["al_dia"]
    assert "202612" in r["aviso"] and "CKAN" in r["aviso"]
    assert not (datos / "bip.parquet").exists()


def test_avisa_base_vieja_si_el_portal_se_atrasa(datos):
    _local(datos, "202611")
    r = b.revisar_corte(obtener=_catalogo("202611"), ahora=datetime.datetime(2027, 2, 15))
    assert r["al_dia"] and r["edad_dias"] == 77 and "77 días" in r["aviso"]


def test_sin_red_no_falla_y_usa_lo_ultimo_sabido(datos):
    _local(datos, "202611")
    b.revisar_corte(obtener=_catalogo("202612"), ahora=AHORA)

    def caido():
        raise ConnectionError("portal caído")
    r = b.revisar_corte(obtener=caido, ahora=AHORA + datetime.timedelta(days=2))
    assert r["error_revision"].startswith("ConnectionError") and r["hay_corte_nuevo"]


def test_sin_base_local(datos):
    r = b.revisar_corte(obtener=_catalogo("202611"), ahora=AHORA)
    assert not r["al_dia"] and "CKAN" in r["aviso"]


# --- Regresión A09-03: cachés del corte dañados no tumban proyecto_historial ---------------------

@pytest.mark.parametrize("revision", ["{corrupto", '{"revisado": "no-es-fecha"}',
                                      '{"revisado": "2026-12-19T10:00:00+00:00"}',
                                      '{"revisado": "2099-01-01T00:00:00"}'])
def test_revisar_corte_tolera_revision_danada(tmp_path, monkeypatch, revision):
    (tmp_path / "bip").mkdir()
    (tmp_path / "bip" / "corte.json").write_text(json.dumps({"corte": "202611"}))
    (tmp_path / "bip" / "revision.json").write_text(revision)
    monkeypatch.setattr(b, "DATOS", tmp_path)
    llamadas = []
    monkeypatch.setattr(b, "corte_publicado", lambda o=None: llamadas.append(1) or ("202611", "u"))
    r = b.revisar_corte(ahora=datetime.datetime(2026, 12, 19, 12))
    assert r["corte_local"] == "202611" and r["al_dia"]
    if "2099" in revision or "corrupto" in revision or "no-es" in revision:
        assert llamadas            # la marca dañada o del futuro no frena la revisión


@pytest.mark.parametrize("corte", ["{corrupto", '{"otro": 1}', '{"corte": "202613"}'])
def test_corte_local_danado_se_trata_como_ausente(tmp_path, monkeypatch, corte):
    (tmp_path / "bip").mkdir()
    (tmp_path / "bip" / "corte.json").write_text(corte)
    monkeypatch.setattr(b, "DATOS", tmp_path)
    monkeypatch.setattr(b, "corte_publicado", lambda o=None: ("202611", "u"))
    assert b.revisar_corte()["corte_local"] is None


def test_fin_de_mes_valida_el_mes():
    with pytest.raises(ValueError):
        b._fin_de_mes("202613")
    assert b._fin_de_mes("202612") == datetime.date(2026, 12, 31)



# --- asegurar_corte: la consulta trae sola el corte oficial del CKAN ---------------------------
def _bajar_falso(datos, corte):
    def bajar(aviso=print):
        bajar.veces += 1
        (datos / "corte.json").write_text(json.dumps({"corte": corte, "url": f"https://x/inversiones_{corte}.rdata"}))
        return corte
    bajar.veces = 0
    return bajar


def test_sin_corte_lo_trae_del_ckan(datos):
    bajar = _bajar_falso(datos, "202611")
    r = b.asegurar_corte(aviso=lambda *_: None, obtener=_catalogo("202610", "202611"), ahora=AHORA, bajar=bajar)
    assert bajar.veces == 1 and r["actualizado_ahora"] and r["corte"] == "202611"
    assert r["url"].endswith("inversiones_202611.rdata") and "CKAN" in r["origen"] and r["avisos"] == []


def test_corte_nuevo_publicado_se_baja_solo(datos):
    _local(datos, "202610")
    bajar = _bajar_falso(datos, "202611")
    r = b.asegurar_corte(aviso=lambda *_: None, obtener=_catalogo("202610", "202611"), ahora=AHORA, bajar=bajar)
    assert bajar.veces == 1 and r["corte"] == "202611" and r["corte_publicado"] == "202611"


def test_al_dia_no_descarga(datos):
    _local(datos, "202611")
    bajar = _bajar_falso(datos, "202611")
    r = b.asegurar_corte(aviso=lambda *_: None, obtener=_catalogo("202611"), ahora=AHORA, bajar=bajar)
    assert bajar.veces == 0 and not r["actualizado_ahora"] and r["corte"] == "202611"


def test_ckan_caido_con_corte_previo_sigue_y_avisa(datos):
    _local(datos, "202611")

    def caido():
        raise ConnectionError("portal caído")
    bajar = _bajar_falso(datos, "202612")
    r = b.asegurar_corte(aviso=lambda *_: None, obtener=caido, ahora=AHORA, bajar=bajar)
    assert bajar.veces == 0 and r["corte"] == "202611"
    assert any("no se pudo confirmar" in a.lower() and "202611" in a for a in r["avisos"])


def test_descarga_falla_con_corte_previo_usa_el_previo(datos):
    _local(datos, "202610")

    def falla(aviso=print):
        raise b.requests.ConnectionError("corte a mitad de archivo")
    r = b.asegurar_corte(aviso=lambda *_: None, obtener=_catalogo("202611"), ahora=AHORA, bajar=falla)
    assert r["corte"] == "202610" and any("202610" in a and "CKAN" in a for a in r["avisos"])


def test_descarga_falla_sin_corte_es_error_de_conexion(datos):
    def falla(aviso=print):
        raise b.requests.ConnectionError("sin respuesta")
    with pytest.raises(b.requests.ConnectionError):
        b.asegurar_corte(aviso=lambda *_: None, obtener=_catalogo("202611"), ahora=AHORA, bajar=falla)


def test_candado_funciona_en_cualquier_sistema_y_excluye_a_otra_consulta(tmp_path):
    # En Windows no existe fcntl: el candado usaba solo fcntl y proyecto_historial caía con error interno.
    ruta = tmp_path / "descarga.lock"
    with b._candado(ruta):
        with pytest.raises(RuntimeError, match="demasiado tiempo"):
            with b._candado(ruta, espera_max=0):
                pass
    with b._candado(ruta):            # se soltó: se puede volver a tomar
        pass
