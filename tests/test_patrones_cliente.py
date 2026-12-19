"""Etapa 6 del análisis de cliente: señales y verificación de los patrones que redacta la IA."""
import copy
import json
from datetime import date
from pathlib import Path

import pytest

from agente.reglas.patrones_cliente import MAX_PATRONES, metricas_id, senales, verificar_patrones

FIX = Path(__file__).parent / "fixtures"
CASTRO = json.loads((FIX / "cliente" / "castro_metricas.json").read_text())
M, CODIGOS = CASTRO["metricas"], set(CASTRO["codigos"])


def _p(tema, afirmacion, cifras, codigos=()):
    return {"tema": tema, "afirmacion": afirmacion, "cifras": cifras, "codigos": list(codigos)}


BUENOS = [
    _p("plazos", "Resuelve después de lo programado en 38,3% de las licitaciones (85 de 222); el atraso "
       "mediano es 0 días y el p75, 7 días.",
       ["plazos.resueltas_despues_de_lo_programado", "plazos.atraso_resolucion_dias"]),
    _p("resultados", "Quedan desiertas 80 de 222 licitaciones terminadas (36%).",
       ["resultados.finales_con_historial.desierta"], ["966131-102-LQ24"]),
    _p("pago", "Tiene 17 reclamos por pago no oportuno en 12 meses sobre 241 compras (7,05 por cada 100), "
       "dato de todo el organismo.", ["pago"]),
]


def test_senales_de_castro_con_umbrales():
    s = {x["id"]: x for x in senales(M)}
    assert s["plazos_resuelve_tarde"]["nivel"] == "medio" and s["plazos_resuelve_tarde"]["fuerza"] == "fuerte"
    assert "38,3% (85 de 222)" in s["plazos_resuelve_tarde"]["texto"]
    assert s["resultados_desiertas"]["nivel"] == "alto"
    assert s["pago_reclamos"]["nivel"] == "alto" and "7,05 por cada 100" in s["pago_reclamos"]["texto"]
    assert "montos_iva" in s and "relicitaciones_frecuentes" in s
    assert "resultados_revoca" not in s            # 17 de 222 = 7,7% < 10%
    assert s["plazos_vencidas_abiertas"]["fuerza"] == "debil"     # n = 4


def test_cada_senal_pasa_su_propio_verificador():
    """Las señales son un borrador válido: si el LLM las usa tal cual, la verificación las acepta."""
    ss = senales(M)
    for s in ss:
        v = verificar_patrones(M, CODIGOS, [_p(s["tema"], s["texto"], s["cifras"], s["codigos"][:2])])
        assert v["aceptado"], (s["id"], v["problemas"])


def test_acepta_patrones_respaldados_y_juicio_con_dos_temas():
    v = verificar_patrones(M, CODIGOS, BUENOS, "Organismo poco confiable en plazos y pago: 38,3% resuelto "
                                               "tarde y 7,05 reclamos por cada 100 compras.")
    assert v["aceptado"], v["problemas"]
    assert not v["preliminar"] and len(v["patrones"]) == 3


@pytest.mark.parametrize("patron, problema", [
    (_p("plazos", "Resuelve tarde en 52% de los casos (85 de 222).",
        ["plazos.resueltas_despues_de_lo_programado"]), "números que no están en las cifras citadas: 52"),
    (_p("plazos", "Resuelve tarde en 38,3%.", ["plazos.no_existe"]), "no existen en las métricas"),
    (_p("plazos", "Resuelve tarde en 38,3%.", []), "cita al menos una cifra"),
    (_p("resultados", "Quedan desiertas 80 de 222.", ["resultados.finales_con_historial.desierta"],
        ["1-1-LE99"]), "no son del universo"),
    (_p("resultados", "Quedan desiertas 80 de 222.", ["resultados.finales_con_historial.desierta"],
        ["966131-81-LE22"]), "no aparecen en la evidencia"),
    (_p("plazos", "Es un organismo confiable: resuelve tarde solo en 38,3%.",
        ["plazos.resueltas_despues_de_lo_programado"]), "van solo en la síntesis"),
    (_p("otro", "Resuelve tarde en 38,3%.", ["plazos.resueltas_despues_de_lo_programado"]), "«tema»"),
])
def test_rechaza_lo_que_no_tiene_respaldo(patron, problema):
    v = verificar_patrones(M, CODIGOS, [patron])
    assert not v["aceptado"] and any(problema in p for p in v["problemas"]), v["problemas"]


def test_pocos_datos_debe_decirse():
    ruta = "plazos.abiertas_con_resolucion_vencida.dias_vencidas"
    assert M["plazos"]["abiertas_con_resolucion_vencida"]["dias_vencidas"]["pocos_datos"]
    malo = _p("plazos", "Tiene 4 licitaciones abiertas con la adjudicación vencida.", [ruta,
              "plazos.abiertas_con_resolucion_vencida"])
    v = verificar_patrones(M, CODIGOS, [malo])
    assert not v["aceptado"] and any("pocos datos" in p for p in v["problemas"])
    bueno = {**malo, "afirmacion": "Con pocos casos: tiene 4 licitaciones abiertas con la adjudicación vencida."}
    assert verificar_patrones(M, CODIGOS, [bueno])["aceptado"]


def test_juicio_global_necesita_dos_temas():
    v = verificar_patrones(M, CODIGOS, BUENOS[:1], "Es un organismo riesgoso.")
    assert not v["aceptado"] and any("al menos dos temas" in p for p in v["problemas"])


def test_numero_de_la_sintesis_debe_estar_en_las_cifras_citadas():
    v = verificar_patrones(M, CODIGOS, BUENOS, "En resumen, atrasa 60% de las veces.")
    assert not v["aceptado"] and any("Síntesis: números" in p for p in v["problemas"])


def test_preliminar_obliga_a_decirlo():
    m = copy.deepcopy(M)
    m["cobertura"]["preliminar"] = True
    assert not verificar_patrones(m, CODIGOS, BUENOS)["aceptado"]
    assert not verificar_patrones(m, CODIGOS, BUENOS, "Resumen del organismo.")["aceptado"]
    v = verificar_patrones(m, CODIGOS, BUENOS, "Lectura preliminar, con 64 de 231 licitaciones.")
    # 64 no está en las cifras citadas: el n de N debe salir de cobertura, que siempre es fuente.
    assert not v["aceptado"]
    m["cobertura"]["con_historial"] = 64
    v = verificar_patrones(m, CODIGOS, BUENOS, "Lectura preliminar, con 64 de 231 licitaciones.")
    assert v["aceptado"] and v["preliminar"], v["problemas"]
    assert all(s["fuerza"] != "fuerte" for s in senales(m))       # preliminar: nunca «fuerte»


def test_maximo_de_patrones_y_lista_vacia():
    assert any("Falta al menos" in p for p in verificar_patrones(M, CODIGOS, [])["problemas"])
    v = verificar_patrones(M, CODIGOS, BUENOS * 3)
    assert any(f"Máximo {MAX_PATRONES}" in p for p in v["problemas"])


def test_metricas_id_estable():
    assert metricas_id(M) == metricas_id(copy.deepcopy(M)) and len(metricas_id(M)) == 12


# --- conector -----------------------------------------------------------------------------------
from extractor import historial as h  # noqa: E402
from extractor.red import Respuesta  # noqa: E402


def _falso_get(url):
    import re
    codigo = re.search(r"(?:idlicitacion=|/)([\w-]+)$", url).group(1)
    tipo = ("ficha.html" if "DetailsAcquisition" in url else
            "ocds_tender.json" if "/tender/" in url else "ocds_award.json")
    ruta = FIX / "mercadopublico" / f"{codigo}_{tipo}"
    return Respuesta(url, url, 200, ruta.read_bytes() if ruta.exists() else b'{"status": 404}', 5)


def _sesion(tmp_path, n=12, listas=12):
    from conector.sesion import Sesion
    s = Sesion(tmp_path / "c.sqlite", ocr=(None, None), get=_falso_get, dir_historial=tmp_path / "hist")
    lic = {f"{i}-1-LE25": {"codigo": f"{i}-1-LE25", "fecha_publicacion": "2025-03-01",
                           "estado": "Adjudicada a uno o varios proveedores"} for i in range(n)}
    s._guardar_universo({"ids": ["9"], "ventanas": [], "licitaciones": lic})
    base = h.historial_de("5061-55-L125", tmp_path / "base", obtener=_falso_get, hoy=date.today())
    for c in list(lic)[:listas]:
        h._escribir(tmp_path / "hist", c, {**base, "codigo": c})
    return s


def test_conector_registra_solo_lo_verificado(tmp_path):
    from conector.sesion import ErrorConector
    s = _sesion(tmp_path)
    m, _, _ = s._metricas_guardadas(["9"])
    tarde = m["plazos"]["resueltas_despues_de_lo_programado"]
    patron = _p("plazos", f"Resuelve después de lo programado en {tarde['casos']} de {tarde['n']} licitaciones.",
                ["plazos.resueltas_despues_de_lo_programado"])
    with pytest.raises(ErrorConector, match="números que no están"):
        s.cliente_patrones_registrar({"ids": ["9"], "patrones": [{**patron, "afirmacion": "Atrasa 77 de 12."}]})
    r = s.cliente_patrones_registrar({"ids": ["9"], "patrones": [patron], "metricas_id": "viejo"})
    assert r["estado"] == "registrado" and r["informe"]["patrones"][0]["afirmacion"] == patron["afirmacion"]
    assert "cambiaron" in r["aviso"] and not r["informe"]["preliminar"]
    assert s.cliente_patrones_ver({"ids": ["9"]})["informe"]["metricas_id"] == metricas_id(m)


def test_conector_sin_muestra_no_registra(tmp_path):
    from conector.sesion import ErrorConector
    s = _sesion(tmp_path, n=70, listas=20)
    with pytest.raises(ErrorConector, match="Aún no hay métricas"):
        s.cliente_patrones_registrar({"ids": ["9"], "patrones": BUENOS})


def test_conector_preliminar_exige_decirlo(tmp_path):
    from conector.sesion import ErrorConector
    s = _sesion(tmp_path, n=70, listas=60)
    m, _, av = s._metricas_guardadas(["9"])
    assert av["muestra_preliminar"] and m["cobertura"]["preliminar"]
    ofs = m["competencia"]["oferentes"]
    patron = _p("competencia", f"Oferentes por licitación: mediana {ofs['mediana']} (n {ofs['n']}).",
                ["competencia.oferentes"])
    with pytest.raises(ErrorConector, match="preliminar"):
        s.cliente_patrones_registrar({"ids": ["9"], "patrones": [patron]})
    r = s.cliente_patrones_registrar({"ids": ["9"], "patrones": [patron],
                                      "sintesis": "Lectura preliminar: 60 de 70 licitaciones con historial."})
    assert r["informe"]["preliminar"] and "PRELIMINARES" in r["siguiente_paso"]


def test_herramientas_en_el_servidor_mcp(tmp_path):
    import asyncio

    from mcp import Client

    from conector.servidor import crear_servidor
    s = _sesion(tmp_path)

    async def correr():
        async with Client(crear_servidor(s)) as c:
            nombres = [x.name for x in (await c.list_tools()).tools]
            r = await c.call_tool("cliente_patrones_registrar", {"ids": ["9"], "patrones": [
                _p("plazos", "Resuelve tarde en 99 de 1.", ["plazos.resueltas_despues_de_lo_programado"])]},
            )
            return nombres, r.content[0].text, r.is_error
    nombres, texto, error = asyncio.run(correr())
    assert {"cliente_patrones_registrar", "cliente_patrones_ver"} <= set(nombres)
    assert error and "No se registraron" in texto


def test_router_planea_el_registro_de_patrones():
    from agente.router import clasificar_rapido, plan_ejecucion
    plan = plan_ejecucion(clasificar_rapido("¿La muni de Castro es confiable como cliente?"))
    assert [p["herramienta"] for p in plan["pasos"]] == ["cliente_analizar", "cliente_patrones_registrar"]
    assert plan["modulos_desconectados"] == [] and "patrones_llm" in plan["modulos_conectados"]


def test_constantes_solo_para_su_cifra():
    """Visto en vivo: un «promedio de 12 días» inventado pasaba por los 12 meses del pago."""
    malo = _p("plazos", "Atrasa sus adjudicaciones en promedio 12 días.", ["plazos.atraso_resolucion_dias"])
    v = verificar_patrones(M, CODIGOS, [malo])
    assert not v["aceptado"] and any("12" in p for p in v["problemas"])
    assert verificar_patrones(M, CODIGOS, [BUENOS[2]])["aceptado"]        # en pago, 12 meses sí


def test_metricas_no_dependen_del_orden_de_los_registros():
    """Visto en vivo: mismas cifras, otro orden de llegada → otros ejemplos y otro metricas_id."""
    import random

    from agente.reglas.metricas_cliente import metricas_cliente
    regs = [{"codigo": f"{i}-1-LE25", "estado": "Desierta (o art. 3 ó 9 Ley 19.886)", "final": True,
             "fechas": {}, "dias": {}, "n_oferentes": 0, "criterios": [], "garantias": []} for i in range(30)]
    universo = [{"codigo": r["codigo"], "fecha_publicacion": "2025-01-01", "estado": "Sin ofertas recibidas"}
                for r in regs]
    a = metricas_cliente(universo, regs, date(2026, 12, 19))
    random.Random(7).shuffle(regs)
    random.Random(8).shuffle(universo)
    b = metricas_cliente(universo, regs, date(2026, 12, 19))
    assert metricas_id(a) == metricas_id(b)
    assert a["resultados"]["finales_con_historial"]["desierta"]["ejemplos"] == \
        b["resultados"]["finales_con_historial"]["desierta"]["ejemplos"]
