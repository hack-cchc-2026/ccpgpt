"""Memoria del agente del panel (frontend/servidor/memoria.py → estado/memoria.sqlite)."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

SERVIDOR = Path(__file__).resolve().parents[1] / "frontend" / "servidor"
sys.path.insert(0, str(SERVIDOR))
import memoria  # noqa: E402


@pytest.fixture(autouse=True)
def base_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path / "memoria.sqlite"))
    conector = tmp_path / "conector.sqlite"
    with sqlite3.connect(conector) as c:
        c.execute("CREATE TABLE hallazgos (hallazgo_id TEXT, caso_id TEXT)")
    monkeypatch.setattr(memoria, "CONECTOR", conector)
    return conector


def _hallazgos(conector, caso, ids):
    with sqlite3.connect(conector) as c:
        c.executemany("INSERT INTO hallazgos VALUES (?, ?)", [(h, caso) for h in ids])


def test_revision_queda_guardada_con_pasos_y_hallazgos_propios(base_temporal):
    _hallazgos(base_temporal, "1048-93-LR26", ["H-000"])  # ya estaba antes de cualquier revisión del panel
    memoria.iniciar_revision("rev-1", "1048-93-lr26", "claude-code", "revisa", True)
    _hallazgos(base_temporal, "1048-93-LR26", ["H-001", "H-002"])
    r = memoria.terminar_revision("rev-1", "listo", "Resumen uno", None, 40,
                                  [{"herramienta": "docs_buscar", "detalle": "garantía"}])
    assert r["hallazgos_nuevos"] == 2
    # Una segunda revisión solo se queda con los hallazgos que ella registró.
    memoria.iniciar_revision("rev-2", "1048-93-LR26", "codex", "otra vez", True)
    _hallazgos(base_temporal, "1048-93-LR26", ["H-003"])
    memoria.terminar_revision("rev-2", "listo", "Resumen dos", None, 30, [])
    v1, v2 = memoria.ver_revision("rev-1"), memoria.ver_revision("rev-2")
    assert v1["hallazgos"] == ["H-001", "H-002"] and v1["pasos"][0]["herramienta"] == "docs_buscar"
    assert v2["hallazgos"] == ["H-003"]
    assert {x["revision_id"] for x in memoria.licitacion("1048-93-LR26")["revisiones"]} == {"rev-1", "rev-2"}


def test_revision_huerfana_se_cierra_como_error():
    memoria.iniciar_revision("rev-x", "558836-7-LP26", "claude-code", "", False)
    assert memoria.cerrar_huerfanas() == 1
    v = memoria.ver_revision("rev-x")
    assert v["estado"] == "error" and "reinici" in v["error"]


def test_respuesta_se_reutiliza_solo_con_los_mismos_datos():
    memoria.guardar_respuesta("claude-code", "¿cuándo cierra?", '{"cierre":"2026-12-21"}', "El 21 de diciembre.", None, "X-1")
    assert memoria.respuesta_guardada("claude-code", "¿cuándo cierra?", '{"cierre":"2026-12-21"}')["texto"] == "El 21 de diciembre."
    assert memoria.respuesta_guardada("claude-code", "¿cuándo cierra?", '{"cierre":"2026-12-22"}') is None
    assert memoria.respuesta_guardada("codex", "¿cuándo cierra?", '{"cierre":"2026-12-21"}') is None


def test_decisiones_e_importacion_desde_el_navegador():
    memoria.decidir("C01", "H-1", {"tipo": "aprobado", "rol": "jefe"})
    assert memoria.decisiones("C01")["H-1"]["tipo"] == "aprobado"
    out = memoria.ejecutar({"op": "importar_decisiones", "decisiones": {
        "C01/H-1": {"tipo": "descartado", "rol": "x"},  # ya existe: no se pisa
        "C01/H-2": {"tipo": "editado", "texto_editado": "otro", "rol": "x", "fecha": "2026-12-01T10:00:00"},
        "malo": {"tipo": "aprobado"}}})
    assert out == {"importadas": 1}
    d = memoria.decisiones("C01")
    assert d["H-1"]["tipo"] == "aprobado" and d["H-2"]["texto_editado"] == "otro"
    memoria.decidir("C01", "H-1", None)
    assert "H-1" not in memoria.decisiones("C01")
    with pytest.raises(ValueError):
        memoria.decidir("C01", "H-3", {"tipo": "quizas"})


def test_historia_bip_vale_solo_para_su_corte():
    historia = {"estado": "ok", "fuente": {"corte": "202611", "url": "u", "avisos": ["a"]},
                "proyecto": {"codigo_bip": "20064586", "nombre": "CESFAM"}}
    memoria.guardar_historia("CESFAM  Pan de Azúcar", historia)
    assert memoria.historia_guardada("cesfam pan de azucar", "202611")["proyecto"]["codigo_bip"] == "20064586"
    assert memoria.historia_guardada("cesfam pan de azucar", "202612") is None  # corte nuevo: se vuelve a consultar
    memoria.guardar_historia("otra", {"estado": "ambiguo", "fuente": {"corte": "202611"}})
    assert memoria.historia_guardada("otra", "202611") is None


def test_riesgo_y_resumen_para_la_ia():
    memoria.guardar_riesgo("1048-93-LR26", {"oferta_pct": 0.95}, {
        "semaforo_integrado": "cautela", "desierta_m7": {"probabilidad": 0.31},
        "monte_carlo_oferta": {"margen_esperado_pct": 6.2, "prob_perdida_pct": 18.0},
        "recomendaciones_precio": {"optimo_valor_esperado": {"oferta_clp": 1_000_000}}})
    memoria.decidir("1048-93-LR26", "H-001", {"tipo": "aprobado", "rol": "jefe"})
    r = memoria.para_la_ia("1048-93-LR26")
    assert r["ultimo_analisis_de_riesgo"]["semaforo"] == "cautela"
    assert r["ultimo_analisis_de_riesgo"]["precio_recomendado_clp"] == 1_000_000
    assert r["decisiones_de_la_empresa_sobre_hallazgos"]["H-001"]["tipo"] == "aprobado"
    assert memoria.para_la_ia("NADA-1") is None and memoria.para_la_ia(None) is None


def test_programa_por_stdin(tmp_path):
    entrada = json.dumps({"op": "licitacion", "codigo_mp": "1048-93-LR26"})
    out = subprocess.run([sys.executable, str(SERVIDOR / "memoria.py")], input=entrada, capture_output=True,
                         text=True, check=True, env={"CCPGPT_MEMORIA": str(tmp_path / "m.sqlite"), "PATH": ""})
    assert json.loads(out.stdout)["revisiones"] == []
    out = subprocess.run([sys.executable, str(SERVIDOR / "memoria.py")], input='{"op": "nada"}', capture_output=True,
                         text=True, check=True, env={"CCPGPT_MEMORIA": str(tmp_path / "m.sqlite"), "PATH": ""})
    assert "error" in json.loads(out.stdout)


def test_conversacion_del_chat_se_guarda_y_se_recuerda_en_otra():
    memoria.chat_guardar_sesion("chat-1", "claude-code")
    memoria.chat_guardar_sesion("chat-1", "claude-code", "claude-abc")  # llega el id de la sesión de Claude
    memoria.chat_guardar_mensaje("chat-1", "usuario", "¿qué sabes de la 1048-93-lr26?")
    memoria.chat_guardar_mensaje("chat-1", "asistente", "Cierra el 21-dic.\n<<<OPCIONES>>>[]<<<FIN_OPCIONES>>>",
                                 [{"id": "t1", "nombre": "caso_abrir", "input": {"codigo": "2430-73-LR26"}, "estado": "ok"}],
                                 "listo", None, 2100)
    c = memoria.chat_ver("chat-1")
    assert c["claude_session_id"] == "claude-abc" and c["titulo"].startswith("¿qué sabes")
    assert [m["rol"] for m in c["mensajes"]] == ["usuario", "asistente"]
    assert c["mensajes"][1]["herramientas"][0]["nombre"] == "caso_abrir"
    assert memoria.chat_listar()[0]["codigos"] == ["1048-93-LR26", "2430-73-LR26"]
    # Otra conversación sobre la misma licitación recibe lo último que respondió el copiloto, sin las opciones.
    r = memoria.para_la_ia("1048-93-LR26", excepto_chat="chat-2")
    assert r["conversaciones_anteriores_con_el_copiloto"][0]["ultima_respuesta"] == "Cierra el 21-dic."
    assert memoria.para_la_ia("1048-93-LR26", excepto_chat="chat-1") is None  # no se recuerda a sí misma
    with pytest.raises(ValueError):
        memoria.chat_guardar_mensaje("chat-nada", "usuario", "hola")


def test_conversacion_sin_mensajes_no_se_lista():
    memoria.chat_guardar_sesion("chat-vacia", "claude-code")
    assert memoria.chat_listar() == []
    assert memoria.chat_ver("chat-otra") is None


def test_charla_nueva_recibe_el_indice_de_las_anteriores_y_se_puede_borrar():
    memoria.chat_guardar_sesion("chat-a", "claude-code")
    memoria.chat_guardar_mensaje("chat-a", "usuario", "comisaria de calama")
    memoria.chat_guardar_mensaje("chat-a", "asistente", "Hay 3 códigos BIP.\n<<<OPCIONES>>>[]<<<FIN_OPCIONES>>>",
                                 [{"input": {"codigo": "1151-5-LR26"}}], "listo")
    memoria.chat_guardar_sesion("chat-b", "claude-code")
    r = memoria.chat_recientes(excepto="chat-b")
    assert r == [{"fecha": r[0]["fecha"], "tema": "comisaria de calama", "licitaciones": ["1151-5-LR26"],
                  "ultima_respuesta": "Hay 3 códigos BIP."}]
    assert memoria.chat_recientes(excepto="chat-a") == []
    assert memoria.chat_borrar("chat-a") is True
    assert memoria.chat_ver("chat-a") is None and memoria.chat_listar() == []


def _charla(sesion, titulo, respuesta, codigo=None):
    memoria.chat_guardar_sesion(sesion, "claude-code")
    memoria.chat_guardar_mensaje(sesion, "usuario", titulo)
    memoria.chat_guardar_mensaje(sesion, "asistente", respuesta + (f" Licitación {codigo}." if codigo else ""), estado="listo")


def test_buscar_charlas_sin_tildes_y_por_licitacion():
    _charla("a", "Comisaría de Calama", "El precio recomendado es $1.123 M.", "1151-5-LR26")
    _charla("b", "Escuela de Angol", "Faltan las bases técnicas.", "2751-2-LE26")
    assert {c["sesion_id"] for c in memoria.chat_listar()} == {"a", "b"}
    r = memoria.chat_listar(buscar="comisaria")
    assert [c["sesion_id"] for c in r] == ["a"]
    r = memoria.chat_listar(buscar="TECNICAS")
    assert [c["sesion_id"] for c in r] == ["b"] and "bases técnicas" in r[0]["fragmento"]
    assert [c["sesion_id"] for c in memoria.chat_listar(codigo="2751-2-le26")] == ["b"]
    assert memoria.chat_listar(buscar="no aparece") == []


def test_renombrar_y_archivar_charlas():
    _charla("a", "pregunta larga del usuario", "respuesta")
    assert memoria.chat_renombrar("a", "  Visita a terreno  ")
    memoria.chat_guardar_mensaje("a", "usuario", "otra pregunta")  # un mensaje nuevo no pisa el nombre
    assert memoria.chat_listar()[0]["titulo"] == "Visita a terreno"
    with pytest.raises(ValueError):
        memoria.chat_renombrar("a", "   ")
    assert memoria.chat_archivar("a")
    assert memoria.chat_listar() == []
    assert [c["sesion_id"] for c in memoria.chat_listar(archivadas=True)] == ["a"]
    assert memoria.chat_recientes()  # archivada sigue en la memoria del agente
    assert memoria.chat_archivar("a", False) and memoria.chat_listar()[0]["archivada_en"] is None


def test_codigos_con_letra_y_digito_se_reconocen_y_se_siguen():
    # Los códigos tipo O1/R1 (ej. 5407-111-O126) son válidos en Mercado Público; antes se rechazaban
    # y oportunidad_guardar respondía «no es un código de licitación».
    assert memoria.codigos_en("revisa 5407-111-o126 y 1048-93-LR26") == ["1048-93-LR26", "5407-111-O126"]
    memoria.seguir("5407-111-O126", "en_estudio")
    assert any(p.get("codigo") == "5407-111-O126" for p in memoria.proyectos_seguidos())
