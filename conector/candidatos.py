"""Junta de qué organismo, unidad y región es una licitación, y consulta con eso la propuesta de competidores."""
from __future__ import annotations

import json

from agente.reglas import candidatos_competencia as cc
from agente.reglas.competidores import analizar_competidores


def nota() -> str:
    """La precisión y los años salen de la base: se ponen al día solos cuando se rehace."""
    v = cc.validacion()
    n = lambda x: f"{x:n}".replace(".", ",")  # noqa: E731
    mop, muni = v["mop_o1"], v["municipalidades"]
    return ("Propuesta según dónde ha ofertado antes cada empresa. No es un pronóstico: al probarla con obras de "
            f"{v['prueba'].replace('-', ' y ')}, se presentó de verdad el {n(mop['acierto_pct'])}% de las empresas propuestas en el MOP y el "
            f"{n(muni['acierto_pct'])}% en municipalidades; acertó al menos una en el {n(mop['con_alguna_pct'])}% y el "
            f"{n(muni['con_alguna_pct'])}% de las licitaciones. Los datos van de {v['anios'][0]} a {v['anios'][1]} en todos los organismos.")


def lugar(sesion, codigo: str | None, organismo: str | None = None, region: str | None = None) -> tuple[list[str], str | None]:
    """(organismos, región). El MOP licita por unidades («Dirección de Vialidad - IX Región…»): la unidad identifica mejor."""
    organismos = [organismo] if organismo else []
    if codigo:
        foto = sesion.fotos().get(codigo)
        try:
            lic = json.loads((foto / "licitacion.json").read_text(encoding="utf-8")) if foto else {}
        except (OSError, ValueError):
            lic = {}
        organismos += [lic.get("mandante"), lic.get("unidad_compra")]
        region = region or lic.get("region")
        u = sesion.base_masiva.unidad(codigo)
        if u:
            organismos += [u["organismo"], u["unidad"]]
            region = region or u["region"]
    return [x for x in dict.fromkeys(organismos) if x and x != "—"], region


def posibles(sesion, codigo: str | None = None, organismo: str | None = None, region: str | None = None,
             presupuesto_clp: float | None = None, excluir_rut: str | None = None) -> dict:
    """Candidatas con su perfil de precios, que entrega competidores_analizar sin cambios."""
    organismos, region = lugar(sesion, codigo, organismo, region)
    candidatas = cc.proponer(organismos, region, excluir_rut)
    perfil = {}
    if candidatas:
        r = analizar_competidores(competidores=[c["rut"] for c in candidatas], region=region,
                                  presupuesto_oficial_clp=presupuesto_clp, excluir_rut=excluir_rut)
        perfil = {x["rut"]: x for x in r["competidores"]}
    campos = ("fuente", "anios", "perfil", "n_ofertas", "n_con_rivales", "eb_sesgo_vs_rivales_pct", "tasa_gana_adjudicadas_pct", "rango_esperado_clp")
    return {"codigo": codigo, "organismos": organismos, "region": region, "nota": nota(),
            "competidores": [{**c, **{k: perfil[c["rut"]][k] for k in campos}} for c in candidatas if c["rut"] in perfil]}
