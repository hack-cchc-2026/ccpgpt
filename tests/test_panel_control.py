"""Panel de control: cartera, etapas, tareas por hacer y seguimiento (frontend/servidor/panel_control.py)."""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest

SERVIDOR = Path(__file__).resolve().parents[1] / "frontend" / "servidor"
sys.path.insert(0, str(SERVIDOR))
import memoria  # noqa: E402
import panel_control  # noqa: E402

HOY = date(2026, 12, 19)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path / "memoria.sqlite"))
    monkeypatch.setenv("CCPGPT_MOP_DB", str(tmp_path / "sin_mop.sqlite"))
    conector = tmp_path / "conector.sqlite"
    with sqlite3.connect(conector) as c:
        c.execute("CREATE TABLE hallazgos (hallazgo_id TEXT, caso_id TEXT, severidad TEXT)")
    monkeypatch.setenv("CCPGPT_DB", str(conector))
    fotos = tmp_path / "Licitaciones"
    fotos.mkdir()
    monkeypatch.setattr(panel_control, "_carpetas", lambda: [fotos])
    return fotos, conector


def _licitacion(fotos: Path, codigo: str, cierre: str, docs=(), foro: str | None = None):
    d = fotos / codigo
    d.mkdir()
    (d / "licitacion.json").write_text(json.dumps({
        "codigo": codigo, "nombre": f"Obra {codigo}", "mandante": "Municipalidad", "monto_estimado_clp": 100_000_000,
        "fecha_descarga": "2026-12-18T10:00:00", "fechas": {"cierre_ofertas": cierre, "cierre_foro": foro},
        "documentos": [{"tipo": t, "archivo": f"{t}.pdf"} for t in docs]}), encoding="utf-8")


def test_cartera_con_etapas_y_tareas_urgentes(entorno):
    fotos, conector = entorno
    _licitacion(fotos, "1-1-LE26", "2026-12-21T15:00")                                   # sin bases, cierra en 2
    _licitacion(fotos, "2-2-LE26", "2026-12-22T15:00", ["bases_administrativas"])         # bases sin revisar
    _licitacion(fotos, "3-3-LE26", "2026-12-24T15:00", ["bases_administrativas"], "2026-12-20T13:00")
    _licitacion(fotos, "4-4-LE26", "2026-11-01T15:00")                                    # ya cerró
    with sqlite3.connect(conector) as c:
        c.executemany("INSERT INTO hallazgos VALUES (?, ?, ?)",
                      [("H-001", "3-3-LE26", "alta"), ("H-002", "3-3-LE26", "media")])
    memoria.decidir("3-3-LE26", "H-001", {"tipo": "aprobado"})

    p = panel_control.armar(HOY)
    etapas = {f["codigo"]: f["etapa"] for f in p["cartera"]}
    assert etapas == {"1-1-LE26": "descargada", "2-2-LE26": "bases", "3-3-LE26": "revisada", "4-4-LE26": "descargada"}
    assert [f["codigo"] for f in p["cartera"]][:3] == ["1-1-LE26", "2-2-LE26", "3-3-LE26"]  # abiertas por cierre
    assert p["cartera"][-1]["codigo"] == "4-4-LE26"
    h = next(f for f in p["cartera"] if f["codigo"] == "3-3-LE26")["hallazgos"]
    assert h == {"total": 2, "alta": 1, "sin_decidir": 1}

    tipos = {(t["tipo"], t["codigo"]) for t in p["por_hacer"]}
    assert ("bases", "1-1-LE26") in tipos and ("revision", "2-2-LE26") in tipos
    assert ("hallazgos", "3-3-LE26") in tipos and ("foro", "3-3-LE26") in tipos
    assert not any(t["codigo"] == "4-4-LE26" for t in p["por_hacer"])      # cerrada: no pide nada
    assert ("carpeta", None) in tipos and ("mop", None) in tipos         # sistema sin configurar
    assert p["por_hacer"][0]["prioridad"] == 1
    assert p["resumen"] == {"en_cartera": 4, "abiertas": 3, "cierran_7_dias": 3, "hallazgos_sin_decidir": 1,
                            "por_postular": 0}


def test_seguimiento_cambia_la_etapa_y_apaga_las_tareas(entorno):
    fotos, _ = entorno
    _licitacion(fotos, "1-1-LE26", "2026-12-21T15:00")
    memoria.seguir("1-1-le26", "no_postular", "No tenemos la experiencia exigida")
    p = panel_control.armar(HOY)
    fila = p["cartera"][0]
    assert fila["etapa"] == "decidida" and fila["seguimiento"]["motivo"] == "No tenemos la experiencia exigida"
    assert not any(t["codigo"] == "1-1-LE26" for t in p["por_hacer"])
    assert p["actividad"][0]["texto"] == "1-1-LE26 marcada como «no postular»"

    memoria.seguir("1-1-LE26", "postulada")
    assert panel_control.armar(HOY)["cartera"][0]["etapa"] == "postulada"
    memoria.seguir("1-1-LE26", None)
    assert panel_control.armar(HOY)["cartera"][0]["seguimiento"] is None


def test_seguimiento_valida_codigo_y_decision(entorno):
    with pytest.raises(ValueError):
        memoria.seguir("no-es-codigo", "postular")
    with pytest.raises(ValueError):
        memoria.seguir("1-1-LE26", "tal_vez")


def test_actividad_ignora_simulaciones_sin_licitacion(entorno):
    fotos, _ = entorno
    _licitacion(fotos, "1-1-LE26", "2026-12-21T15:00")
    memoria.guardar_riesgo("9999-1-LP26", {"a": 1}, {"semaforo_integrado": "cautela"})
    memoria.guardar_riesgo("1-1-LE26", {"a": 1}, {"semaforo_integrado": "cautela"})
    memoria.guardar_riesgo("1-1-LE26", {"a": 2}, {"semaforo_integrado": "alto_riesgo"})
    act = panel_control.armar(HOY)["actividad"]
    assert [e["codigo"] for e in act] == ["1-1-LE26"]


def test_un_solo_seguimiento_etapa_y_decision(entorno):
    """La decisión del Panel de control es la etapa del proyecto en Seguimiento (proyecto_seguido)."""
    memoria.seguir("1-1-LE26", "postular", base={"nombre": "Obra de prueba", "organismo": "Municipio"})
    p = memoria.proyectos_seguidos()[0]
    assert (p["etapa"], p["nombre"], p["origen"]) == ("oferta", "Obra de prueba", "copiloto")
    memoria.seguir("1-1-LE26", "no_postular")
    p = memoria.proyectos_seguidos()[0]
    assert (p["etapa"], p["resultado"]) == ("cerrada", "descartada")
    assert memoria.seguimientos()["1-1-LE26"]["decision"] == "no_postular"
    # lo que mueve la vista Seguimiento (etapa foro) se lee como «en estudio», y «en estudio» no la retrocede
    memoria.proyecto_guardar({**p, "etapa": "foro", "resultado": None})
    assert memoria.seguimientos()["1-1-LE26"]["decision"] == "en_estudio"
    memoria.seguir("1-1-LE26", "en_estudio")
    assert memoria.proyectos_seguidos()[0]["etapa"] == "foro"


def test_los_ejemplos_ficticios_no_entran_a_la_cartera(entorno):
    memoria.proyecto_guardar({"codigo": "I02", "nombre": "Ejemplo", "etapa": "oferta", "ficticia": True})
    assert memoria.seguimientos() == {}


def test_proyecto_seguido_sin_descargar_usa_los_datos_de_la_ficha(entorno):
    memoria.proyecto_guardar({"codigo": "9-9-LE26", "nombre": "Obra en radar", "organismo": "Municipio X",
                              "monto": 50_000_000, "etapa": "radar", "fechas": {"cierre_ofertas": "2026-12-30"}})
    fila = next(f for f in panel_control.armar(HOY)["cartera"] if f["codigo"] == "9-9-LE26")
    assert (fila["nombre"], fila["mandante"], fila["monto_clp"]) == ("Obra en radar", "Municipio X", 50_000_000)
    assert "proyecto" not in fila["seguimiento"]


def test_migra_la_tabla_seguimiento_antigua(entorno):
    import sqlite3
    with sqlite3.connect(memoria.ruta_base()) as c:
        memoria.conectar().close()
        c.execute("INSERT INTO seguimiento VALUES ('2-2-LE26', 'postulada', 'Se envió', '2026-12-01T10:00:00')")
    p = next(x for x in memoria.proyectos_seguidos() if x["codigo"] == "2-2-LE26")
    assert (p["etapa"], p["resultado"], p["motivo"]) == ("cerrada", "postulada", "Se envió")
    with sqlite3.connect(memoria.ruta_base()) as c:
        assert c.execute("SELECT COUNT(*) FROM seguimiento").fetchone()[0] == 0
