"""Elegibilidad DS 127: Registro Nacional de Contratistas MINVU.

Las obras que licitan SERVIU y MINVU exigen inscripción en el Registro Nacional de
Contratistas del MINVU (D.S. N° 127 (V. y U.), de 1977), no en el Registro MOP (DS 75).
La inscripción la declara la empresa desde su certificado (vigencia de 60 días) y llega
aquí como `declaracion` (la consulta en vivo al RENAC por RUT está en renac-minvu/):

    {"inscripciones": [{"registro": "A1", "categoria": "2ª", "especialidades": []}],
     "emitido": "2026-12-01", "certificado_n": "...", "razon_social": "..."}

`evaluar_ds127` devuelve la misma forma que `evaluar_ds75` (clasificación, etiqueta,
motivo y requisitos), más el régimen y el tope por obra del art. 15, sin excluir
ninguna licitación.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Callable

VIGENCIA_CERTIFICADO_DIAS = 60

REGISTROS: dict[str, tuple[str, int]] = {
    # código: (nombre, grupo del cuadro del art. 15)
    "A1": ("Viviendas", 1),
    "A2": ("Edificios que no constituyen viviendas", 1),
    "B1": ("Obras viales", 2),
    "B2": ("Obras sanitarias", 2),
    "B3": ("Obras de electrificación", 3),
    "C1": ("Instalaciones sanitarias domiciliarias", 3),
    "C2": ("Instalaciones eléctricas domiciliarias", 3),
    "C3": ("Otras especialidades", 3),
}

CATEGORIAS = ("1ª", "2ª", "3ª", "4ª")
# 1ª es la más alta: rango mayor = más capacidad.
_RANGO = {"1ª": 4, "2ª": 3, "3ª": 2, "4ª": 1}

# Art. 15: monto máximo por obra en UF (None = sin límite).
_TOPE_UF: dict[int, dict[str, int | None]] = {
    1: {"1ª": None, "2ª": 56_000, "3ª": 28_000, "4ª": 7_000},
    2: {"1ª": None, "2ª": 32_000, "3ª": 16_000, "4ª": 4_000},
    3: {"1ª": None, "2ª": 20_000, "3ª": 10_000, "4ª": 2_500},
}

_NOMBRES_REGISTRO = [
    (re.compile(r"edificios? que no constituyen? viviendas?"), "A2"),
    (re.compile(r"registro (?:de )?viviendas?"), "A1"),
    (re.compile(r"instalaciones? sanitarias? domiciliarias?"), "C1"),
    (re.compile(r"instalaciones? electricas? domiciliarias?"), "C2"),
    (re.compile(r"registro (?:de )?obras? viales"), "B1"),
    (re.compile(r"registro (?:de )?obras? sanitarias"), "B2"),
    (re.compile(r"registro (?:de )?obras? de electrificacion"), "B3"),
    (re.compile(r"registro (?:de )?otras especialidades"), "C3"),
]
# "registro A1", "rubro A, registro A.1", "registros A-1 y A-2"
_RE_CODIGO = re.compile(r"(?:registros?|rubros?|inscrit[oa]s? en)\b[^;\n]{0,40}")
_RE_CODIGO_SUELTO = re.compile(r"\b([abc])\s?[-.]?\s?([123])\b")
_RE_CATEGORIA = [
    re.compile(r"\b(primera|segunda|tercera|cuarta|[1-4])\s?(?:ra|da|ta|era|a|°|º|ª)?\s*categoria"),
    re.compile(r"categoria\s*:?\s*(primera|segunda|tercera|cuarta|[1-4])\b"),
]
_ORDINAL = {"primera": "1ª", "segunda": "2ª", "tercera": "3ª", "cuarta": "4ª", "1": "1ª", "2": "2ª", "3": "3ª", "4": "4ª"}
_RE_DS127 = re.compile(
    r"d\.?\s?s\.?\s*(?:n[°º]?\s*)?127|registro nacional de contratistas|registro (?:de contratistas )?(?:del )?minvu"
    r"|ministerio de vivienda|vivienda y urbanizacion|vivienda y urbanismo|\bserviu\b|\bminvu\b"
)


def _plano(texto: str | None) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sin_tildes).lower()


def tope_uf(registro: str, categoria: str) -> int | None:
    return _TOPE_UF[REGISTROS[registro][1]][categoria]


def normalizar_declaracion(declaracion: Any) -> dict | None:
    """Valida la declaración que manda el cliente y descarta lo que no sea del DS 127."""
    if not isinstance(declaracion, dict):
        return None
    inscripciones = []
    for ins in declaracion.get("inscripciones") or []:
        if not isinstance(ins, dict):
            continue
        reg = str(ins.get("registro") or "").upper()
        cat = str(ins.get("categoria") or "")
        if reg not in REGISTROS or cat not in CATEGORIAS:
            continue
        esp = [str(e) for e in (ins.get("especialidades") or []) if isinstance(e, str)] if reg == "C3" else []
        inscripciones.append({"registro": reg, "categoria": cat, "especialidades": esp})
    if not inscripciones:
        return None
    emitido = declaracion.get("emitido")
    return {
        "inscripciones": inscripciones,
        "emitido": emitido if isinstance(emitido, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", emitido) else None,
        "certificado_n": str(declaracion.get("certificado_n") or "") or None,
        "razon_social": str(declaracion.get("razon_social") or "") or None,
        "fuente": "renac" if declaracion.get("fuente") == "renac" else "declarada",
    }


def aplica_ds127(mandante: str | None, texto: str | None = None) -> bool:
    """True si la licitación es de SERVIU/MINVU o sus bases piden el registro DS 127."""
    if _RE_DS127.search(_plano(mandante)):
        return True
    return bool(texto and _RE_DS127.search(_plano(texto)) and not re.search(r"obras publicas|\bmop\b", _plano(mandante)))


def parse_ds127_from_text(texto: str | None) -> dict:
    """Detecta registros (A1…C3) y categoría DS 127 en el texto de una ficha o bases (solo regex)."""
    plano = _plano(texto)
    registros: list[str] = []

    def _agregar(codigo: str) -> None:
        if codigo in REGISTROS and codigo not in registros:
            registros.append(codigo)

    for pat, codigo in _NOMBRES_REGISTRO:
        if pat.search(plano):
            _agregar(codigo)
    for tramo in _RE_CODIGO.finditer(plano):
        for letra, num in _RE_CODIGO_SUELTO.findall(tramo.group(0)):
            _agregar(f"{letra.upper()}{num}")

    categoria = None
    for pat in _RE_CATEGORIA:
        m = pat.search(plano)
        if m:
            categoria = _ORDINAL[m.group(1)]
            break
    return {"registro": ", ".join(registros) or None, "registros": registros, "especialidades": [], "categoria": categoria}


def dias_vigencia(emitido: str | None, hoy: date | None = None) -> int | None:
    if not emitido:
        return None
    try:
        a, m, d = (int(x) for x in emitido.split("-"))
        vence = date(a, m, d) + timedelta(days=VIGENCIA_CERTIFICADO_DIAS)
    except ValueError:
        return None
    return (vence - (hoy or date.today())).days


def monto_en_uf(
    monto_clp: float | None,
    moneda: str | None = None,
    monto_original: float | None = None,
    obtener_uf: Callable[[], dict | None] | None = None,
) -> float | None:
    """Monto de la obra en UF: directo si viene en UF, o convirtiendo CLP con la UF del día."""
    if (moneda or "").upper() in ("CLF", "UF") and isinstance(monto_original, (int, float)):
        return float(monto_original)
    if not isinstance(monto_clp, (int, float)) or monto_clp <= 0 or obtener_uf is None:
        return None
    uf = obtener_uf()
    valor = (uf or {}).get("valor_uf_clp")
    return round(float(monto_clp) / valor, 1) if isinstance(valor, (int, float)) and valor > 0 else None


def _fmt_uf(x: float | int | None) -> str:
    return "sin límite" if x is None else f"{round(x):,} UF".replace(",", ".")


def evaluar_ds127(declaracion: Any, req: dict | None, monto_uf: float | None = None, hoy: date | None = None) -> dict:
    """Cruza la inscripción MINVU declarada con lo que pide la licitación. Nunca excluye: marca la brecha."""
    req = req or {"registro": None, "registros": [], "especialidades": [], "categoria": None}
    pedidos: list[str] = list(req.get("registros") or [])
    cat_req = req.get("categoria")
    decl = normalizar_declaracion(declaracion)

    pide_txt = ", ".join(
        ([f"pide registro {' y '.join(pedidos)}"] if pedidos else [])
        + ([f"{cat_req} categoría o superior"] if cat_req else [])
        + ([f"obra de {_fmt_uf(monto_uf)}"] if monto_uf else [])
    )

    def _resultado(clasificacion: str, etiqueta: str, *motivos: str | None, tope: float | None = None) -> dict:
        partes = [m for m in motivos if m]
        return {
            "regimen": "DS 127",
            "clasificacion": clasificacion,
            "etiqueta": etiqueta,
            "motivo": "; ".join(partes) if partes else etiqueta,
            "requisitos_ds75": {"registro": req.get("registro"), "especialidades": [], "categoria": cat_req},
            "monto_uf": monto_uf,
            "tope_uf": tope,
        }

    if decl is None:
        return _resultado(
            "sin_inscripcion",
            "Sin registro MINVU",
            pide_txt or "Obra SERVIU/MINVU: exige inscripción en el Registro Nacional de Contratistas (DS 127)",
            "declara tu inscripción MINVU en Mi empresa",
        )

    dias = dias_vigencia(decl["emitido"], hoy)
    if dias is not None and dias < 0:
        if decl["fuente"] == "renac":
            return _resultado(
                "no_verificado", "Consulta RENAC antigua", pide_txt,
                f"la consulta al RENAC tiene {VIGENCIA_CERTIFICADO_DIAS - dias} días: vuelve a consultarla en Mi empresa",
            )
        return _resultado("no_habilitada", "Certificado MINVU vencido", pide_txt, f"el certificado venció hace {-dias} días")

    tenidas = {ins["registro"]: ins for ins in decl["inscripciones"]}
    tiene_txt = "tiene " + ", ".join(f"{r} {i['categoria']}" for r, i in tenidas.items())

    faltan = [r for r in pedidos if r not in tenidas]
    if pedidos and len(faltan) == len(pedidos):
        return _resultado("brecha_registro", f"Brecha de registro ({', '.join(pedidos)})", pide_txt, tiene_txt)

    relevantes = [tenidas[r] for r in pedidos if r in tenidas] or list(tenidas.values())
    topes = [tope_uf(i["registro"], i["categoria"]) for i in relevantes]
    mejor_tope = None if any(t is None for t in topes) else max(t for t in topes if t is not None)
    tope_txt = f"tope por obra {_fmt_uf(mejor_tope)} (art. 15)"

    if cat_req and pedidos:
        bajas = [r for r in pedidos if r in tenidas and _RANGO[tenidas[r]["categoria"]] < _RANGO[cat_req]]
        if bajas:
            return _resultado("brecha_categoria", "Brecha de categoría", pide_txt, tiene_txt, tope=mejor_tope)

    if monto_uf is not None and mejor_tope is not None and monto_uf > mejor_tope:
        return _resultado(
            "brecha_categoria",
            "Monto sobre tu tope MINVU",
            pide_txt,
            tiene_txt,
            f"{tope_txt}: la obra lo supera",
            tope=mejor_tope,
        )

    if faltan:
        return _resultado(
            "revisar_bases",
            "Revisar bases",
            pide_txt,
            tiene_txt,
            f"no tienes {', '.join(faltan)}: confirma si las bases los piden juntos o como alternativa",
            tope=mejor_tope,
        )

    if not pedidos:
        return _resultado(
            "revisar_bases",
            "Revisar bases",
            pide_txt,
            "la ficha no indica qué registro MINVU exige",
            tiene_txt,
            tope_txt,
            tope=mejor_tope,
        )

    if not cat_req and monto_uf is None:
        return _resultado(
            "revisar_bases", "Revisar bases", pide_txt, tiene_txt, "la ficha no indica categoría ni monto", tope_txt, tope=mejor_tope
        )

    return _resultado(
        "elegible", "Coincide con la ficha (MINVU)", pide_txt, tiene_txt, tope_txt, "confirmar en las bases", tope=mejor_tope
    )
