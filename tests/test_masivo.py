"""Base masiva (extractor/masivo.py): lectura de los archivos, mezcla, cobertura y uso en el análisis de cliente.

Sin red: los archivos son sintéticos con las columnas reales y los proveedores son inventados."""
import csv
import gzip
import io
import json
import zipfile
from datetime import date

import pytest

from extractor import cliente as c
from extractor import historial as h
from extractor import masivo as m
from extractor import red
from extractor.red import ErrorRed, Respuesta

HOY = date(2024, 3, 20)
COLS = ["CodigoExterno", "Nombre", "CriteriosEvaluacion", "Tipo de Adquisicion", "Estado", "CodigoOrganismo",
        "NombreOrganismo", "sector", "CodigoUnidad", "NombreUnidad", "ComunaUnidad", "RegionUnidad", "CodigoMoneda",
        "FechaCierre", "FechaPublicacion", "FechaAdjudicacion", "FechaEstimadaAdjudicacion", "FechaEstimadaFirma",
        "VisibilidadMonto", "MontoEstimado", "ExtensionPlazo", "NumeroOferentes", "Codigoitem", "CodigoProductoONU",
        "CodigoProveedor", "RutProveedor", "NombreProveedor", "Nombre de la Oferta", "CantidadAdjudicada",
        "MontoLineaAdjudica", "Oferta seleccionada"]


def fila(codigo, **k):
    base = dict.fromkeys(COLS, "")
    base.update({"CodigoExterno": codigo, "Nombre": f"Obra {codigo}", "CriteriosEvaluacion": "Precio ; Plazo ",
                 "Estado": "Adjudicada", "CodigoOrganismo": "100127", "NombreOrganismo": "I MUNICIPALIDAD DE CASTRO",
                 "CodigoUnidad": "966131", "NombreUnidad": "SECPLAN", "RegionUnidad": "Región de los Lagos ",
                 "CodigoMoneda": "CLP", "FechaPublicacion": "2024-01-10", "FechaCierre": "2024-01-30",
                 "FechaEstimadaAdjudicacion": "2024-02-10", "FechaAdjudicacion": "2024-02-15",
                 "FechaEstimadaFirma": "1900-01-01", "VisibilidadMonto": "0", "MontoEstimado": "1,54e+08",
                 "ExtensionPlazo": "0", "NumeroOferentes": "2", "Codigoitem": "1", "CodigoProductoONU": "72131702",
                 "CodigoProveedor": "11", "RutProveedor": "76.000.000-K", "NombreProveedor": "PROVEEDOR INVENTADO",
                 "Nombre de la Oferta": "of", "CantidadAdjudicada": "1", "MontoLineaAdjudica": "1000",
                 "Oferta seleccionada": "Seleccionada"})
    base.update(k)
    return base


def escribir_zip(ruta, filas):
    t = io.StringIO()
    w = csv.DictWriter(t, COLS, delimiter=";")
    w.writeheader()
    w.writerows(filas)
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("lic.csv", t.getvalue().encode("latin-1"))


def release(codigo, estado="unsuccessful", producto="72131702", **tender):
    return {"ocid": f"ocds-70d2nz-{codigo}", "date": "2024-02-20T18:34:00Z",
            "parties": [{"id": "CL-MP-966131", "roles": ["buyer"], "contactPoint": {"name": "Persona Inventada"}}],
            "awards": [] if estado == "active" else [{"status": estado}],
            "tender": {"id": codigo, "title": f"Obra {codigo}", "status": estado,
                       "items": [{"classification": {"id": producto}}],
                       "procuringEntity": {"id": "CL-MP-966131", "name": "I MUNICIPALIDAD DE CASTRO | SECPLAN"},
                       "tenderPeriod": {"startDate": "2024-02-01T10:00:00Z", "endDate": "2024-02-20T18:30:00Z"},
                       "awardPeriod": {"endDate": "2024-02-28T19:00:00Z"}, **tender}}


def sin_ofertas(codigo, publicada):
    return release(codigo, tenderPeriod={"startDate": f"{publicada}T10:00:00Z", "endDate": "2024-03-10T10:00:00Z"})


def escribir_ocds(ruta, releases):
    with gzip.open(ruta, "wt", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in releases)


ADJUDICADA = release("966131-1-LP24", "complete", value={"amount": 2000.0, "currency": "CLP"}) | {
    "awards": [{"status": "active", "date": "2024-02-15T09:00:00Z", "value": {"amount": 900.0, "currency": "CLP"},
                "suppliers": [{"id": "CL-MP-11", "name": "PROVEEDOR INVENTADO"}]}]}
ADJUDICADA["tender"]["tenderPeriod"] = {"startDate": "2024-01-10T10:00:00Z", "endDate": "2024-01-30T15:00:00Z"}
ADJUDICADA["tender"]["awardPeriod"] = {"endDate": "2024-02-10T19:00:00Z"}


@pytest.fixture
def base(tmp_path):
    """Tres meses de CSV y un año de OCDS, importados por el mismo camino que usa la persona."""
    def descargar(url, destino, modificado_desde=None):
        if modificado_desde:
            return {"estado": 304, "modificado": modificado_desde, "bytes": 0}
        if "2024-1.zip" in url:
            escribir_zip(destino, [fila("966131-1-LP24"),
                                   fila("966131-1-LP24", CodigoProveedor="22", **{"Oferta seleccionada": "No Seleccionada"}),
                                   fila("966131-9-LE24", CodigoProductoONU="10101500")])
        elif "2024-2.zip" in url:
            escribir_zip(destino, [fila("966131-5-LE24", Estado="Cerrada", FechaPublicacion="2024-02-12")])
        elif "2024-3.zip" in url:
            escribir_zip(destino, [fila("966131-6-LE24", Estado="Cerrada", FechaPublicacion="2024-03-19")])
        else:
            escribir_ocds(destino, [ADJUDICADA, release("966131-2-LE24"), release("966131-3-LE24", producto="80141607"),
                                    sin_ofertas("966131-10-LE24", "2024-01-05"), sin_ofertas("966131-11-LE24", "2024-03-02"),
                                    release("966131-5-LE24", "active"), release("966131-6-LE24", "active", tenderPeriod={
                                        "startDate": "2024-03-19T10:00:00Z", "endDate": "2024-04-02T10:00:00Z"}),
                                    release("966131-7-LE24", "active", tenderPeriod={
                                        "startDate": "2024-03-18T10:00:00Z", "endDate": "2024-04-01T10:00:00Z"})])
        return {"estado": 200, "modificado": "Wed, 20 Mar 2024 00:00:00 GMT", "bytes": 1}

    def uf(url):
        return Respuesta(url, url, 200, b'{"serie":[{"fecha":"2024-02-15T03:00:00Z","valor":36000.0}]}', 1)
    args = dict(desde="2024-01", hoy=HOY, dir_base=tmp_path, descargar=descargar, obtener=uf, procesos=0, barrer=False,
                avisar=lambda t: None)
    r = m.actualizar(**args)
    assert not r["errores"], r
    return m.BaseMasiva(tmp_path / "licitacion_historica.sqlite"), r, args


@pytest.mark.parametrize("producto, si", [("72131702", True), ("101101001", True), ("104101001", True),
                                          ("10101500", False), ("102101001", False), ("72102504", False), ("", False)])
def test_es_obra_distingue_el_largo_del_codigo(producto, si):
    assert m.es_obra(producto) is si


def test_mezcla_de_las_dos_fuentes(base):
    b, r, _ = base
    assert r["licitaciones"] == 7 and r["solo_ocds"] == 4
    x = b.registros(["966131-1-LP24"])["966131-1-LP24"]
    assert x["fuentes"] == {"masivo_csv": "ok", "masivo_ocds": "ok"}
    # El «MontoEstimado» oculto del CSV (154 millones) no pasa por presupuesto: manda el publicado en OCDS.
    assert x["monto_estimado_clp"] == 2000 and x["monto_adjudicado_clp"] == 900
    assert x["n_oferentes"] == 2
    assert x["dias"] == {"publicacion_a_cierre": 20, "prorroga_cierre": None, "cierre_a_resolucion": 16,
                         "atraso_resolucion": 5}


def test_desierta_sin_ofertas_sale_de_ocds_con_su_organismo(base):
    x = base[0].registros(["966131-2-LE24"])["966131-2-LE24"]
    assert (x["estado"], x["n_oferentes"], x["mandante"]) == ("Desierta", 0, "I MUNICIPALIDAD DE CASTRO")
    # OCDS no dice cuándo se declaró desierta: sin fecha no hay atraso que contar.
    assert x["fechas"]["resolucion_real"] is None and x["dias"]["atraso_resolucion"] is None
    assert x["monto_adjudicado_clp"] is None
    assert "966131-2-LE24" in {f["codigo"] for f in base[0].universo(["100127"], "2024-01-01", "2024-03-20")}


def test_una_abierta_no_sale_de_la_base(base):
    assert base[0].registros(["966131-5-LE24", "966131-6-LE24"], HOY) == {}
    # Si lleva más de 180 días cerrada, en vivo diría lo mismo: se usa, pero sin darla por resuelta.
    x = base[0].registros(["966131-5-LE24"], date(2025, 3, 20))["966131-5-LE24"]
    assert (x["estado"], x["final"], x["fechas"]["resolucion_real"]) == ("Cerrada", False, None)


def test_monto_oculto_no_es_presupuesto():
    f = m.mezclar({"presupuesto": None, "monto_visible": 0, "monto_csv": 5.0}, None)
    assert f["presupuesto"] is None
    assert m.mezclar({"presupuesto": None, "monto_visible": 1, "monto_csv": 5.0}, None)["presupuesto"] == 5.0


def test_un_monto_imposible_no_rompe_la_base():
    r = release("966131-2-LE24", value={"amount": 10 ** 22, "currency": "CLP"})
    assert m.licitacion_ocds(r)["presupuesto"] is None


def test_montos_en_uf_pasan_a_pesos_del_dia():
    uf = {"2024-02-15": 36000.0}
    assert m._clp(10, "CLF", "2024-02-15T10:00", uf) == 360000
    assert m._clp(10, "CLF", "2024-02-16", uf) is None and m._clp(10, "USD", "2024-02-15", uf) is None


def test_no_guarda_datos_de_proveedores_ni_contactos(base):
    crudo = base[0].ruta.read_bytes()
    for dato in (b"76.000.000", b"PROVEEDOR INVENTADO", b"Persona Inventada"):
        assert dato not in crudo


def test_cobertura_con_margen_y_sin_huecos(base, tmp_path):
    assert base[0].cobertura() == [("2024-01-01", "2024-03-12")]     # 19-03 (último OCDS) menos 7 días
    db = m.abrir(base[0].ruta)
    db.execute("DELETE FROM origen WHERE archivo = '2024-2.zip'")
    assert m.cobertura(db) == [("2024-01-01", "2024-01-31"), ("2024-03-01", "2024-03-12")]
    db.execute("DELETE FROM licitacion_historica WHERE fuentes = 'ocds'")
    assert m.cobertura(db) == []                                     # sin OCDS faltarían las desiertas
    db.close()


def test_un_mes_con_hueco_en_ocds_se_lee_en_vivo(base):
    """Visto en la publicación real: agosto y septiembre de 2025 vienen casi vacíos."""
    db = m.abrir(base[0].ruta)
    db.execute("UPDATE licitacion_historica SET fuentes = 'csv' WHERE codigo = '966131-5-LE24'")
    db.commit()
    db.close()
    u, pedidos = c.universo_nuevo(["100127"], HOY, anios=0), []
    u["ventanas"] = [{"desde": "2024-01-01", "hasta": "2024-03-20", "total": None, "paginas": 0, "completa": False}]
    c.avanzar_universo(u, HOY, obtener=_buscador([], pedidos), base=base[0])
    assert ("2024-02-01", "2024-02-29") in pedidos and ("2024-03-13", "2024-03-20") in pedidos


def _hueco_de_febrero(ruta):
    """Febrero como quedó OCDS desde julio de 2025: sin las licitaciones sin ofertas."""
    db = m.abrir(ruta)
    db.execute("DELETE FROM cruda WHERE codigo = '966131-2-LE24'")
    db.commit()
    m.reconstruir(db)
    return db


def test_un_mes_sin_las_sin_ofertas_se_barre_en_el_buscador(base):
    b, _, args = base
    db = _hueco_de_febrero(b.ruta)
    assert ("2024-01-01", "2024-01-31") in b.cobertura() and m.meses_por_barrer(db, HOY) == ["2024-02"]
    db.close()
    pedidos = []
    r = m.actualizar(**{**args, "barrer": True}, buscar=_buscador(
        ["966131-5-LE24", "966131-2-LE24"], pedidos, estado="Sin ofertas recibidas"))
    assert pedidos == [("2024-02-01", "2024-02-29")] and r["cobertura"] == [{"desde": "2024-01-01", "hasta": "2024-03-12"}]
    x = b.registros(["966131-2-LE24"])["966131-2-LE24"]
    assert (x["estado"], x["n_oferentes"]) == ("Desierta", 0)
    assert "966131-2-LE24" in {f["codigo"] for f in b.universo(["100127"], "2024-02-01", "2024-02-29")}   # por su prefijo


def test_un_barrido_incompleto_no_cuenta():
    with pytest.raises(ErrorRed, match="1 de 30"):
        m.barrer_mes("2024-02", _buscador(["966131-2-LE24"], [], total=30))


def test_repetir_no_vuelve_a_importar_lo_que_no_cambio(base):
    _, r, args = base
    assert r["importados"] == 4
    assert m.actualizar(**args)["importados"] == 0


def test_un_archivo_que_falla_se_informa_y_no_bloquea(tmp_path):
    def descargar(url, destino, modificado_desde=None):
        if "2024-3" in url:
            destino.write_bytes(b"no es un zip")
            return {"estado": 200, "modificado": "x", "bytes": 1}
        if "open-contracting" in url:
            raise ErrorRed("sin conexión")
        escribir_zip(destino, [fila("966131-1-LP24")])
        return {"estado": 200, "modificado": "x", "bytes": 1}
    r = m.actualizar("2024-01", HOY, tmp_path, descargar=descargar, procesos=0, barrer=False, avisar=lambda t: None,
                     obtener=lambda u: (_ for _ in ()).throw(ErrorRed("x")))
    assert set(r["errores"]) == {"2024-3.zip", "ocds-144-2024.jsonl.gz"}
    assert r["licitaciones"] == 1 and r["cobertura"] == []


def test_sin_base_local_todo_sigue_en_vivo(tmp_path):
    b = m.BaseMasiva(tmp_path / "no_esta.sqlite")
    assert b.cobertura() == [] and b.registros(["1-1-LE24"]) == {} and b.universo(["1"], "2024-01-01", "2024-02-01") == []
    (tmp_path / "rota.sqlite").write_bytes(b"basura" * 100)
    assert m.BaseMasiva(tmp_path / "rota.sqlite").cobertura() == []


# --- Uso en el análisis de cliente ------------------------------------------------------------------
def _buscador(codigos, pedidos, estado="", total=None):
    def post(filtros):
        pedidos.append((filtros["fechaInicio"][:10], filtros["fechaFin"][:10]))
        html = f"<p>Se están encontrando {total or len(codigos)} resultados</p>" + "".join(
            f'<div class="lic-bloq-wrap"><h2>Obra {x}</h2><span class="clearfix estado-texto">{estado}</span>'
            f'<p><strong>Fecha de publicación</strong></p><span>12/02/2024</span><strong>ID Licitación:</strong> <span>{x}</span></div>'
            for x in codigos)
        return Respuesta("u", "u", 200, html.encode(), 1)
    return post


def test_el_universo_pide_en_vivo_solo_lo_posterior_al_corte(base):
    u, pedidos = c.universo_nuevo(["100127"], HOY, anios=0), []
    u["ventanas"] = [{"desde": "2024-01-01", "hasta": "2024-03-20", "total": None, "paginas": 0, "completa": False}]
    c.avanzar_universo(u, HOY, obtener=_buscador(["966131-6-LE24"], pedidos), base=base[0])
    assert pedidos[0] == ("2024-03-13", "2024-03-20")
    assert set(u["licitaciones"]) == {"966131-1-LP24", "966131-2-LE24", "966131-5-LE24", "966131-6-LE24",
                                      "966131-10-LE24", "966131-11-LE24"}
    av = c.avance_universo(u)
    assert av["completo"] and av["desde_base_masiva"] == 5 and av["paginas_leidas"] == av["paginas_estimadas"] == 1
    # Al otro día solo se relee lo reciente, no lo que puso la base.
    pedidos.clear()
    c.avanzar_universo(u, date(2024, 3, 21), obtener=_buscador(["966131-6-LE24"], pedidos), base=base[0])
    assert ("2024-03-13", "2024-03-21") in pedidos and len(u["licitaciones"]) == 6


def test_sin_conexion_queda_lo_de_la_base(base):
    u = c.universo_nuevo(["100127"], HOY, anios=0)
    u["ventanas"] = [{"desde": "2024-01-01", "hasta": "2024-03-20", "total": None, "paginas": 0, "completa": False}]

    def caido(f):
        raise ErrorRed("caído")
    c.avanzar_universo(u, HOY, obtener=caido, base=base[0])
    assert u["error"] == "caído" and len(u["licitaciones"]) == 5 and not c.avance_universo(u)["completo"]


def test_historial_prefiere_la_cache_y_completa_con_la_base(base, tmp_path):
    cache = tmp_path / "hist"
    propio = {"codigo": "966131-1-LP24", "final": True, "version": h.VERSION, "fecha_descarga": "2024-03-01"}
    h._escribir(cache, "966131-1-LP24", propio)
    codigos = ["966131-1-LP24", "966131-2-LE24", "966131-5-LE24"]
    r = h.registros_al_dia(codigos, cache, HOY, base[0])
    assert r["966131-1-LP24"] == propio and r["966131-2-LE24"]["origen_foto"] == "base_masiva"
    assert r["966131-5-LE24"] is None                                # abierta: se baja en vivo
    av = h.avance_historial(codigos, cache, HOY, de_base={"966131-2-LE24": r["966131-2-LE24"]})
    assert (av["listas"], av["pendientes"]) == (2, 1)


def test_el_atraso_desde_la_base_se_presenta_como_minimo(base):
    from agente.reglas.metricas_cliente import plazos
    regs = list(base[0].registros(["966131-1-LP24"]).values())
    assert "ÚLTIMA fecha programada" in plazos(regs, HOY)["nota_fecha_reprogramada"]
    assert "nota_fecha_reprogramada" not in plazos([{**regs[0], "origen_foto": "descarga"}], HOY)


def test_los_oferentes_deducidos_del_buscador_se_corrigen_con_la_base(base, tmp_path):
    h._escribir(tmp_path / "hist", "966131-1-LP24", {
        "codigo": "966131-1-LP24", "final": True, "version": h.VERSION, "n_oferentes": 0,
        "n_oferentes_origen": "estado_buscador", "garantias": ["seriedad"]})
    x = h.registros_al_dia(["966131-1-LP24"], tmp_path / "hist", HOY, base[0])["966131-1-LP24"]
    assert (x["n_oferentes"], x["n_oferentes_origen"], x["garantias"]) == (2, "base_masiva", ["seriedad"])


# --- Descarga ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("url", ["https://ejemplo.cl/a.zip", "http://data.open-contracting.org/a",
                                 "https://api.mercadopublico.cl/a"])
def test_la_descarga_masiva_solo_va_a_sus_dominios(url, tmp_path):
    with pytest.raises(ErrorRed, match="no permitida"):
        red.descargar_archivo(url, tmp_path / "a")


def test_get_no_acepta_los_dominios_masivos():
    with pytest.raises(ErrorRed, match="no permitida"):
        red.get("https://transparenciachc.blob.core.windows.net/lic-da/2024-1.zip")


class _Resp(io.BytesIO):
    def __init__(self, cuerpo, estado, largo):
        super().__init__(cuerpo)
        self.status, self.headers = estado, {"Content-Length": str(largo), "ETag": '"e1"', "Last-Modified": "ayer"}


def test_una_bajada_cortada_se_retoma(tmp_path, monkeypatch):
    pedidos = []

    class Abridor:
        def open(self, req, timeout):
            pedidos.append(req.headers.get("Range"))
            return _Resp(b"abc", 200, 6) if len(pedidos) == 1 else _Resp(b"def", 206, 3)
    monkeypatch.setattr(red, "_abridor_masivo", Abridor())
    monkeypatch.setattr(red.time, "sleep", lambda s: None)
    r = red.descargar_archivo(m.URL_MES.format("2024-1"), tmp_path / "x.zip")
    assert pedidos == [None, "bytes=3-"] and r["bytes"] == 6
    assert (tmp_path / "x.zip").read_bytes() == b"abcdef" and [p.name for p in tmp_path.iterdir()] == ["x.zip"]


def test_regresion_castro_contra_la_descarga_una_por_una(tmp_path):
    """Filas reales de la base contra las métricas medidas en vivo, licitación por licitación (231)."""
    from pathlib import Path

    from agente.reglas.metricas_cliente import metricas_cliente
    carpeta = Path(__file__).parent / "fixtures" / "cliente"
    vivo = json.loads((carpeta / "castro_metricas.json").read_text(encoding="utf-8"))["metricas"]
    d = json.loads((carpeta / "castro_base_masiva.json").read_text(encoding="utf-8"))
    db = m.abrir(tmp_path / "castro.sqlite")
    db.executemany(f"INSERT INTO licitacion_historica ({', '.join(d['columnas'])}) "
                   f"VALUES ({', '.join('?' * len(d['columnas']))})", d["filas"])
    db.commit()
    db.close()
    b, hoy = m.BaseMasiva(tmp_path / "castro.sqlite"), date(2026, 12, 19)
    universo = b.universo(["100127"], "2021-12-19", "2026-11-30")
    assert len(universo) == 230                     # la 231 se publicó después del corte: se lee en vivo
    x = metricas_cliente(universo, list(b.registros([u["codigo"] for u in universo], hoy).values()), hoy, True)
    finales, esperados = x["resultados"]["finales_con_historial"], vivo["resultados"]["finales_con_historial"]
    assert finales["adjudicada"]["casos"] == esperados["adjudicada"]["casos"] == 125
    assert finales["revocada"]["casos"] == esperados["revocada"]["casos"] == 17
    assert abs(finales["desierta"]["casos"] - esperados["desierta"]["casos"]) <= 1
    assert x["plazos"]["cierre_a_resolucion_dias"]["mediana"] == vivo["plazos"]["cierre_a_resolucion_dias"]["mediana"]
    # Diferencias conocidas (docs/datos-masivos.md): el atraso es un mínimo y hay menos «sin oferentes».
    assert "nota_fecha_reprogramada" in x["plazos"]
    assert x["competencia"]["sin_oferentes"]["pct"] < vivo["competencia"]["sin_oferentes"]["pct"]
