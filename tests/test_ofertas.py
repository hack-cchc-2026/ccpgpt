"""Base de competidores desde las ofertas individuales (extractor/ofertas.py y construir_competidores).

Sin red: archivos sintéticos con las columnas reales y proveedores inventados."""
import csv
import io
import json
import sqlite3
import zipfile
from datetime import date

import pytest

from agente.datos import construir_competidores as cc
from agente.datos import validar_candidatos as v
from extractor import ofertas as o
from extractor.red import ErrorRed

A, B, C = "76.000.001-1", "76.000.002-2", "76.000.003-3"


def fila(codigo, rut, valor, **k):
    base = {"CodigoExterno": codigo, "Estado": "Adjudicada", "Tipo": "LP", "Obras": "2",
            "NombreOrganismo": "I MUNICIPALIDAD DE PRUEBA", "NombreUnidad": "SECPLAN", "RegionUnidad": "Región del Maule ",
            "CodigoMoneda": "CLP", "FechaPublicacion": "2026-02-10", "FechaAdjudicacion": "2026-04-01", "VisibilidadMonto": "1",
            "MontoEstimado": "1e+08", "Codigoitem": "1", "RutProveedor": rut, "NombreProveedor": f"Constructora {rut[-1]} SpA", "RazonSocialProveedor": f"CONSTRUCTORA {rut[-1]} SPA",
            "Nombre de la Oferta": "of", "Estado Oferta": "Aceptada", "Moneda de la Oferta": "Peso Chileno",
            "Valor Total Ofertado": str(valor), "MontoLineaAdjudica": "0",
            "Oferta seleccionada": "No Seleccionada", "CodigoProveedor": rut}
    return {**base, **k}


def escribir(ruta, filas):
    t = io.StringIO()
    w = csv.DictWriter(t, list(o.COLUMNAS), delimiter=";")
    w.writeheader()
    w.writerows(filas)
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("lic.csv", t.getvalue().encode("latin-1"))


def leer(tmp_path, filas):
    escribir(tmp_path / "m.zip", filas)
    lics, ofertas, _ = o.leer_ofertas(tmp_path / "m.zip")
    return {x[0]: x for x in lics}, {(x[0], x[1]): x for x in ofertas}


def base(tmp_path, filas):
    """Pasa por todo el camino real: zip, sqlite y carga."""
    escribir(tmp_path / "origen.zip", filas)

    def descargar(url, destino, modificado_desde=None):
        destino.write_bytes((tmp_path / "origen.zip").read_bytes())
        return {"estado": 200, "modificado": "x"}
    assert o.actualizar("2026-02", date(2026, 2, 20), tmp_path / "m", descargar, procesos=0, avisar=lambda t: None) == {}
    return cc.cargar(tmp_path / "m" / cc.ARCHIVO_OFERTAS)


def test_suma_items_y_no_cuenta_filas_repetidas(tmp_path):
    uno, dos = fila("1-1-LP26", A, 100), fila("1-1-LP26", A, 50, Codigoitem="2")
    _, ofertas = leer(tmp_path, [uno, uno, dos, dos, fila("1-1-LP26", B, 70)])
    assert ofertas["1-1-LP26", A][4] == 150 and ofertas["1-1-LP26", A][6] == 2
    assert ofertas["1-1-LP26", B][4] == 70 and ofertas["1-1-LP26", B][6] == 1


def test_ofertas_alternativas_no_se_suman(tmp_path):
    otra = {"Nombre de la Oferta": "alternativa", "Oferta seleccionada": "Seleccionada", "MontoLineaAdjudica": "120"}
    _, ofertas = leer(tmp_path, [fila("1-1-LP26", A, 100), fila("1-1-LP26", A, 120, **otra),
                                 fila("1-1-LP26", B, 10), fila("1-1-LP26", B, 20, **{"Nombre de la Oferta": "b", "Codigoitem": "2"})])
    assert ofertas["1-1-LP26", A][4] == 120 and ofertas["1-1-LP26", A][9] == 120      # manda la elegida
    assert ofertas["1-1-LP26", B][4] == 30                                            # ítems distintos: son partes


def test_solo_obras_y_un_archivo_que_cambio_avisa(tmp_path):
    lics, _ = leer(tmp_path, [fila("1-1-LP26", A, 1), fila("1-2-LP26", A, 1, Obras="0"), fila("1-3-O126", A, 1, Obras="0", Tipo="O1")])
    assert set(lics) == {"1-1-LP26", "1-3-O126"}
    with zipfile.ZipFile(tmp_path / "malo.zip", "w") as z:
        z.writestr("lic.csv", "CodigoExterno;Estado\n1;2\n")
    with pytest.raises(ValueError, match="cambió"):
        o.leer_ofertas(tmp_path / "malo.zip")


def test_presupuesto_visible_y_excepcion_o1(tmp_path):
    gana = {"Oferta seleccionada": "Seleccionada", "MontoLineaAdjudica": "1e+08"}
    oculto = {"VisibilidadMonto": "0"}
    lics, _ = base(tmp_path, [
        fila("1-1-LP26", A, 9e7), fila("1-2-LP26", A, 9e7, **oculto),
        fila("1-3-O126", A, 9e7, Tipo="O1", **oculto), fila("1-4-O126", A, 1e8, Tipo="O1", **oculto, **gana),
        fila("1-5-O226", A, 9e7, Tipo="O2", **oculto)])
    assert {c: x["presupuesto"] for c, x in lics.items()} == {
        "1-1-LP26": 1e8, "1-2-LP26": None, "1-3-O126": 1e8, "1-4-O126": None, "1-5-O226": None}


def test_compara_misma_moneda_mismos_items_y_descarta_escala(tmp_path):
    _, ofertas = base(tmp_path, [
        fila("1-1-LP26", A, 100), fila("1-1-LP26", B, 110), fila("1-1-LP26", C, 3, **{"Moneda de la Oferta": "Unidad de Fomento"}),
        fila("1-2-LP26", A, 100), fila("1-2-LP26", B, 110), fila("1-2-LP26", C, 1),
        fila("1-3-LP26", A, 60), fila("1-3-LP26", A, 60, Codigoitem="2"), fila("1-3-LP26", B, 60)])
    r = {c: [x["rut"] for x in lista] for c, lista in cc.ofertas_comparables(ofertas).items()}
    assert r == {"1-1-LP26": [A, B], "1-2-LP26": [A, B], "1-3-LP26": [A]}


def test_un_mismo_criterio_para_todos_y_ganadas_solo_adjudicadas(tmp_path):
    gana = {"Oferta seleccionada": "Seleccionada", "MontoLineaAdjudica": "100"}
    mop = {"Tipo": "O1", "NombreOrganismo": "MINISTERIO DE OBRAS PUBLICAS DIREC CION GRAL DE OO PP DCYF", "NombreUnidad": "Vialidad Maule"}
    lics, ofertas = base(tmp_path, [
        fila("1-1-LP26", A, 100, **gana), fila("1-1-LP26", B, 110), fila("1-2-O126", A, 100, **mop), fila("1-2-O126", B, 90, **mop, **gana),
        fila("1-3-LP26", A, 100, Estado="Revocada", **gana), fila("1-4-LP26", C, 5)])
    e, _ = cc.construir_empresas(lics, ofertas)
    assert set(e) == {A, B}                                                   # con una sola oferta no entra
    assert e[A]["n_ofertas"] == 3 and e[A]["n_o1"] == 1                       # MOP y municipal, juntas
    assert e[A]["tasa_gana_adjudicadas"] == 0.5
    assert e[A]["organismos_top"] == ["I MUNICIPALIDAD DE PRUEBA", "Vialidad Maule"]
    assert e[A]["adjudicadas_recientes"] == [
        {"codigo": "1-1-LP26", "organismo": "I MUNICIPALIDAD DE PRUEBA", "fecha": "2026-04-01", "monto_clp": 100}]
    assert cc.construir_empresas(lics, ofertas, hasta=2025)[0] == {}          # la prueba no ve el futuro


def test_una_persona_natural_no_queda_rastreable_por_su_adjudicacion():
    f = {"rut": "9.999.999-9", "nombre": "Persona Inventada", "n_ofertas": 2, "adjudicadas_recientes": [{"codigo": "1-1-LP26"}]}
    salida = cc.seudonimizar_personas({f["rut"]: f})
    assert "1-1-LP26" not in json.dumps(salida) and cc.personas_expuestas({"empresas": salida}) == []
    # El nombre es de fantasía y solo la razón social dice que es una EIRL
    g = {"rut": A, "nombre": "Fantasía Sur", "n_ofertas": 2, "razones": ["PERSONA INVENTADA CONSTRUCCIONES E.I.R.L."]}
    h = {"rut": B, "nombre": "Fantasía Norte", "n_ofertas": 2, "razones": ["FANTASIA NORTE SPA"]}
    salida = cc.seudonimizar_personas({A: g, B: h})
    assert list(salida) == [B, "N-0001"] and "razones" not in salida[B] and "INVENTADA" not in json.dumps(salida)
    # Razón social sin forma societaria: puede ser una persona. Una institución sí se puede nombrar
    sin_forma = {A: {"rut": A, "nombre": "Fantasía", "razones": ["PERSONA INVENTADA MANTENCIONES"]},
                 B: {"rut": B, "nombre": "Fundación Inventada", "razones": ["FUNDACION INVENTADA"]},
                 C: {"rut": C, "nombre": "Fantasía", "razones": ["X", "PERSONA INVENTADA EMPRESA INDIVIDUAL DE RES"]}}
    assert sorted(cc.seudonimizar_personas(sin_forma)) == [B, "N-0001", "N-0002"]
    assert cc.personas_expuestas({"empresas": {"N-0001": {"rut": "N-0001", "nombre": "N-0001", "adjudicadas_recientes": []}}})


def test_retoma_sin_duplicar_y_no_construye_si_falta_un_mes(tmp_path, monkeypatch):
    pedidos, caido = [], {"2026-2.zip"}

    def descargar(url, destino, modificado_desde=None):
        pedidos.append((destino.name, modificado_desde))
        if destino.name in caido:
            raise ErrorRed("sin red")
        if modificado_desde:
            return {"estado": 304, "modificado": modificado_desde, "bytes": 0}
        mes = destino.name.split("-")[1][0]
        escribir(destino, [fila(f"1-{mes}-LP26", A, 100, FechaPublicacion=f"2026-0{mes}-10")])
        return {"estado": 200, "modificado": f"m{mes}", "bytes": 1}

    correr = lambda: o.actualizar("2026-01", date(2026, 3, 5), tmp_path, descargar, procesos=0, avisar=lambda t: None)  # noqa: E731
    contar = lambda: sqlite3.connect(tmp_path / cc.ARCHIVO_OFERTAS).execute("SELECT COUNT(*) FROM oferta").fetchone()[0]  # noqa: E731
    assert list(correr()) == ["2026-2.zip"] and contar() == 2
    caido.clear()
    pedidos.clear()
    assert correr() == {} and contar() == 3
    assert sorted(pedidos) == [("2026-1.zip", "m1"), ("2026-2.zip", None), ("2026-3.zip", "m3")]
    (tmp_path / "crudos" / "2026-1.zip.modificado").unlink()                  # se vuelve a leer el mes: no duplica
    assert correr() == {} and contar() == 3

    monkeypatch.setattr(o, "actualizar", lambda *a, **k: {"2026-2.zip": "sin red"})
    monkeypatch.setattr(cc, "main", lambda *a: pytest.fail("no debe rehacer la base con meses de menos"))
    assert o.main([]) == 1


def test_validacion_mide_solo_lo_posterior_al_corte(tmp_path):
    filas = [fila(f"1-{i}-LP26", r, p, FechaPublicacion=f"{a}-03-01") for i, a in enumerate((2023, 2024, 2025, 2026))
             for r, p in ((A, 90), (B, 100))]
    lics, ofertas = base(tmp_path, filas)
    m = v.medir(lics, ofertas, corte=2024)
    assert m == {"municipalidades": {"licitaciones": 2, "acierto_pct": 100.0, "con_alguna_pct": 100.0}}
    assert v._auc([2, 3], [1, 1]) == 1.0 and v._auc([1], [1]) == 0.5 and v._auc([], [1]) is None
