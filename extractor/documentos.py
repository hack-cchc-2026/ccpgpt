"""Qué anexos de una licitación sirven para estudiarla, y en qué orden bajarlos.

Mercado Público baja los anexos marcados en un solo archivo de hasta ~20 MB (20.400 KB). Muchas
licitaciones pasan de eso, parten un documento en varias partes o suben fotos y planos CAD que el
agente no lee. Este módulo, con las mismas reglas que usa la extensión de Chrome
(extension-chrome/reglas.js), decide:

- la categoría de cada archivo (bases, EETT, itemizado, aclaraciones…) y su prioridad;
- qué archivos se descartan (fotos, videos, CAD/BIM) y por qué;
- qué archivos son partes de un mismo documento, para no dejar una parte afuera;
- las tandas de descarga: cada una cabe en el límite, primero lo esencial.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

REGLAS_JS = Path(__file__).resolve().parents[1] / "extension-chrome" / "reglas.js"
ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}


@lru_cache(maxsize=1)
def reglas() -> dict:
    """Las reglas compartidas con la extensión: el JSON que va entre «= » y el «;» final de reglas.js."""
    texto = REGLAS_JS.read_text(encoding="utf-8")
    inicio, fin = texto.index("= {") + 2, texto.rindex("};") + 1
    return json.loads(texto[inicio:fin])


def plano(texto: str) -> str:
    """MAYÚSCULAS, sin tildes, con todo lo que no es letra o número cambiado por un espacio."""
    t = unicodedata.normalize("NFD", texto or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).upper()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", t).split())


@dataclass
class Archivo:
    nombre: str
    kb: float | None = None
    descripcion: str = ""
    categoria: str = "otro"
    prioridad: int = 3
    orden: int = 99                   # dentro de una prioridad: bases, EETT, itemizado, aclaraciones…
    tipo_foto: str = "otro"
    descartado: str | None = None
    grupo: str | None = None          # documento al que pertenece cuando viene en partes
    parte: int | None = None
    total: int | None = None          # cuando el nombre lo dice («2 de 3»)
    partido: bool = False             # comprimido partido (.z01, .part2.rar, .001): solo sirve completo
    extras: dict = field(default_factory=dict)


def _extension(nombre: str) -> str:
    return Path(nombre).suffix.lower()


def _numero(token: str) -> int | None:
    token = token.strip().upper()
    return int(token) if token.isdigit() else ROMANOS.get(token)


def clasificar(nombre: str, descripcion: str = "", kb: float | None = None) -> Archivo:
    r = reglas()
    a = Archivo(nombre=nombre, kb=kb, descripcion=descripcion or "")
    # «Anexo Técnico» o «Anexos Administrativos de Adquisición» no dicen qué es: solo cuenta el nombre
    util = "" if re.fullmatch(r["descripcion_generica"], plano(descripcion)) else descripcion or ""
    texto = plano(f"{Path(nombre).stem} {util}")
    for c in r["categorias"]:
        if re.search(c["patron"], texto):
            a.categoria, a.prioridad, a.tipo_foto, a.orden = c["id"], c["prioridad"], c["tipo_foto"], c["orden"]
            break
    if _extension(nombre) in r["descartar"]["extensiones"] or (
            a.prioridad > 1 and re.search(r["descartar"]["patron"], texto)):
        a.descartado, a.prioridad = r["descartar"]["motivo"], 9

    crudo = (nombre or "").upper()
    m = re.search(r["partes"]["archivo_partido"], crudo)
    if m:
        a.partido = True
        a.grupo = plano(crudo[: m.start()])
        numeros = re.findall(r"\d+", m.group(1))
        a.parte = int(numeros[0]) if numeros else None
    else:
        base = plano(Path(nombre).stem)
        m = re.search(r["partes"]["texto"], base)
        if m:
            fichas = m.group(0).split()          # «PARTE 2», «2 DE 3», «TOMO II», «VOLUMEN 3»
            a.grupo = " ".join(base.replace(m.group(0), " ").split())
            a.parte = _numero(fichas[0]) if fichas[0].isdigit() else _numero(fichas[1])
            if len(fichas) == 3 and fichas[1] == "DE":
                a.total = _numero(fichas[2])
    return a


def unir_partidos(archivos: list[Archivo]) -> list[Archivo]:
    """Un zip o rar partido termina en un .zip/.rar con el mismo nombre (Planos.z01 + Planos.zip): es su
    última parte, y sin las demás no se abre."""
    partidos = {a.grupo: a for a in archivos if a.partido}
    for a in archivos:
        if not a.partido and _extension(a.nombre) in (".zip", ".rar"):
            g = plano(Path(a.nombre).stem)
            if g in partidos:
                a.partido, a.grupo = True, g
                a.parte = max(x.parte or 0 for x in archivos if x.grupo == g and x is not a) + 1
                a.prioridad = min(a.prioridad, partidos[g].prioridad)
    return archivos


def grupos_incompletos(archivos: list[Archivo]) -> list[dict]:
    """Documentos en partes a los que les falta alguna (por número: 1, 2, _, 4)."""
    por_grupo: dict[str, list[int]] = {}
    totales: dict[str, int] = {}
    for a in archivos:
        if a.grupo and a.parte is not None:
            por_grupo.setdefault(a.grupo, []).append(a.parte)
            if a.total:
                totales[a.grupo] = max(totales.get(a.grupo, 0), a.total)
    faltan = []
    for g, partes in por_grupo.items():
        ultima = max(max(partes), totales.get(g, 0))
        # un comprimido partido numera desde 0 o 1 según el programa: se cuenta desde la menor que llegó
        primera = 0 if 0 in partes else 1
        huecos = sorted(set(range(primera, ultima + 1)) - set(partes))
        if huecos:
            faltan.append({"documento": g, "tiene": sorted(partes), "faltan": huecos})
    return faltan


def tandas(archivos: list[Archivo], limite_kb: float | None = None) -> dict:
    """Reparte los archivos útiles en tandas que caben en el límite de descarga, lo esencial primero.

    Las partes de un mismo documento van seguidas para que no quede una afuera. Un archivo que por sí
    solo pasa el límite no cabe en ninguna tanda: se baja solo, con «Ver». Lo descartado no se baja.
    """
    r = reglas()
    limite = (limite_kb or r["limite_kb"]) - r["margen_kb"]
    unir_partidos(archivos)
    utiles = [a for a in archivos if not a.descartado]
    # las partes de un documento se ordenan como un todo: la prioridad y el orden de su mejor parte, y
    # el peso del documento entero, para que vayan seguidas
    por_grupo: dict[str, tuple[int, int, float]] = {}
    for a in utiles:
        if a.grupo:
            p, o, kb = por_grupo.get(a.grupo, (9, 99, 0.0))
            por_grupo[a.grupo] = (min(p, a.prioridad), min(o, a.orden), kb + (a.kb or 0))

    def clave(a: Archivo):
        p, o, kb = por_grupo[a.grupo] if a.grupo else (a.prioridad, a.orden, a.kb or 0)
        return (p, o, kb, a.grupo or a.nombre, a.parte or 0)

    orden = sorted(utiles, key=clave)
    # cada archivo entra en la primera tanda donde cabe: lo esencial llena la primera y lo chico no
    # queda para después por culpa de uno grande
    salida: list[list[Archivo]] = []
    usado: list[float] = []
    sueltos, sin_tamano = [], []
    for a in orden:
        if a.kb is None:
            sin_tamano.append(a)
            continue
        if a.kb > limite:
            sueltos.append(a)
            continue
        i = next((i for i, u in enumerate(usado) if u + a.kb <= limite), None)
        if i is None:
            salida.append([])
            usado.append(0.0)
            i = len(salida) - 1
        salida[i].append(a)
        usado[i] += a.kb
    return {
        "tandas": [[a.nombre for a in t] for t in salida],
        "kb_por_tanda": [round(sum(a.kb or 0 for a in t)) for t in salida],
        "solo_con_ver": [a.nombre for a in sueltos],
        "sin_tamano": [a.nombre for a in sin_tamano],
        "descartados": [{"archivo": a.nombre, "motivo": a.descartado} for a in archivos if a.descartado],
    }


# ------------------------------------------------------------------ qué decirle a la persona antes de bajar
# Los nombres exactos de los anexos solo se ven en el navegador de la persona (la página los protege con
# reCAPTCHA). Antes de eso, la ficha y el foro ya nombran varios documentos: se usan como pistas.
MENCION_FORO = re.compile(
    r"BASES ADMINISTRATIVAS (?:ESPECIALES|GENERALES)|BASES TECNICAS|\bBAE\b|\bBAG\b|ESPECIFICACIONES TECNICAS|"
    r"\bEETT\b|TERMINOS DE REFERENCIA|\bTDR\b|ITEMIZADO|PRESUPUESTO (?:OFICIAL|DETALLADO)|"
    r"ANEXO N ?\d+|FORMULARIO N ?\d+|PLANOS?\b|LAMINAS?\b|MEMORIA (?:EXPLICATIVA|DE CALCULO)")


CANONICO = [  # mención en el foro → nombre único con que se muestra
    (r"BAE|BASES ADMINISTRATIVAS ESPECIALES", "Bases Administrativas Especiales (BAE)"),
    (r"BAG|BASES ADMINISTRATIVAS GENERALES", "Bases Administrativas Generales (BAG)"),
    (r"EETT|ESPECIFICACIONES TECNICAS", "Especificaciones Técnicas (EETT)"),
    (r"TDR|TERMINOS DE REFERENCIA", "Términos de Referencia (TDR)"),
    (r"BASES TECNICAS", "Bases técnicas"),
    (r"ITEMIZADO", "Itemizado"),
    (r"PRESUPUESTO OFICIAL", "Presupuesto oficial"),
    (r"PRESUPUESTO DETALLADO", "Presupuesto detallado"),
    (r"PLANOS?|LAMINAS?", "Planos o láminas"),
    (r"MEMORIA EXPLICATIVA", "Memoria explicativa"),
    (r"MEMORIA DE CALCULO", "Memoria de cálculo"),
]


def _canonico(mencion: str) -> str:
    m = re.fullmatch(r"(ANEXO|FORMULARIO) N ?(\d+)", mencion)
    if m:
        return f"{m.group(1).capitalize()} N° {int(m.group(2))}"
    return next((nombre for patron, nombre in CANONICO if re.fullmatch(patron, mencion)), mencion.capitalize())


def _enquiries(dir_foto: Path) -> list[dict]:
    try:
        crudo = json.loads((dir_foto / "crudo" / "ocds_tender.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pila = [crudo]
    while pila:
        o = pila.pop()
        if isinstance(o, dict):
            if isinstance(o.get("enquiries"), list):
                return o["enquiries"]
            pila.extend(o.values())
        elif isinstance(o, list):
            pila.extend(o)
    return []


def que_bajar(foto: dict, dir_foto: Path | None = None) -> dict:
    """Qué documentos bajar de Mercado Público y cómo reconocerlos, para decírselo a la persona.

    Los nombres exactos solo se ven en el listado (en su navegador). Antes de eso se sabe: el orden y cómo
    suele llamarse cada documento (reglas.js), qué documentos nombra el foro de esta licitación (existen) y
    qué formularios pide presentar la ficha (sus formatos suelen venir entre los anexos).
    """
    r = reglas()
    por_orden = sorted(r["categorias"], key=lambda c: c["orden"])
    en_foro: dict[str, str] = {}
    for q in _enquiries(dir_foto) if dir_foto else []:
        for m in MENCION_FORO.finditer(plano(f"{q.get('description', '')} {q.get('answer', '')}")):
            nombre = _canonico(m.group(0))
            en_foro.setdefault(nombre, nombre)
    formatos = []
    for grupo in (foto.get("requisitos_oferta") or {}).values():
        for nombre in grupo or []:
            n = " ".join(str(nombre).split()).rstrip(".")
            a = clasificar(n)
            # un formato es un anexo o formulario con nombre corto; «Según punto 2.1…» o un certificado no
            if a.categoria in ("formularios", "itemizado") and len(n) <= 90 and not plano(n).startswith("SEGUN"):
                formatos.append(n)
    return {
        "bajar_primero": [{"documento": c["texto"], "suele_llamarse": c["se_llama"]} for c in por_orden if c["prioridad"] == 1],
        "si_cabe": [{"documento": c["texto"], "suele_llamarse": c["se_llama"]} for c in por_orden if c["prioridad"] == 2],
        "no_bajar": "Fotos, videos, archivos KMZ y planos en CAD (.dwg) o BIM: el agente no los lee.",
        "nombrados_en_el_foro": sorted(en_foro, key=lambda n: (clasificar(n).prioridad, clasificar(n).orden, n)),
        "formatos_que_pide_la_oferta": list(dict.fromkeys(formatos)),
        "limite": f"Mercado Público baja hasta {r['limite_kb'] // 1000} MB por vez. La extensión ccpgpt marca sola "
                  "lo esencial y, si no cabe, lo reparte en tandas: cada tanda pide escribir otro código.",
        "nota": "Los nombres exactos de los archivos solo se ven al abrir el listado en el navegador.",
    }
