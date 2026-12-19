"""Regresiones de los hallazgos medios y bajos de la auditoría 10×10 (2026-12-19)."""
import hashlib
import json
import sqlite3
import zipfile

import pytest

from agente.ingesta.docx import paginas_docx
from agente.ingesta.indice import Indice
from agente.ingesta.pii import TablaPII, borrar_pii, encontrar_pii
from agente.ingesta.planillas import leer_itemizado
from agente.verificacion.citas import cita_en_texto
from agente.verificacion.numeros import huerfanos


# --- A06-08: números huérfanos -----------------------------------------------------------
def test_cifras_chicas_con_unidad_se_exigen():
    assert huerfanos("Garantía 10% y multa 5% u 8 UF.", ["Presupuesto $100.000.000"]) == ["10", "5", "8"]
    assert huerfanos("en 2 documentos y 3 partidas", []) == []


def test_redondeo_a_un_decimal_se_acepta_pero_no_otro():
    assert huerfanos("Aumento 8,1%.", ['{"delta_pct": 8.06}']) == []
    assert huerfanos("Aumento 8,3%.", ['{"delta_pct": 8.06}']) == ["8.3"]


def test_codigos_y_fechas_equivalentes_no_son_huerfanos():
    fuente = ['{"cierre": "2026-12-18T15:00:00"}']
    assert huerfanos("Cierre 18/12/2026, licitación 1388974-34-L126, BIP 30123456-0", fuente) == []
    assert huerfanos("Cierre 19/12/2026", fuente) == ["2026-12-19"]


# --- A06-10: citas con tipografía ---------------------------------------------------------
@pytest.mark.parametrize("pagina,cita", [
    ('El “Mandante” exigirá “garantía”.', 'El "Mandante" exigirá "garantía".'),
    ("cons\u00adtruc\u00adción de obras", "construcción de obras"),
    ("Art. 5 — Plazo — 10 días", "Art. 5 - Plazo - 10 días"),
    ("La edifi-\r\ncación será de dos pisos", "La edificación será de dos pisos"),
])
def test_cita_fiel_con_tipografia(pagina, cita):
    assert cita_en_texto(pagina, cita)


# --- A07-03: PII ------------------------------------------------------------------------
def test_telefonos_fijos_rut_con_espacios_y_nombres_en_mayusculas():
    tipos = [t for t, _ in encontrar_pii(
        "Fono +56 2 2345 6789, +56 41 234 5678, +56 (9) 8765 4321, RUT 12.345.678 - 9")]
    assert tipos.count("TELEFONO") == 3 and tipos.count("RUT") == 1
    limpio = borrar_pii("Inspector Fiscal: MARÍA ELENA SOTO RAMÍREZ | Firma: Representante Legal "
                        "del Oferente | Responsable: Juan Soto de la Fuente", TablaPII())
    assert "MARÍA" not in limpio and "Fuente" not in limpio
    assert "Firma: Representante Legal" in limpio


# --- A07-07: itemizado en varias hojas ------------------------------------------------------
def test_itemizado_en_varias_hojas(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    for i, (titulo, fila) in enumerate([("Cap 1", ["1.1", "Excavacion", "m3", 100, 5000]),
                                        ("Cap 2", ["2.1", "Asfalto", "m2", 500, 28000]),
                                        ("APU", ["2.1", "Asfalto (análisis)", "m2", 1, 28000])]):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = titulo
        ws.append(["Item", "Descripcion", "Unidad", "Cantidad", "Precio Unitario"])
        ws.append(fila)
    wb.save(tmp_path / "multi.xlsx")
    partidas = leer_itemizado(tmp_path / "multi.xlsx")
    assert [p["codigo"] for p in partidas] == ["1.1", "2.1"]
    assert [p["orden"] for p in partidas] == [0, 1]


# --- A07-08: DOCX -----------------------------------------------------------------------
def test_docx_tablas_anidadas_sdt_encabezados_y_saltos(tmp_path):
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (f'<w:document xmlns:w="{W}"><w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Ext</w:t></w:r></w:p>'
           '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>ANIDADA</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:tc></w:tr></w:tbl>'
           '<w:sdt><w:sdtContent><w:p><w:r><w:t>EN_SDT</w:t></w:r></w:p></w:sdtContent></w:sdt>'
           '<w:p><w:r><w:t>FIN_PAGINA_1</w:t><w:br w:type="page"/><w:t>INICIO_PAGINA_2</w:t></w:r></w:p>'
           '</w:body></w:document>')
    f = tmp_path / "a.docx"
    with zipfile.ZipFile(f, "w") as zf:
        zf.writestr("word/document.xml", xml)
        zf.writestr("word/header1.xml", f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>HEADER</w:t></w:r></w:p></w:hdr>')
    pags = paginas_docx(f)
    assert len(pags) == 2
    for t in ("HEADER", "Ext", "ANIDADA", "EN_SDT", "FIN_PAGINA_1"):
        assert t in pags[0]["texto"]
    assert pags[1]["texto"] == "INICIO_PAGINA_2"


# --- A07-14: ingesta atómica ---------------------------------------------------------------
def test_ingesta_que_falla_no_deja_la_base_a_medias(tmp_path):
    def foto(docs):
        (tmp_path / "licitacion.json").write_text(json.dumps({"codigo": "C", "documentos": docs}))

    def doc(doc_id, texto, sha=None):
        f = tmp_path / f"{doc_id}.docx"
        W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        with zipfile.ZipFile(f, "w") as zf:
            zf.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body><w:p><w:r>'
                                             f'<w:t>{texto}</w:t></w:r></w:p></w:body></w:document>')
        return {"doc_id": doc_id, "archivo": f.name, "tipo": "otro",
                "sha256": sha or hashlib.sha256(f.read_bytes()).hexdigest()}

    db = sqlite3.connect(":memory:")
    ind = Indice(db, ocr=(None, None))
    foto([doc("BA-01", "version uno")])
    ind.ingerir_foto("C", tmp_path)
    foto([doc("BA-01", "version dos"), doc("OT-01", "x", sha="0" * 64)])
    with pytest.raises(ValueError):
        ind.ingerir_foto("C", tmp_path)
    assert not db.in_transaction
    assert "version uno" in ind.pagina("C", "BA-01", 1)


# --- Admisibilidad y validación ---------------------------------------------------------
from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402

from agente.reglas.admisibilidad import _fecha, _num, revisar_admisibilidad  # noqa: E402
from agente.reglas.validacion import _fecha_dt, validar_datos  # noqa: E402
from agente.verificacion.citas import verificar_cita  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
C01 = RAIZ / "evals" / "casos" / "C01" / "foto"
FOTOS = RAIZ / "fotos"


def _idx(caso, carpeta):
    idx = Indice(sqlite3.connect(":memory:"), ocr=(None, None))
    idx.ingerir_foto(caso, carpeta)
    return idx


def test_garantia_que_vence_antes_del_cierre_y_oferta_cero_fallan():
    """A05-13."""
    idx = _idx("C01", C01)
    r = revisar_admisibilidad(idx, "C01", {"garantia_seriedad": {"monto_clp": 4_500_000,
                                                                  "vencimiento": "2026-12-20"}},
                              hoy=date(2026, 12, 19))
    venc = next(c for c in r["chequeos_oferta"] if c["chequeo"] == "garantia_seriedad_vencimiento")
    assert venc["estado"] == "falla"
    for total in (0, -500):
        r = revisar_admisibilidad(idx, "C01", {"oferta_total_clp": total}, hoy=date(2026, 12, 19))
        assert next(c for c in r["chequeos_oferta"]
                    if c["chequeo"] == "oferta_sobre_presupuesto")["estado"] == "falla"


def test_zonas_horarias_y_fechas_chilenas():
    """A05-14."""
    ok = validar_datos({"fechas": {"publicacion": "2026-12-10T23:00:00Z",
                                   "cierre_foro": "2026-12-10T21:00:00-03:00"}}, "fechas")
    assert ok["ok"]
    mal = validar_datos({"fechas": {"publicacion": "2026-12-10T23:00:00-03:00",
                                    "cierre_foro": "2026-12-11T01:00:00Z"}}, "fechas")
    assert not mal["ok"]
    assert _fecha_dt("21/12/2026").day == 21 and _fecha_dt("21-12-2026 19:55:00").hour == 19
    assert _fecha("21-12-2026") == _fecha("21/12/2026") == date(2026, 12, 21)
    assert _num(True) is None and _num("$2.817.000 CLP") == 2_817_000
    assert _num("2.817.000.-") == 2_817_000 and _num("-2.817.000") == -2_817_000


def test_citas_de_admisibilidad_pasan_f4():
    """A05-16: ninguna cita de bases queda bajo el largo mínimo del verificador."""
    db = sqlite3.connect(":memory:")
    idx = Indice(db, ocr=(None, None))
    idx._guardar_paginas("T", {"doc_id": "BA-01", "tipo": "bases_administrativas", "archivo": "BA-01.pdf"},
                         "f", [{"pagina": 1, "texto": "Anexo 1.\nInadmisible.\nOtra línea más.\n",
                                "requiere_ocr": False}])
    db.execute("INSERT INTO licitaciones VALUES (?,?)", ("T", json.dumps({"codigo": "T", "documentos": []})))
    r = revisar_admisibilidad(idx, "T", hoy=date(2026, 12, 19))
    citas = [c for req in r["requisitos"] for c in req["citas_bases"]]
    assert citas
    for c in citas:
        assert verificar_cita(lambda p: idx.pagina("T", "BA-01", p), 1, 1, c["cita"]) == 1, c


def test_bases_dentro_de_resolucion_se_usan():
    """A01-06: sin documento marcado como bases, se buscan en la resolución (tipo «otro»)."""
    db = sqlite3.connect(":memory:")
    idx = Indice(db, ocr=(None, None))
    idx._guardar_paginas("R", {"doc_id": "OT-01", "tipo": "otro", "archivo": "OT-01.pdf"}, "f", [
        {"pagina": 1, "texto": "RESOLUCIÓN EXENTA N° 319. Apruébense las bases administrativas.\n"
                               "La garantía de seriedad de la oferta tendrá vigencia de 90 días.\n"
                               "Serán declaradas inadmisibles las ofertas que no acompañen el Anexo N° 3.",
         "requiere_ocr": False}])
    db.execute("INSERT INTO licitaciones VALUES (?,?)", ("R", json.dumps({"codigo": "R", "documentos": []})))
    r = revisar_admisibilidad(idx, "R", {"oferta_total_clp": 1}, hoy=date(2026, 12, 19))
    assert r["fuentes"]["bases_en_otros_documentos"] == ["OT-01"]
    req = {x["id"]: x for x in r["requisitos"]}
    assert req["garantia_seriedad"]["vigencia_minima_dias_bases"] == 90
    assert req["causales_inadmisibilidad"]["citas_bases"][0]["doc_id"] == "OT-01"
    assert "sin bases administrativas" not in r["resumen"]["motivos_no_lista"]


@pytest.mark.skipif(not (FOTOS / "3296-30-LP26").is_dir() or not (FOTOS / "1388974-34-L126").is_dir(),
                    reason="fotos reales no descargadas")
def test_entrega_de_garantia_y_clausulas_de_la_ficha():
    """A05-17."""
    r1 = revisar_admisibilidad(_idx("3296-30-LP26", FOTOS / "3296-30-LP26"), "3296-30-LP26",
                               {"garantia_seriedad": {"monto_clp": 1}}, hoy=date(2026, 12, 19))
    seriedad = next(x for x in r1["requisitos"] if x["id"] == "garantia_seriedad")
    assert seriedad["entrega_fisica"][0]["fecha"].startswith("2026-12-21T13:00")
    assert any(c["chequeo"] == "garantia_seriedad_entrega" for c in r1["chequeos_oferta"])
    r2 = revisar_admisibilidad(_idx("1388974-34-L126", FOTOS / "1388974-34-L126"), "1388974-34-L126",
                               hoy=date(2026, 12, 19))
    assert next(x for x in r2["requisitos"] if x["id"] == "causales_inadmisibilidad")["encontrado"]


# --- Presupuesto y riesgo -----------------------------------------------------------------
from agente.reglas import presupuesto as pres  # noqa: E402
from agente.reglas import riesgo_hibrido as rh  # noqa: E402


def test_presupuesto_anterior_a_2017_usa_el_general_empalmado():
    """A03-04: 2015-01 se acota a 2017-01 del general, no a 2019-01 de la división."""
    a = pres.actualizar_presupuesto_global(100_000_000, "2015-01", "2026-10", division="42")
    b = pres.actualizar_presupuesto_global(100_000_000, "2017-01", "2026-10", division="42")
    assert a["factor"] == b["factor"]


def test_fechas_en_espanol_despues_de_2026_y_dias_imposibles():
    """A03-05."""
    assert pres.normalizar_anio_mes("marzo 2027")[0] == "2027-03"
    assert pres.normalizar_anio_mes("enero 2016")[0] == "2016-01"
    for f in ("2024-02-30", "32-03-2024", "2024-02-99"):
        with pytest.raises(ValueError):
            pres.normalizar_anio_mes(f)


def test_cada_palabra_clave_ipmic_clasifica_en_su_grupo():
    """A03-10: ninguna palabra clave queda tapada por una más genérica de otro grupo."""
    datos = pres.cargar_ipmic()
    for grupo, palabras in pres.REGLAS_GRUPOS_IPMIC:
        if grupo not in datos["grupos"]:
            continue
        for kw in palabras:
            assert pres.clasificar_partida_ipmic(kw)["codigo_serie"] == grupo, kw


def test_canasta_pre_2019_usa_clave_general():
    """A03-10: antes del desglose la canasta dice general:general, no division:general."""
    r = pres.actualizar_itemizado([{"codigo": "1.1", "descripcion": "Hormigón G25", "cantidad": "100",
                                    "precio_unitario": "100000"}], "2018-06", "2026-10")
    cob = r["cobertura_clasificacion"]
    assert "division:general" not in cob["pesos_canasta"]
    assert cob["n_por_general"] == 1 and cob["n_por_division"] == 0


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), 0.0, -0.5])
def test_logits_o1_rechazan_nan_cero_y_negativos(valor):
    """A04-01."""
    with pytest.raises(ValueError):
        rh.evaluar_desierta_brecha_o1("1369-30-O126", 5e8, valor)
    with pytest.raises(ValueError):
        rh.estimar_prob_ganar(valor)
    with pytest.raises(ValueError):
        rh.evaluar_desierta_mercado_o1("1369-30-O126", 5e8, 1.3, valor)


def test_costo_supuesto_se_marca_y_la_grilla_cubre_costos_altos():
    """A04-05."""
    r = rh.evaluar_riesgo_hibrido(5e8, n_iteraciones=300)
    assert r["parametros_simulacion"]["costo_base_es_supuesto"] is True
    assert any("costo base es un supuesto" in a for a in r["advertencias"])
    r = rh.evaluar_riesgo_hibrido(5e8, costo_estimado_clp=6.5e8, n_iteraciones=300)
    assert r["parametros_simulacion"]["costo_base_es_supuesto"] is False
    razones = [c["razon_sobre_presupuesto_actualizado"] for c in r["curva_valor_esperado"]]
    assert max(razones) > 1.3


def test_datos_de_mercado_invalidos_no_entran_a_la_simulacion():
    """A04-09 / A04-06."""
    r = rh.evaluar_riesgo_hibrido(5e8, datos_mercado={
        "macro": {"estado": "ok", "costo_financiero_referencia": {"tasa_anual_estimada_pct": -100.0}},
        "comparables_recientes": {"resumen": {"n_con_brecha": 5, "brecha_mediana_adjudicado_sobre_presupuesto": 1.2,
                                              "competencia_mediana_oferentes": -2, "n_con_competencia": 5}}},
        n_iteraciones=300)
    ps = r["parametros_simulacion"]
    assert ps["n_competidores_esperados"] >= 1 and ps["tasa_financiera_anual_pct"] is None
    assert any("tasa financiera" in a for a in r["advertencias"])
    with pytest.raises(ValueError):
        rh.evaluar_riesgo_hibrido(5e8, n_competidores=float("inf"), n_iteraciones=100)


def test_clasificacion_mop_compartida():
    """A04-11: la consulta clasifica igual que la construcción de la referencia."""
    from agente.datos.clasificacion_mop import clasificar_direccion, clasificar_tipo_obra
    r = pres._buscar_referencia_mop({"tipo_mandante": "MOP", "mandante": "DOH Biobío", "unidad_compra": "DOH",
                                     "nombre": "Pista de aterrizaje y Comisaría"})
    assert (r["direccion_detectada"], r["tipo_obra_detectado"]) == ("Obras Hidráulicas", "aeroportuaria")
    assert clasificar_direccion("Dirección de Obras Portuarias", "") == "Obras Portuarias"
    assert clasificar_direccion("ADAPTACIÓN MOP", "") == "Otra MOP"
    assert clasificar_tipo_obra("Jardín Infantil Los Pinos") == "edificacion"


# --- Router y plan --------------------------------------------------------------------------
from agente.router import MOTIVO_SIMULACION_DIRECTA, clasificar_rapido, plan_ejecucion  # noqa: E402
from agente.tipos import DecisionRuta  # noqa: E402


def _sin_relleno(plan):
    for p in plan["pasos"]:
        for v in p["argumentos"].values():
            assert not (isinstance(v, str) and v.startswith("<")), p
            assert not (isinstance(v, list) and any(isinstance(x, str) and x.startswith("<") for x in v)), p


def test_varios_codigos_mp_se_avisan():
    """A02-04."""
    r = clasificar_rapido("Entre 6-36-LP26, 3296-30-LP26 y 1388974-34-L126 cuál conviene")
    assert r.codigo_mp == "6-36-LP26" and r.codigos_mp == ["6-36-LP26", "3296-30-LP26", "1388974-34-L126"]
    assert "3 licitaciones" in plan_ejecucion(r)["aviso"]


def test_simulacion_sin_monto_pregunta_en_vez_de_rellenar():
    """A02-06."""
    r = DecisionRuta(condicion="condicion_1_vida_proyecto", necesita_aclaracion=False, pregunta_usuario=None,
                     modo="ofertante", codigo_mp=None, codigo_bip=None, consulta_proyecto="obra",
                     dato_solicitado=None, fuentes=[], motivo=MOTIVO_SIMULACION_DIRECTA, monto_clp=None,
                     institucion="MOP")
    plan = plan_ejecucion(r)
    assert plan["accion"] == "preguntar_usuario" and "presupuesto" in plan["pregunta"]


def test_monto_en_uf_trae_la_uf_primero_y_sin_relleno():
    """A02-06 / A02-14."""
    plan = plan_ejecucion(clasificar_rapido("¿Conviene ofertar una obra MOP de 20.000 UF en Biobío?"))
    _sin_relleno(plan)
    assert plan["pasos"][0]["herramienta"] == "mercado_consultar"
    pres_ = next(p for p in plan["pasos"] if p["herramienta"] == "presupuesto_actualizar")
    assert pres_["argumentos"]["monto_clp"] is None and "UF" in pres_["completar"]["monto_clp"]


@pytest.mark.parametrize("pedido", [
    "¿Vale la pena ofertar en la licitación 6-36-LP26?",
    "Busca obras de pavimentación publicadas en Los Lagos y dime si conviene ofertar",
    "Historia del puente Industrial y si conviene ofertar",
])
def test_planes_sin_textos_de_relleno(pedido):
    """A02-14."""
    _sin_relleno(plan_ejecucion(clasificar_rapido(pedido)))


def test_pedido_que_solo_nombra_al_mandante_pide_aclaracion():
    """A02-10."""
    r = clasificar_rapido("Quiero ofertar a una obra del MOP")
    assert r.necesita_aclaracion and r.consulta_proyecto is None
    assert clasificar_rapido("Licitación municipal de 500 millones en Ñuble, ¿conviene ofertar?").institucion == "Otra"


def test_entradas_limite_del_router():
    """A02-12."""
    plan = plan_ejecucion(clasificar_rapido("hola", ["a", "b"]))
    assert plan["accion"] == "sin_identificador" and plan["pasos"][0]["herramienta"] == "casos_listar"
    assert clasificar_rapido(None).necesita_aclaracion
    assert clasificar_rapido("hola", "6-36-LP26").codigo_mp == "6-36-LP26"


def test_sesion_valida_tipos_de_enrutar(tmp_path):
    """A02-12: tipos inválidos dan un error accionable, no un error interno."""
    from conector.servidor import ejecutar
    from conector.sesion import Sesion
    s = Sesion(tmp_path / "t.sqlite", ocr=(None, None))
    texto, es_error = ejecutar(s, "pedido_enrutar", {"consulta": 123})
    assert es_error and "consulta" in texto and "interno" not in texto
    texto, es_error = ejecutar(s, "pedido_enrutar", {"consulta": "hola", "aclaraciones": "6-36-LP26"})
    assert not es_error and "6-36-LP26" in texto


# --- Ediciones de Gemini adoptadas (A04-04, A10-04) -------------------------------------------
def test_m7_rechaza_montos_invalidos_y_tolera_moneda_none():
    """A04-04."""
    from modelos.riesgo_desierta.predecir import predecir_riesgo
    for monto in (float("nan"), float("inf"), -1000, True):
        with pytest.raises(ValueError):
            predecir_riesgo("1019-86-LE24", monto)
    r = predecir_riesgo("1019-86-LE24", 45e6, moneda=None)
    assert 0 < r.probabilidad < 1


def test_metricas_toleran_citas_adicionales_none():
    """A10-04."""
    from evals.metricas import _citas
    h = {"doc_id": "BA-01", "pagina": 1, "cita_textual": "x", "citas_adicionales": None}
    assert len(_citas(h)) == 1


def test_pii_fijos_y_rut_espaciado_con_rotulo_sin_tocar_montos():
    """A07-03: fijo sin +56 tras «Fono», RUT con espacios tras «RUT», nombre en mayúsculas."""
    from agente.ingesta.pii import TablaPII, borrar_pii, encontrar_pii_en, tapar_contactos
    assert encontrar_pii_en("fono (41) 234 5678") == [("TELEFONO", "(41) 234 5678")]
    assert encontrar_pii_en("Teléfono: 2 2345 6789") == [("TELEFONO", "2 2345 6789")]
    assert encontrar_pii_en("RUT 12 345 678-5") == [("RUT", "12 345 678-5")]
    assert encontrar_pii_en("Fono +56 2 2345 6789") == [("TELEFONO", "+56 2 2345 6789")]
    for monto in ("Monto 12 345 678", "Cantidad 234 5678 m3", "Partida 2 2345 6789"):
        assert encontrar_pii_en(monto) == []
    assert tapar_contactos("RUT 12 345 678-5, fono (41) 234 5678") == "RUT [rut], fono [teléfono]"
    t = borrar_pii("Inspector Fiscal: JUAN PÉREZ SOTO, tel. 9 8765 4321", TablaPII())
    assert "JUAN" not in t and "8765" not in t and "[PERSONA_1]" in t and "tel. [TELEFONO_1]" in t


def test_medir_bip_cli_ayuda_y_argumento_invalido(capsys):
    """A09-11: --help y un argumento no numérico salen por argparse, sin traceback."""
    from evals.medir_bip import _args
    with pytest.raises(SystemExit) as ayuda:
        _args(["--help"])
    assert ayuda.value.code == 0
    for malo in (["abc"], ["-3"]):
        with pytest.raises(SystemExit) as e:
            _args(malo)
        assert e.value.code == 2
    assert _args([]).n == 0 and _args(["5"]).n == 5
