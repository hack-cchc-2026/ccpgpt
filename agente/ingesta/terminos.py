"""Equivalencias del rubro para docs_buscar: plurales y sinónimos que las bases usan indistintamente."""
import re
import unicodedata

VACIAS = set("a al ante con de del e el en la las lo los o para por que se si sin su sus u un una y".split())
SINONIMOS = [tuple(g.split("/")) for g in (
    "multa/sancion/penalidad", "garantia/boleta/poliza/caucion", "colegio/escuela/liceo/establecimiento educacional",
    "cesfam/consultorio/posta/cecosf", "camino/ruta/vialidad", "pavimento/carpeta asfaltica/calzada",
    "apr/ssr/agua potable rural", "vereda/acera", "cancha/multicancha", "cantidad/cubicacion/metrado",
    "contratista/adjudicatario/empresa constructora", "oferente/proponente/licitante", "oferta/propuesta",
    "mandante/unidad tecnica/entidad licitante", "ito/inspeccion tecnica/inspector fiscal/inspeccion fiscal",
    "itemizado/presupuesto detallado/listado de partidas", "reajuste/reajustabilidad/polinomico",
    "inadmisible/inadmisibilidad/fuera de bases/rechazada", "experiencia/obras similares", "retencion/retenciones",
    "residente/administrador de obra/jefe de obra", "prevencionista/prevencion de riesgos", "anticipo/anticipos",
    "termino anticipado/terminacion anticipada/resciliacion", "recepcion provisoria/recepcion provisional",
    "hormigon/concreto", "enfierradura/acero de refuerzo/armadura", "moldaje/encofrado", "excavacion/movimiento de tierras",
    "demolicion/retiro", "techumbre/cubierta", "luminaria/alumbrado", "alcantarillado/aguas servidas",
)]


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


def _formas(p: str) -> list[str]:
    """Singular y plural de una palabra."""
    if len(p) < 3 or not p.isalpha():
        return [p]
    formas = [p]
    if p.endswith("ces"):
        formas.append(p[:-3] + "z")
    elif p.endswith("es") and len(p) > 5 and p[-3] in "nrldj":        # sanciones, planes
        formas.append(p[:-2])
    if p.endswith("s"):
        formas.append(p[:-1])
    elif p.endswith("z"):
        formas.append(p[:-1] + "ces")
    else:
        formas.append(p + ("s" if p[-1] in "aeiou" else "es"))
    return formas


def equivalentes(palabra: str) -> list[str]:
    """La palabra, su singular o plural y sus sinónimos (que pueden ser frases)."""
    formas = _formas(sin_tildes(palabra)) + [palabra.lower()]        # «m³» se busca también como «m3»
    for grupo in SINONIMOS:
        if set(formas) & set(grupo):
            formas += [f for g in grupo for f in (_formas(g) if " " not in g else [g])]
    return list(dict.fromkeys(formas))


def palabras_utiles(consulta: str) -> list[str]:
    palabras = [p.strip(".,") for p in re.findall(r"[\w.,²³]+", consulta.lower())]
    palabras = [p for p in palabras if p]
    return [p for p in palabras if sin_tildes(p) not in VACIAS] or palabras
