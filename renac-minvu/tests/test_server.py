"""Pruebas sin red de renac-minvu (licitaciones, etiquetas y caché).

Ejecutar desde renac-minvu/:  .\\.venv\\Scripts\\python -m unittest discover -s tests -v
"""

import asyncio
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as s  # noqa: E402

HOST = "https://proveedores-tecnicos.minvu.gob.cl"
OFERTANTE = (
    "El RUT 77544827 (CONSTRUCTORA X SPA) SÍ registra inscripción en el RENAC (MINVU): "
    "VIGENTE, rol 467, región 4; rubros: A-1 VIVIENDAS (cat. 4); A-2 EDIFICIOS QUE NO "
    "CONSTITUYEN VIVIENDAS (cat. 4); B-1 OBRAS VIALES (cat. 4); B-2 OBRAS SANITARIAS (cat. 4)."
)


def articulo(n: int, href: str, nombre: str, id_lic: str = "") -> str:
    extracto = f"Licitación ID: {id_lic}" if id_lic else "sin id"
    return (
        f'<article id="post-{n}"><h2 class="entry-title"><a href="{href}">{nombre}</a></h2>'
        f'<div class="post-content-inner">{extracto}</div></article>'
    )


def ficha_html(id_lic: str, cierre: str = "28-12-2099 15:00:00", desc: str = "Obras varias") -> str:
    return (
        '<div class="entry-content"><p>Licitación ID: ' + id_lic + "</p>"
        "<p>Responsable de esta licitación: SERVIU DE PRUEBA</p>"
        f"<p>Fecha de Cierre: {cierre}</p><p>Descripción: {desc}</p>"
        '<a href="https://www.mercadopublico.cl/ficha?id=' + id_lic + '">Ver oferta</a>'
        "</div><!-- .entry-content -->"
    )


class ConDBTemporal(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self._db_original = s.DB_PATH
        self._descargar_original = s._descargar
        s.DB_PATH = Path(self._dir.name) / "cache.db"

    def tearDown(self):
        s.DB_PATH = self._db_original
        s._descargar = self._descargar_original
        self._dir.cleanup()


# --------------------------------------------------------------- problema 1
class ValidarRutTest(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(s.validar_rut_sin_dv(" 77544827 "), "77544827")
        self.assertEqual(s.validar_rut_sin_dv("123456"), "123456")
        for malo in ("", "abc", "12345", "123456789", "77.544.827-K", "77544827K",
                     "７７５４４８２７", "٧٧٥٤٤٨٢٧"):
            self.assertIsNone(s.validar_rut_sin_dv(malo), malo)


class CacheRenacTest(ConDBTemporal):
    def setUp(self):
        super().setUp()
        self._consultar_original = s.consultar_portal
        self.llamadas = 0

    def tearDown(self):
        s.consultar_portal = self._consultar_original
        super().tearDown()

    def _portal(self, respuesta: str, completa: bool):
        async def falso(rut):
            self.llamadas += 1
            return respuesta, completa
        s.consultar_portal = falso

    async def test_respuesta_completa_se_cachea(self):
        self._portal(OFERTANTE, True)
        self.assertEqual(await s.verificar_renac_minvu("77544827"), OFERTANTE)
        self.assertEqual(await s.verificar_renac_minvu("77544827"), OFERTANTE)
        self.assertEqual(self.llamadas, 1)

    async def test_sin_rubros_por_falla_de_ficha_no_se_cachea(self):
        sin_rubros = "El RUT 77544827 (X) SÍ registra inscripción en el RENAC (MINVU): VIGENTE, rol 1, región 4."
        self._portal(sin_rubros, False)
        self.assertEqual(await s.verificar_renac_minvu("77544827"), sin_rubros)
        self.assertIsNone(s.leer_cache("77544827"))
        await s.verificar_renac_minvu("77544827")
        self.assertEqual(self.llamadas, 2)

    async def test_error_no_se_cachea(self):
        async def caido(rut):
            raise TimeoutError("Timeout 30000ms exceeded")
        s.consultar_portal = caido
        respuesta = await s.verificar_renac_minvu("77544827")
        self.assertTrue(respuesta.startswith("No se pudo consultar el portal MINVU"), respuesta)
        self.assertIsNone(s.leer_cache("77544827"))

    async def test_rut_unicode_no_llega_al_portal(self):
        self._portal(OFERTANTE, True)
        self.assertEqual(await s.verificar_renac_minvu("７７５４４８２７"), s.MENSAJE_RUT)
        self.assertEqual(self.llamadas, 0)


# --------------------------------------------------------------- problema 2
class EtiquetasTest(unittest.TestCase):
    req_a1 = {"rubros": ["A1"], "categorias": [2], "menciona_renac": True}

    def test_vigente_sin_rubros_leidos_no_es_brecha(self):
        etiqueta = s._etiquetar({"requisitos": self.req_a1}, "vigente", {})
        self.assertTrue(etiqueta.startswith("[Revisar bases]"), etiqueta)
        self.assertNotIn("Brecha", etiqueta)

    def test_brecha_y_coincidencia(self):
        of = s._rubros_ofertante(OFERTANTE)
        self.assertTrue(
            s._etiquetar({"requisitos": {"rubros": ["C1"], "categorias": [], "menciona_renac": True}},
                         "vigente", of).startswith("[Brecha de rubro]"))
        etiqueta = s._etiquetar({"requisitos": self.req_a1}, "vigente", of)
        self.assertTrue(etiqueta.startswith("[Rubro coincide] (A1)"), etiqueta)
        self.assertIn("categoría exigida 2ª, ofertante 4ª", etiqueta)

    def test_estados_del_ofertante(self):
        lic = {"requisitos": self.req_a1}
        self.assertEqual(s._etiquetar(lic, "no_inscrito", {}), "[No inscrito en RENAC]")
        self.assertEqual(s._etiquetar(lic, "no_vigente", {}), "[RENAC no vigente]")
        self.assertEqual(s._etiquetar(lic, "error", {}), "[Estado RENAC no disponible]")


# --------------------------------------------------------------- problema 4
class ExtraccionRubrosTest(unittest.TestCase):
    def test_direccion_no_es_rubro(self):
        req = s._extraer_requisitos("Descripción: Pavimentación pasaje B 2 y calle A 1, villa Los Registros.")
        self.assertEqual(req["rubros"], [])

    def test_lote_no_es_rubro(self):
        self.assertEqual(s._extraer_requisitos("Obras en Lote C-1, sector Las Rosas.")["rubros"], [])

    def test_requisito_real(self):
        req = s._extraer_requisitos(
            "Requisitos: inscrito en el Registro Nacional de Contratistas del MINVU (DS 127), "
            "rubro A1 en 2ª categoría o superior."
        )
        self.assertEqual(req, {"menciona_renac": True, "rubros": ["A1"], "categorias": [2]})

    def test_rubro_lejos_del_contexto_no_cuenta(self):
        texto = "Se exige RENAC. " + "x" * 200 + " Etapa B 2 del loteo."
        self.assertEqual(s._extraer_requisitos(texto)["rubros"], [])


# ------------------------------------------------------------ problemas 7 y 8
class RubrosOfertanteTest(unittest.TestCase):
    def test_formato_normal(self):
        self.assertEqual(s._rubros_ofertante(OFERTANTE), {"A1": 4, "A2": 4, "B1": 4, "B2": 4})

    def test_nombre_con_parentesis(self):
        self.assertEqual(s._rubros_ofertante("x; rubros: C-3 OBRAS (ELECTRICAS) (cat. 1)."), {"C3": 1})

    def test_dos_registros_se_queda_la_mejor_categoria(self):
        texto = ("x: VIGENTE, rol 1, región 4; rubros: A-1 VIVIENDAS (cat. 2) | "
                 "VIGENTE, rol 9, región 13; rubros: A-1 VIVIENDAS (cat. 4); B-1 OBRAS VIALES (cat. 3).")
        self.assertEqual(s._rubros_ofertante(texto), {"A1": 2, "B1": 3})

    def test_rubro_no_vigente_se_ignora(self):
        texto = "x; rubros: A-1 VIVIENDAS (cat. 4); B-2 OBRAS SANITARIAS (cat. 3) [NO VIGENTE]."
        self.assertEqual(s._rubros_ofertante(texto), {"A1": 4})

    def test_rubro_sin_categoria(self):
        self.assertEqual(s._rubros_ofertante("x; rubros: A-1 VIVIENDAS."), {"A1": None})
        etiqueta = s._etiquetar(
            {"requisitos": {"rubros": ["A1"], "categorias": [1], "menciona_renac": True}},
            "vigente", {"A1": None})
        self.assertEqual(etiqueta, "[Rubro coincide] (A1)")


# --------------------------------------------------------------- problema 5
class DominioTest(unittest.TestCase):
    def test_descargar_rechaza_otros_esquemas_y_sitios(self):
        for url in ("file:///C:/Windows/win.ini", "http://proveedores-tecnicos.minvu.gob.cl/x/",
                    "https://evil.example/x/", "https://proveedores-tecnicos.minvu.gob.cl.evil.example/"):
            with self.assertRaises(ValueError, msg=url):
                s._descargar(url)

    def test_listado_ignora_links_externos_y_resuelve_relativos(self):
        pagina = (articulo(1, "file:///C:/secreto.txt", "Falsa")
                  + articulo(2, "https://otro.sitio/x/", "Otra")
                  + articulo(3, "/obra-real/", "Real", "1-2-O126"))
        items = s._parsear_listado(pagina)
        self.assertEqual([i["url"] for i in items], [HOST + "/obra-real/"])


# ------------------------------------------------------------------ problema 9
class CierreTest(unittest.TestCase):
    ahora = datetime(2026, 12, 19, 12, 0)

    def test_esta_cerrada(self):
        self.assertTrue(s._esta_cerrada("15-12-2026 15:30:00", self.ahora))
        self.assertTrue(s._esta_cerrada("19-12-2026 9:00", self.ahora))
        self.assertFalse(s._esta_cerrada("19-12-2026", self.ahora))  # sin hora: fin del día
        self.assertFalse(s._esta_cerrada("28-12-2026 15:00:00", self.ahora))
        self.assertFalse(s._esta_cerrada("", self.ahora))
        self.assertFalse(s._esta_cerrada("31-02-2026", self.ahora))

    def test_linea_marca_cerrada_sin_ocultarla(self):
        lic = {"id": "1-1-O126", "nombre": "Obra", "organismo": "SERVIU",
               "cierre": "15-12-2026 15:30:00", "url": HOST + "/obra/"}
        self.assertIn("cierre: 15-12-2026 15:30:00 [Cerrada]", s._linea_licitacion(lic, self.ahora))
        lic["cierre"] = "28-12-2026 15:00:00"
        self.assertNotIn("[Cerrada]", s._linea_licitacion(lic, self.ahora))


# --------------------------------------------------- problemas 3, 12 y 14
class CacheFichasTest(ConDBTemporal):
    item = {"id": "999-1-O126", "url": HOST + "/x/", "nombre": "X", "extracto": ""}

    async def test_pagina_de_error_no_se_guarda(self):
        s._descargar = lambda url: "<html><body>503 Service Unavailable</body></html>"
        await s._obtener_ficha(self.item)
        self.assertIsNone(s._leer_ficha_cache("999-1-O126"))

    async def test_ficha_util_se_guarda_y_se_reutiliza(self):
        llamadas = []
        s._descargar = lambda url: llamadas.append(url) or ficha_html("999-1-O126")
        f1 = await s._obtener_ficha(self.item)
        f2 = await s._obtener_ficha(self.item)
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(f1["organismo"], "SERVIU DE PRUEBA")
        self.assertEqual(f1, f2)

    async def test_si_la_descarga_falla_usa_la_guardada(self):
        s._descargar = lambda url: ficha_html("999-1-O126")
        await s._obtener_ficha(self.item)
        self._envejecer("999-1-O126", dias=2)

        def caido(url):
            raise urllib.error.URLError("timed out")
        s._descargar = caido
        self.assertEqual((await s._obtener_ficha(self.item))["organismo"], "SERVIU DE PRUEBA")

    async def test_abierta_se_refresca_y_ve_la_prorroga(self):
        s._descargar = lambda url: ficha_html("999-1-O126", cierre="20-12-2099 10:00:00")
        await s._obtener_ficha(self.item)
        self._envejecer("999-1-O126", dias=1)
        s._descargar = lambda url: ficha_html("999-1-O126", cierre="30-12-2099 10:00:00")
        self.assertEqual((await s._obtener_ficha(self.item))["cierre"], "30-12-2099 10:00:00")

    def test_regla_de_vigencia_de_la_cache(self):
        hoy = date(2026, 12, 19)
        abierta = {"cierre": "28-12-2026 15:00:00"}
        cerrada_antes = {"cierre": "10-12-2026 15:00:00"}
        self.assertTrue(s._ficha_cache_vigente(abierta, "2026-12-19", hoy))
        self.assertFalse(s._ficha_cache_vigente(abierta, "2026-12-18", hoy))
        self.assertTrue(s._ficha_cache_vigente(cerrada_antes, "2026-12-12", hoy))
        self.assertFalse(s._ficha_cache_vigente({"cierre": ""}, "2026-12-12", hoy))

    def test_conexiones_se_cierran(self):
        s.guardar_cache("123456", "x")
        self.assertEqual(s.leer_cache("123456"), "x")
        s._guardar_ficha_cache("1-1-O1", HOST + "/a/", {"cierre": ""})
        s._leer_ficha_cache("1-1-O1")
        os.remove(s.DB_PATH)  # en Windows falla si quedó una conexión abierta
        self.assertFalse(s.DB_PATH.exists())

    def _envejecer(self, id_lic: str, dias: int):
        import sqlite3
        con = sqlite3.connect(s.DB_PATH)
        with con:
            con.execute("UPDATE requisitos_ds127 SET descargada = ? WHERE id = ?",
                        ((date.today() - timedelta(days=dias)).isoformat(), id_lic))
        con.close()


# ------------------------------------------------- problemas 6, 10 y 11
class ListadoTest(ConDBTemporal):
    def _portal(self, n_items: int, demora: float = 0.0, registro: list | None = None):
        listado = "".join(articulo(i, f"{HOST}/obra-{i}/", f"OBRA {i}", f"{i}-1-O126")
                          for i in range(1, n_items + 1))
        activos = {"n": 0, "max": 0}
        lock = threading.Lock()

        def descargar(url):
            if registro is not None:
                registro.append(url)
            if "obra-" not in url:
                return listado if "page/" not in url else ""
            with lock:
                activos["n"] += 1
                activos["max"] = max(activos["max"], activos["n"])
            time.sleep(demora)
            with lock:
                activos["n"] -= 1
            i = url.rstrip("/").rsplit("-", 1)[1]
            return ficha_html(f"{i}-1-O126")
        s._descargar = descargar
        return activos

    async def test_formato_cambiado_da_error_claro(self):
        s._descargar = lambda url: "<html><div class='nuevo'></div></html>"
        respuesta = await s.buscar_licitaciones_minvu()
        self.assertIn("No se pudo consultar", respuesta)
        self.assertIn("cambiado su formato", respuesta)

    async def test_descargas_paralelas_limitadas(self):
        activos = self._portal(12, demora=0.05)
        await s.buscar_licitaciones_minvu(limite=12)
        self.assertLessEqual(activos["max"], s.MAX_DESCARGAS_PARALELAS)
        self.assertGreater(activos["max"], 0)

    async def test_nota_cuando_limite_fuera_de_rango(self):
        self._portal(25)
        r0 = await s.buscar_licitaciones_minvu(limite=0)
        self.assertIn("se usó 1", r0)
        self.assertEqual(r0.count("OBRA "), 1)
        r50 = await s.buscar_licitaciones_minvu(limite=50)
        self.assertIn("se usó 20", r50)
        self.assertEqual(r50.count("OBRA "), 20)
        r5 = await s.buscar_licitaciones_minvu(limite=5)
        self.assertNotIn("Nota", r5)

    async def test_palabra_clave_con_tilde_y_mayusculas(self):
        self._portal(3)
        respuesta = await s.buscar_licitaciones_minvu(palabra_clave="ÓBRA 2", limite=5)
        self.assertIn("OBRA 2", respuesta)
        self.assertNotIn("OBRA 1", respuesta)

    async def test_evaluar_estructurado(self):
        self._portal(3)

        async def renac_falso(rut):
            return OFERTANTE
        original = s.verificar_renac_minvu
        s.verificar_renac_minvu = renac_falso
        try:
            r = await s.evaluar_estructurado("77544827", limite=50)
        finally:
            s.verificar_renac_minvu = original
        self.assertEqual(r["estado"], "vigente")
        self.assertEqual(r["rubros"], {"A1": 4, "A2": 4, "B1": 4, "B2": 4})
        self.assertEqual(r["limite"], 20)
        self.assertIn("se usó 20", r["nota_limite"])
        self.assertEqual(len(r["licitaciones"]), 3)
        self.assertEqual({l["clase"] for l in r["licitaciones"]}, {"revisar"})
        self.assertEqual(set(r["licitaciones"][0]) >= {"id", "cierre", "cerrada", "url", "etiqueta"}, True)
        self.assertEqual(await s.evaluar_estructurado("abc"), {"error": s.MENSAJE_RUT})

    def test_clase_etiqueta(self):
        self.assertEqual(s._clase_etiqueta("[Rubro coincide] (A1)"), "coincide")
        self.assertEqual(s._clase_etiqueta("[Brecha de rubro] (pide C1)"), "brecha")
        self.assertEqual(s._clase_etiqueta("[Revisar bases] (x)"), "revisar")
        self.assertEqual(s._clase_etiqueta("[RENAC no vigente]"), "no_vigente")
        self.assertEqual(s._clase_etiqueta("[Estado RENAC no disponible]"), "sin_estado")

    async def test_evaluar_no_excluye_ninguna(self):
        self._portal(4)

        async def renac_falso(rut):
            return OFERTANTE
        original = s.verificar_renac_minvu
        s.verificar_renac_minvu = renac_falso
        try:
            respuesta = await s.evaluar_licitaciones_minvu("77544827", limite=4)
        finally:
            s.verificar_renac_minvu = original
        for i in range(1, 5):
            self.assertIn(f"OBRA {i}", respuesta)
        self.assertEqual(respuesta.count("[Revisar bases]"), 4)


if __name__ == "__main__":
    unittest.main()
