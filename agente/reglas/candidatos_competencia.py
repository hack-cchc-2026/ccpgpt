"""Qué empresas podrían presentarse a una licitación, según dónde han ofertado antes.

``competidores_analizar`` describe a empresas que alguien ya nombró; este módulo propone los nombres, con la misma
base (``agente/datos/competidores_mop.json``) y sin red. Una empresa es candidata si el organismo está
entre los tres donde más ha ofertado, o si lo está la región y además trabaja con ese tipo de organismo. Es una señal, no un pronóstico: ver ``validacion``.
"""
from __future__ import annotations

import math
from functools import lru_cache

from agente.datos.construir_competidores import normalizar_rut
from agente.reglas.competidores import _norm, buscar_competidor, cargar_base_competidores

LIMITE = 8
_SIN_PESO = {"i", "ilustre", "de", "del", "la", "las", "el", "los", "y"}
_REGIONES = ("arica", "tarapaca", "antofagasta", "atacama", "coquimbo", "valparaiso", "metropolitana", "higgins", "maule",
             "nuble", "biobio", "araucania", "rios", "lagos", "aysen", "magallanes")
# Quien le vende a una municipalidad no suele ser quien pavimenta rutas: el tipo de organismo separa esos mercados
_SECTORES = (("municipal", ("municipalidad", "corp municipal", "corporacion municipal", "daem")), ("vialidad", ("vialidad",)),
             ("hidraulica", ("hidraulic", "aguas")), ("arquitectura", ("arquitectura",)), ("puertos", ("portuari", "aeropuert")),
             ("vivienda", ("serviu", "vivienda")), ("salud", ("salud", "hospital", "cesfam")),
             ("educacion", ("jardines", "junji", "educacion", "universidad", "liceo")), ("deporte", ("deporte",)),
             ("defensa", ("ejercito", "armada", "carabineros", "fuerza aerea", "gendarmeria", "investigaciones")),
             ("regional", ("gobierno regional", "gore")))


@lru_cache(maxsize=50_000)
def sector(organismo: str | None) -> str | None:
    t = _norm(organismo or "")
    return next((s for s, claves in _SECTORES if any(c in t for c in claves)), None)


@lru_cache(maxsize=50_000)
def _organismo(s: str | None) -> tuple[str, ...]:
    return tuple(p for p in _norm(s or "").split() if p not in _SIN_PESO)


@lru_cache(maxsize=1_000)
def _region(s: str | None) -> str | None:
    t = _norm(s or "").replace("bio bio", "biobio").split()
    return next((r for r in _REGIONES if r in t), None)


def _posicion(ficha: dict, organismos: list[tuple[str, ...]], region: str | None) -> tuple[int | None, int | None]:
    """Lugar (0 a 2) del organismo y de la región entre los habituales de la empresa."""
    def calza(propio: tuple[str, ...]) -> bool:
        # «I MUNICIPALIDAD DE LOTA DEPTO SALUD» es de «I MUNICIPALIDAD DE LOTA»; al revés no
        return len(propio) >= 2 and any(o[:len(propio)] == propio for o in organismos)
    o = next((i for i, x in enumerate(ficha.get("organismos_top") or []) if calza(_organismo(x))), None)
    r = next((i for i, x in enumerate(ficha.get("regiones_top") or []) if region and _region(x) == region), None)
    return o, r


def puntaje(pos_organismo: int | None, pos_region: int | None, del_sector: float, n_ofertas: int, antiguedad: int) -> float:
    """0 si no hay vínculo. Pesan el organismo, la región, el tipo de organismo, la experiencia y lo reciente.

    «del_sector»: qué parte de sus organismos habituales es del mismo tipo. Sin ninguno, la región sola no basta."""
    if pos_organismo is None and (pos_region is None or not del_sector):
        return 0.0
    return (1.5 * (0 if pos_organismo is None else 3 - pos_organismo) + (0 if pos_region is None else 3 - pos_region)
            + 2 * del_sector + 1.5 * math.log1p(n_ofertas) - antiguedad)


def validacion(ruta_base: str | None = None) -> dict:
    """Precisión medida al construir la base (``agente.datos.validar_candidatos``), con los años que cubren los datos."""
    meta = cargar_base_competidores(ruta_base)["metadatos"]
    return {"anios": meta["anios"], **meta["validacion_candidatos"]}


def _vinculo(ficha: dict, o: int | None, r: int | None) -> dict:
    return {
        "organismo": ficha["organismos_top"][o].strip() if o is not None else None,
        "region": ficha["regiones_top"][r].strip() if r is not None else None,
        "ultimo_anio": (ficha.get("anios") or [None])[-1],
    }


def proponer(organismos: list[str | None], region: str | None, excluir_rut: str | None = None, limite: int = LIMITE,
             ruta_base: str | None = None) -> list[dict]:
    """Empresas candidatas, de la más a la menos probable. Las personas naturales quedan fuera (no tienen nombre)."""
    return proponer_entre(cargar_base_competidores(ruta_base)["empresas"], organismos, region, excluir_rut, limite)


def proponer_entre(fichas: dict[str, dict], organismos: list[str | None], region: str | None, excluir_rut: str | None = None,
                   limite: int = LIMITE) -> list[dict]:
    """``proponer`` sobre unas fichas dadas (``agente.datos.validar_candidatos`` la prueba con las de años anteriores)."""
    propias, reg = [x for x in map(_organismo, organismos) if x], _region(region)
    fuera, filas = normalizar_rut(excluir_rut) if excluir_rut else None, []
    sectores = {x for x in map(sector, organismos) if x}
    hasta = max((f["anios"][-1] for f in fichas.values() if f.get("anios")), default=0)
    for rut, f in fichas.items():
        if rut == fuera or f["nombre"] == rut or not f.get("anios"):
            continue
        o, r = _posicion(f, propias, reg)
        suyos = [sector(x) for x in f["organismos_top"]]
        # si no se reconoce el tipo de organismo, no se usa para descartar
        afin = sum(x in sectores for x in suyos) / len(suyos) if sectores and suyos else 1.0
        p = puntaje(o, r, afin, f["n_ofertas"], hasta - f["anios"][-1])
        if p:
            filas.append((-p, rut, {"rut": rut, "nombre": f["nombre"], **_vinculo(f, o, r)}))
    filas.sort(key=lambda x: x[:2])
    return [x[2] for x in filas[:limite]]


def interes(competidor: str, organismos: list[str | None], region: str | None, ruta_base: str | None = None) -> dict:
    """Qué dice el historial de una empresa puntual sobre su interés en una licitación (o dónde suele ofertar)."""
    hits = buscar_competidor(competidor, limite=3, region=region, ruta_base=ruta_base)
    if not hits:
        return {"encontrada": False, "consulta": competidor,
                "aviso": "Sin historial en la base local: no permite afirmar ni descartar interés. Puede ser una empresa nueva, "
                         "con muy pocas ofertas, o una persona natural o EIRL (la base no las identifica)."}
    f = hits[0]["ficha"]
    propias, reg = [x for x in map(_organismo, organismos) if x], _region(region)
    o, r = _posicion(f, propias, reg)
    senal = None if not (propias or reg) else "fuerte" if o is not None else "media" if r is not None else "sin_senal"
    sectores = {x for x in map(sector, organismos) if x}
    return {
        "encontrada": True, "consulta": competidor, "rut": f["rut"], "nombre": f["nombre"],
        "confianza_nombre": hits[0]["match_confianza"],
        "otras_coincidencias": [{"rut": h["rut"], "nombre": h["nombre"]} for h in hits[1:]],
        "senal": senal, "coincide": _vinculo(f, o, r),
        "mismo_tipo_de_organismo": bool(sectores.intersection(map(sector, f["organismos_top"]))) if sectores else None,
        "organismos_habituales": [x.strip() for x in f.get("organismos_top") or []],
        "regiones_habituales": [x.strip() for x in f.get("regiones_top") or []],
        "n_ofertas": f["n_ofertas"], "anios": f.get("anios") or [],
        # Son licitaciones que se adjudicó: de aquí no se sabe si la obra partió, sigue o terminó
        "adjudicadas_recientes": f.get("adjudicadas_recientes") or [],
    }
