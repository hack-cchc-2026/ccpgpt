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
    for q in ("hospital sotero del rio", "cesfam"):  # varios posibles: jamás elegir en silencio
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
        b.a_markdown({"proyecto": p, "fuente": {"base": "", "corte": ""}, "obra": {"unidos": []}, "linea_de_tiempo": []})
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


# --- una obra, varios códigos ---------------------------------------------------------------------------
@con_base
def test_une_los_codigos_de_una_misma_obra():
    r = b.rastrear("el puente de chacao", mercado_publico=False)
    assert r["estado"] == "ok" and set(r["obra"]["codigos"]) == {"30125021", "20090165", "40083811"}
    assert {h["referencia"] for h in r["linea_de_tiempo"]} == set(r["obra"]["codigos"])       # una sola historia
    assert [h["fecha"] for h in r["linea_de_tiempo"]] == sorted(h["fecha"] for h in r["linea_de_tiempo"])
    assert all(x["motivo"] and x["confianza"] in ("confirmada", "probable") for x in r["obra"]["unidos"])
    assert "## Historia completa" in b.a_markdown(r)


@con_base
def test_la_union_dice_que_relacion_tiene_cada_codigo():
    r = b.rastrear("cesfam entre lagos", mercado_publico=False)
    rel = {x["codigo_bip"]: x["relacion"] for x in r["obra"]["unidos"]}
    assert r["proyecto"]["codigo_bip"] == "30071021"                          # la obra, no la ambulancia
    assert rel["40074173"] == "misma obra, otra intervención" and rel["20111425"] == "mismo proyecto"
    cesfam = b.rastrear("20064586", mercado_publico=False)["obra"]["unidos"]
    assert [(x["codigo_bip"], x["confianza"]) for x in cesfam] == [("20159456", "confirmada")]


@con_base
def test_candidatos_son_obras_y_no_codigos_sueltos():
    r = b.rastrear("presupuesto CFAM de los lagos", mercado_publico=False)
    assert r["estado"] == "ambiguo" and r["obras"] < r["coincidencias"] * 0.65 and "comuna" in r["mensaje"]
    codigos = [c for x in r["candidatos"] for c in x["codigos"]]
    assert len(codigos) == len(set(codigos))


@con_base
@pytest.mark.parametrize("a,otro", [
    ("20121510", "30039948"),    # consultorio La Esperanza de Maipú / de San Ramón
    ("20124707", "20124713"),    # primer y segundo juzgado civil de Concepción
    ("20179112", "20188869"),    # mismo programa en Coelemu y en Quillón
    ("30072480", "30067803"),    # CESFAM de Castro y de Calbuco
    ("40000095", "40045913"),    # tercera compañía de bomberos de Limache y de Los Andes
    ("20094791", "20094765"),    # hospital de Copiapó y de Huasco
    ("40035230", "40035227"),    # escuela Valdivia de Paine y colegio de Maipo, ambas en Buin
    ("20176641", "30045494"),    # plantas de tratamiento de comunas distintas
])
def test_no_junta_obras_distintas(bip, a, otro):
    assert otro not in [x["codigo_bip"] for x in bip.uniones.unir(a, bip.proyecto(a)["relacionados"])]


@con_base
def test_sustituto_que_no_se_parece_no_se_une(bip):
    unidos = bip.uniones.unir("20159645", bip.proyecto("20159645")["relacionados"])    # declara sustituto a otra cosa
    assert "30007883" not in [x["codigo_bip"] for x in unidos]


@con_base
def test_en_un_hospital_grande_no_se_pierde_la_obra_principal():
    r = b.rastrear("normalizacion hospital dr. sotero del rio", mercado_publico=False)
    rel = {x["codigo_bip"]: x["relacion"] for x in r["obra"]["unidos"]}
    assert rel["30479750"] == "misma obra, otro intento" and r["obra"]["sin_mostrar"] == []    # el hospital nuevo
    assert "30479750" in r["consulta_mercado_publico"]["codigos_alternativos"][:9]              # y se busca en Mercado Público


@con_base
def test_intento_anterior_y_vehiculos_se_distinguen(bip):
    rel = lambda c: {x["codigo_bip"]: x["relacion"] for x in bip.uniones.unir(c, bip.proyecto(c)["relacionados"])}
    assert rel("40006872")["30071938"] in ("mismo proyecto", "misma obra, otro intento")      # normalización hospital de Achao
    assert rel("30062221")["30219823"] == "misma obra, otra intervención"                     # furgones del CESFAM de Chonchi


@con_base
def test_un_error_del_bip_no_gana_a_la_palabra_bien_escrita():
    assert b.rastrear("actualizacion plan de desarorllo comunal", mercado_publico=False)["estado"] == "ambiguo"


@con_base
def test_codigos_cortos_con_contexto_y_basura_repetitiva(bip):
    """A09-07 / A09-10."""
    cortos = sorted(c for c in bip.codigos if len(c) in (6, 7))
    if cortos:
        c = cortos[0]
        assert c in bip.interpretar(f"dame info del bip {c}")["codigos"]
        assert c in bip.interpretar(f"código IDI {c}-0 por favor")["codigos"]
    assert bip._parecidas("A" * 200) == ()
