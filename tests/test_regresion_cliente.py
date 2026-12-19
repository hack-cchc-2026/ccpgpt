"""Fallas halladas al revisar el análisis de cliente con organismos reales (19-12-2026)."""
import json
import threading
import time
from datetime import date
from pathlib import Path

import pytest

import conector.sesion as modulo
from agente.reglas.metricas_cliente import objeto_de, relicitaciones
from agente.reglas.patrones_cliente import _dias_txt, verificar_patrones
from conector.sesion import Sesion
from extractor.cliente import (avance_universo, avanzar_universo, identificar_cliente, sumar_bip,
                               universo_nuevo)
from extractor.red import Respuesta

HOY = date(2026, 12, 19)
CASTRO = json.loads((Path(__file__).parent / "fixtures" / "cliente" / "castro_metricas.json").read_text())


def _post(filas_por_anio, pedidos):
    def post(filtros):
        pedidos.append((filtros["fechaInicio"][:10], filtros["fechaFin"][:10]))
        cods = filas_por_anio.get(int(filtros["fechaInicio"][:4]), [])
        html = f"<p>Se están encontrando {len(cods)} resultados</p>" if cods else "<p>No se han encontrado</p>"
        html += "".join(f'<div class="lic-bloq-wrap"><h2>Obra {c}</h2><strong>ID Licitación:</strong> '
                        f'<span>{c}</span></div>' for c in cods)
        return Respuesta("u", "u", 200, html.encode(), 5)
    return post


def test_el_universo_llega_hasta_hoy_aunque_se_haya_creado_antes():
    u = universo_nuevo(["1"], HOY)
    avanzar_universo(u, HOY, obtener=_post({2026: ["1-1-LP26"]}, []))
    pedidos = []
    avanzar_universo(u, date(2027, 3, 1), obtener=_post({2026: ["1-1-LP26", "2-1-LP26"], 2027: ["3-1-LP27"]}, pedidos))
    assert [(v["desde"], v["hasta"]) for v in u["ventanas"]][-2:] == [
        ("2026-01-01", "2026-12-31"), ("2027-01-01", "2027-03-01")]
    assert len(pedidos) == 2 and set(u["licitaciones"]) == {"1-1-LP26", "2-1-LP26", "3-1-LP27"}
    assert avance_universo(u)["completo"]


def test_releer_una_licitacion_no_pierde_su_vinculo_bip():
    u = universo_nuevo(["1"], HOY)
    avanzar_universo(u, HOY, obtener=_post({2026: ["1-1-LP26"]}, []))
    sumar_bip(u, {"30111111": [{"codigo": "1-1-LP26"}]})
    avanzar_universo(u, date(2026, 12, 20), obtener=_post({2026: ["1-1-LP26"]}, []))
    x = u["licitaciones"]["1-1-LP26"]
    assert x["codigos_bip"] == ["30111111"] and x["origen"] == ["MP", "BIP"]


@pytest.mark.parametrize("pedido, oficial, region", [
    ("muni de Los Lagos", "I MUNICIPALIDAD DE LOS LAGOS", 14),
    ("Municipalidad de O'Higgins", "I MUNICIPALIDAD DE O HIGGINS", 11)])
def test_comuna_con_nombre_de_otra_region(pedido, oficial, region, monkeypatch):
    monkeypatch.setattr("extractor.cliente.resolver_comprador", lambda q, g: [{"id": "7", "nombre": oficial}])
    r = identificar_cliente(nombre=pedido)
    assert r["estado"] == "identificado" and r["identidad"]["region"] == region


def test_numeros_de_la_obra_no_son_numeros_de_llamado():
    assert objeto_de("Construcción sede social N° 1 Alto") != objeto_de("Construcción sede social N° 2 Alto")
    assert objeto_de("Mejoramiento plaza Gamboa etapa 1") != objeto_de("Mejoramiento plaza Gamboa etapa 2")
    base = "mejoramiento plaza gamboa"
    for n in ("2° llamado Mejoramiento plaza Gamboa", "Mejoramiento plaza Gamboa (tercer llamado)",
              "Mejoramiento plaza Gamboa, llamado N° 3", "Segunda licitación pública Mejoramiento plaza Gamboa"):
        assert objeto_de(n) == base, n


def _fila(codigo, fecha, estado):
    return {"codigo": codigo, "nombre": "Programa de habitabilidad rural", "fecha_publicacion": fecha, "estado": estado}


def test_lo_que_sigue_a_una_adjudicacion_no_es_relicitacion():
    anual = [_fila(f"{i}-1-LE2{i}", f"202{i}-03-01", "Adjudicada") for i in (2, 3, 4)]
    assert relicitaciones(anual)["objetos_relicitados"] == 0
    r = relicitaciones([anual[0], _fila("5-1-LE23", "2023-01-01", "Sin ofertas recibidas"), anual[1], anual[2]])
    assert r["objetos_relicitados"] == 1
    assert [s["codigo"] for s in r["mas_repetidos"][0]["secuencia"]] == ["5-1-LE23", "3-1-LE23"]


@pytest.mark.parametrize("texto, pasa", [
    ("Resuelve tarde 38,3% (85 de 222).", True), ("Resuelve tarde el 222% de las veces.", False),
    ("Resuelve tarde el 85 por ciento de las veces.", False)])
def test_una_cantidad_no_pasa_como_porcentaje(texto, pasa):
    p = {"tema": "plazos", "afirmacion": texto, "cifras": ["plazos.resueltas_despues_de_lo_programado"]}
    v = verificar_patrones(CASTRO["metricas"], set(CASTRO["codigos"]), [p])
    assert v["aceptado"] is pasa and (pasa or "no es un porcentaje" in v["problemas"][0])


def test_dias_antes_y_despues_se_leen_bien():
    assert [_dias_txt(d) for d in (-1, 0, 5)] == ["1 día antes", "0 días", "5 días después"]


IDENTIDAD = {"nombre": "I MUNICIPALIDAD DE X", "ids": ["1"], "region": 10}


def test_bajar_el_bip_no_bloquea_la_llamada(tmp_path, monkeypatch):
    listo = threading.Event()

    def lento(identidad):
        listo.wait(5)
        return {"estado": "sin_alias", "alias": [], "nota": None}
    monkeypatch.setattr(modulo, "_alias_bip", lento)
    monkeypatch.setattr(modulo, "ESPERA_BIP_S", 0.05)
    s = Sesion(":memory:", ocr=(None, None), post=_post({2026: ["1-1-LP26"]}, []), dir_historial=tmp_path)
    t = time.monotonic()
    r, bip = s._universo_cliente(IDENTIDAD, hoy=HOY)
    assert time.monotonic() - t < 2 and bip["estado"] == "descargando" and r["avance"]["completo"]
    assert "segundo plano" in r["avisos"][0]
    listo.set()
    monkeypatch.setattr(modulo, "ESPERA_BIP_S", 5)
    assert s._universo_cliente(IDENTIDAD, hoy=HOY)[1]["estado"] == "sin_alias"


def test_bip_sin_conexion_se_reintenta_y_luego_se_avisa(tmp_path, monkeypatch):
    pytest.importorskip("polars")
    from bip import bip_tool, licitaciones

    class Base:
        def por_institucion(self, *_):
            return {"alias": [{"codigos_bip": ["30111111"]}]}
    monkeypatch.setattr(bip_tool, "cargar", lambda: Base())
    respuestas = [{"estado": "error", "licitaciones": []},
                  {"estado": "ok", "licitaciones": [{"codigo": "9-1-LP26", "confianza": "confirmada",
                                                      "fecha_publicacion": "2026-02-01"}]}]
    monkeypatch.setattr(licitaciones, "buscar_licitaciones", lambda *a, **k: respuestas.pop(0))
    s = Sesion(":memory:", ocr=(None, None), dir_historial=tmp_path)
    u = universo_nuevo(["1"], HOY)
    assert s._enlazar_bip(u, IDENTIDAD, {"estado": "ok"}, HOY, 10) == []
    assert u["licitaciones"]["9-1-LP26"]["codigos_bip"] == ["30111111"]
    u2 = universo_nuevo(["1"], HOY)
    monkeypatch.setattr(licitaciones, "buscar_licitaciones", lambda *a, **k: {"estado": "error", "licitaciones": []})
    assert "error de conexión" in s._enlazar_bip(u2, IDENTIDAD, {"estado": "ok"}, HOY, 10)[0]
