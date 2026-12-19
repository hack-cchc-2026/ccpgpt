"""Qué anexos sirven, en qué tandas bajarlos y qué partes faltan (extractor/documentos.py + reglas.js)."""
import json
import shutil
from pathlib import Path

import pytest

from extractor import adjuntos as adj
from extractor import documentos as docs


@pytest.mark.parametrize("nombre, categoria, prioridad", [
    ("Bases Administrativas Especiales.pdf", "bases_administrativas", 1),
    ("DECRETO_APRUEBA_BASES_obra.pdf", "bases_administrativas", 1),
    ("L1 CÁMARAS.pdf", "laminas", 2),
    ("7-L12 detalle postes.pdf", "laminas", 2),
    ("L-01_arquitectura.pdf", "laminas", 2),
    ("Lista de precios.pdf", "otro", 3),
    ("DA №9402 02 nov 2026 Aprueba Convenio y Bases Cámaras de Seguerid.pdf", "bases_administrativas", 1),
    ("2_Resol 3612 25.09.2026 aprueba transferencia de recursos.pdf", "tramite", 3),
    ("Especificaciones Técnicas.pdf", "eett", 1),
    ("Anexo N°3 Formulario oferta económica.xlsx", "itemizado", 1),
    ("Respuestas a consultas del foro.pdf", "aclaraciones", 1),
    ("Lámina 01 planta.pdf", "laminas", 2),
    ("Anexo 5 Declaración jurada.docx", "formularios", 2),
    ("Mecánica de suelos.pdf", "estudios", 2),
    ("Certificado disponibilidad presupuestaria.pdf", "tramite", 3),
    ("documento.pdf", "otro", 3),
])
def test_categoria_y_prioridad(nombre, categoria, prioridad):
    a = docs.clasificar(nombre)
    assert (a.categoria, a.prioridad, a.descartado) == (categoria, prioridad, None)


@pytest.mark.parametrize("nombre", ["Foto terreno 1.jpg", "Planos arquitectura.dwg", "Render fachada.pdf", "video recorrido.mp4"])
def test_descarta_lo_que_el_agente_no_lee(nombre):
    assert docs.clasificar(nombre).descartado


def test_las_bases_no_se_descartan_aunque_digan_imagen():
    assert docs.clasificar("Bases administrativas imagen corporativa.pdf").descartado is None


@pytest.mark.parametrize("nombre, grupo, parte", [
    ("EETT Arquitectura parte 2.pdf", "EETT ARQUITECTURA", 2),
    ("Informe 2 de 3.pdf", "INFORME", 2),
    ("Memoria Tomo II.pdf", "MEMORIA", 2),
    ("Planos.z01", "PLANOS", 1),
    ("Planos.part3.rar", "PLANOS", 3),
    ("Planos.7z.002", "PLANOS 7Z", 2),
])
def test_reconoce_partes(nombre, grupo, parte):
    a = docs.clasificar(nombre)
    assert (a.grupo, a.parte) == (grupo, parte)


def test_partes_faltantes_y_zip_partido():
    archivos = [docs.clasificar(n) for n in ["Informe 1 de 3.pdf", "Informe 3 de 3.pdf", "Planos.z01", "Planos.zip"]]
    docs.unir_partidos(archivos)
    assert archivos[3].partido and archivos[3].parte == 2
    assert docs.grupos_incompletos(archivos) == [{"documento": "INFORME", "tiene": [1, 3], "faltan": [2]}]


def test_tandas_bajo_el_limite_lo_esencial_primero():
    """El mismo caso que frontend/scripts/prueba_extension.mjs: extensión y extractor reparten igual."""
    archivos = [docs.clasificar(n, kb=kb) for n, kb in [
        ("Bases Administrativas.pdf", 800), ("EETT parte 1.pdf", 15000), ("EETT parte 2.pdf", 9000),
        ("Itemizado.xlsx", 60), ("Foto terreno.jpg", 3072), ("Lamina 1.pdf", 6000), ("Memoria Tomo II.pdf", 22000)]]
    t = docs.tandas(archivos)
    assert t["tandas"][0] == ["Bases Administrativas.pdf", "EETT parte 1.pdf", "Itemizado.xlsx"]
    assert t["tandas"][1] == ["EETT parte 2.pdf", "Lamina 1.pdf"]
    assert all(kb <= docs.reglas()["limite_kb"] for kb in t["kb_por_tanda"])
    assert t["solo_con_ver"] == ["Memoria Tomo II.pdf"]
    assert [d["archivo"] for d in t["descartados"]] == ["Foto terreno.jpg"]


def test_importar_omite_fotos_y_partidos_y_avisa_la_parte_que_falta(tmp_path):
    dir_fotos = tmp_path / "fotos"
    (dir_fotos / "1-1-LE26").mkdir(parents=True)
    (dir_fotos / "1-1-LE26" / "licitacion.json").write_text(json.dumps(
        {"codigo": "1-1-LE26", "documentos": [], "adjuntos": {"estado": "pendiente_humano"}}), encoding="utf-8")
    bajados = tmp_path / "descargas"
    bajados.mkdir()
    for n in ["EETT parte 1.pdf", "EETT parte 3.pdf", "Foto terreno.pdf", "Planos.z01", "Planos.zip"]:
        (bajados / n).write_bytes(b"%PDF-1.4 " + n.encode())
    r = adj.importar("1-1-LE26", sorted(bajados.iterdir()), dir_fotos)
    assert sorted(d["nombre_original"] for d in r["registrados"]) == ["EETT parte 1.pdf", "EETT parte 3.pdf"]
    omitidos = {o["archivo"]: o["motivo"] for o in r["omitidos"]}
    assert "no sirve" in omitidos["Foto terreno.pdf"] and "partido" in omitidos["Planos.z01"]
    assert "partido" in omitidos["Planos.zip"]
    assert r["avisos"][0] == "Falta la parte 2 de «Eett»: llegó 1, 3. Bájala en otra tanda."
    assert "Todavía no llega: bases administrativas, itemizado y presupuesto" in r["avisos"][1]

    # la parte 2 llega en la tanda siguiente: con las de la foto, ya no falta nada
    nueva = tmp_path / "tanda2"
    nueva.mkdir()
    (nueva / "EETT parte 2.pdf").write_bytes(b"%PDF-1.4 parte 2")
    avisos = adj.importar("1-1-LE26", [nueva / "EETT parte 2.pdf"], dir_fotos)["avisos"]
    assert not any("Falta la parte" in a for a in avisos)


def test_si_lo_esencial_no_cabe_va_primero_bases_eett_itemizado():
    """Los esenciales pasan el límite: la primera tanda lleva bases, EETT e itemizado; las aclaraciones,
    que por nombre irían primero, pasan a la segunda. Mismo caso en prueba_extension.mjs."""
    archivos = [docs.clasificar(n, kb=kb) for n, kb in [
        ("Aclaraciones.pdf", 6000), ("Bases Administrativas.pdf", 800), ("EETT.pdf", 12000), ("Itemizado.xlsx", 3000)]]
    t = docs.tandas(archivos)
    assert t["tandas"] == [["Bases Administrativas.pdf", "EETT.pdf", "Itemizado.xlsx"], ["Aclaraciones.pdf"]]


def test_dentro_de_una_categoria_el_mas_liviano_primero():
    archivos = [docs.clasificar(n, kb=kb) for n, kb in [("EETT estructura.pdf", 9000), ("EETT arquitectura.pdf", 300)]]
    assert docs.tandas(archivos)["tandas"][0] == ["EETT arquitectura.pdf", "EETT estructura.pdf"]


def _foto_con_foro(tmp_path, requisitos, preguntas):
    d = tmp_path / "1-1-LE26"
    (d / "crudo").mkdir(parents=True)
    (d / "crudo" / "ocds_tender.json").write_text(json.dumps(
        {"releases": [{"tender": {"enquiries": [{"description": p, "answer": r} for p, r in preguntas]}}]}), encoding="utf-8")
    return {"requisitos_oferta": requisitos, "documentos": []}, d


def test_que_bajar_orden_foro_y_formatos(tmp_path):
    foto, d = _foto_con_foro(tmp_path, {
        "administrativos": ["Anexo N°1 Declaración Jurada", "Certificado de vigencia emitido por el SII.",
                            "Según Punto N°2.1.1 de las Bases Administrativas Generales."],
        "economicos": ["Itemizado Económico."]},
        [("¿Las BAE exigen boleta?", "Ver punto 3 de las bases administrativas especiales."),
         ("¿Hay láminas en DWG?", "No, las EETT y el Anexo N°3 bastan.")])
    q = docs.que_bajar(foto, d)
    assert [c["documento"] for c in q["bajar_primero"]] == [
        "Bases administrativas", "Especificaciones técnicas", "Itemizado y presupuesto", "Aclaraciones y cambios a las bases"]
    # BAE y «bases administrativas especiales» son el mismo documento; esenciales primero, anexos al final
    assert q["nombrados_en_el_foro"] == ["Bases Administrativas Especiales (BAE)", "Especificaciones Técnicas (EETT)",
                                         "Planos o láminas", "Anexo N° 3"]
    # formatos: anexos e itemizado sí; un certificado o una cita de las bases no se bajan
    assert q["formatos_que_pide_la_oferta"] == ["Anexo N°1 Declaración Jurada", "Itemizado Económico"]


def test_que_bajar_sin_foro_ni_ficha(tmp_path):
    q = docs.que_bajar({}, tmp_path / "no-existe")
    assert q["nombrados_en_el_foro"] == [] and q["formatos_que_pide_la_oferta"] == []
    assert q["bajar_primero"][0]["suele_llamarse"].startswith("Bases Administrativas")


def test_avisa_si_solo_llega_algo_que_no_es_esencial(tmp_path):
    """Caso real: el zip traía solo una factibilidad eléctrica; antes se registraba sin ningún aviso."""
    dir_fotos = tmp_path / "fotos"
    (dir_fotos / "1-1-LE26").mkdir(parents=True)
    (dir_fotos / "1-1-LE26" / "licitacion.json").write_text(json.dumps(
        {"codigo": "1-1-LE26", "documentos": [], "adjuntos": {"estado": "pendiente_humano"}}), encoding="utf-8")
    f = tmp_path / "1-Factibilidad_Frontel_Los_Alamos.pdf"
    f.write_bytes(b"%PDF-1.4 factibilidad")
    r = adj.importar("1-1-LE26", [f], dir_fotos)
    assert len(r["registrados"]) == 1
    assert r["avisos"] == ["Todavía no llega: bases administrativas, especificaciones técnicas, itemizado y presupuesto. "
                           "Lo que se bajó no los trae: en el listado marca esos archivos (por su nombre) y "
                           "descárgalos en otra tanda."]


def test_descripcion_generica_no_clasifica():
    """En Mercado Público «Anexo Técnico» lo tienen hasta las fotos: no convierte nada en EETT."""
    assert docs.clasificar("Planimetria general.pdf", "Anexo Técnico").categoria == "laminas"
    assert docs.clasificar("Documento 4.pdf", "Anexos Técnicos de Adquisición").categoria == "otro"
    assert docs.clasificar("Documento 4.pdf", "Especificaciones Tecnicas").categoria == "eett"


def _foto_vacia(dir_fotos):
    (dir_fotos / "1-1-LE26").mkdir(parents=True)
    (dir_fotos / "1-1-LE26" / "licitacion.json").write_text(json.dumps(
        {"codigo": "1-1-LE26", "documentos": [], "adjuntos": {"estado": "pendiente_humano"}}), encoding="utf-8")


@pytest.mark.skipif(not adj._bsdtar(), reason="sin bsdtar")
def test_abre_comprimidos_que_no_son_zip_dentro_del_zip(tmp_path):
    """Mercado Público entrega un zip que trae «PLANIMETRIAS.rar» o «FORMATOS ANEXOS.rar» adentro."""
    import subprocess
    import zipfile
    dir_fotos = tmp_path / "fotos"
    _foto_vacia(dir_fotos)
    fuente = tmp_path / "fuente"
    (fuente / "carpeta interna").mkdir(parents=True)
    (fuente / "carpeta interna" / "Anexo 3 Formulario oferta economica.pdf").write_bytes(b"%PDF-1.4 anexo")
    (fuente / "foto obra.jpg").write_bytes(b"\xff\xd8 jpg")
    interno = tmp_path / "FORMATOS ANEXOS.7z"   # bsdtar no escribe .rar; el .7z sigue el mismo camino
    subprocess.run([adj._bsdtar(), "-c", "--format", "7zip", "-f", str(interno), "-C", str(fuente), "."], check=True)
    descarga = tmp_path / "Licitaciones_20261219.zip"
    with zipfile.ZipFile(descarga, "w") as z:
        z.write(interno, "FORMATOS ANEXOS.7z")
        z.writestr("Bases Administrativas Especiales.pdf", b"%PDF-1.4 bae")
    r = adj.importar("1-1-LE26", [descarga], dir_fotos)
    nombres = sorted(d["nombre_original"] for d in r["registrados"])
    assert nombres == ["Anexo 3 Formulario oferta economica.pdf", "Bases Administrativas Especiales.pdf"]
    assert any(o["archivo"] == "foto obra.jpg" for o in r["omitidos"])


def test_comprimido_ilegible_no_aborta(tmp_path):
    dir_fotos = tmp_path / "fotos"
    _foto_vacia(dir_fotos)
    roto = tmp_path / "PLANIMETRIAS.rar"
    roto.write_bytes(b"no es un rar")
    bases = tmp_path / "Bases Administrativas Generales.pdf"
    bases.write_bytes(b"%PDF-1.4 bag")
    r = adj.importar("1-1-LE26", [roto, bases], dir_fotos)
    assert [d["nombre_original"] for d in r["registrados"]] == ["Bases Administrativas Generales.pdf"]
    assert r["omitidos"][0]["archivo"] == "PLANIMETRIAS.rar"


@pytest.mark.skipif(not shutil.which("textutil"), reason="textutil solo existe en macOS")
def test_convierte_doc_antiguo_a_docx(tmp_path):
    """Los formatos de la oferta llegan en .doc (Word antiguo): se registran convertidos a .docx."""
    import subprocess
    dir_fotos = tmp_path / "fotos"
    _foto_vacia(dir_fotos)
    txt = tmp_path / "formato.txt"
    txt.write_text("Declaración jurada simple del oferente", encoding="utf-8")
    doc = tmp_path / "FORMATO DECLARACIÓN JURADA.doc"
    subprocess.run(["textutil", "-convert", "doc", "-output", str(doc), str(txt)], check=True)
    r = adj.importar("1-1-LE26", [doc], dir_fotos)
    assert [d["nombre_original"] for d in r["registrados"]] == ["FORMATO DECLARACIÓN JURADA.doc"]
    assert r["registrados"][0]["archivo"].endswith(".docx")
