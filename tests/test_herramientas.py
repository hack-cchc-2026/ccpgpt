import json
import sqlite3
from pathlib import Path

import pytest

from agente.ciclo import ErrorHerramienta
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.consistencia import candidatos_itemizado_eett

FOTO_C01 = Path(__file__).resolve().parent.parent / "evals" / "casos" / "C01" / "foto"
CITA_D1 = "El volumen total de hormigón G25 para la partida 4.2.1 es de 150 m3"


@pytest.fixture
def h():
    db = sqlite3.connect(":memory:")
    ix, reg = Indice(db), Registro(db)
    ix.ingerir_foto("C01", FOTO_C01)
    reg.guardar_candidatos("C01", candidatos_itemizado_eett(ix, "C01"))
    return Herramientas("C01", "mandante", ix, reg)


def hallazgo(**kw):
    base = {"modulo": "C", "tipo": "inconsistencia_itemizado_eett", "severidad": "alta",
            "doc_id": "ET-01", "pagina": 6, "cita_textual": CITA_D1,
            "explicacion": "Las EETT fijan 150 m3 para la partida 4.2.1.",
            "calculo_ids": [], "candidato_id": None}
    return {**base, **kw}


def test_candidatos_c01(h):
    cands = candidatos_itemizado_eett(h.indice, "C01")
    assert {(c["regla"], c["codigo"]) for c in cands} == {
        ("cantidad_o_unidad", "2.4"), ("cantidad_o_unidad", "3.1"),
        ("cantidad_o_unidad", "4.2.1"), ("cantidad_o_unidad", "5.1"),
        ("partida_sin_itemizado", "5.3")}


def test_herramienta_desconocida_o_pendiente(h):
    with pytest.raises(ErrorHerramienta, match="no existe"):
        h("borrar_todo", {})
    with pytest.raises(ErrorHerramienta, match="no está disponible"):
        h("riesgo_predecir", {"indicadores": ["desierta"]})


def test_docs_buscar_y_leer(h):
    r = json.loads(h("docs_buscar", {"consulta": "malla ACMA", "doc_id": None,
                                     "max_resultados": 5}))
    assert r["resultados"][0]["doc_id"] == "ET-01"
    pags = json.loads(h("docs_leer_pagina", {"doc_id": "ET-01", "paginas": [6]}))
    assert pags[0]["origen"] == "eett" and "150 m3" in pags[0]["texto"]


@pytest.mark.parametrize("entrada,mensaje", [
    ({"doc_id": "ET-01", "paginas": [48]}, "no existen en ET-01 \\(tiene 8\\)"),
    ({"doc_id": "XX-99", "paginas": [1]}, "No existe el documento"),
    ({"doc_id": "ET-01", "paginas": list(range(1, 12))}, "como máximo 10"),
])
def test_leer_pagina_errores_accionables(h, entrada, mensaje):
    with pytest.raises(ErrorHerramienta, match=mensaje):
        h("docs_leer_pagina", entrada)


def test_itemizado_ver_calcula_totales(h):
    r = json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))
    assert r["calculo_id"].startswith("it-")
    assert r["partidas"][0]["total"] == "37200000" and r["subtotal"] == "37200000"
    # El id es determinista: la misma consulta da el mismo calculo_id.
    assert json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))["calculo_id"] \
        == r["calculo_id"]
    caps = json.loads(h("itemizado_ver", {"codigo": None, "capitulo": None}))["capitulos"]
    assert [c["codigo"] for c in caps] == ["1", "2", "3", "4", "5", "6"]


def test_licitacion_ver(h):
    r = json.loads(h("licitacion_ver", {"seccion": "montos"}))
    assert r["montos"]["monto_estimado_clp"] == 450000000 and r["fecha_descarga"]


def test_hallazgo_valido_queda_pendiente_y_cierra_candidato(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(candidato_id="K3")))
    assert r == {"hallazgo_id": "H-001", "estado": "pendiente"}
    assert h.registro.candidato("C01", "K3")["estado"] == "hallazgo"


def test_cita_inventada_se_rechaza(h):
    with pytest.raises(ErrorHerramienta, match="La cita no está en ET-01 p.6"):
        h("hallazgo_registrar", hallazgo(cita_textual="El hormigón de la losa es de 120 m3 según planos"))
    assert h.registro.hallazgos("C01") == []
    assert h.registro.intentos("C01")[0]["motivo"] == "cita"


def test_pagina_vecina_se_corrige(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(pagina=7)))
    assert "nota" in r and h.registro.hallazgos("C01")[0]["pagina"] == 6


def test_numero_huerfano_se_rechaza_y_pasa_con_calculo(h):
    expl = "El itemizado indica 120 m3 y las EETT 150 m3 para la partida 4.2.1."
    with pytest.raises(ErrorHerramienta, match="números que no están.*120"):
        h("hallazgo_registrar", hallazgo(explicacion=expl))
    cid = json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))["calculo_id"]
    r = json.loads(h("hallazgo_registrar", hallazgo(explicacion=expl, calculo_ids=[cid])))
    assert r["estado"] == "pendiente"


def test_calculo_inexistente_y_duplicado(h):
    with pytest.raises(ErrorHerramienta, match="no existen"):
        h("hallazgo_registrar", hallazgo(calculo_ids=["it-falso"]))
    h("hallazgo_registrar", hallazgo())
    with pytest.raises(ErrorHerramienta, match="Ya registraste"):
        h("hallazgo_registrar", hallazgo())


def test_enums_sin_distinguir_mayusculas(h):
    r = json.loads(h("hallazgo_registrar", hallazgo(modulo="c", tipo="Inconsistencia_Itemizado_EETT",
                                                    severidad="ALTA")))
    assert r["estado"] == "pendiente"


def test_candidato_descartar(h):
    r = json.loads(h("candidato_descartar", {"candidato_id": "K2",
                                             "motivo": "m2 y m² son la misma unidad y la cantidad es igual."}))
    assert r["estado"] == "descartado"
    with pytest.raises(ErrorHerramienta, match="ya está cerrado"):
        h("candidato_descartar", {"candidato_id": "K2", "motivo": "otra vez el mismo motivo"})
    with pytest.raises(ErrorHerramienta, match="No existe"):
        h("candidato_descartar", {"candidato_id": "K99", "motivo": "no existe este candidato"})


# --- Citas múltiples (conflictos entre documentos) ----------------------------------
LAMINA = {"doc_id": "LA-01", "pagina": 2, "cita_textual": "Espesor de losa: 15 cm. Hormigón G25."}
EETT_20 = {"doc_id": "ET-01", "pagina": 5,
           "cita_textual": "La losa tendrá un espesor de 20 cm en toda su"}


def conflicto(**kw):
    return hallazgo(tipo="inconsistencia_laminas", **LAMINA,
                    explicacion="La lámina dice 15 cm y las EETT 20 cm.", **kw)


def test_cifra_de_otro_documento_sin_su_cita_es_huerfana(h):
    with pytest.raises(ErrorHerramienta, match="citas_adicionales"):
        h("hallazgo_registrar", conflicto(citas_adicionales=[]))


def test_conflicto_entre_documentos_con_ambas_citas_se_acepta(h):
    r = json.loads(h("hallazgo_registrar", conflicto(citas_adicionales=[EETT_20])))
    guardado = h.registro.hallazgos("C01")[0]
    assert r["hallazgo_id"] == guardado["hallazgo_id"] == "H-001"
    assert guardado["citas_adicionales"] == [{**EETT_20, "pagina_indicada": 5}]


def test_cita_adicional_inventada_se_rechaza(h):
    falsa = {**EETT_20, "cita_textual": "La losa tendrá un espesor de 25 cm en toda su"}
    with pytest.raises(ErrorHerramienta, match="cita adicional 1"):
        h("hallazgo_registrar", conflicto(citas_adicionales=[falsa]))
    assert h.registro.intentos("C01")[-1]["motivo"] == "cita"


def test_cita_adicional_con_pagina_vecina_se_corrige(h):
    r = json.loads(h("hallazgo_registrar", conflicto(citas_adicionales=[{**EETT_20, "pagina": 4}])))
    assert "ET-01" in r["nota"] and h.registro.hallazgos("C01")[0]["citas_adicionales"][0]["pagina"] == 5


@pytest.mark.parametrize("adicionales,motivo", [
    ([EETT_20] * 4, "Máximo 3"),
    ([LAMINA], "repetidas"),
    ([{**EETT_20, "doc_id": "XX-99"}], "Cita adicional 1"),
])
def test_citas_adicionales_mal_formadas(h, adicionales, motivo):
    with pytest.raises(ErrorHerramienta, match=motivo):
        h("hallazgo_registrar", conflicto(citas_adicionales=adicionales))
    assert h.registro.intentos("C01")[-1]["motivo"].startswith("previo:")


def test_no_se_ensucia_la_entrada_del_modelo(h):
    entrada = conflicto(citas_adicionales=[dict(EETT_20)])
    h("hallazgo_registrar", entrada)
    assert entrada["citas_adicionales"] == [EETT_20]


def test_base_antigua_sin_columna_se_migra():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE hallazgos (hallazgo_id TEXT, caso_id TEXT, modulo TEXT, tipo TEXT, "
               "severidad TEXT, doc_id TEXT, pagina INTEGER, pagina_indicada INTEGER, "
               "cita_textual TEXT, explicacion TEXT, calculo_ids TEXT, candidato_id TEXT, "
               "estado TEXT DEFAULT 'pendiente', PRIMARY KEY (caso_id, hallazgo_id))")
    db.execute("INSERT INTO hallazgos (hallazgo_id, caso_id, modulo, tipo, severidad, doc_id, "
               "pagina, cita_textual) VALUES ('H-001','C01','C','x','alta','ET-01',1,'c')")
    assert Registro(db).hallazgos("C01")[0]["citas_adicionales"] == []


def test_entrada_sin_campo_requerido_explica_cual(h):
    with pytest.raises(ErrorHerramienta, match="Faltan campos.*doc_id, max_resultados"):
        h("docs_buscar", {"consulta": "losa"})


def test_el_modelo_solo_ve_herramientas_implementadas():
    from agente.contexto.armado import herramientas_disponibles
    from agente.herramientas.catalogo import CATALOGO
    nombres = [x["name"] for x in herramientas_disponibles()]
    assert nombres == [x["name"] for x in CATALOGO if x["name"] in nombres]       # orden fijo
    assert all(hasattr(Herramientas, f"_{n}") for n in nombres)
    texto = json.dumps(herramientas_disponibles(), ensure_ascii=False)
    for ausente in {x["name"] for x in CATALOGO} - set(nombres):
        assert ausente not in texto, f"una descripción manda a {ausente}, que no existe aún"


def test_docs_leer_pagina_deduplica_y_rechaza_bool(h):
    pags = json.loads(h("docs_leer_pagina", {"doc_id": "ET-01", "paginas": [6, 6, 5]}))
    assert [p["pagina"] for p in pags] == [6, 5]
    with pytest.raises(ErrorHerramienta, match="número entero"):
        h("docs_leer_pagina", {"doc_id": "ET-01", "paginas": [True]})
    with pytest.raises(ErrorHerramienta, match="entre 1 y 20"):
        h("docs_buscar", {"consulta": "losa", "doc_id": None, "max_resultados": True})


def test_itemizado_ver_resumen_incluye_subtotales_y_calculo_id(h):
    r = json.loads(h("itemizado_ver", {"codigo": None, "capitulo": None}))
    assert r["calculo_id"].startswith("it-")
    caps = {c["codigo"]: c for c in r["capitulos"]}
    assert caps["4"]["n_partidas"] == 3
    assert caps["4"]["subtotal"] == "64930000"
    assert r["total_general"] == "146564000"


def test_docs_buscar_avisa_coincidencia_parcial(h):
    r = json.loads(h("docs_buscar", {"consulta": "120 m³", "doc_id": None, "max_resultados": 5}))
    assert r["resultados"][0]["coincidencia"] == "ampliada" and "m3" in r["resultados"][0]["fragmento"]
    r = json.loads(h("docs_buscar", {"consulta": "hormigón zeppelin", "doc_id": None, "max_resultados": 5}))
    assert r["resultados"] and r["resultados"][0]["coincidencia"] == "parcial"
    assert "parciales" in r["nota"]


def test_dato_validar_calcula_y_guarda_calculo_id(h):
    r = json.loads(h("dato_validar", {"campo": "todo"}))
    assert r["calculo_id"].startswith("val-")
    codigos = {b["codigo"] for b in r["banderas"]}
    assert "monto_redondeado" in codigos
    assert "tipo_licitacion_fuera_entrenamiento" in codigos
    assert r["calculo_id"] in h.registro.calculos("C01", [r["calculo_id"]])
    with pytest.raises(ErrorHerramienta, match="no válido"):
        h("dato_validar", {"campo": "otro"})


# --- Regresiones de hallazgos medios (auditoría 10×10) -------------------------------------
@pytest.mark.parametrize("cambio,mensaje", [
    ({"modulo": "Z"}, "modulo"),
    ({"severidad": "extrema"}, "severidad"),
    ({"explicacion": "   "}, "explicación"),
    ({"pagina": 0}, "pagina"),
    ({"pagina": 99}, "no existe la página"),
    ({"modulo": None}, "modulo"),
    ({"calculo_ids": "it-1"}, "calculo_ids"),
    ({"citas_adicionales": [{"doc_id": "BA-01"}]}, "Cita adicional 1"),
])
def test_hallazgo_con_entrada_invalida_se_rechaza(h, cambio, mensaje):
    """A01-09 / A06-09: enums, tipos y páginas se validan con un error accionable."""
    with pytest.raises(ErrorHerramienta, match=mensaje):
        h("hallazgo_registrar", hallazgo(**cambio))
    assert h.registro.hallazgos("C01") == []


def test_descartar_y_buscar_con_tipos_invalidos(h):
    """A06-09 / A07-11: motivo o consulta que no son texto no revientan con AttributeError."""
    cid = h.registro.db.execute("SELECT candidato_id FROM candidatos LIMIT 1").fetchone()[0]
    with pytest.raises(ErrorHerramienta, match="motivo"):
        h("candidato_descartar", {"candidato_id": cid, "motivo": None})
    for consulta in (None, 5, ["a"], " "):
        with pytest.raises(ErrorHerramienta, match="consulta"):
            h("docs_buscar", {"consulta": consulta, "doc_id": None, "max_resultados": 5})


def test_hallazgos_devuelve_calculo_ids_como_lista(h):
    """A01-05 / A05-15 / A06-13."""
    cid = json.loads(h("itemizado_ver", {"codigo": "4.2.1", "capitulo": None}))["calculo_id"]
    h("hallazgo_registrar", hallazgo(calculo_ids=[cid]))
    assert h.registro.hallazgos("C01")[0]["calculo_ids"] == [cid]


def test_calculo_id_de_otro_caso_no_se_reutiliza():
    """A06-11: si el id ya existe en otro caso, se genera otro y queda en este caso."""
    reg = Registro(sqlite3.connect(":memory:"))
    a = reg.guardar_calculo("C_OTRO", "x", {"k": 1}, {"v": 1}, "it")
    # Simula la colisión: el id que tocaría a C_NUEVO ya está ocupado por C_OTRO.
    import hashlib
    base = json.dumps(["C_NUEVO", "x", {"k": 1}], sort_keys=True, ensure_ascii=False)
    choque = f"it-{hashlib.sha256(base.encode()).hexdigest()[:6]}"
    reg.db.execute("UPDATE calculos SET calculo_id=? WHERE calculo_id=?", (choque, a))
    b = reg.guardar_calculo("C_NUEVO", "x", {"k": 1}, {"v": 1}, "it")
    assert b != choque and reg.calculos("C_NUEVO", [b]) == {b: '{"v": 1}'}
