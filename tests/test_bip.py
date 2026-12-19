"""Los tests sobre datos reales se omiten si no está la base: python -m bip --actualizar"""
import json

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("polars")

from bip import bip_tool as b  # noqa: E402
from evals.medir_bip import juzgar  # noqa: E402
from tests.casos_bip import CASOS  # noqa: E402

con_base = pytest.mark.skipif(not (b.DATOS / "bip" / "bip.parquet").exists(), reason="falta la base del BIP")


@pytest.fixture(scope="module")
def bip():
    return b.cargar()


@pytest.fixture(scope="module")
def cesfam(bip):
    return bip.proyecto("20064586")


def test_int64_disfrazado_de_decimal():
    crudo = np.array([1138194, 0, np.iinfo("int64").min], dtype="int64").view("float64")
    r = b.corregir_int64(pd.Series(crudo))
    assert r[0] == 1138194 and r[1] == 0 and np.isnan(r[2])
    normal = pd.Series([1.5, 2e6])
    assert b.corregir_int64(normal) is normal


@con_base
@pytest.mark.parametrize("q", ["cesfam pan de azucar", "CESFAM Rural Pan de Azúcar", "20064586", "20064586-0",
                               "centro de salud familiar rural pan de azucar", "azucar pan cesfam", "cesfam pan de azucra"])
def test_encuentra_por_variantes(q):
    r = b.rastrear(q, mercado_publico=False)
    assert r["estado"] == "ok" and r["proyecto"]["codigo_bip"] == "20064586"


@con_base
def test_coincide_con_ficha_oficial_2010(cesfam):
    h = next(x for x in cesfam["historial"] if x["anio"] == 2010 and x["postula_a"] == "EJECUCION")
    assert (h["costo_total"], h["solicitado"], h["rate"], h["fecha_rate"]) == (1138194000, 98953000, "FI", "20-10-2009")
    assert cesfam["beneficiarios"] == 10000
    assert len([x for x in cesfam["historial"] if x["anio"] == 2016]) == 1  # no duplica


@con_base
def test_codigo_duplicado_citado_por_el_analista(cesfam):
    x = next(x for x in cesfam["relacionados"] if x["codigo_bip"] == "20159456")
    assert x["relacion"] == "CITADO EN TEXTO" and "DUPLICA" in x["origen"]


@con_base
def test_sustituto_en_ambos_sentidos(bip):
    assert any(x["codigo_bip"] == "20080249" and x["relacion"] == "SUSTITUTO" for x in bip.proyecto("20079319")["relacionados"])
    assert any(x["codigo_bip"] == "20079319" for x in bip.proyecto("20080249")["relacionados"])


@con_base
def test_ambiguo_y_no_encontrado():
    for q in ("puente chacao", "hospital sotero del rio", "cesfam"):  # varios posibles: jamás elegir en silencio
        assert b.rastrear(q, mercado_publico=False)["estado"] == "ambiguo"
    assert b.rastrear("construccion sede social", mercado_publico=False)["estado"] == "ambiguo"
    assert b.rastrear("xyzzy qwerty plugh", mercado_publico=False)["estado"] == "no_encontrado"
    assert b.rastrear("", mercado_publico=False)["estado"] == "no_encontrado"
    assert b.rastrear("99999999", mercado_publico=False)["estado"] == "no_encontrado"


@con_base
def test_salida_serializable_y_contrato_mp():
    r = b.rastrear("20064586", mercado_publico=False)
    json.dumps(r, allow_nan=False)
    mp = r["consulta_mercado_publico"]
    assert mp["codigo_bip"] == "20064586" and "20159456" in mp["codigos_alternativos"] and r["mercado_publico"] is None
    assert "20159456" in b.a_markdown(r)


@con_base
def test_anios_que_la_ficha_pdf_entrega_vacios(bip):
    h = {(x["anio"], x["postula_a"]): x for x in bip.proyecto("20079319")["historial"]}
    assert h[(1999, "EJECUCION")]["costo_total"] == 5763000000
    assert h[(2015, "DISEÑO")]["solicitado"] == 360000  # igual a la ficha oficial


@con_base
def test_muestra_amplia_sin_errores(bip):
    for c in sorted(bip.codigos)[::4000]:
        p = bip.proyecto(c)
        json.dumps(p, allow_nan=False)
        b.a_markdown({"proyecto": p, "fuente": {"base": "", "corte": ""}})
        assert c in [x["codigo_bip"] for x in bip.buscar(p["nombre"], 400)], p["nombre"]


@con_base
@pytest.mark.parametrize("prompt,esperado", CASOS, ids=[p[:40] or "vacio" for p, _ in CASOS])
def test_prompts(prompt, esperado):
    assert juzgar(b.rastrear(prompt, mercado_publico=False), esperado) == "bien"


def test_region_y_fonetica():
    assert b._region_pedida("CESFAM IV REGION") == (172, "CESFAM")
    assert b._region_pedida("PUENTE REGION DEL MAULE")[0] == 175
    assert b._region_pedida("PUENTE QUEIME")[0] is None
    assert b._fonetica("ASUCAR") == b._fonetica("AZUCAR") and b._fonetica("VIOBIO") == b._fonetica("BIOBIO")
