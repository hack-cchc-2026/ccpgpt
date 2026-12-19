"""Puente BIP -> Mercado Público: las licitaciones de un proyecto del BIP, con su evidencia. Sin LLM.

Usa el buscador del extractor del equipo (extractor/busqueda.py), única pieza con red hacia Mercado Público.
Medido el 19-12-2026:
- El código BIP se busca sin dígito verificador: «20064586» trae 2 licitaciones exactas; «20064586-0», 2,8 millones.
- Con estado «todas» hay que mandar fechas: sin ellas el buscador responde 0.
- Muchas licitaciones no citan el código BIP: por eso también se busca por nombre, y se dice cuál es cuál.

confianza: "confirmada" (cita el código BIP) | "probable" (el nombre calza y es obra o estudio)
           | "posible" (calza en parte, o es un servicio para el mismo recinto). Solo la primera es segura.
"""
from datetime import date

from bip import bip_tool as b
from extractor.busqueda import ErrorBusqueda, codigo_region
from extractor.busqueda import buscar as buscar_mp
from extractor.red import ErrorRed

PROBABLE, POSIBLE = 0.85, 0.6   # parte del nombre del proyecto que debe aparecer, ponderada por rareza
MAX_CODIGOS, MAX_NOMBRES = 10, 2
# Regiones que se dividieron: la licitación puede estar en cualquiera de las dos.
VECINAS = {8: [8, 16], 16: [16, 8], 10: [10, 14], 14: [14, 10], 1: [1, 15], 15: [15, 1]}
DE_PROYECTO = b.ACCIONES | set("""OBRA OBRAS TERMINACION PAVIMENTACION ESTUDIO CONSULTORIA INGENIERIA ARQUITECTURA ANTEPROYECTO
    PREFACTIBILIDAD FACTIBILIDAD ASESORIA INSPECCION ITO AITE EQUIPAMIENTO PROYECTO DEMOLICION""".split())
# Palabras que dicen que una licitación es obra o estudio. «ADQUISICIÓN» no: comprar medicamentos para
# el CESFAM que nombra el proyecto no es la obra del proyecto.
ES_OBRA = DE_PROYECTO - {"ADQUISICION"}


def _regiones(region):
    try:
        r = codigo_region(region)
    except ErrorBusqueda:     # interregional u otra forma: sin filtro
        return [None]
    return VECINAS.get(r, [r]) if r != -1 else [None]


def calce(nombres, texto, pesos):
    """Parte del nombre del proyecto (0 a 1) que aparece en el texto; las palabras raras pesan más."""
    hay, mejor = set(b.tokens(texto)), 0.0
    for n in nombres:
        propias = set(b.tokens(n)) - DE_PROYECTO
        total = sum(pesos[t] for t in propias)
        if total:
            mejor = max(mejor, sum(pesos[t] for t in propias & hay) / total)
    return mejor


def buscar_licitaciones(codigo_bip, codigos_alternativos=(), nombres=(), instituciones=(), region=None,
                        desde=None, hasta=None, contrato_vigente_clp=None, buscar=buscar_mp, pesos=None):
    """-> {estado, licitaciones, consultas, errores}. Nunca lanza por la red: si falla, lo dice en `errores`."""
    pesos = pesos if pesos is not None else b.cargar().pesos
    hoy = date.today()
    rango = {"desde": "%d-01-01" % max(2003, (desde or 2003) - 1),
             "hasta": min(date(min((hasta or hoy.year) + 6, 2100), 12, 31), hoy).isoformat()}
    halladas, consultas, errores = {}, [], []
    # El buscador quiere el código sin dígito verificador: «20064586» trae las licitaciones exactas
    # y «20064586-0», millones.
    codigo_bip = b.limpiar_codigo(codigo_bip) or codigo_bip
    codigos_alternativos = [b.limpiar_codigo(c) or c for c in codigos_alternativos]

    def pedir(que, **filtros):
        try:
            r = buscar(estado="todas", orden="relevancia", **rango, **filtros)
        except (ErrorBusqueda, ErrorRed) as e:
            errores.append("%s: %s" % (que, e))
            return []
        consultas.append({"por": que, "encontradas": len(r["resultados"]), "hay_mas": r["hay_mas"]})
        return r["resultados"]

    def anotar(x, confianza, evidencia):
        if x["codigo"] not in halladas:
            halladas[x["codigo"]] = {**{k: x.get(k) for k in (
                "codigo", "nombre", "estado", "tipo", "monto", "monto_clp", "fecha_publicacion", "fecha_cierre",
                "organismo", "descripcion", "url_ficha")}, "confianza": confianza, "evidencia": evidencia}

    for c in [codigo_bip, *codigos_alternativos][:MAX_CODIGOS]:
        for x in pedir("código %s" % c, palabras=[c], max_resultados=50):
            en_vista = c in "%s %s" % (x.get("nombre"), (x.get("descripcion") or "").replace(".", ""))
            propio = c == codigo_bip
            anotar(x, "confirmada" if propio else "probable",
                   "cita el código BIP %s%s" % (c, "" if propio else " (relacionado con %s)" % codigo_bip) if en_vista
                   else "el buscador la trae por el código BIP %s, que no se ve en el resumen" % c)

    for n in list(nombres)[:MAX_NOMBRES]:
        palabras = [t for t in dict.fromkeys(b.tokens(n)) if t not in DE_PROYECTO]
        if not palabras:
            continue
        for reg in _regiones(region):
            for x in pedir("nombre «%s»%s" % (" ".join(palabras), " en región %s" % reg if reg else ""),
                           texto=" ".join(palabras), region=reg, max_resultados=30):
                en_nombre = calce(nombres, x.get("nombre"), pesos)
                en_todo = calce(nombres, "%s %s" % (x.get("nombre"), x.get("descripcion")), pesos)
                obra = bool(set(b.normalizar(x.get("nombre") or "").split()) & ES_OBRA)
                if en_nombre >= POSIBLE:
                    ev = "su nombre contiene %d%% del nombre del proyecto" % round(100 * en_nombre)
                elif en_todo >= PROBABLE and obra:
                    ev = "su descripción nombra al proyecto"
                else:
                    continue
                anotar(x, "probable" if en_nombre >= PROBABLE and obra else "posible",
                       ev + ("" if obra else "; no dice ser obra ni estudio"))

    orden = {"confirmada": 0, "probable": 1, "posible": 2}
    lista = sorted(halladas.values(), key=lambda x: (orden[x["confianza"]], x["fecha_publicacion"] or "", x["codigo"]))
    return {"estado": "ok" if not errores else "parcial" if consultas else "error", "licitaciones": lista,
            "consultas": consultas, "errores": errores,
            "codigos_sin_consultar": [codigo_bip, *codigos_alternativos][MAX_CODIGOS:]}


def linea_de_tiempo(proyecto, licitaciones=(), expedientes=(), unidos=()):
    """Una sola historia con todos los códigos BIP de la obra, licitaciones y evaluación ambiental (solo lo confirmado o probable), en orden."""
    hechos = []
    for x in [{**proyecto, "relacion": "este código", "confianza": "confirmada"}, *unidos]:
        for h in x["historial"]:
            hechos.append({"fecha": str(h["anio"]), "fuente": "BIP", "referencia": x["codigo_bip"],
                           "hecho": "%sPostula a %s: %s" % ("«%s». " % x["nombre"] if x["relacion"] != "este código" else "",
                                                            h["postula_a"], b.RATES.get(h["rate"], h["rate"] or "sin RATE")),
                           "confianza": x["confianza"], "relacion": x["relacion"]})
    for x in licitaciones:
        if x["confianza"] != "posible":
            hechos.append({"fecha": x["fecha_publicacion"] or "", "fuente": "Mercado Público", "referencia": x["codigo"],
                           "hecho": "Licita «%s»: %s" % (x["nombre"], x["estado"]), "confianza": x["confianza"], "relacion": None})
    for e in expedientes:
        if e["confianza"] != "posible":
            for h in e.get("hitos", []):
                hechos.append({"fecha": h["fecha"] or "", "fuente": "SEIA", "referencia": e["id_expediente"],
                               "hecho": h["etapa"] + (": " + h["detalle"] if h["detalle"] else ""), "confianza": e["confianza"], "relacion": None})
    return sorted(hechos, key=lambda h: (h["fecha"], h["fuente"]))
