"""Búsqueda en el buscador público, sin red: respuesta guardada con la estructura real.

Cada test fija un comportamiento medido en el buscador real el 18-12-2026 (ver el
docstring de extractor/busqueda.py): páginas desde 1, palabras unidas con «o», sin
plurales, palabras vacías que calzan con todo y rubros por código exacto.
"""
import json
from pathlib import Path

import pytest

from extractor import red
from extractor.busqueda import (CATEGORIAS, ErrorBusqueda, armar_texto, buscar, codigo_region,
                                coincidencias, leer_resultados, region_de_comuna)
from extractor.red import ErrorRed, Respuesta

FIX = Path(__file__).parent / "fixtures" / "mercadopublico" / "buscador_3.html"


class FalsoBuscador:
    """La página guardada en la página 1 (las páginas cuentan desde 1) y vacío después.

    total cambia el contador de resultados, para simular regiones con muchas licitaciones.
    """

    def __init__(self, html=None, total=3):
        html = html if html is not None else FIX.read_text(encoding="utf-8")
        self.html = html.replace("'n-result'>3<", f"'n-result'>{total}<")
        self.total, self.pedidos = total, []

    def __call__(self, filtros):
        self.pedidos.append(filtros)
        n = filtros["pagina"]
        if n == 1:
            cuerpo = self.html
        elif self.total > 3 and (n - 1) * 10 < self.total:
            # Páginas siguientes llenas (10) con códigos nuevos, sin nombrar ningún lugar.
            bloque = self.html.split('<div class="lic-bloq-wrap')[2]      # el de Osorno
            cuerpo = f"Se han encontrando {self.total} resultados" + "".join(
                '<div class="lic-bloq-wrap' + bloque.replace("2308-117-LP26", f"{n}-{i}-LE26")
                .replace("OSORNO", "PUERTO X").replace("Osorno", "Puerto X") for i in range(10))
        else:
            cuerpo = f"Se han encontrando {self.total} resultados"
        return Respuesta(red.URL_BUSCADOR, red.URL_BUSCADOR, 200, cuerpo.encode(), 5)


def falso_get_comprador(url):
    assert url.startswith("https://www.mercadopublico.cl/BuscarLicitacion/Home/BuscarComprador?q=")
    datos = [{"id": "100127", "text": "I MUNICIPALIDAD DE CASTRO"}] if "castro" in url else []
    return Respuesta(url, url, 200, json.dumps(datos).encode(), 5)


def test_lee_codigo_organismo_monto_fechas_y_reclamos():
    total, filas = leer_resultados(FIX.read_text(encoding="utf-8"))
    assert total == 3 and len(filas) == 3
    castro = filas[0]
    assert castro["codigo"] == "2730-139-LE26"
    assert castro["organismo"] == "I MUNICIPALIDAD DE CASTRO"
    assert castro["monto"] == "$ 24.000.000" and castro["monto_clp"] == 24_000_000
    assert castro["fecha_cierre"] == "2026-12-22"
    assert (castro["compras_12m"], castro["reclamos_pago_12m"]) == (241, 17)
    assert filas[1]["nombre"] == "Reposición de Veredas Población El Esfuerzo II"
    assert castro["url_ficha"].endswith("idlicitacion=2730-139-LE26")


def test_filtros_que_recibe_el_buscador():
    falso = FalsoBuscador()
    buscar(palabras=["veredas"], region="Región de los Lagos", tipo="lp", categoria="obras",
           comprador="castro", garantias=["seriedad"], presupuesto_publicado=True,
           cierre=["este_mes"], orden="monto_mayor", obtener=falso,
           obtener_get=falso_get_comprador)
    f = falso.pedidos[0]
    assert (f["codigoRegion"], f["idTipoLicitacion"], f["idEstado"], f["idOrden"],
            f["pagina"]) == ("10", "3", "5", "7", 1)
    assert f["textoBusqueda"] == "veredas vereda"
    assert f["rubros"] == list(CATEGORIAS["obras"]) and f["compradores"] == ["100127"]
    assert (f["garantias"], f["esPublicoMontoEstimado"], f["idTipoFecha"]) == (["2"], ["1"], ["1"])


def test_las_paginas_cuentan_desde_1():
    """La página 0 del buscador repite la 1: pedirla hacía leer dos veces la primera."""
    base = FalsoBuscador(total=25)
    pedidos = []

    def falso(filtros):                  # todas las páginas llenas, como una región grande
        pedidos.append(filtros["pagina"])
        return base({**filtros, "pagina": filtros["pagina"] + 1})
    r = buscar(max_resultados=100, obtener=falso)
    assert pedidos == [1, 2, 3]                          # 25 resultados: 3 páginas, sin repetir
    assert len(r["resultados"]) == len({x["codigo"] for x in r["resultados"]}) == 20


def test_armar_texto_frases_variantes_y_vacias():
    ignoradas = []
    q, terminos = armar_texto(["agua potable", "vereda", "Curaco de Vélez", "de", "AP",
                               "pavimentación", "colegios"], ignoradas=ignoradas)
    assert q == ('"agua potable" vereda veredas "Curaco de Vélez" pavimentación '
                 'pavimentaciones colegios colegio')
    assert ignoradas == ["de", "AP"]
    assert "agua potable" in terminos


def test_coincidencias_dice_donde_calzo_cada_termino():
    fila = {"nombre": "Reposición de Veredas", "descripcion": "en la escuela", "organismo": "X"}
    assert coincidencias(fila, ["veredas", "escuela", "liceo"]) == {
        "nombre": ["veredas"], "descripcion": ["escuela"]}


def test_aviso_si_ningun_termino_esta_en_el_nombre():
    r = buscar(palabras=["contenedores", "ciudad"], obtener=FalsoBuscador())
    osorno = next(x for x in r["resultados"] if x["codigo"] == "2308-117-LP26")
    assert osorno["coincidencias"] == {"descripcion": ["ciudad"]}
    assert any("no tienen ningún término en el nombre" in a and "2308-117-LP26" in a
               for a in r["avisos"])


def test_palabras_ignoradas_se_avisan():
    r = buscar(palabras=["de", "obra"], obtener=FalsoBuscador())
    assert r["consulta"]["texto_enviado"] is None
    assert any("Ignoré" in a and "categoria='obras'" in a for a in r["avisos"])


def test_con_comunas_solo_quedan_las_que_nombran_la_comuna():
    """El buscador une palabras con «o»: Osorno no debe colarse en una búsqueda de Chiloé."""
    r = buscar(palabras=["contenedores", "planta"], comunas=["Castro", "Ancud"],
               region="Los Lagos", obtener=FalsoBuscador())
    assert [x["codigo"] for x in r["resultados"]] == ["2730-139-LE26", "2660-99-LP26"]
    assert [x["calza_con"] for x in r["resultados"]] == ["Castro", "Ancud"]
    assert any("1 resultados del buscador no nombraban" in a for a in r["avisos"])


def test_pocas_en_la_region_una_sola_consulta_y_filtro_local():
    falso = FalsoBuscador(total=3)
    r = buscar(zona="Chiloé", obtener=falso)
    assert len(falso.pedidos) == 1 and falso.pedidos[0]["codigoRegion"] == "10"
    assert {x["codigo"] for x in r["resultados"]} == {"2730-139-LE26", "2660-99-LP26"}


def test_muchas_en_la_region_una_consulta_por_comuna_con_comillas():
    """«Curaco de Vélez» sin comillas trae la región entera (calza con «de»)."""
    falso = FalsoBuscador(total=500)
    r = buscar(zona="Chiloé", obtener=falso)
    consultas = [p["textoBusqueda"] for p in falso.pedidos]
    assert {"Castro", "Quellón", '"Curaco de Vélez"'} <= set(consultas)
    assert len({x["codigo"] for x in r["resultados"]}) == len(r["resultados"])   # sin repetir
    assert "2308-117-LP26" not in {x["codigo"] for x in r["resultados"]}


def test_comuna_sin_region_usa_la_region_de_la_comuna():
    """«Castro» a nivel nacional calza con calles de otras regiones (se vio una de Curicó)."""
    assert region_de_comuna("Castro") == 10 and region_de_comuna("Quellón") == 10
    assert region_de_comuna("Valdivia") == 14 and region_de_comuna("Narnia") is None
    falso = FalsoBuscador()
    r = buscar(comunas=["Castro"], obtener=falso)
    assert falso.pedidos[0]["codigoRegion"] == "10" and r["consulta"]["region"] == 10


def test_monto_minimo_ordena_por_monto_y_corta():
    falso = FalsoBuscador(total=500)
    r = buscar(monto_min_clp=100_000_000, obtener=falso)
    assert falso.pedidos[0]["idOrden"] == "7" and len(falso.pedidos) == 1
    assert [x["codigo"] for x in r["resultados"]] == ["2308-117-LP26", "2660-99-LP26"]


def test_adjudicadas_ordenan_por_recientes_y_filtran_fechas():
    falso = FalsoBuscador()
    r = buscar(estado="adjudicadas", desde="2026-11-01", hasta="2026-11-30", orden="cierre",
               obtener=falso)
    f = falso.pedidos[0]
    assert (f["idEstado"], f["idOrden"]) == ("8", "5")
    assert f["fechaInicio"].startswith("2026-11-01") and f["fechaFin"].startswith("2026-11-30")
    assert any("solo sirve en publicadas" in a for a in r["avisos"])


def test_comprador_inexistente_explica_que_hacer():
    with pytest.raises(ErrorBusqueda, match="No encontré un organismo comprador"):
        buscar(comprador="narnia", obtener=FalsoBuscador(), obtener_get=falso_get_comprador)


def test_busqueda_por_codigo():
    falso = FalsoBuscador()
    buscar(texto="3296-30-lp26", obtener=falso)
    assert falso.pedidos[0]["textoBusqueda"] == "3296-30-LP26"


def test_max_resultados_corta_la_lista():
    r = buscar(max_resultados=2, obtener=FalsoBuscador())
    assert len(r["resultados"]) == 2


@pytest.mark.parametrize("kwargs, mensaje", [
    ({"region": "Narnia"}, "No reconozco la región"),
    ({"estado": "vigente"}, "estado debe ser"),
    ({"tipo": "ZZ"}, "tipo debe ser"),
    ({"zona": "Patagonia"}, "Zona «Patagonia» no definida"),
    ({"categoria": "aseo"}, "categoria debe ser"),
    ({"cierre": ["hoy"]}, "cierre acepta"),
    ({"rubros": ["obras"]}, "códigos numéricos exactos"),
    ({"estado": "adjudicada", "desde": "noviembre"}, "AAAA-MM-DD"),
])
def test_filtros_invalidos_explican_que_hacer(kwargs, mensaje):
    with pytest.raises(ErrorBusqueda, match=mensaje):
        buscar(obtener=FalsoBuscador(), **kwargs)


def test_pagina_ilegible_avisa_en_vez_de_devolver_vacio():
    with pytest.raises(ErrorBusqueda, match="cambiado la página"):
        buscar(obtener=FalsoBuscador("<html>mantención</html>"))


def test_codigos_de_region():
    assert codigo_region("Los Lagos") == 10 and codigo_region("biobío") == 8
    assert codigo_region("Región de La Araucanía") == 9 and codigo_region("X") == 10
    assert codigo_region("región del Ñuble") == 16 and codigo_region("RM") == 13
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
    red.post_buscador({"pagina": 1})
    assert visto == {"url": red.URL_BUSCADOR, "metodo": "POST", "datos": {"pagina": 1}}
    with pytest.raises(ErrorRed, match="no permitida"):
        red.get("https://evil.example/x")


# --- Regresiones de hallazgos medios (auditoría 10×10) -------------------------------------
import pytest as _pytest  # noqa: E402

from extractor.busqueda import armar_texto as _armar, region_de_comuna as _region  # noqa: E402


@_pytest.mark.parametrize("plural,singular", [("puentes", "puente"), ("calles", "calle"), ("postes", "poste"),
                                              ("cables", "cable"), ("bases", "base"), ("sedes", "sede"),
                                              ("hospitales", "hospital"), ("redes", "red")])
def test_plural_en_es_no_corrompe_el_singular(plural, singular):
    """A08-05."""
    terminos = _armar([plural])[1]
    assert singular in terminos and all(len(t) >= len(singular) - 1 for t in terminos)
    assert "puent" not in terminos and "call" not in terminos


def test_comunas_con_apostrofo_o_guion():
    """A08-07."""
    assert _region("Llay Llay") == _region("Llay-Llay") is not None
    assert _region("O’Higgins") == _region("O'Higgins")


def test_licitacion_sin_monto_no_se_cuenta_dos_veces():
    """A08-06: la misma licitación vista en dos consultas aparece una vez en el aviso."""
    import re as _re
    from pathlib import Path as _P

    from extractor import busqueda, red
    h = (_P(__file__).parent / "fixtures" / "mercadopublico" / "buscador_3.html").read_text()
    h = _re.sub(r"24\.000\.000", "No publicado", h)
    h = _re.sub(r"(encontrando[\s\S]{0,60}?)\b3\b", r"\g<1>500", h, count=1)
    h = h.replace("MUNICIPALIDAD CASTRO", "MUNICIPALIDAD CASTRO ANCUD")
    r = busqueda.buscar(comunas=["Castro", "Ancud"], monto_min_clp=1_000_000,
                        obtener=lambda f: red.Respuesta(red.URL_BUSCADOR, red.URL_BUSCADOR, 200, h.encode(), 1))
    aviso = next(a for a in r["avisos"] if "sin monto publicado" in a)
    codigos = _re.findall(r"\d+-\d+-[A-Z0-9]+ \(", aviso)
    assert len(codigos) == len(set(codigos)) and "Al menos 1 " in aviso
