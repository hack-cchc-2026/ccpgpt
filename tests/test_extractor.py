"""Extractor de Mercado Público sin red: respuestas reales guardadas y saneadas en fixtures.

Fixtures (18-dic-2026): 6-36-LP26 (SERVIU, publicada), 5048-94-O126 (MOP O1, sin monto
publicado), 5061-55-L125 (municipio, adjudicada) y 9-9-XX26 (no existe). Nombres de
funcionarios y proveedores reemplazados por valores sintéticos.
"""
import ast
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from extractor import red
from extractor.foto import ErrorExtraccion, adjuntar, extraer
from extractor.red import ErrorRed, Respuesta

RAIZ = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "mercadopublico"
HOY = date(2026, 12, 18)


def falso_get(url: str) -> Respuesta:
    codigo = re.search(r"(?:idlicitacion=|/)([\w-]+)$", url).group(1)
    tipo = ("ficha.html" if "DetailsAcquisition" in url else
            "ocds_tender.json" if "/tender/" in url else "ocds_award.json")
    ruta = FIX / f"{codigo}_{tipo}"
    cuerpo = ruta.read_bytes() if ruta.exists() else b'{"status": 404}'
    return Respuesta(url, url, 200, cuerpo, 5)


@pytest.fixture
def fotos(tmp_path):
    return tmp_path / "fotos"


def _extraer(codigo, fotos):
    return extraer(codigo, fotos, obtener=falso_get, hoy=HOY)


def test_licitacion_publicada_trae_lo_que_la_ficha_publica(fotos):
    f = _extraer("6-36-LP26", fotos)
    assert (f["tipo_mandante"], f["tipo_licitacion"], f["estado"]) == ("SERVIU", "LP", "Publicada")
    assert f["monto_estimado_clp"] == 90_000_000 and f["monto_publicado"] is True
    assert f["fechas"]["cierre_ofertas"] == "2026-12-31T09:00"
    assert f["fechas"]["cierre_foro"] == "2026-12-21T12:00"
    assert len(f["criterios_evaluacion"]) == 6
    assert sum(c["ponderacion_pct"] for c in f["criterios_evaluacion"]) == 100
    assert f["garantias"][0]["monto"] == "5" and f["garantias"][0]["unidad"] == "%"
    assert f["condiciones"]["financiamiento"] == "FNDR"
    assert f["reclamos_pago_12m"] == 61
    assert f["fecha_descarga"] == "2026-12-18"


def test_discrepancia_entre_fuentes_queda_con_ambos_valores(fotos):
    f = _extraer("6-36-LP26", fotos)
    assert f["discrepancias"] == [{"campo": "fechas.adjudicacion", "ficha": "2027-03-31T18:00",
                                   "ocds": "2027-02-01T18:00", "se_usa": "ficha",
                                   "nota": "Las fuentes oficiales no coinciden."}]
    assert f["fechas"]["adjudicacion"] == "2027-03-31T18:00"


def test_no_guarda_datos_de_funcionarios(fotos):
    f = _extraer("6-36-LP26", fotos)
    texto = json.dumps(f, ensure_ascii=False)
    assert "SINTÉTICA" not in texto and "@" not in texto
    assert not any("Responsable" in c["etiqueta"] or "R.U.T" in c["etiqueta"]
                   for c in f["campos_ficha"])


def test_fuentes_con_hash_y_crudo(fotos):
    f = _extraer("6-36-LP26", fotos)
    estados = {x["fuente"]: x["estado"] for x in f["fuentes"]}
    assert estados == {"ficha_publica": "ok", "ocds_tender": "ok", "ocds_award": "no_encontrada"}
    for x in f["fuentes"]:
        assert len(x["sha256"]) == 64 and (fotos / "6-36-LP26" / x["archivo_crudo"]).exists()
    assert f["adjuntos"]["estado"] == "pendiente_humano"


def test_mop_o1_sin_monto_publicado(fotos):
    f = _extraer("5048-94-o126", fotos)                   # el código se normaliza
    assert (f["codigo"], f["tipo_mandante"], f["tipo_licitacion"]) == ("5048-94-O126", "MOP", "O1")
    assert f["monto_estimado_clp"] is None and f["monto_publicado"] is False
    assert f["condiciones"]["tipo_contratacion"] == "Suma alzada y Precios Unitarios"
    assert f["condiciones"]["codigo_safi"] == "441156"
    assert f["fechas_otras"] == [{"nombre": "ACLARACIONES", "fecha": "2027-02-02T20:00"}]
    assert f["unidad_compra"].startswith("Dirección de Vialidad")


def test_adjudicada_trae_adjudicacion_de_ocds(fotos):
    f = _extraer("5061-55-L125", fotos)
    assert f["tipo_mandante"] == "municipio" and f["estado"] == "Adjudicada"
    assert f["adjudicacion"]["adjudicaciones"][0]["monto_clp"] == 4_550_000
    assert f["adjudicacion"]["n_oferentes"] == 5
    # El «active» genérico de OCDS no se compara con el estado de la ficha.
    assert [d["campo"] for d in f["discrepancias"]] == ["fechas.adjudicacion"]
    assert "Proveedor" not in json.dumps(f["adjudicacion"], ensure_ascii=False)


def test_codigo_inexistente_no_deja_foto(fotos):
    with pytest.raises(ErrorExtraccion, match="no tiene una licitación con el código 9-9-XX26"):
        _extraer("9-9-XX26", fotos)
    assert not (fotos / "9-9-XX26" / "licitacion.json").exists()


@pytest.mark.parametrize("codigo", ["", "6-36", "abc", "6-36-LP26; rm"])
def test_codigo_mal_formado(fotos, codigo):
    with pytest.raises(ValueError, match="formato"):
        _extraer(codigo, fotos)


def test_solo_dominios_fijos_y_https():
    for url in ["http://api.mercadopublico.cl/x", "https://evil.example/x",
                "https://api.mercadopublico.cl.evil.example/x", "file:///etc/passwd"]:
        with pytest.raises(ErrorRed, match="no permitida"):
            red.get(url)
    with pytest.raises(ErrorRed, match="no permitido"):
        red._RedireccionSoloDominiosFijos().redirect_request(
            None, None, 302, "", {}, "https://evil.example/robado")


def test_adjuntar_registra_con_hash_y_no_duplica(fotos):
    _extraer("6-36-LP26", fotos)
    pdf = RAIZ / "evals" / "casos" / "C01" / "foto" / "BA-01.pdf"
    doc = adjuntar("6-36-LP26", pdf, "bases_administrativas", fotos)
    assert doc["doc_id"] == "BA-01" and (fotos / "6-36-LP26" / "BA-01.pdf").exists()
    assert adjuntar("6-36-LP26", pdf, "bases_administrativas", fotos) == doc
    txt = fotos / "itemizado.txt"
    txt.write_text("1.1 Hormigón")
    with pytest.raises(ValueError, match=".csv"):
        adjuntar("6-36-LP26", txt, "itemizado", fotos)
    # Volver a extraer no borra lo que registró una persona.
    reextraida = _extraer("6-36-LP26", fotos)
    assert reextraida["documentos"] == [doc]
    # A08-03: con documentos registrados ya no se dice que «no están en la foto».
    assert reextraida["adjuntos"]["motivo"] is None
    lic = json.loads((fotos / "6-36-LP26" / "licitacion.json").read_text())
    assert lic["adjuntos"]["motivo"] is None and lic["adjuntos"]["registrados"] == 1


def test_cli_extraer_json_deja_solo_json_en_stdout(fotos, monkeypatch, capsys):
    """A08-14."""
    from extractor import __main__ as cli
    from extractor import foto as foto_mod
    real = foto_mod.extraer
    monkeypatch.setattr(cli, "extraer", lambda c, d: real(c, d, obtener=falso_get, hoy=HOY))
    assert cli.main(["extraer", "6-36-LP26", "--dir", str(fotos), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["con_foto"] == 1


def test_cli_adjuntar_archivo_inexistente_sale_limpio(fotos, capsys):
    """A08-14: un archivo que no existe da código 1 y un mensaje, no un traceback."""
    from extractor import __main__ as cli
    assert cli.main(["adjuntar", "6-36-LP26", str(fotos / "no_existe.pdf"), "--tipo", "otro", "--dir", str(fotos)]) == 1
    assert "No se pudo adjuntar" in capsys.readouterr().err


@pytest.mark.parametrize("valor,codigo", [("U.F.", "CLF"), ("U.T.M.", "UTM"), ("€", "EUR"),
                                          ("Unidad de Fomento", "CLF"), ("$", "CLP")])
def test_codigo_moneda_con_siglas_y_simbolos(valor, codigo):
    """A08-09."""
    from extractor.normalizar import codigo_moneda
    assert codigo_moneda(valor) == codigo


@pytest.mark.parametrize("cuerpo", [b'{"serie": [null]}', b'{"serie": [{"valor": true, "fecha": "2026-12-19"}]}',
                                    b'{"serie": [{"valor": NaN, "fecha": "2026-12-19"}]}', b'{"serie": "x"}'])
def test_serie_uf_malformada_se_rechaza(cuerpo):
    """A08-08."""
    from extractor.moneda import _parsear_serie_uf
    assert _parsear_serie_uf(cuerpo) is None


def test_de_codigo_a_lo_que_lee_el_llm(fotos):
    """Extractor → foto → F0 → licitacion_ver: el modelo recibe lo extraído, sin red."""
    _extraer("6-36-LP26", fotos)
    adjuntar("6-36-LP26", RAIZ / "evals" / "casos" / "C01" / "foto" / "ET-01.pdf", "eett", fotos)
    db = sqlite3.connect(":memory:")
    indice, registro = Indice(db), Registro(db)
    indice.ingerir_foto("6-36-LP26", fotos / "6-36-LP26")
    h = Herramientas("6-36-LP26", "ofertante", indice, registro)

    todo = json.loads(h("licitacion_ver", {"seccion": "todo"}))
    assert set(todo) >= {"resumen", "fechas", "montos", "evaluacion", "condiciones",
                         "documentos", "fuentes", "avisos"}
    assert todo["avisos"] == ["fechas.adjudicacion: ficha 2027-03-31T18:00 / OCDS 2027-02-01T18:00"]
    assert todo["evaluacion"]["criterios"][4]["nombre"] == "OFERTA ECONÓMICA"
    assert todo["documentos"]["documentos"] == [{"doc_id": "ET-01", "tipo": "eett", "nombre": "ET-01.pdf"}]
    solo = json.loads(h("licitacion_ver", {"seccion": "evaluacion"}))
    assert set(solo) == {"codigo", "fecha_descarga", "fuente", "evaluacion", "avisos"}
    assert json.loads(h("docs_buscar", {"consulta": "hormigón", "doc_id": None,
                                        "max_resultados": 3}))["resultados"]


def _importes(ruta: Path) -> set[str]:
    nombres = set()
    for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def test_la_red_vive_solo_en_extractor_red():
    red_libs = {"urllib", "http", "httpx", "requests", "socket", "ssl", "aiohttp"}
    for ruta in (RAIZ / "extractor").rglob("*.py"):
        if ruta.name != "red.py":
            assert not _importes(ruta) & red_libs, ruta
    for ruta in (RAIZ / "agente").rglob("*.py"):
        assert "extractor" not in _importes(ruta), ruta       # el agente no dispara descargas


def _html_o1(codigo: str, moneda: str, presupuesto: str, pub: str = "29-10-2026 10:00:00") -> bytes:
    return (
        f'<html><body><span id="lblNumLicitacion">{codigo}</span>'
        f'<span id="lblNombreLicitacion">Obra vial de prueba</span>'
        f'<span id="lblFicha1TituloMoneda">Moneda:</span>'
        f'<span id="lblFicha1Moneda">{moneda}</span>'
        f'<span id="lblFicha1TituloPresupuestoMOP">Presupuesto:</span>'
        f'<span id="lblFicha1PresupuestoMOP">{presupuesto}</span>'
        f'<span id="lblFicha2TituloRazon">Organismo:</span>'
        f'<span id="lblFicha2Razon">SERVIU Región de Tarapacá</span>'
        f'<span id="lblFicha3TituloPublicacion">Publicación:</span>'
        f'<span id="lblFicha3Publicacion">{pub}</span>'
        f'</body></html>'
    ).encode("utf-8")


def test_o1_presupuesto_mop_en_clp(fotos):
    def fake(url: str) -> Respuesta:
        if "DetailsAcquisition" in url:
            return Respuesta(url, url, 200, _html_o1("861693-3-O126", "Peso Chileno", "1390000000"), 5)
        return Respuesta(url, url, 404, b'{"status": 404}', 5)

    f = extraer("861693-3-O126", fotos, obtener=fake, hoy=HOY)
    assert f["monto_estimado_clp"] == 1_390_000_000
    assert f["monto_estimado_original"] == 1_390_000_000.0
    assert f["moneda_codigo"] == "CLP"
    assert f["monto_publicado"] is True
    assert f["conversion_moneda"] is None


def test_o1_y_adjudicacion_en_uf_convierte_con_mindicador(fotos):
    award_clf = json.dumps({
        "releases": [{
            "awards": [{
                "statusDetails": "8-Adjudicada",
                "date": "2026-12-18T17:56:01Z",
                "value": {"amount": 6421.8, "currency": "CLF"},
                "suppliers": [{"id": "s1"}],
            }],
            "parties": [{"roles": ["tenderer"]}],
        }]
    }).encode("utf-8")

    def fake(url: str) -> Respuesta:
        if "DetailsAcquisition" in url:
            return Respuesta(url, url, 200, _html_o1("6-23-O126", "Unidad de Fomento", "6559,09"), 5)
        if "/award/" in url:
            return Respuesta(url, url, 200, award_clf, 5)
        if "mindicador.cl/api/uf/29-10-2026" in url:
            return Respuesta(url, url, 200, b'{"serie":[{"fecha":"2026-10-29T03:00:00.000Z","valor":41237.01}]}', 5)
        if "mindicador.cl/api/uf/18-12-2026" in url:
            return Respuesta(url, url, 200, b'{"serie":[{"fecha":"2026-12-18T03:00:00.000Z","valor":41574.08}]}', 5)
        return Respuesta(url, url, 404, b'{"status": 404}', 5)

    f = extraer("6-23-O126", fotos, obtener=fake, hoy=HOY)
    assert f["moneda_codigo"] == "CLF"
    assert f["monto_estimado_original"] == 6559.09
    assert f["monto_estimado_clp"] == round(6559.09 * 41237.01)
    assert f["conversion_moneda"]["fecha_uf"] == "2026-10-29"
    assert f["monto_publicado"] is True
    adj = f["adjudicacion"]["adjudicaciones"][0]
    assert adj["monto_original"] == 6421.8
    assert adj["moneda_codigo"] == "CLF"
    assert adj["monto_clp"] == round(6421.8 * 41574.08)
    assert adj["conversion_moneda"]["fecha_uf"] == "2026-12-18"


def test_uf_sin_red_deja_monto_clp_en_none_y_no_guarda_uf_como_pesos(fotos):
    from agente.reglas.validacion import validar_datos

    award_clf = json.dumps({
        "releases": [{
            "awards": [{
                "statusDetails": "8-Adjudicada",
                "date": "2026-12-18T17:56:01Z",
                "value": {"amount": 6421.8, "currency": "CLF"},
                "suppliers": [{"id": "s1"}],
            }],
            "parties": [],
        }]
    }).encode("utf-8")

    def fake_sin_uf(url: str) -> Respuesta:
        if "DetailsAcquisition" in url:
            return Respuesta(url, url, 200, _html_o1("6-23-O126", "Unidad de Fomento", "6559,09"), 5)
        if "/award/" in url:
            return Respuesta(url, url, 200, award_clf, 5)
        if "mindicador.cl" in url:
            raise ErrorRed("sin conexión a mindicador")
        return Respuesta(url, url, 404, b'{"status": 404}', 5)

    f = extraer("6-23-O126", fotos, obtener=fake_sin_uf, hoy=HOY)
    assert f["monto_estimado_original"] == 6559.09
    assert f["monto_estimado_clp"] is None
    assert f["monto_publicado"] is True
    assert f["conversion_moneda"] is None
    adj = f["adjudicacion"]["adjudicaciones"][0]
    assert adj["monto_original"] == 6421.8
    assert adj["monto_clp"] is None

    val = validar_datos(f, "monto_estimado")
    assert [b["codigo"] for b in val["banderas"]] == ["moneda_no_convertida"]


def _fake_moneda(html_moneda, html_monto, ocds_monto, ocds_moneda, uf=41237.01):
    """Ficha y OCDS con monto/moneda a elección; mindicador responde una UF fija."""
    def fake(url: str) -> Respuesta:
        if "DetailsAcquisition" in url:
            return Respuesta(url, url, 200, _html_o1("6-23-O126", html_moneda, html_monto), 5)
        if "/tender/" in url:
            valor = {"amount": ocds_monto, "currency": ocds_moneda} if ocds_monto is not None else {}
            return Respuesta(url, url, 200, json.dumps({"releases": [{"tender": {
                "id": "6-23-O126", "title": "T", "value": valor}}]}).encode(), 5)
        if "mindicador.cl/api/uf/" in url:
            return Respuesta(url, url, 200, json.dumps({"serie": [{
                "fecha": "2026-10-29T03:00:00.000Z", "valor": uf}]}).encode(), 5)
        return Respuesta(url, url, 404, b'{"status": 404}', 5)
    return fake


def test_ficha_en_uf_y_ocds_en_clp_no_guarda_uf_como_pesos(fotos):
    """Regresión A08-15: la moneda venía de la ficha y el monto en CLP de OCDS (error ~41.500x)."""
    f = extraer("6-23-O126", fotos, obtener=_fake_moneda("Unidad de Fomento", "6559,09", 6559, "CLP"),
                hoy=HOY)
    assert f["moneda_codigo"] == "CLF"
    assert f["monto_estimado_original"] == 6559.09
    assert f["monto_estimado_clp"] == round(6559.09 * 41237.01)
    campos = {d["campo"] for d in f["discrepancias"]}
    assert {"monto_estimado_original", "moneda_codigo"} <= campos


def test_ficha_sin_monto_toma_monto_y_moneda_de_ocds_juntos(fotos):
    f = extraer("6-23-O126", fotos, obtener=_fake_moneda("Peso Chileno", "", 6559.09, "CLF"), hoy=HOY)
    assert f["moneda_codigo"] == "CLF"
    assert f["monto_estimado_original"] == 6559.09
    assert f["monto_estimado_clp"] == round(6559.09 * 41237.01)


def test_dos_montos_en_uf_distintos_quedan_como_discrepancia(fotos):
    f = extraer("6-23-O126", fotos, obtener=_fake_moneda("Unidad de Fomento", "6559,09", 9000.0, "CLF"),
                hoy=HOY)
    assert f["monto_estimado_original"] == 6559.09
    assert any(d["campo"] == "monto_estimado_original" for d in f["discrepancias"])


def test_contactos_fijos_y_rut_se_tapan_en_la_foto_y_el_buscador():
    """Regresión A08-16: teléfonos fijos y RUT llegaban al LLM en la ficha y la búsqueda."""
    from extractor import busqueda, foto
    limpio = foto._sin_contactos("Fono +56 2 2345 6789 / +56 65 263 1234 RUT 12.345.678-9 "
                                 "licitación 1388974-1-LP26 BIP 30123456-0")
    assert "2345 6789" not in limpio and "263 1234" not in limpio and "12.345.678-9" not in limpio
    assert "1388974-1-LP26" in limpio and "30123456-0" in limpio
    html = (Path(__file__).parent / "fixtures" / "mercadopublico" / "buscador_3.html").read_text()
    html = html.replace("ADQ DE CONTENEDORES", "ADQ juan@castro.cl +56 9 8765 4321 12.345.678-9")
    nombres = " ".join(r["nombre"] or "" for r in busqueda.leer_resultados(html)[1])
    assert "juan@castro.cl" not in nombres and "8765" not in nombres and "12.345.678-9" not in nombres


# --- Regresiones de la auditoría 10×10 (A08-01, A08-02, A08-04, A08-10, A08-11, A08-12) --------
def test_numero_decimal_cero_punto_tres_decimales():
    from extractor.normalizar import numero_decimal
    assert numero_decimal("0.500") == 0.5 and numero_decimal("90.000") == 90000.0


def test_ficha_no_pierde_monto_tras_clave_mop_vacia():
    from extractor.ficha import leer
    h = ("<span id=lblNumLicitacion>10-6-O126</span><span id=lblFicha1TituloMoneda>M</span>"
         "<span id=lblFicha1Moneda>CLP</span><span id=lblFicha1TituloPresupuestoMOP>P</span>"
         "<span id=lblFicha1PresupuestoMOP>No hay información</span><span id=lblFicha7TituloMontoEstimado>M</span>"
         "<span id=lblFicha7MontoEstimado>90.000.000</span>")
    assert leer(h, "10-6-O126")["monto_estimado_clp"] == 90_000_000


@pytest.mark.parametrize("url", [
    "https://www.mercadopublico.cl:8443/x", "https://www.mercadopublico.cl:80/x",
    "https://evil.com@www.mercadopublico.cl/x", "https://evil.com\\@www.mercadopublico.cl/x",
    "https://www.mercadopublico.cl/x\r\nX:1"])
def test_red_rechaza_puertos_credenciales_y_control(url):
    assert not red._permitida(url)
    assert red._permitida("https://www.mercadopublico.cl/x") and red._permitida("https://www.mercadopublico.cl:443/x")


def test_extraccion_fallida_no_toca_la_foto_previa(fotos):
    import hashlib

    from extractor.foto import ErrorExtraccion, extraer
    from extractor.red import Respuesta
    _extraer("6-36-LP26", fotos)
    with pytest.raises(ErrorExtraccion):
        extraer("6-36-LP26", fotos, obtener=lambda u: Respuesta(u, u, 503, b"503", 1))
    foto = json.loads((fotos / "6-36-LP26" / "licitacion.json").read_text())
    crudo = (fotos / "6-36-LP26" / "crudo" / "ficha.html").read_bytes()
    assert foto["fuentes"][0]["sha256"] == hashlib.sha256(crudo).hexdigest()
    with pytest.raises(ErrorExtraccion):
        extraer("9-9-XX26", fotos, obtener=lambda u: Respuesta(u, u, 404, b"", 1))
    assert not (fotos / "9-9-XX26").exists()


def test_adjuntar_rechaza_codigo_con_ruta(tmp_path):
    base = tmp_path / "fotos"
    base.mkdir()
    (tmp_path / "escape").mkdir()
    (tmp_path / "escape" / "licitacion.json").write_text('{"codigo": "X", "documentos": []}')
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError):
        adjuntar("../escape", pdf, "otro", base)
    from extractor.adjuntos import importar
    with pytest.raises(ValueError):
        importar("../escape", [pdf], base)


def test_importar_acepta_itemizado_pdf_y_planilla_sin_palabra_clave(fotos, tmp_path):
    from extractor.adjuntos import importar
    _extraer("6-36-LP26", fotos)
    pdf = tmp_path / "Presupuesto Oficial e Itemizado.pdf"
    pdf.write_bytes((RAIZ / "evals" / "casos" / "C01" / "foto" / "BA-01.pdf").read_bytes())
    xlsx = tmp_path / "Anexo_4_Presupuesto.xlsx"
    xlsx.write_bytes(b"PK\x03\x04")
    r = importar("6-36-LP26", [pdf, xlsx], fotos)
    assert r["omitidos"] == [] and {d["tipo"] for d in r["registrados"]} == {"itemizado"}
