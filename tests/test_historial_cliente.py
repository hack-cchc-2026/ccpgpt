"""Etapa 4 del análisis de cliente: historial de cada licitación (extractor/historial.py). Sin red."""
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from extractor import historial as h
from extractor.red import Respuesta

FIX = Path(__file__).parent / "fixtures" / "mercadopublico"
HOY = date(2026, 12, 19)


def falso_get(llamadas=None, caida=False):
    def get(url):
        if llamadas is not None:
            llamadas.append(url)
        if caida:
            from extractor.red import ErrorRed
            raise ErrorRed("sin red")
        codigo = re.search(r"(?:idlicitacion=|/)([\w-]+)$", url).group(1)
        tipo = ("ficha.html" if "DetailsAcquisition" in url else
                "ocds_tender.json" if "/tender/" in url else "ocds_award.json")
        ruta = FIX / f"{codigo}_{tipo}"
        return Respuesta(url, url, 200, ruta.read_bytes() if ruta.exists() else b'{"status": 404}', 5)
    return get


def test_registro_separa_programado_de_real(tmp_path):
    r = h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    f = r["fechas"]
    # OCDS tender (versión de la publicación): adjudicación programada; award y ficha: la real.
    assert f["adjudicacion_programada"].startswith("2025-08-18")
    assert f["resolucion_real"].startswith("2025-07-23")
    assert f["cierre_programado"].startswith("2025-07-03") and f["cierre_real"].startswith("2025-07-03")
    assert r["dias"]["prorroga_cierre"] == 0 and r["dias"]["atraso_resolucion"] < 0   # se adjudicó antes
    assert r["dias"]["cierre_a_resolucion"] == 20
    assert r["final"] and r["monto_adjudicado_clp"] == 4550000
    assert r["fuentes"] == {"ficha_publica": "ok", "ocds_tender": "ok", "ocds_award": "ok"}
    # La caché guarda el registro y la foto, sin la ficha cruda (pesa ~280 KB por licitación).
    d = tmp_path / "5061-55-L125"
    assert (d / "historial.json").exists() and (d / "licitacion.json").exists()
    assert not (d / "crudo" / "ficha.html").exists() and (d / "crudo" / "ocds_tender.json").exists()


def test_sin_ficha_no_hay_fecha_real_inventada():
    foto = {"codigo": "1-1-LE24", "estado": "Adjudicada", "fechas": {"adjudicacion": "2024-02-01T10:00"},
            "fuentes": [{"fuente": "ficha_publica", "estado": "error"}], "adjudicacion": None}
    r = h.registro_de_foto(foto, None)
    assert r["fechas"]["resolucion_real"] is None and r["fechas"]["adjudicacion_programada"] is None


def test_cache_final_no_se_vuelve_a_bajar_y_abierta_si(tmp_path):
    llamadas = []
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY)
    n = len(llamadas)
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY + timedelta(days=400))
    assert len(llamadas) == n                               # adjudicada: no cambia más
    abierta = {"codigo": "x", "final": False, "fecha_descarga": HOY.isoformat()}
    assert h.vigente(abierta, HOY + timedelta(days=6))
    assert not h.vigente(abierta, HOY + timedelta(days=7))
    assert not h.vigente({"error": "x", "fecha_descarga": HOY.isoformat()}, HOY + timedelta(days=1))


def test_codigo_inexistente_queda_como_error_y_sin_red_avisa(tmp_path):
    r = h.historial_de("1-1-LE24", tmp_path, obtener=falso_get(), hoy=HOY)
    assert r["error"] and h.vigente(r, HOY)
    from extractor.red import ErrorRed
    with pytest.raises(ErrorRed):
        h.historial_de("2-2-LE24", tmp_path, obtener=falso_get(caida=True), hoy=HOY)
    assert h.leer_registro(tmp_path, "2-2-LE24") is None   # se reintenta, no queda marcado


def test_orden_intercala_anios_de_lo_reciente_a_lo_antiguo():
    lic = [{"codigo": f"{a}-{i}", "fecha_publicacion": f"{a}-0{i}-01"} for a in (2022, 2023, 2024)
           for i in (1, 2, 3)][:-1]
    assert h.orden_de_descarga(lic) == ["2024-2", "2023-3", "2022-3", "2024-1", "2023-2", "2022-2",
                                        "2023-1", "2022-1"]


def test_avance(tmp_path):
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    h.historial_de("1-1-LE24", tmp_path, obtener=falso_get(), hoy=HOY)
    av = h.avance_historial(["5061-55-L125", "1-1-LE24", "6-36-LP26"], tmp_path, HOY)
    assert {k: av[k] for k in ("total", "listas", "con_error", "pendientes", "completo")} == {
        "total": 3, "listas": 1, "con_error": 1, "pendientes": 1, "completo": False}
    assert av["minutos_restantes"] == round(h.SEGUNDOS_POR_LICITACION / 60, 1)


def test_descargador_trabaja_en_segundo_plano(tmp_path):
    d = h.Descargador(tmp_path, obtener=falso_get(), hoy=lambda: HOY)
    d.pedir("c", ["5061-55-L125", "6-36-LP26"])
    d.esperar(10)
    assert not d.activo("c") and d.error is None
    assert h.avance_historial(["5061-55-L125", "6-36-LP26"], tmp_path, HOY)["completo"]


def test_descargador_se_detiene_si_mercado_publico_no_responde(tmp_path, monkeypatch):
    monkeypatch.setattr(h.time, "sleep", lambda s: None)
    d = h.Descargador(tmp_path, obtener=falso_get(caida=True), hoy=lambda: HOY)
    d.pedir("c", [f"{i}-1-LE24" for i in range(1, 9)])
    d.esperar(10)
    assert "sin red" in d.error and not d.activo("c")
    # Al volver a pedir, parte de nuevo con lo que falte.
    d.obtener = falso_get()
    d.pedir("c", ["5061-55-L125"])
    d.esperar(10)
    assert d.error is None and h.leer_registro(tmp_path, "5061-55-L125")["final"]


def test_conector_historial_del_universo(tmp_path):
    from conector.sesion import Sesion
    s = Sesion(tmp_path / "c.sqlite", ocr=(None, None), get=falso_get(), dir_historial=tmp_path / "hist")
    s._guardar_universo({"ids": ["1"], "ventanas": [], "licitaciones": {
        c: {"codigo": c, "fecha_publicacion": f} for c, f in
        (("5061-55-L125", "2025-06-18"), ("6-36-LP26", "2026-01-05"), ("1-1-LE24", "2024-01-01"))}})
    r, regs = s._historial_cliente(["1"], hoy=HOY, espera_s=10)
    assert r["avance"]["completo"] and r["avance"]["listas"] == 2 and r["avance"]["con_error"] == 1
    assert r["datos_disponibles"]["con_ambas"] == 1 and r["datos_disponibles"]["con_monto_adjudicado"] == 1
    t = time.monotonic()
    s._historial_cliente(["1"], hoy=HOY, espera_s=10)        # todo en caché: no espera
    assert time.monotonic() - t < 1


def test_registro_de_version_anterior_se_rehace_sin_red(tmp_path):
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    p = tmp_path / "5061-55-L125" / "historial.json"
    viejo = json.loads(p.read_text())
    viejo.pop("version")
    viejo["monto_adjudicado_clp"] = None
    p.write_text(json.dumps(viejo))

    def sin_red(url):
        raise AssertionError(f"no debía bajar {url}")
    r = h.historial_de("5061-55-L125", tmp_path, obtener=sin_red, hoy=HOY)
    assert r["version"] == h.VERSION and r["monto_adjudicado_clp"] == 4550000
    assert h.registro_al_dia(tmp_path, "5061-55-L125", HOY)["version"] == h.VERSION


# --- mejoras: paralelismo, consultas omitidas, muestra preliminar, cachés unificadas --------------
import threading  # noqa: E402

from extractor import foto as foto_mp  # noqa: E402
from extractor import red  # noqa: E402


def test_turno_por_dominio_con_reloj_simulado(monkeypatch):
    """El turno de red.py: 1 s entre consultas a un mismo dominio; dominios distintos no se esperan."""
    reloj = {"t": 100.0}
    monkeypatch.setattr(red.time, "monotonic", lambda: reloj["t"])
    monkeypatch.setattr(red.time, "sleep", lambda s: reloj.__setitem__("t", reloj["t"] + s))
    monkeypatch.setattr(red, "_ultima_llamada", {})
    inicios = []
    for dominio in ("www", "api", "www", "api", "api"):
        red._esperar_turno(dominio)
        inicios.append((dominio, reloj["t"]))
    assert inicios == [("www", 100.0), ("api", 100.0), ("www", 101.0), ("api", 101.0), ("api", 102.0)]
    # Una consulta que termina tarde corre el turno desde su término, sin pisar reservas futuras.
    red._ultima_llamada["api"] = 105.0
    red._marcar("api")
    assert red._ultima_llamada["api"] == 105.0


class _AbridorFalso:
    """Reemplaza al abridor de urllib: anota cuándo empieza cada consulta y responde fixtures."""

    def __init__(self, latencia=0.05):
        self.latencia, self.inicios, self._c = latencia, [], threading.Lock()

    def open(self, req, timeout=None):
        from urllib.parse import urlsplit
        with self._c:
            self.inicios.append((urlsplit(req.full_url).hostname, time.monotonic(), req.full_url))
        time.sleep(self.latencia)
        r = falso_get()(req.full_url)

        class _R:
            status, cuerpo = r.estado, r.cuerpo

            def read(self, n):
                return self.cuerpo

            def geturl(self):
                return req.full_url

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return _R()


def test_paralelo_ficha_y_ocds_a_la_vez_respetando_el_turno(tmp_path, monkeypatch):
    pausa = 0.2
    abridor = _AbridorFalso(latencia=0.15)
    monkeypatch.setattr(red, "PAUSA_ENTRE_LLAMADAS_S", pausa)
    monkeypatch.setattr(red, "_abridor", abridor)
    monkeypatch.setattr(red, "_ultima_llamada", {})
    d = h.Descargador(tmp_path, obtener=red.get, hoy=lambda: HOY, en_curso=2)
    codigos = ["5061-55-L125", "6-36-LP26", "5048-94-O126", "9-9-XX26"]
    d.pedir("c", codigos)
    d.esperar(20)
    assert h.avance_historial(codigos, tmp_path, HOY)["completo"]
    por_dominio = {}
    for dominio, t, _ in abridor.inicios:
        por_dominio.setdefault(dominio, []).append(t)
    for dominio, ts in por_dominio.items():
        ts.sort()
        assert all(b - a >= pausa - 0.01 for a, b in zip(ts, ts[1:])), dominio     # turno respetado
    # Hubo consultas a www y api en curso al mismo tiempo (cada dominio con su turno).
    www, api = por_dominio["www.mercadopublico.cl"], por_dominio["api.mercadopublico.cl"]
    assert any(abs(a - w) < 0.15 for w in www for a in api)
    assert len(www) == 4 and len(api) == 8


def test_paralelo_apagado_por_defecto_en_foto_extraer(tmp_path):
    orden = []
    foto_mp.extraer("5061-55-L125", tmp_path, obtener=falso_get(orden), hoy=HOY)
    assert ["DetailsAcquisition" in orden[0], "/tender/" in orden[1], "/award/" in orden[2]] == [True] * 3


@pytest.mark.parametrize("estado, oferentes, origen", [
    ("Sin ofertas recibidas", 0, "estado_buscador"),
    ("Revocada", None, None),
    ("Cancelada por el organismo", None, None),
])
def test_award_omitido_por_estado_del_buscador(tmp_path, estado, oferentes, origen):
    llamadas = []
    r = h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY, estado_buscador=estado)
    assert not any("/award/" in u for u in llamadas)
    assert any("/tender/" in u for u in llamadas) and any("DetailsAcquisition" in u for u in llamadas)
    assert r["fuentes"]["ocds_award"] == "omitida" and estado.split()[0] in r["omitidas"]["ocds_award"]
    assert r["n_oferentes"] == oferentes and r["n_oferentes_origen"] == origen
    assert r["monto_adjudicado_clp"] is None and r["adjudicaciones"] == []
    # Tender (programada) y ficha (resolución) siguen.
    assert r["fechas"]["adjudicacion_programada"] and r["fechas"]["resolucion_real"]
    foto = json.loads((tmp_path / "5061-55-L125" / "licitacion.json").read_text())
    award = next(f for f in foto["fuentes"] if f["fuente"] == "ocds_award")
    assert award["estado"] == "omitida" and award["estado_buscador"] == estado


def test_award_se_pide_si_el_estado_no_lo_descarta(tmp_path):
    llamadas = []
    r = h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(llamadas), hoy=HOY,
                       estado_buscador="Adjudicada a uno o varios proveedores")
    assert any("/award/" in u for u in llamadas) and r["omitidas"] == {}
    assert r["n_oferentes_origen"] == "ocds_award"


def test_metricas_no_cuentan_lo_omitido_como_cero(tmp_path):
    from agente.reglas.metricas_cliente import metricas_cliente
    regs = [h.historial_de("5061-55-L125", tmp_path / "a", obtener=falso_get(), hoy=HOY),
            {**h.historial_de("5061-55-L125", tmp_path / "b", obtener=falso_get(), hoy=HOY,
                              estado_buscador="Sin ofertas recibidas"), "codigo": "2-2-LE25"},
            {**h.historial_de("5061-55-L125", tmp_path / "c", obtener=falso_get(), hoy=HOY,
                              estado_buscador="Revocada"), "codigo": "3-3-LE25", "estado": "Revocada"}]
    regs[1]["estado"] = "Desierta (o art. 3 ó 9 Ley 19.886)"
    universo = [{"codigo": r["codigo"], "fecha_publicacion": "2025-06-18", "estado": r["estado"]} for r in regs]
    m = metricas_cliente(universo, regs, HOY)
    c = m["competencia"]
    # La adjudicada (award) y la sin ofertas (0 por estado) cuentan; la revocada queda fuera, no como 0.
    assert c["oferentes"]["n"] == 2 and c["sin_oferentes"]["ejemplos"] == ["2-2-LE25"]
    assert c["ceros_por_estado_sin_ofertas"] == 1 and c["fuera_por_award_omitido"] == ["3-3-LE25"]
    mo = m["montos"]
    assert mo["adjudicadas_sin_monto_adjudicado"]["n"] == 1 and mo["adjudicadas_sin_monto_adjudicado"]["casos"] == 0
    assert mo["sin_adjudicacion_award_omitido"] == 2 and mo["monto_adjudicado_clp"]["n"] == 1
    assert m["cobertura"]["consultas_omitidas"] == {"ocds_award": 2}


def _registro_listo(d, codigo):
    h._escribir(d, codigo, {"codigo": codigo, "final": True, "fecha_descarga": HOY.isoformat(),
                            "version": h.VERSION})


def test_muestra_preliminar_minimo_y_por_anio(tmp_path):
    codigos = [f"{i}-1-LE{a % 100}" for a in (2022, 2023, 2024) for i in range(40)]
    anios = {c: "20" + c[-2:] for c in codigos}
    for c in [c for c in codigos if c.endswith("22")][:40] + [c for c in codigos if c.endswith("23")][:19]:
        _registro_listo(tmp_path, c)
    av = h.avance_historial(codigos, tmp_path, HOY, anios)
    assert av["listas"] == 59 and not av["muestra_preliminar"]            # menos de 60
    _registro_listo(tmp_path, "0-1-LE24")
    av = h.avance_historial(codigos, tmp_path, HOY, anios)
    assert av["listas"] == 60 and not av["muestra_preliminar"]            # 2024 con 1 de 3
    _registro_listo(tmp_path, "1-1-LE24")
    _registro_listo(tmp_path, "2-1-LE24")
    av = h.avance_historial(codigos, tmp_path, HOY, anios)
    assert av["muestra_preliminar"] and not av["completo"]
    assert av["muestra"]["por_anio"]["2024"] == {"total": 40, "listas": 3, "con_error": 0}


def test_muestra_con_universo_chico_y_anio_con_errores(tmp_path):
    codigos = ["1-1-LE24", "2-1-LE24", "3-1-LE25"]
    anios = {"1-1-LE24": "2024", "2-1-LE24": "2024", "3-1-LE25": "2025"}
    _registro_listo(tmp_path, "1-1-LE24")
    _registro_listo(tmp_path, "2-1-LE24")
    assert not h.avance_historial(codigos, tmp_path, HOY, anios)["muestra_preliminar"]
    h._escribir(tmp_path, "3-1-LE25", {"codigo": "3-1-LE25", "error": "x", "fecha_descarga": HOY.isoformat()})
    av = h.avance_historial(codigos, tmp_path, HOY, anios)
    assert av["completo"] and av["muestra_preliminar"] and av["muestra"]["minimo"] == 2


class _DescargadorQuieto:
    """Deja las pendientes como pendientes (el hilo real se prueba aparte)."""
    error = None

    def pedir(self, *a, **k):
        self.pedido = a

    def esperar(self, s):
        pass

    def activo(self, clave):
        return True


def _sesion_con_universo(tmp_path, n_listas, monkeypatch, n=70):
    from conector.sesion import Sesion
    from extractor import cliente as ext_cliente
    s = Sesion(tmp_path / "c.sqlite", ocr=(None, None), get=falso_get(), dir_historial=tmp_path / "hist",
               dir_descargas=tmp_path / "descargas")
    lic = {f"{i}-1-LE{24 + i % 2}": {"codigo": f"{i}-1-LE{24 + i % 2}", "fecha_publicacion": f"202{4 + i % 2}-03-01",
                                     "estado": "Adjudicada a uno o varios proveedores"} for i in range(n)}
    s._guardar_universo({"ids": ["9"], "ventanas": [], "licitaciones": lic})
    base = h.historial_de("5061-55-L125", tmp_path / "base", obtener=falso_get(), hoy=HOY)
    for c in list(lic)[:n_listas]:
        h._escribir(tmp_path / "hist", c, {**base, "codigo": c, "fecha_descarga": date.today().isoformat()})
    s._descargador = _DescargadorQuieto()
    monkeypatch.setattr(ext_cliente, "identificar_cliente", lambda **k: {
        "estado": "identificado", "identidad": {"nombre": "X", "ids": ["9"], "region": 10}})
    monkeypatch.setattr(s, "_universo_cliente", lambda identidad: (
        {"avance": {"completo": True, "paginas_leidas": 7, "paginas_estimadas": 7, "licitaciones": n}}, {}))
    return s


def test_conector_sin_muestra_solo_informa_avance(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 30, monkeypatch)
    r = s.cliente_analizar({"nombre": "x"})
    assert "metricas" not in r and r["etapa"] == "historial"
    assert not r["historial"]["avance"]["muestra_preliminar"]
    assert "Aún no hay métricas" in r["siguiente_paso"] and "60" in r["siguiente_paso"]


def test_conector_con_muestra_entrega_metricas_preliminares(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 60, monkeypatch)
    r = s.cliente_analizar({"nombre": "x"})
    assert r["etapa"] == "metricas" and r["historial"]["avance"]["muestra_preliminar"]
    cob = r["metricas"]["cobertura"]
    assert cob["preliminar"] and cob["con_historial"] == 60 and cob["universo"] == 70
    assert cob["por_anio"] == {"2024": {"con_historial": 30, "universo": 35},
                               "2025": {"con_historial": 30, "universo": 35}}
    assert "PRELIMINARES" in r["siguiente_paso"] and "n de N" in r["siguiente_paso"]
    assert "no saques conclusiones definitivas" in r["siguiente_paso"]


def test_conector_historial_completo_no_es_preliminar(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 12, monkeypatch, n=12)
    r = s.cliente_analizar({"nombre": "x"})
    assert not r["metricas"]["cobertura"]["preliminar"] and "PRELIMINARES" not in r["siguiente_paso"]


def _foto_del_usuario(carpeta, codigo="5061-55-L125", hoy=HOY):
    f = foto_mp.extraer(codigo, carpeta, obtener=falso_get(), hoy=hoy)
    lic = carpeta / codigo / "licitacion.json"
    f["documentos"] = [{"doc_id": "BA-1", "tipo": "bases_administrativas", "ruta": "/privado/bases.pdf"}]
    f["adjuntos"] = {"estado": "registrados", "registrados": 1}
    lic.write_text(json.dumps(f))
    return carpeta / codigo


def test_historial_reutiliza_foto_del_usuario_sin_red(tmp_path):
    carpeta = _foto_del_usuario(tmp_path / "usuario")

    def sin_red(url):
        raise AssertionError(f"no debía bajar {url}")
    r = h.historial_de("5061-55-L125", tmp_path / "hist", obtener=sin_red, hoy=HOY, foto_usuario=carpeta)
    assert r["origen_foto"] == "carpeta_usuario" and r["fechas"]["adjudicacion_programada"]
    assert r["monto_adjudicado_clp"] == 4550000
    # A la caché del historial no pasan sus adjuntos ni la ficha cruda.
    copia = json.loads((tmp_path / "hist" / "5061-55-L125" / "licitacion.json").read_text())
    assert "documentos" not in copia and "adjuntos" not in copia
    assert not (tmp_path / "hist" / "5061-55-L125" / "crudo" / "ficha.html").exists()
    assert "privado" not in json.dumps(r)


def test_historial_pide_solo_el_tender_si_la_foto_del_usuario_no_lo_trae(tmp_path):
    carpeta = _foto_del_usuario(tmp_path / "usuario")
    (carpeta / "crudo" / "ocds_tender.json").unlink()
    llamadas = []
    r = h.historial_de("5061-55-L125", tmp_path / "hist", obtener=falso_get(llamadas), hoy=HOY, foto_usuario=carpeta)
    assert len(llamadas) == 1 and "/tender/" in llamadas[0]
    assert r["fechas"]["adjudicacion_programada"].startswith("2025-08-18")


def test_foto_abierta_y_vieja_del_usuario_no_se_usa(tmp_path):
    carpeta = _foto_del_usuario(tmp_path / "usuario", "6-36-LP26", hoy=HOY - timedelta(days=10))
    llamadas = []
    r = h.historial_de("6-36-LP26", tmp_path / "hist", obtener=falso_get(llamadas), hoy=HOY, foto_usuario=carpeta)
    assert r["origen_foto"] == "descarga" and any("DetailsAcquisition" in u for u in llamadas)


def test_sesion_pasa_las_fotos_del_usuario_al_descargador(tmp_path, monkeypatch):
    s = _sesion_con_universo(tmp_path, 0, monkeypatch, n=2)
    (tmp_path / "descargas" / "0-1-LE24").mkdir(parents=True)          # foto del usuario en descargas
    (tmp_path / "descargas" / "0-1-LE24" / "licitacion.json").write_text('{"codigo": "0-1-LE24"}')
    s._historial_cliente(["9"], hoy=HOY, espera_s=0)
    clave, pendientes, contexto = s._descargador.pedido
    assert contexto["0-1-LE24"]["foto"] == tmp_path / "descargas" / "0-1-LE24"
    assert contexto["1-1-LE25"] == {"estado": "Adjudicada a uno o varios proveedores", "foto": None}


def test_exportar_final_reutiliza_ocds_y_pide_solo_la_ficha(tmp_path):
    h.historial_de("5061-55-L125", tmp_path / "hist", obtener=falso_get(), hoy=HOY)
    llamadas = []
    f = h.exportar_a("5061-55-L125", tmp_path / "hist", tmp_path / "descargas", obtener=falso_get(llamadas), hoy=HOY)
    assert len(llamadas) == 1 and "DetailsAcquisition" in llamadas[0]
    d = tmp_path / "descargas" / "5061-55-L125"
    assert (d / "crudo" / "ficha.html").exists() and (d / "crudo" / "ocds_award.json").exists()
    assert f["adjudicacion"]["adjudicaciones"][0]["monto_clp"] == 4550000
    assert {x["fuente"]: x.get("reutilizada") is not None for x in f["fuentes"]} == {
        "ficha_publica": False, "ocds_tender": True, "ocds_award": True}


def test_exportar_abierta_refresca_ficha_y_award(tmp_path):
    h.historial_de("6-36-LP26", tmp_path / "hist", obtener=falso_get(), hoy=HOY)
    llamadas = []
    h.exportar_a("6-36-LP26", tmp_path / "hist", tmp_path / "descargas", obtener=falso_get(llamadas), hoy=HOY)
    assert sorted("ficha" if "Details" in u else "award" if "/award/" in u else "tender" for u in llamadas) == [
        "award", "ficha"]


def test_sesion_descargar_usa_la_cache_del_historial(tmp_path):
    from conector.sesion import Sesion
    h.historial_de("5061-55-L125", tmp_path / "hist", obtener=falso_get(), hoy=HOY)
    llamadas = []
    s = Sesion(tmp_path / "c.sqlite", ocr=(None, None), get=falso_get(llamadas), dir_historial=tmp_path / "hist",
               dir_descargas=tmp_path / "descargas")
    r = s.descargar("5061-55-L125")
    assert r["estado"] and len(llamadas) == 1 and (tmp_path / "descargas" / "5061-55-L125" / "crudo" / "ficha.html").exists()


def test_registro_v2_se_rehace_con_los_campos_nuevos_sin_red(tmp_path):
    h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY, estado_buscador="Revocada")
    p = tmp_path / "5061-55-L125" / "historial.json"
    v2 = json.loads(p.read_text())
    for k in ("omitidas", "n_oferentes_origen", "origen_foto"):
        v2.pop(k)
    v2["version"] = 2
    p.write_text(json.dumps(v2))

    def sin_red(url):
        raise AssertionError(url)
    r = h.historial_de("5061-55-L125", tmp_path, obtener=sin_red, hoy=HOY)
    assert r["version"] == 3 and "ocds_award" in r["omitidas"] and r["origen_foto"] == "descarga"


def test_registro_viejo_sin_foto_en_cache_se_vuelve_a_procesar(tmp_path):
    h._escribir(tmp_path, "5061-55-L125", {"codigo": "5061-55-L125", "final": True, "version": 1,
                                           "fecha_descarga": HOY.isoformat()})
    assert h.registro_al_dia(tmp_path, "5061-55-L125", HOY) is None
    r = h.historial_de("5061-55-L125", tmp_path, obtener=falso_get(), hoy=HOY)
    assert r["version"] == h.VERSION


def test_al_cerrarse_el_proceso_no_se_marcan_errores(tmp_path, monkeypatch):
    """Visto en vivo: al terminar el proceso, los hilos de fondo fallaban con RuntimeError y la
    caché quedaba con 166 «errores» que no se reintentaban hasta el otro día."""
    monkeypatch.setattr(h.sys, "is_finalizing", lambda: True)

    def cerrando(url):
        raise RuntimeError("cannot schedule new futures after interpreter shutdown")
    d = h.Descargador(tmp_path, obtener=cerrando, hoy=lambda: HOY)
    d.pedir("c", ["5061-55-L125", "6-36-LP26"])
    d.esperar(5)
    assert h.leer_registro(tmp_path, "5061-55-L125") is None and h.leer_registro(tmp_path, "6-36-LP26") is None
