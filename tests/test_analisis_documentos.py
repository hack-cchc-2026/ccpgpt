"""Mapa, temas y búsqueda sobre documentos que no siguen una plantilla."""
import json
import sqlite3

import pymupdf
import pytest

from agente.ciclo import ErrorHerramienta
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.estructura import paginas_indice, plano, secciones, tipo_por_contenido
from agente.ingesta.indice import Indice
from agente.ingesta.terminos import equivalentes
from agente.reglas.temas import TEMAS, ubicar
from agente.verificacion.citas import cita_en_texto
from tests.test_herramientas import FOTO_C01

# Formas reales de titular, vistas en bases de distintos mandantes.
TITULOS = {
    "numero_en_otra_linea": "15.\nMULTAS\n",
    "con_letra": "A.19. MULTAS\n",
    "numerado": "45.3. MULTAS POR ATRASO\n",
    "articulo": "ARTÍCULO 12: MULTAS\n",
    "romano": "IX. MULTAS\n",
    "minusculas": "7.2 Multas y sanciones\n",
}
CLAUSULA = "Por cada día de atraso se aplicará al contratista\nuna multa de 1/1000 del valor neto del contrato.\n"


def doc(*paginas, tipo="bases_administrativas", doc_id="BA-01"):
    return {"doc_id": doc_id, "tipo": tipo, "paginas": list(enumerate(paginas, 1))}


@pytest.mark.parametrize("titulo", TITULOS.values(), ids=TITULOS)
def test_ubica_el_tema_con_cualquier_forma_de_titular(titulo):
    d = doc("Portada de la licitación\n", "Texto previo del contrato.\n" + titulo + CLAUSULA)
    m = ubicar([d])["multas"]
    assert m["estado"] == "encontrado" and m["paginas"] == {"BA-01": [2]}
    assert "1/1000" in m["pasajes"][0]["texto"] and "seccion" in m["pasajes"][0]


def test_la_clausula_gana_a_las_menciones_y_al_indice():
    indice = "ÍNDICE\n" + "\n".join(f"{i}. {t} ......... {i}" for i, t in enumerate(
        ["GARANTÍAS", "PLAZOS", "MULTAS", "SEGUROS", "RECEPCIÓN"], 1))
    relleno = "El saldo se pagará descontadas las multas que correspondan.\n"
    d = doc(indice, relleno, relleno + "Otro párrafo.\n", "3. MULTAS\n" + CLAUSULA)
    m = ubicar([d])["multas"]
    assert m["pasajes"][0]["pagina"] == 4 and 1 not in m["paginas"]["BA-01"]
    assert paginas_indice(d["paginas"]) == {1}


def test_estados_del_tema():
    r = ubicar([doc("El contrato se pagará restando las retenciones y lo que corresponda.\n"
                    "La oferta es a suma alzada, sin reajustes de ninguna especie.\n")])
    assert r["retenciones"]["estado"] == "solo_mencion"
    assert r["reajuste"]["estado"] == "encontrado"            # negarlo también es regularlo
    assert r["garantia_seriedad"] == {"nombre": TEMAS["garantia_seriedad"][0], "estado": "no_encontrado",
                                      "menciones": 0, "paginas": {}, "pasajes": []}


def test_encabezado_repetido_no_es_seccion():
    paginas = [f"BASES ADMINISTRATIVAS ESPECIALES\n{n}. CAPITULO {t}\nTexto corriente de la página.\n"
               for n, t in enumerate(["ALFA", "BETA", "GAMA", "DELTA", "SIGMA"], 1)]
    titulos = [s["titulo"] for s in secciones(list(enumerate(paginas, 1)))]
    assert titulos == ["CAPITULO ALFA", "CAPITULO BETA", "CAPITULO GAMA", "CAPITULO DELTA", "CAPITULO SIGMA"]


def test_no_toma_por_titulo_paginas_unidades_ni_cifras():
    assert secciones([(1, "37\n10 UTM\n50 puntos.\nN°69.070.400-5.\n1. Si el contratista no asiste a la entrega del "
                          "terreno en la fecha fijada por la inspección,\n")]) == []


def test_plano_conserva_posiciones():
    s = "Garantía Nº 5 «ñandú» … 5 m² ½"
    assert len(plano(s)) == len(s) and plano("GARANTÍA") == "garantia"


BASES = ("BASES ADMINISTRATIVAS\nLas ofertas deberán incluir garantía de seriedad de la oferta. La apertura de las ofertas y la "
         "adjudicación se harán en el portal. Criterios de evaluación: precio. Las ofertas fuera de bases se rechazan. "
         "Habrá multas. Las consultas y respuestas se harán por el foro.\n")
EETT = ("ESPECIFICACIONES TÉCNICAS\nInstalación de faenas. Hormigón G25 según NCh 170, espesor 15 cm. Se consulta "
        "revestimiento cerámico y pavimento de hormigón. Suministro e instalación de cubierta de zinc, con todos sus remates y fijaciones.\n")


def test_tipo_por_contenido():
    assert tipo_por_contenido([(1, BASES)]) == "bases_administrativas"
    assert tipo_por_contenido([(1, EETT)]) == "eett"
    assert tipo_por_contenido([(1, "INFORME COMISIÓN EVALUADORA\nPuntaje final de cada oferente. " + BASES[40:])]) \
        == "informe_evaluacion"
    assert tipo_por_contenido([(1, "RESPUESTAS A CONSULTAS\n1. ¿Cuál es el plazo? Respuesta: 90 días corridos. " * 5)]) \
        == "aclaraciones"
    assert tipo_por_contenido([(1, "Carta sin relación con nada en particular. " * 10)]) is None
    assert tipo_por_contenido([(1, "")]) is None


def _foto(tmp_path, documentos):
    """documentos: {doc_id: (tipo, [texto por página])} -> carpeta de foto con PDF reales."""
    import hashlib
    lista = []
    for doc_id, (tipo, paginas) in documentos.items():
        pdf = pymupdf.open()
        for t in paginas:
            pdf.new_page().insert_textbox((40, 40, 560, 800), t, fontsize=10)
        ruta = tmp_path / f"{doc_id}.pdf"
        pdf.save(ruta)
        lista.append({"doc_id": doc_id, "tipo": tipo, "archivo": ruta.name,
                      "sha256": hashlib.sha256(ruta.read_bytes()).hexdigest()})
    (tmp_path / "licitacion.json").write_text(json.dumps({"codigo": "1-1-LP26", "documentos": lista}), encoding="utf-8")
    return tmp_path


def _abrir(foto, caso="T"):
    db = sqlite3.connect(":memory:")
    ix = Indice(db, ocr=(None, None), cache_ocr=None)
    ix.ingerir_foto(caso, foto)
    return Herramientas(caso, "ofertante", ix, Registro(db))


def test_documento_sin_nombre_util_se_usa_por_su_contenido(tmp_path):
    h = _abrir(_foto(tmp_path, {"OT-01": ("otro", [BASES, "3. MULTAS\n" + CLAUSULA]), "OT-02": ("otro", [EETT])}))
    docs = {d["doc_id"]: d for d in h.indice.documentos("T")}
    assert docs["OT-01"]["tipo"] == "bases_administrativas" and docs["OT-01"]["tipo_segun"] == "contenido"
    assert docs["OT-02"]["tipo"] == "eett"
    h.indice.db.execute("UPDATE documentos SET tipo_contenido=NULL")        # base indexada con la versión anterior
    assert {d["doc_id"]: d for d in h.indice.documentos("T")} == docs


def test_base_anterior_se_migra(tmp_path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE documentos (caso_id TEXT, doc_id TEXT, tipo TEXT, archivo TEXT, sha256 TEXT, "
               "n_paginas INTEGER, PRIMARY KEY (caso_id, doc_id))")
    db.execute("INSERT INTO documentos VALUES ('V','OT-01','otro','a.pdf','x',1)")
    ix = Indice(db, ocr=(None, None), cache_ocr=None)
    assert ix.documentos("V") == [{"doc_id": "OT-01", "tipo": "otro", "paginas": 1}]


@pytest.fixture
def c01():
    return _abrir(FOTO_C01, "C01")


def test_docs_mapa(c01):
    r = json.loads(c01("docs_mapa", {"doc_id": None}))
    docs = {d["doc_id"]: d for d in r["documentos"]}
    assert "p.3 4 GARANTÍAS" in docs["BA-01"]["secciones"] and docs["IT-01"]["secciones"] == []
    uno = json.loads(c01("docs_mapa", {"doc_id": "ET-01"}))["documentos"]
    assert [d["doc_id"] for d in uno] == ["ET-01"] and any("4.2.1" in s for s in uno[0]["secciones"])
    with pytest.raises(ErrorHerramienta, match="No existe el documento"):
        c01("docs_mapa", {"doc_id": "XX-99"})


def test_docs_temas_entrega_citas_que_pasan_f4(c01):
    r = json.loads(c01("docs_temas", {"temas": [], "fragmentos_por_tema": 3}))
    assert set(r["temas"]) | set(r["no_encontrados"]) == set(TEMAS)
    pasajes = [p for t in r["temas"].values() for p in t["pasajes"]]
    assert pasajes
    for p in pasajes:
        assert cita_en_texto(c01.indice.pagina("C01", p["doc_id"], p["pagina"]), p["texto"])


@pytest.mark.parametrize("entrada,mensaje", [
    ({"temas": ["inventado"], "fragmentos_por_tema": 2}, "Temas no válidos"),
    ({"temas": [], "fragmentos_por_tema": 0}, "entre 1 y 8"),
    ({"temas": [], "fragmentos_por_tema": True}, "entre 1 y 8"),
])
def test_docs_temas_rechaza(c01, entrada, mensaje):
    with pytest.raises(ErrorHerramienta, match=mensaje):
        c01("docs_temas", entrada)


def test_cobertura_muestra_lo_que_falto_leer(tmp_path):
    h = _abrir(_foto(tmp_path, {"BA-01": ("bases_administrativas", [BASES, "3. MULTAS\n" + CLAUSULA])}))
    antes = h.cobertura()
    assert antes["temas_sin_leer"]["multas"]["pagina"] == 2 and antes["paginas_leidas"] == 0
    assert TEMAS["anticipo"][0] in antes["temas_no_encontrados"]
    h("docs_leer_pagina", {"doc_id": "BA-01", "paginas": [2]})
    despues = h.cobertura()
    assert "multas" not in despues["temas_sin_leer"] and despues["paginas_leidas"] == 1


def test_documento_cambiado_vuelve_a_quedar_sin_leer(tmp_path):
    foto = _foto(tmp_path, {"BA-01": ("bases_administrativas", [BASES])})
    h = _abrir(foto)
    h("docs_leer_pagina", {"doc_id": "BA-01", "paginas": [1]})
    _foto(tmp_path, {"BA-01": ("bases_administrativas", [BASES + CLAUSULA])})
    h.indice.ingerir_foto("T", foto)
    assert h.indice.leidas("T") == set()


def test_buscar_con_plurales_y_sinonimos(tmp_path):
    h = _abrir(_foto(tmp_path, {"BA-01": ("bases_administrativas", [
        "La sanción por atraso será de 5 UTM diarias.\n", "Las multas se descuentan del estado de pago.\n"])}))
    r = json.loads(h("docs_buscar", {"consulta": "multa", "doc_id": None, "max_resultados": 5}))
    assert {(x["pagina"], x["coincidencia"]) for x in r["resultados"]} == {(1, "ampliada"), (2, "ampliada")}
    assert "sinónimo" in r["nota"]
    exacta = h.indice.buscar("T", "multas", None, 5)
    assert exacta[0] == {**exacta[0], "pagina": 2, "coincidencia": "todas"}       # lo literal va primero
    assert h.indice.buscar("T", "multas", None, 1)[0]["pagina"] == 2


@pytest.mark.parametrize("palabra,otra", [("sanciones", "multa"), ("boletas", "garantia"), ("Pólizas", "caucion"),
                                          ("luz", "luces"), ("plan", "planes")])
def test_equivalentes(palabra, otra):
    assert otra in equivalentes(palabra)
