"""Etapa 4 del análisis de cliente: historial de cada licitación (extractor/historial.py). Sin red."""
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from extractor import historial as h
from extractor.red import Respuesta

FIX = Path(__file__).parent / "fixtures" / "mercadopublico"
HOY = date(2026, 12, 19)


def falso_get(llamadas=None, caida=False):
    def get(url):
        if llamadas is not None:
            llamadas.append(url)
        if caida:
            from extractor.red import ErrorRed
            raise ErrorRed("sin red")
        codigo = re.search(r"(?:idlicitacion=|/)([\w-]+)$", url).group(1)
        tipo = ("ficha.html" if "DetailsAcquisition" in url else
                "ocds_tender.json" if "/tender/" in url else "ocds_award.json")
        ruta = FIX / f"{codigo}_{tipo}"
        return Respuesta(url, url, 200, ruta.read_bytes() if ruta.exists() else b'{"status": 404}', 5)
    return get


def test_registro_separa_programado_de_real(tmp_path):
    r = h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    f = r["fechas"]
    # OCDS tender (versión de la publicación): adjudicación programada; award y ficha: la real.
    assert f["adjudicacion_programada"].startswith("2025-08-18")
    assert f["resolucion_real"].startswith("2025-07-23")
    assert f["cierre_programado"].startswith("2025-07-03") and f["cierre_real"].startswith("2025-07-03")
    assert r["dias"]["prorroga_cierre"] == 0 and r["dias"]["atraso_resolucion"] < 0   # se adjudicó antes
    assert r["dias"]["cierre_a_resolucion"] == 20
    assert r["final"] and r["monto_adjudicado_clp"] == 4550000
    assert r["fuentes"] == {"ficha_publica": "ok", "ocds_tender": "ok", "ocds_award": "ok"}
    # La caché guarda el registro y la foto, sin la ficha cruda (pesa ~280 KB por licitación).
    d = tmp_path / "5061-55-L125"
    assert (d / "historial.json").exists() and (d / "licitacion.json").exists()
    assert not (d / "crudo" / "ficha.html").exists() and (d / "crudo" / "ocds_tender.json").exists()


def test_sin_ficha_no_hay_fecha_real_inventada():
    foto = {"codigo": "1-1-LE24", "estado": "Adjudicada", "fechas": {"adjudicacion": "2024-02-01T10:00"},
            "fuentes": [{"fuente": "ficha_publica", "estado": "error"}], "adjudicacion": None}
    r = h.registro_de_foto(foto, None)
    assert r["fechas"]["resolucion_real"] is None and r["fechas"]["adjudicacion_programada"] is None


def test_cache_final_no_se_vuelve_a_bajar_y_abierta_si(tmp_path):
    llamadas = []
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY)
    n = len(llamadas)
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY + timedelta(days=400))
    assert len(llamadas) == n                               # adjudicada: no cambia más
    abierta = {"codigo": "x", "final": False, "fecha_descarga": HOY.isoformat()}
    assert h.vigente(abierta, HOY + timedelta(days=6))
    assert not h.vigente(abierta, HOY + timedelta(days=7))
    assert not h.vigente({"error": "x", "fecha_descarga": HOY.isoformat()}, HOY + timedelta(days=1))


def test_codigo_inexistente_queda_como_error_y_sin_red_avisa(tmp_path):
    r = h.historial_de("1-1-LE24", tmp_path, obtener=falso_get(), hoy=HOY)
    assert r["error"] and h.vigente(r, HOY)
    from extractor.red import ErrorRed
    with pytest.raises(ErrorRed):
        h.historial_de("2-2-LE24", tmp_path, obtener=falso_get(caida=True), hoy=HOY)
    assert h.leer_registro(tmp_path, "2-2-LE24") is None   # se reintenta, no queda marcado


def test_orden_intercala_anios_de_lo_reciente_a_lo_antiguo():
    lic = [{"codigo": f"{a}-{i}", "fecha_publicacion": f"{a}-0{i}-01"} for a in (2022, 2023, 2024)
           for i in (1, 2, 3)][:-1]
    assert h.orden_de_descarga(lic) == ["2024-2", "2023-3", "2022-3", "2024-1", "2023-2", "2022-2",
                                        "2023-1", "2022-1"]


def test_avance(tmp_path):
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    h.historial_de("1-1-LE24", tmp_path, obtener=falso_get(), hoy=HOY)
    av = h.avance_historial(["5061-55-L125", "1-1-LE24", "6-36-LP26"], tmp_path, HOY)
    assert av == {"total": 3, "listas": 1, "con_error": 1, "pendientes": 1, "completo": False,
                  "minutos_restantes": 0.1}


def test_descargador_trabaja_en_segundo_plano(tmp_path):
    d = h.Descargador(tmp_path, obtener=falso_get(), hoy=lambda: HOY)
    d.pedir("c", ["5061-55-L125", "6-36-LP26"])
    d.esperar(10)
    assert not d.activo("c") and d.error is None
    assert h.avance_historial(["5061-55-L125", "6-36-LP26"], tmp_path, HOY)["completo"]


def test_descargador_se_detiene_si_mercado_publico_no_responde(tmp_path, monkeypatch):
    monkeypatch.setattr(h.time, "sleep", lambda s: None)
    d = h.Descargador(tmp_path, obtener=falso_get(caida=True), hoy=lambda: HOY)
    d.pedir("c", [f"{i}-1-LE24" for i in range(1, 9)])
    d.esperar(10)
    assert "sin red" in d.error and not d.activo("c")
    # Al volver a pedir, parte de nuevo con lo que falte.
    d.obtener = falso_get()
    d.pedir("c", ["5061-55-L125"])
    d.esperar(10)
    assert d.error is None and h.leer_registro(tmp_path, "5061-55-L125")["final"]


def test_conector_historial_del_universo(tmp_path):
    from conector.sesion import Sesion
    s = Sesion(tmp_path / "c.sqlite", ocr=(None, None), get=falso_get(), dir_historial=tmp_path / "hist")
    s._guardar_universo({"ids": ["1"], "ventanas": [], "licitaciones": {
        c: {"codigo": c, "fecha_publicacion": f} for c, f in
        (("5061-55-L125", "2025-06-18"), ("6-36-LP26", "2026-01-05"), ("1-1-LE24", "2024-01-01"))}})
    r, regs = s._historial_cliente(["1"], hoy=HOY, espera_s=10)
    assert r["avance"]["completo"] and r["avance"]["listas"] == 2 and r["avance"]["con_error"] == 1
    assert r["datos_disponibles"]["con_ambas"] == 1 and r["datos_disponibles"]["con_monto_adjudicado"] == 1
    t = time.monotonic()
    s._historial_cliente(["1"], hoy=HOY, espera_s=10)        # todo en caché: no espera
    assert time.monotonic() - t < 1


def test_registro_de_version_anterior_se_rehace_sin_red(tmp_path):
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    p = tmp_path / "5061-55-L125" / "historial.json"
    viejo = json.loads(p.read_text())
    viejo.pop("version")
    viejo["monto_adjudicado_clp"] = None
    p.write_text(json.dumps(viejo))

    def sin_red(url):
        raise AssertionError(f"no debía bajar {url}")
    r = h.historial_de("5061-55-L125", tmp_path, obtener=sin_red, hoy=HOY)
    assert r["version"] == h.VERSION and r["monto_adjudicado_clp"] == 4550000
    assert h.registro_al_dia(tmp_path, "5061-55-L125", HOY)["version"] == h.VERSION
