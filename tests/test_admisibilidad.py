"""Revisión de admisibilidad de la oferta (N4): ficha + bases, sin LLM ni red."""
import json
import sqlite3
from datetime import date

import pytest

from agente.ingesta.indice import Indice
from agente.reglas.admisibilidad import revisar_admisibilidad
from conector.sesion import RAIZ
from tests.test_conector import conversar

FOTO_C01 = RAIZ / "evals" / "casos" / "C01" / "foto"
FOTO_REAL = RAIZ / "tests" / "datos" / "ficha_admisibilidad"   # sintética, versionada
HOY = date(2026, 12, 19)


def _indice(caso, foto):
    idx = Indice(sqlite3.connect(":memory:"), ocr=(None, None))
    idx.ingerir_foto(caso, foto)
    return idx


def _chequeo(res, nombre):
    return next(c for c in res["chequeos_oferta"] if c["chequeo"] == nombre)


def test_checklist_desde_bases_con_citas_textuales_verificables():
    idx = _indice("C01", FOTO_C01)
    res = revisar_admisibilidad(idx, "C01", hoy=HOY)
    seriedad = next(r for r in res["requisitos"] if r["id"] == "garantia_seriedad")
    assert res["fuentes"]["bases_administrativas"] == ["BA-01"]
    assert seriedad["porcentaje_bases"] == 1.0
    assert seriedad["monto_minimo_clp_segun_bases"] == 4_500_000        # 1% de 450 MM
    for c in seriedad["citas_bases"]:                                 # cita = substring exacto de la página
        assert c["cita"] in idx.pagina("C01", c["doc_id"], c["pagina"])
    assert res["chequeos_oferta"] == [] and res["resumen"]["lista_para_enviar"] is None


def test_contraste_de_oferta_con_bases_marca_fallas():
    idx = _indice("C01", FOTO_C01)
    oferta = {"garantia_seriedad": {"monto_clp": 4_000_000}, "oferta_total_clp": 470_000_000,
              "itemizado_total_clp": 469_000_000, "fecha_entrega": "2027-01-04"}
    res = revisar_admisibilidad(idx, "C01", oferta, hoy=HOY)
    assert _chequeo(res, "garantia_seriedad_monto")["estado"] == "falla"
    assert _chequeo(res, "garantia_seriedad_monto")["diferencia_clp"] == -500_000
    assert _chequeo(res, "itemizado_cuadra_con_oferta")["estado"] == "falla"
    assert _chequeo(res, "oferta_sobre_presupuesto")["estado"] == "falla"
    assert _chequeo(res, "entrega_antes_del_cierre")["estado"] == "ok"
    assert res["resumen"]["lista_para_enviar"] is False


def test_ficha_sin_bases_garantia_vencimiento_glosa_y_emision():
    idx = _indice("9999-7-LP26", FOTO_REAL)
    lic = json.loads((FOTO_REAL / "licitacion.json").read_text(encoding="utf-8"))
    gs = next(g for g in lic["garantias"] if "Seriedad" in g["tipo"])
    base = revisar_admisibilidad(idx, "9999-7-LP26", hoy=HOY)
    seriedad = next(r for r in base["requisitos"] if r["id"] == "garantia_seriedad")
    assert seriedad["ficha"]["exigido"]["monto_minimo_clp"] == 2_817_000
    puntos = {p["punto"] for p in seriedad["ficha"]["puntos_de_falla"]}
    assert {"entrega_fisica_oficina_partes", "fecha_de_emision_exigida", "glosa_obligatoria"} <= puntos
    assert any("Sin bases administrativas" in a for a in base["advertencias"])

    mala = revisar_admisibilidad(idx, "9999-7-LP26", {"garantia_seriedad": {
        "monto_clp": 2_817_000, "vencimiento": "2027-02-10", "fecha_emision": "2026-12-20",
        "glosa": "Seriedad de la oferta"}}, hoy=HOY)
    assert _chequeo(mala, "garantia_seriedad_monto")["estado"] == "ok"
    assert _chequeo(mala, "garantia_seriedad_vencimiento")["estado"] == "falla"   # vence antes de lo exigido
    assert _chequeo(mala, "garantia_seriedad_glosa")["estado"] == "falla"

    buena = revisar_admisibilidad(idx, "9999-7-LP26", {"garantia_seriedad": {
        "monto_clp": 2_817_000, "vencimiento": gs["vencimiento"], "fecha_emision": "2026-12-20",
        "glosa": gs["glosa"]}, "garantia_fiel_disponible": True,
        "anexos_incluidos": [1, 2, 6, "Bases técnicas"]}, hoy=HOY)
    # Regresión A05-04: la regla de emisión de las bases no se verifica en código: nunca "ok".
    assert _chequeo(buena, "garantia_seriedad_emision")["estado"] == "no_verificable"
    assert {c["estado"] for c in buena["chequeos_oferta"]
            if c["chequeo"] != "garantia_seriedad_emision"} == {"ok"}
    # Regresión A05-01: todo cuadra contra la ficha, pero sin bases no hay "lista para enviar".
    assert buena["resumen"]["lista_para_enviar"] is False
    assert "sin bases administrativas" in buena["resumen"]["motivos_no_lista"]


def test_sin_bases_ni_campos_obligatorios_no_hay_falso_verde():
    """Regresión A05-01: antes, solo el monto total bastaba para lista_para_enviar=True."""
    idx = _indice("9999-7-LP26", FOTO_REAL)
    res = revisar_admisibilidad(idx, "9999-7-LP26", {"oferta_total_clp": 85_000_000}, hoy=HOY)
    assert res["resumen"]["lista_para_enviar"] is False
    assert _chequeo(res, "anexos_completos")["estado"] == "no_verificable"
    assert _chequeo(res, "puede_firmar_si_gana")["estado"] == "no_verificable"

    # garantia_fiel_disponible=None es válido en el esquema MCP: no se sabe, no es falla.
    nulo = revisar_admisibilidad(idx, "9999-7-LP26", {"garantia_fiel_disponible": None}, hoy=HOY)
    assert _chequeo(nulo, "puede_firmar_si_gana")["estado"] == "no_verificable"
    falso = revisar_admisibilidad(idx, "9999-7-LP26", {"garantia_fiel_disponible": False}, hoy=HOY)
    assert _chequeo(falso, "puede_firmar_si_gana")["estado"] == "falla"


def test_herramienta_mcp_registra_calculo_y_pide_caso_abierto():
    nombres, s = conversar([
        ("oferta_revisar_admisibilidad", {}),
        ("caso_abrir", {"codigo": "C01", "modo": "ofertante"}),
        ("oferta_revisar_admisibilidad", {"oferta": {"garantia_seriedad": {"monto_clp": 4_500_000}}}),
    ])
    assert "oferta_revisar_admisibilidad" in nombres
    (sin_caso, e0), _, (ok, e2) = s
    assert e0 and "caso_abrir" in sin_caso
    res = json.loads(ok)
    assert not e2 and res["calculo_id"].startswith("adm-")
    assert any(c["chequeo"] == "garantia_seriedad_monto" and c["estado"] == "ok"
               for c in res["chequeos_oferta"])


def test_anexos_exigidos_desde_la_ficha():
    idx = _indice("9999-7-LP26", FOTO_REAL)
    res = revisar_admisibilidad(idx, "9999-7-LP26", {"anexos_incluidos": ["Anexo 1"]}, hoy=HOY)
    assert _chequeo(res, "anexos_completos")["faltantes"] == [2, 6]


# --- Regresiones de la auditoría 10×10 (A05-03 a A05-06) ----------------------------------------
class _FichaFalsa:
    def __init__(self, garantia: dict, pagina: str = "", fechas: dict | None = None):
        self.g, self.p = garantia, pagina
        self.f = fechas or {"publicacion": "2026-12-03", "cierre_ofertas": "2027-01-05"}

    def licitacion(self, c):
        return {"codigo": c, "monto_estimado_clp": 450_000_000, "fechas": self.f,
                "garantias": [{"tipo": "Garantía de Seriedad", **self.g}]}

    def documentos(self, c):
        return [{"doc_id": "BA-01", "tipo": "bases_administrativas", "paginas": 1}] if self.p else []

    def n_paginas(self, c, d):
        return 1

    def pagina(self, c, d, n):
        return self.p


def test_instrumento_de_garantia_se_contrasta():
    """Regresión A05-03: póliza frente a ficha que pide boleta pasaba sin chequeo."""
    idx = _FichaFalsa({"monto": "2000000", "unidad": "Peso Chileno", "descripcion": "Entrega de la Boleta bancaria"},
                      pagina="Garantía de seriedad: no se aceptarán pólizas de seguro.")
    poliza = revisar_admisibilidad(idx, "T", {"garantia_seriedad": {"monto_clp": 2_000_000, "instrumento": "póliza de seguro"}}, hoy=HOY)
    assert _chequeo(poliza, "garantia_seriedad_instrumento")["estado"] == "falla"
    boleta = revisar_admisibilidad(idx, "T", {"garantia_seriedad": {"monto_clp": 2_000_000, "instrumento": "Boleta de garantía"}}, hoy=HOY)
    assert _chequeo(boleta, "garantia_seriedad_instrumento")["estado"] == "ok"


def test_emision_previa_a_la_publicacion_falla():
    """Regresión A05-04: una garantía emitida en 2020 salía "ok"."""
    idx = _FichaFalsa({"monto": "2000000", "unidad": "Peso Chileno", "descripcion": "Indicar fecha de emisión"})
    r = revisar_admisibilidad(idx, "T", {"garantia_seriedad": {"monto_clp": 2_000_000, "fecha_emision": "2020-01-01"}}, hoy=HOY)
    assert _chequeo(r, "garantia_seriedad_emision")["estado"] == "falla"


@pytest.mark.parametrize("exigida,ofrecida,estado", [
    ("CONSTRUCCION ALUMBRADO SECTOR HUENAO RUTA W-571", "CONSTRUCCION ALUMBRADO SECTOR HUENAO RUTA W-999", "falla"),
    ("CONSTRUCCION ALUMBRADO SECTOR HUENAO RUTA W-571", "Construcción alumbrado sector Huenao ruta W-571", "ok"),
    ("“LP 29-2026 BIP 40077951-0”", "cualquier texto completamente distinto", "falla"),
    ("“123”", "", "no_verificable"),
])
def test_glosa_compara_codigos(exigida, ofrecida, estado):
    """Regresión A05-05: cambiar W-571 por W-999 o una glosa solo con códigos pasaba como ok."""
    idx = _FichaFalsa({"monto": "2000000", "unidad": "Peso Chileno", "glosa": exigida})
    r = revisar_admisibilidad(idx, "T", {"garantia_seriedad": {"monto_clp": 2_000_000, "glosa": ofrecida}}, hoy=HOY)
    assert _chequeo(r, "garantia_seriedad_glosa")["estado"] == estado


def test_contradiccion_ficha_bases_usa_lo_mas_exigente():
    """Regresión A05-06: ficha $2M/27 días vs bases 5%/120 días se validaba solo con la ficha."""
    idx = _FichaFalsa({"monto": "2000000", "unidad": "Peso Chileno", "vencimiento": "2027-02-01"},
                      pagina="Garantía de seriedad de la oferta: 5% del presupuesto oficial con vigencia mínima de 120 días desde el cierre.")
    r = revisar_admisibilidad(idx, "T", {"garantia_seriedad": {"monto_clp": 2_000_000, "vencimiento": "2027-02-01"}}, hoy=HOY)
    monto = _chequeo(r, "garantia_seriedad_monto")
    assert monto["estado"] == "falla" and monto["exigido_clp"] == 22_500_000
    assert _chequeo(r, "garantia_seriedad_vencimiento")["estado"] == "falla"
    assert any("CONTRADICCIÓN FICHA vs BASES" in a for a in r["advertencias"])
    assert r["resumen"]["lista_para_enviar"] is False


def test_anexos_alfanumericos_y_documentos_sin_numero():
    """Regresión A05-07: 1-A y 1-B colapsaban en 1; ANEXO A y CERTIFICADO se perdían."""
    class FI:
        def licitacion(self, c):
            return {"codigo": c, "fechas": {"cierre_ofertas": "2027-01-10"}, "requisitos_oferta": {
                "administrativos": ["ANEXO A: IDENTIFICACION", "ANEXO 1-A: BOLETA", "ANEXO 1-B: DECLARACION",
                                    "CERTIFICADO DE VIGENCIA"], "tecnicos": [], "economicos": ["ANEXO B: PRESUPUESTO"]}}

        def documentos(self, c):
            return []

    r = revisar_admisibilidad(FI(), "T", {"anexos_incluidos": ["Anexo 1-A"]}, hoy=HOY)
    anexos = _chequeo(r, "anexos_completos")
    assert anexos["estado"] == "falla" and set(anexos["faltantes"]) == {"1B", "A", "B"}
    assert _chequeo(r, "documentos_sin_numero")["estado"] == "no_verificable"
    completo = revisar_admisibilidad(FI(), "T", {"anexos_incluidos": [
        "Anexo 1-A", "Anexo 1-B", "Anexo A", "Anexo B", "Certificado de vigencia"]}, hoy=HOY)
    assert _chequeo(completo, "anexos_completos")["estado"] == "ok"
    assert _chequeo(completo, "documentos_sin_numero")["estado"] == "ok"
