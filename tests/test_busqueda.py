"""Búsqueda en el buscador público, sin red: respuesta guardada con la estructura real."""
import json
from pathlib import Path

import pytest

from extractor import red
from extractor.busqueda import ErrorBusqueda, buscar, codigo_region, leer_resultados
from extractor.red import ErrorRed, Respuesta

FIX = Path(__file__).parent / "fixtures" / "mercadopublico" / "buscador_3.html"


class FalsoBuscador:
    """Devuelve la página guardada en la primera página y vacío después; anota los filtros."""

    def __init__(self, html=None):
        self.html = html if html is not None else FIX.read_text(encoding="utf-8")
        self.pedidos = []

    def __call__(self, filtros):
        self.pedidos.append(filtros)
        cuerpo = self.html if filtros["pagina"] == 0 else "Se han encontrando 3 resultados"
        return Respuesta(red.URL_BUSCADOR, red.URL_BUSCADOR, 200, cuerpo.encode(), 5)


def test_lee_codigo_organismo_monto_fechas_y_reclamos():
    total, filas = leer_resultados(FIX.read_text(encoding="utf-8"))
    assert total == 3 and len(filas) == 3
    castro = filas[0]
    assert castro["codigo"] == "2730-139-LE26"
    assert castro["organismo"] == "I MUNICIPALIDAD DE CASTRO"
    assert castro["monto"] == "$ 24.000.000" and castro["fecha_cierre"] == "2026-12-22"
    assert (castro["compras_12m"], castro["reclamos_pago_12m"]) == (241, 17)
    assert filas[1]["nombre"] == "Reposición de Veredas Población El Esfuerzo II"
    assert castro["url_ficha"].endswith("idlicitacion=2730-139-LE26")


def test_filtros_que_recibe_el_buscador():
    falso = FalsoBuscador()
    buscar(texto="veredas", region="Región de los Lagos", tipo="lp", estado="publicada",
           orden="monto_mayor", obtener=falso)
    f = falso.pedidos[0]
    assert (f["textoBusqueda"], f["codigoRegion"], f["idTipoLicitacion"], f["idEstado"],
            f["idOrden"], f["pagina"]) == ("veredas", "10", "3", "5", "7", 0)


def test_con_comunas_solo_quedan_las_que_nombran_la_comuna():
    """El buscador une palabras con «o»: Osorno no debe colarse en una búsqueda de Chiloé."""
    r = buscar(texto="obra", comunas=["Castro", "Ancud"], obtener=FalsoBuscador())
    assert [x["codigo"] for x in r["resultados"]] == ["2730-139-LE26", "2660-99-LP26"]
    assert [x["calza_con"] for x in r["resultados"]] == ["Castro", "Ancud"]
    assert r["descartadas_por_no_nombrar_el_lugar"] == 1


def test_zona_chiloe_consulta_por_cada_comuna_en_los_lagos():
    falso = FalsoBuscador()
    r = buscar(zona="Chiloé", obtener=falso)
    consultas = {p["textoBusqueda"] for p in falso.pedidos}
    assert {"Chiloé", "Castro", "Quellón", "Curaco de Vélez"} <= consultas
    assert {p["codigoRegion"] for p in falso.pedidos} == {"10"}
    assert len({x["codigo"] for x in r["resultados"]}) == len(r["resultados"])   # sin repetir
    assert "2308-117-LP26" not in {x["codigo"] for x in r["resultados"]}


def test_max_resultados_corta_la_lista():
    r = buscar(max_resultados=2, obtener=FalsoBuscador())
    assert len(r["resultados"]) == 2


@pytest.mark.parametrize("kwargs, mensaje", [
    ({"region": "Narnia"}, "No reconozco la región"),
    ({"estado": "abierta"}, "estado debe ser"),
    ({"tipo": "ZZ"}, "tipo debe ser"),
    ({"zona": "Patagonia"}, "Zona «Patagonia» no definida"),
])
def test_filtros_invalidos_explican_que_hacer(kwargs, mensaje):
    with pytest.raises(ErrorBusqueda, match=mensaje):
        buscar(obtener=FalsoBuscador(), **kwargs)


def test_pagina_ilegible_avisa_en_vez_de_devolver_vacio():
    with pytest.raises(ErrorBusqueda, match="cambiado la página"):
        buscar(obtener=FalsoBuscador("<html>mantención</html>"))


def test_codigos_de_region():
    assert codigo_region("Los Lagos") == 10 and codigo_region("biobío") == 8
    assert codigo_region(None) == -1 and codigo_region("13") == 13


def test_el_unico_post_va_al_buscador(monkeypatch):
    """post_buscador no acepta URL: no hay forma de mandar un POST a otro lado."""
    import inspect
    assert list(inspect.signature(red.post_buscador).parameters) == ["filtros"]
    assert red.URL_BUSCADOR.startswith("https://www.mercadopublico.cl/")
    visto = {}

    def falso_pedir(url, metodo, datos):
        visto.update(url=url, metodo=metodo, datos=json.loads(datos))
        return Respuesta(url, url, 200, b"", 1)
    monkeypatch.setattr(red, "_pedir", falso_pedir)
    red.post_buscador({"pagina": 0})
    assert visto == {"url": red.URL_BUSCADOR, "metodo": "POST", "datos": {"pagina": 0}}
    with pytest.raises(ErrorRed, match="no permitida"):
        red.get("https://evil.example/x")
