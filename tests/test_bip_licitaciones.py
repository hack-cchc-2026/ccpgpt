"""Puente BIP -> Mercado Público con un buscador simulado: sin red y sin la base del BIP."""
import collections

import pytest

pytest.importorskip("polars")

from bip.licitaciones import buscar_licitaciones, linea_de_tiempo  # noqa: E402
from extractor.red import ErrorRed  # noqa: E402

PESOS = collections.defaultdict(lambda: 1.0)


def lic(codigo, nombre, descripcion="", fecha="2015-07-01"):
    return {"codigo": codigo, "nombre": nombre, "descripcion": descripcion, "estado": "Sin ofertas recibidas",
            "fecha_publicacion": fecha, "organismo": "Servicio de Salud Coquimbo"}


def simulado(por_codigo, por_nombre, pedidos=None):
    def buscar(palabras=None, texto="", **k):
        if pedidos is not None:
            pedidos.append({"palabras": palabras, "texto": texto, **k})
        return {"resultados": por_codigo.get(palabras[0], []) if palabras else por_nombre, "hay_mas": False}
    return buscar


CESFAM = dict(codigo_bip="20064586", nombres=["CONSTRUCCION CESFAM RURAL PAN DE AZUCAR"], region="Coquimbo",
              desde=2001, hasta=2017, pesos=PESOS)


def test_confianza_segun_evidencia():
    r = buscar_licitaciones(**CESFAM, codigos_alternativos=["20159456"], buscar=simulado(
        {"20064586": [lic("1-1-LR15", "Construcción CESFAM Pan de Azucar", "BIP 20064586-0")],
         "20159456": [lic("1-5-LP01", "Consultorio", "BIP 20159456")]},
        [lic("1-1-LR15", "Construcción CESFAM Rural Pan de Azucar"),
         lic("1-2-LP15", "Construcción CESFAM Rural Pan de Azúcar"),
         lic("1-3-L117", "Servicios de Aseo CESFAM Rural Pan de Azúcar"),
         lic("1-4-LE23", "Show artístico", "para el CESFAM Rural Pan de Azúcar")]))
    assert {x["codigo"]: x["confianza"] for x in r["licitaciones"]} == {
        "1-1-LR15": "confirmada", "1-5-LP01": "probable", "1-2-LP15": "probable", "1-3-L117": "posible"}
    assert r["estado"] == "ok" and all(x["evidencia"] for x in r["licitaciones"])


def test_consulta_como_la_necesita_el_buscador():
    pedidos = []
    buscar_licitaciones(**{**CESFAM, "region": "Biobío"}, buscar=simulado({}, [], pedidos))
    assert pedidos[0]["palabras"] == ["20064586"]                       # sin dígito verificador
    assert all(p["estado"] == "todas" and p["desde"] == "2003-01-01" and p["hasta"] for p in pedidos)
    assert [p["region"] for p in pedidos[1:]] == [8, 16]                # Ñuble salió de Biobío


def test_si_mercado_publico_falla_no_se_pierde_el_bip():
    def caido(**k):
        raise ErrorRed("sin respuesta")
    r = buscar_licitaciones(**CESFAM, buscar=caido)
    assert r["estado"] == "error" and r["errores"] and r["licitaciones"] == []


def test_linea_de_tiempo_mezcla_y_omite_lo_dudoso():
    p = {"codigo_bip": "20064586", "historial": [{"anio": 2016, "postula_a": "EJECUCION", "rate": "RS"},
                                                 {"anio": 2014, "postula_a": "EJECUCION", "rate": "RS"}]}
    t = linea_de_tiempo(p, [{**lic("1-2-LP15", "Obra"), "confianza": "probable"}, {**lic("1-3-L117", "Aseo"), "confianza": "posible"}])
    assert [(h["fecha"], h["fuente"]) for h in t] == [("2014", "BIP"), ("2015-07-01", "Mercado Público"), ("2016", "BIP")]


def test_linea_de_tiempo_une_varios_codigos():
    h = lambda a: [{"anio": a, "postula_a": "EJECUCION", "rate": "RS"}]
    r = linea_de_tiempo({"codigo_bip": "2", "nombre": "B", "historial": h(2012)}, unidos=[
        {"codigo_bip": "1", "nombre": "A", "historial": h(1997), "relacion": "mismo proyecto", "confianza": "probable"}])
    assert [(x["referencia"], x["relacion"], x["confianza"]) for x in r] == [
        ("1", "mismo proyecto", "probable"), ("2", "este código", "confirmada")]


def test_avisa_los_codigos_que_no_consulto():
    r = buscar_licitaciones(**CESFAM, codigos_alternativos=[str(i) for i in range(12)], buscar=simulado({}, []))
    assert r["codigos_sin_consultar"] == ["9", "10", "11"]


def test_codigo_con_digito_verificador_se_limpia_y_adquisicion_no_es_obra():
    """A09-08."""
    pedidos = []
    buscar_licitaciones(**{**CESFAM, "codigo_bip": "20064586-0"}, codigos_alternativos=["20159456-K"],
                        buscar=simulado({}, [], pedidos))
    assert pedidos[0]["palabras"] == ["20064586"]
    r = buscar_licitaciones(**CESFAM, buscar=simulado({}, [
        lic("9-9-LE20", "ADQUISICION MEDICAMENTOS Y GUANTES CESFAM RURAL PAN DE AZUCAR")]))
    assert r["licitaciones"][0]["confianza"] == "posible"
