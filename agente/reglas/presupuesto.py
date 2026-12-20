"""Extracción de presupuestos y actualización al presente con índices oficiales INE IPMIC.

Motor determinista y sin red:
- Carga las series mensuales oficiales del INE (IPMIC base anual 2019=100, ene-2019 a oct-2026
  por índice general, 3 divisiones y 18 grupos de materiales; más empalme general 2017-2018).
- Extrae datos de presupuesto de una licitación indexada: monto oficial, itemizado por partidas,
  cuadratura ficha vs itemizado (incl. detección neto/IVA), fecha base en documentos y división.
- Actualiza presupuestos al presente: por partida (clasificando cada partida en su grupo IPMIC)
  cuando hay itemizado, y de forma global por división cuando no hay desglose.
- Genera sensibilidad por rezago (6, 12, 18 y 24 meses) cuando ChileCompra/bases no indican la
  fecha exacta de elaboración del presupuesto.
- Calcula la prueba de estrés de alza de costos usando la peor ventana real de 12 meses del INE,
  comparando suma alzada sin reajuste vs contrato con reajuste polinómico.
"""
from __future__ import annotations

import datetime
import json
import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

from agente.datos.clasificacion_mop import clasificar_direccion, clasificar_tipo_obra
from agente.reglas.validacion import validar_datos

DIR_DATOS = Path(__file__).resolve().parent.parent / "datos"
RUTA_IPMIC = DIR_DATOS / "ipmic_ine.json"
RUTA_MOP_REF = DIR_DATOS / "presupuestos_mop_ref.json"

MESES_ES = {
    "enero": 1, "ene": 1,
    "febrero": 2, "feb": 2,
    "marzo": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "mayo": 5, "may": 5,
    "junio": 6, "jun": 6,
    "julio": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "septiembre": 9, "setiembre": 9, "sep": 9, "sept": 9,
    "octubre": 10, "oct": 10,
    "noviembre": 11, "nov": 11,
    "diciembre": 12, "dic": 12,
}

REGLAS_GRUPOS_IPMIC: list[tuple[str, tuple[str, ...]]] = [
    ("95", ("hormigon", "hormigones", "concreto", "radier", "losa", "viga de hormigon",
            "zapata", "fundacion de hormigon", "h-20", "h-25", "h-30", "g20", "g25", "g30", "g35")),
    ("96", ("asfalto", "asfaltica", "asfaltico", "mezcla asfaltica", "carpeta asfaltica",
            "imprimacion", "riego de liga", "bacheo asfaltico", "sello asfaltico", "emulsion asfaltica")),
    ("99", ("acero de refuerzo", "enfierradura", "fierro", "acero a630", "a630", "a440",
            "malla acma", "barra de acero", "barras de acero", "acero estructural", "armadura de acero")),
    ("101", ("baranda metalica", "barandas metalicas", "estructura metalica", "estructuras metalicas",
             "cercha", "cerchas", "perfil metalico", "perfiles metalicos", "viga metalica",
             "defensa caminera", "defensas camineras", "portico metalico", "techumbre metalica",
             "pilar metalico", "escalera metalica")),
    ("68", ("moldaje", "moldajes", "madera aserrada", "madera impregnada", "pino cepillado",
            "carpinteria en madera", "envigado de madera", "madera")),
    ("69", ("tablero osb", "terciado", "madera prensada", "mdf", "melamina", "cholguan", "osb")),
    ("94", ("cemento", "estuco", "mortero", "yeso", "cal hidraulica", "lechada de cemento")),
    ("97", ("relleno estructural", "base estabilizada", "subbase", "sub-base", "arido", "aridos",
            "grava", "ripio", "arena", "bolones", "enrocado", "solera", "soleras", "adoquin",
            "adoquines", "ladrillo", "bloque de hormigon", "ceramica", "porcelanato", "baldosas",
            "baldosa", "piedra", "albanileria")),
    ("91", ("pvc", "hdpe", "polietileno", "polipropileno", "tuberia plastica", "tubo pvc",
            "tubo hdpe", "geotextil", "geomembrana", "tuberia de polietileno", "plastico")),
    ("85", ("pintura", "pinturas", "barniz", "esmalte", "demarcacion", "tachas", "revestimiento acrilico",
            "anticorrosivo", "oleo")),
    ("93", ("vidrio", "vidrios", "termopanel", "cristal", "ventanal")),
    ("109", ("electrico", "electrica", "electricas", "luminaria", "luminarias", "alumbrado",
             "tablero electrico", "cableado", "conductor electrico", "subestacion", "empalme electrico",
             "iluminacion", "semaforo")),
    ("100", ("cobre", "aluminio", "bronce", "ventana de aluminio", "perfil de aluminio")),
    ("102", ("perno", "pernos", "ferreteria", "cerrajeria", "reja", "rejas", "porton", "cerco metalico",
             "malla bizcocho", "alambre", "candado", "quincalleria", "tuerca")),
    ("103", ("bomba", "bombas", "motobomba", "generador", "grupo electrogeno", "compresor",
             "equipo industrial", "maquinaria industrial", "caldera", "ascensor", "climatizacion")),
    ("84", ("aditivo", "impermeabilizante", "impermeabilizacion", "sellante", "epoxico",
            "resina", "membrana de curado", "quimico")),
    ("115", ("mueble", "muebles", "mobiliario", "estanteria", "escritorio", "butaca")),
    ("108", ("electrodomestico", "artefacto domestico", "calefon", "termo electrico")),
]

_CTX_PRESUPUESTO = re.compile(
    r"(?:presupuesto\s+oficial|presupuesto\s+estimado|presupuesto\s+referencial|"
    r"presupuesto\s+base|valores?\s+de|precios?\s+de|moneda\s+de(?:\s+fecha)?|"
    r"mes\s+base|fecha\s+base|elaborad[oa]\s+en|calculad[oa]\s+en|reajuste\s+desde|"
    r"itemizado\s+oficial|estudio\s+de\s+precios)",
    re.IGNORECASE,
)

_MES_NOMBRES_RE = "|".join(sorted(MESES_ES, key=len, reverse=True))
_RE_MES_ANIO = re.compile(
    rf"\b(?P<mes>{_MES_NOMBRES_RE})\.?\s*(?:de\s+|del\s+|[-/]\s*)?(?P<anio>20(?:1\d|2\d|3\d))\b",
    re.IGNORECASE,
)
_RE_NUM_FECHA = re.compile(
    r"\b(?:(?P<dia>[0-3]?\d)[-/])?(?P<mes>0?[1-9]|1[0-2])[-/](?P<anio>20(?:1\d|2\d|3\d))\b"
    r"|\b(?P<anio2>20(?:1\d|2\d|3\d))[-/](?P<mes2>0?[1-9]|1[0-2])(?:[-/](?P<dia2>[0-3]?\d))?\b"
)


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s.lower()).strip()


def _q_clp(valor: Decimal) -> int:
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _q_dec(valor: Decimal, decimales: int = 4) -> float:
    q = Decimal(10) ** -decimales
    return float(valor.quantize(q, rounding=ROUND_HALF_UP))


def _validar_numero_finito(nombre: str, valor: int | float | Decimal) -> Decimal:
    if isinstance(valor, bool):
        raise ValueError(f"{nombre} debe ser numérico, no booleano.")
    if isinstance(valor, float) and not math.isfinite(valor):
        raise ValueError(f"{nombre} debe ser un número finito.")
    try:
        d = Decimal(str(valor))
    except Exception as e:
        raise ValueError(f"{nombre} no es un número válido: {valor!r}.") from e
    if not d.is_finite():
        raise ValueError(f"{nombre} debe ser un número finito.")
    return d


@lru_cache(maxsize=2)
def cargar_ipmic(ruta: Path = RUTA_IPMIC) -> dict:
    if not ruta.exists():
        raise FileNotFoundError(
            f"No existe la base IPMIC en {ruta}. Ejecuta: python -m agente.datos.construir_bases"
        )
    return json.loads(ruta.read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def cargar_referencia_mop(ruta: Path = RUTA_MOP_REF) -> dict | None:
    if not ruta.exists():
        return None
    return json.loads(ruta.read_text(encoding="utf-8"))


def restar_meses(ym: str, meses: int) -> str:
    anio, mes = map(int, ym.split("-"))
    total = anio * 12 + (mes - 1) - meses
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def meses_entre(ym_desde: str, ym_hasta: str) -> int:
    a1, m1 = map(int, ym_desde.split("-"))
    a2, m2 = map(int, ym_hasta.split("-"))
    return (a2 - a1) * 12 + (m2 - m1)


def _validar_dia(fecha: str, a: int, m: int, dia: str | None) -> None:
    """Un día imposible («2024-02-30», «32-03-2024») no se acepta en silencio."""
    if dia is None:
        return
    try:
        datetime.date(a, m, int(dia))
    except ValueError:
        raise ValueError(f"Fecha inválida: «{fecha}» (el día {int(dia)} no existe en {a}-{m:02d}).")


def normalizar_anio_mes(fecha: str) -> tuple[str, list[str]]:
    if not fecha or not isinstance(fecha, str):
        raise ValueError("La fecha no puede estar vacía.")
    limpio = fecha.strip()
    avisos: list[str] = []

    m_iso = re.fullmatch(
        r"(\d{4})-(\d{1,2})(?:-(\d{1,2})(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?)?",
        limpio,
    )
    if m_iso:
        a, m = int(m_iso.group(1)), int(m_iso.group(2))
        if 1 <= m <= 12:
            _validar_dia(fecha, a, m, m_iso.group(3))
            return f"{a:04d}-{m:02d}", avisos

    m_lat = re.fullmatch(r"(?:(\d{1,2})[-/])?(\d{1,2})[-/](\d{4})", limpio)
    if m_lat:
        a, m = int(m_lat.group(3)), int(m_lat.group(2))
        if 1 <= m <= 12:
            _validar_dia(fecha, a, m, m_lat.group(1))
            return f"{a:04d}-{m:02d}", avisos

    m_es = re.fullmatch(
        rf"(?:de\s+)?(?P<mes>{_MES_NOMBRES_RE})\.?\s*(?:de\s+|del\s+|[-/]\s*)?(?P<anio>20(?:1\d|2\d|3\d))",
        _norm(limpio),
    )
    if m_es:
        m = MESES_ES[m_es.group("mes").lower()]
        a = int(m_es.group("anio"))
        return f"{a:04d}-{m:02d}", avisos

    m_anio = re.fullmatch(r"(\d{4})", limpio)
    if m_anio:
        a = int(m_anio.group(1))
        avisos.append(f"Solo se indicó el año {a}; se usó junio ({a}-06) como mes base.")
        return f"{a:04d}-06", avisos

    raise ValueError(
        f"Formato de fecha no reconocido: «{fecha}». Usa AAAA-MM (ej. 2024-03), "
        "AAAA-MM-DD o «marzo 2024»."
    )


def detectar_division(nombre: str, mandante: str = "", descripcion: str = "") -> tuple[str, str]:
    t_obra = _norm(f"{nombre} {descripcion}")
    t_todo = _norm(f"{nombre} {mandante} {descripcion}")

    # Instalaciones y actividades especializadas (prioridad si el objeto principal de la obra es uno de estos)
    kw_esp = (
        "instalacion electrica", "alumbrado", "fotovoltaico", "fotovoltaica", "luminaria",
        "luminarias", "climatizacion", "caldera", "calderas", "ascensor", "ascensores",
        "demarcacion vial", "senaletica", "pintura exterior", "pintura interior",
        "mantencion electrica", "mantencion sanitaria", "telecomunicaciones", "paneles solares",
    )
    kw_civil = (
        "puente", "viaducto", "pasarela", "camino", "calzada", "calzadas",
        "paviment", "asfalto", "vialidad", "hidraulic", "portuari", "aeropuerto",
        "aerodromo", "alcantarillado", "agua potable", "apr", "ssr", "embalse",
        "canal", "defensa fluvial", "cauce", "muelle", "caleta", "rampa", "borde costero",
        "colector", "aguas lluvias", "obra civil", "obras civiles", "conservacion global",
    )
    kw_edif = (
        "escuela", "liceo", "colegio", "hospital", "cesfam", "cecosf", "edificio",
        "edificacion", "arquitectura", "comisaria", "cuartel", "vivienda", "jardin infantil",
        "gimnasio", "estadio", "teatro", "museo", "sede social", "centro comunitario",
        "recinto educacional", "dependencias",
    )

    if any(k in t_obra for k in kw_esp):
        return "43", "Actividades especializadas de construcción"
    if any(k in t_todo for k in kw_civil):
        return "42", "Construcción de obras de ingeniería civil"
    if any(k in t_todo for k in kw_edif):
        return "41", "Construcción de edificios"
    if "ruta " in t_obra:
        return "42", "Construcción de obras de ingeniería civil"
    return "42", "Construcción de obras de ingeniería civil"


def clasificar_partida_ipmic(descripcion: str, division_defecto: str = "42",
                             ipmic: dict | None = None) -> dict:
    datos = ipmic or cargar_ipmic()
    texto = _norm(descripcion)
    # Gana la palabra clave más larga: «bloque de hormigon» (97) antes que «hormigon» (95).
    coincidencias = [(len(kw), -i, grupo, kw)
                     for i, (grupo, palabras) in enumerate(REGLAS_GRUPOS_IPMIC)
                     for kw in palabras if kw in texto and grupo in datos["grupos"]]
    if coincidencias:
        _, _, grupo, kw = max(coincidencias)
        return {
            "nivel": "grupo",
            "codigo_serie": grupo,
            "glosa": datos["grupos"][grupo]["glosa"],
            "palabra_clave": kw,
        }
    div_info = datos["divisiones"].get(division_defecto)
    if div_info:
        return {
            "nivel": "division",
            "codigo_serie": division_defecto,
            "glosa": div_info["glosa"],
            "palabra_clave": None,
        }
    return {
        "nivel": "general",
        "codigo_serie": "general",
        "glosa": datos["general"]["glosa"],
        "palabra_clave": None,
    }


def obtener_valor_indice(ym: str, division: str | None = None, grupo: str | None = None,
                         ipmic: dict | None = None) -> dict:
    datos = ipmic or cargar_ipmic()
    avisos: list[str] = []

    serie_obj = None
    nivel = "general"
    codigo_serie = "general"

    if grupo and grupo in datos["grupos"]:
        serie_obj = datos["grupos"][grupo]
        nivel, codigo_serie = "grupo", grupo
    elif division and division in datos["divisiones"]:
        serie_obj = datos["divisiones"][division]
        nivel, codigo_serie = "division", division
    else:
        serie_obj = datos["general"]

    serie = serie_obj["serie"]
    meses = sorted(serie)
    ym_efectivo = ym

    if ym < meses[0] and nivel != "general":
        serie_gen = datos["general"]["serie"]
        primero_gen = min(serie_gen)
        if ym in serie_gen or ym < primero_gen:
            # Antes del desglose se usa el general empalmado; antes del empalme, su primer mes
            # (no el primer mes del desglose, que trataría un presupuesto de 2015 como de 2019).
            ym_gen = ym if ym in serie_gen else primero_gen
            avisos.append(
                f"El desglose IPMIC por {nivel} parte en {meses[0]}; para {ym} se usó el índice general empalmado"
                + (f", acotado a su primer mes ({primero_gen})." if ym_gen != ym else ".")
            )
            return {
                "anio_mes_solicitado": ym,
                "anio_mes_usado": ym_gen,
                "valor": Decimal(str(serie_gen[ym_gen])),
                "nivel": "general",
                "codigo_serie": "general",
                "glosa": datos["general"]["glosa"],
                "avisos": avisos,
            }

    if ym > meses[-1]:
        ym_efectivo = meses[-1]
        avisos.append(
            f"La fecha {ym} supera el último mes publicado del INE ({meses[-1]}); "
            f"se proyectó hasta {meses[-1]}."
        )
    elif ym < meses[0]:
        ym_efectivo = meses[0]
        avisos.append(
            f"La fecha {ym} es anterior al inicio de la serie ({meses[0]}); se acotó a {meses[0]}."
        )
    elif ym not in serie:
        anteriores = [m for m in meses if m < ym]
        ym_efectivo = anteriores[-1] if anteriores else meses[0]
        avisos.append(f"Sin dato en {ym} para {codigo_serie}; se usó {ym_efectivo}.")

    if ym_efectivo < "2019-01":
        avisos.append(
            f"El mes {ym_efectivo} proviene de la serie empalmada del INE re-escalada a base 2019=100."
        )

    return {
        "anio_mes_solicitado": ym,
        "anio_mes_usado": ym_efectivo,
        "valor": Decimal(str(serie[ym_efectivo])),
        "nivel": nivel,
        "codigo_serie": codigo_serie,
        "glosa": serie_obj["glosa"],
        "avisos": avisos,
    }


def extraer_fecha_base_documentos(indice, caso_id: str,
                                  fecha_publicacion: str | None = None) -> list[dict]:
    filas = indice.db.execute(
        "SELECT d.doc_id, d.tipo, p.pagina, p.texto "
        "FROM paginas p JOIN documentos d ON d.caso_id = p.caso_id AND d.doc_id = p.doc_id "
        "WHERE p.caso_id = ? AND p.texto IS NOT NULL "
        "ORDER BY CASE d.tipo WHEN 'itemizado' THEN 1 WHEN 'bases_administrativas' THEN 2 "
        "WHEN 'eett' THEN 3 ELSE 4 END, d.doc_id, p.pagina",
        (caso_id,),
    ).fetchall()

    pub_ym = None
    if fecha_publicacion:
        try:
            pub_ym, _ = normalizar_anio_mes(fecha_publicacion)
        except ValueError:
            pub_ym = None

    vistos: set[tuple[str, str, int]] = set()
    candidatos: list[dict] = []

    for doc_id, tipo_doc, pagina, texto in filas:
        for m_ctx in _CTX_PRESUPUESTO.finditer(texto):
            ini = max(0, m_ctx.start() - 60)
            fin = min(len(texto), m_ctx.end() + 140)
            ventana = texto[ini:fin]
            ventana_norm = _norm(ventana)

            halladas: list[str] = []
            for m_es in _RE_MES_ANIO.finditer(ventana_norm):
                mes = MESES_ES[m_es.group("mes").lower()]
                anio = int(m_es.group("anio"))
                halladas.append(f"{anio:04d}-{mes:02d}")
            for m_num in _RE_NUM_FECHA.finditer(ventana):
                anio = int(m_num.group("anio") or m_num.group("anio2"))
                mes = int(m_num.group("mes") or m_num.group("mes2"))
                halladas.append(f"{anio:04d}-{mes:02d}")

            for ym in halladas:
                if pub_ym and ym > pub_ym:
                    continue
                clave = (ym, doc_id, pagina)
                if clave in vistos:
                    continue
                vistos.add(clave)
                fragmento = re.sub(r"\s+", " ", ventana).strip()[:220]
                candidatos.append({
                    "anio_mes": ym,
                    "doc_id": doc_id,
                    "tipo_documento": tipo_doc,
                    "pagina": pagina,
                    "expresion": m_ctx.group(0),
                    "fragmento": fragmento,
                    "confianza": "alta" if tipo_doc in ("bases_administrativas", "itemizado") else "media",
                })

    candidatos.sort(key=lambda c: (0 if c["confianza"] == "alta" else 1, c["anio_mes"]))
    return candidatos


def _buscar_referencia_mop(lic: dict) -> dict | None:
    ref = cargar_referencia_mop()
    if not ref:
        return None
    tipo_m = (lic.get("tipo_mandante") or "").upper()
    mandante = lic.get("mandante") or ""
    unidad = lic.get("unidad_compra") or ""
    nombre = lic.get("nombre") or ""

    # La misma clasificación con que se construyó presupuestos_mop_ref.json.
    direccion = clasificar_direccion(mandante, unidad)
    if direccion == "Otra MOP" and tipo_m != "MOP":
        direccion = None
    tipo_obra = clasificar_tipo_obra(nombre)

    razon_bloque = ref["razon_adjudicado_sobre_presupuesto"]
    clave_dt = f"{direccion}|{tipo_obra}" if direccion else None
    if clave_dt and clave_dt in razon_bloque["por_direccion_y_tipo"]:
        nivel_ref = f"direccion+tipo ({clave_dt})"
        stats = razon_bloque["por_direccion_y_tipo"][clave_dt]
    elif direccion and direccion in razon_bloque["por_direccion"]:
        nivel_ref = f"direccion ({direccion})"
        stats = razon_bloque["por_direccion"][direccion]
    elif tipo_obra in razon_bloque["por_tipo_obra"]:
        nivel_ref = f"tipo_obra ({tipo_obra})"
        stats = razon_bloque["por_tipo_obra"][tipo_obra]
    else:
        nivel_ref = "global MOP O1"
        stats = razon_bloque["global"]

    sesgo_unidad = None
    u_norm = _norm(unidad)
    if u_norm:
        for item in ref.get("sesgo_unidades_o1", []):
            if u_norm in _norm(item["unidad"]) or _norm(item["unidad"]) in u_norm:
                sesgo_unidad = item
                break

    return {
        "aplica_rango_entrenamiento": tipo_m == "MOP",
        "direccion_detectada": direccion,
        "tipo_obra_detectado": tipo_obra,
        "nivel_referencia": nivel_ref,
        "razon_adjudicado_sobre_presupuesto": stats,
        "razon_mediana_ofertas_global_mop": ref.get("razon_mediana_ofertas_sobre_presupuesto"),
        "sesgo_historico_unidad": sesgo_unidad,
        "advertencia": (
            ref["metadata"].get("advertencia_csv") if tipo_m == "MOP"
            else f"Mandante '{tipo_m or 'desconocido'}' fuera del universo MOP O1; usar solo como referencia gruesa."
        ),
    }


def extraer_datos_presupuesto(indice, caso_id: str) -> dict:
    lic = indice.licitacion(caso_id)
    if not lic:
        raise ValueError(f"No hay foto de la licitación para el caso {caso_id}.")

    validacion = validar_datos(lic, "todo")
    div_cod, div_glosa = detectar_division(
        lic.get("nombre") or "", lic.get("mandante") or "", lic.get("descripcion") or ""
    )
    monto_ficha = lic.get("monto_estimado_clp")
    fecha_pub = (lic.get("fechas") or {}).get("publicacion")

    partidas_raw = indice.partidas(caso_id, None, None)
    partidas_valorizadas = []
    capitulos_nombres: dict[str, str] = {}
    total_itemizado = Decimal(0)
    n_sin_precio = 0
    partidas_invalidas: list[str] = []

    for p in partidas_raw:
        if p["es_titulo"]:
            capitulos_nombres[p["codigo"]] = p["descripcion"]
            continue
        try:
            cant = Decimal(p["cantidad"]) if p.get("cantidad") else None
            pu = Decimal(p["precio_unitario"]) if p.get("precio_unitario") else None
        except (InvalidOperation, TypeError, ValueError):
            partidas_invalidas.append(p["codigo"])
            continue
        # Cantidad o precio no finitos o negativos: la partida no se valoriza y queda contada
        # como inválida (A03-07); no debe tumbar la actualización por la ficha.
        if (cant is not None and (not cant.is_finite() or cant < 0)) or \
                (pu is not None and (not pu.is_finite() or pu < 0)):
            partidas_invalidas.append(p["codigo"])
            continue
        if cant is not None and pu is not None:
            tot = cant * pu
            total_itemizado += tot
            clasif = clasificar_partida_ipmic(p["descripcion"], division_defecto=div_cod)
            partidas_valorizadas.append({
                "doc_id": p["doc_id"],
                "codigo": p["codigo"],
                "capitulo": p["codigo"].split(".")[0],
                "descripcion": p["descripcion"],
                "unidad": p["unidad"],
                "cantidad": str(cant),
                "precio_unitario": str(pu),
                "total_clp": _q_clp(tot),
                "clasificacion_ipmic": clasif,
            })
        else:
            n_sin_precio += 1

    cuadratura = None
    if monto_ficha and total_itemizado > 0:
        razon = Decimal(str(total_itemizado)) / Decimal(str(monto_ficha))
        razon_f = _q_dec(razon, 4)
        nota_iva = None
        nota_brecha = None
        if 0.82 <= razon_f <= 0.86:
            nota_iva = "Itemizado equivale a ~1/1,19 del monto de ficha (posible itemizado neto vs ficha con IVA)."
        elif 1.17 <= razon_f <= 1.21:
            nota_iva = "Itemizado equivale a ~1,19 del monto de ficha (posible itemizado con IVA vs ficha neta)."
        elif razon_f < 0.80 or razon_f > 1.22:   # mismo umbral que el freno de cuadratura
            nota_brecha = (
                f"El total del itemizado equivale a {razon_f:.2f}x del monto estimado en ficha; "
                "revisar si faltan partidas, gastos generales/utilidades o IVA."
            )
        cuadratura = {
            "monto_ficha_clp": int(monto_ficha),
            "total_itemizado_clp": _q_clp(total_itemizado),
            "diferencia_clp": _q_clp(total_itemizado - Decimal(str(monto_ficha))),
            "razon_itemizado_sobre_ficha": razon_f,
            "nota_iva": nota_iva,
            "nota_brecha": nota_brecha,
        }

    fechas_doc = extraer_fecha_base_documentos(indice, caso_id, fecha_publicacion=fecha_pub)

    return {
        "codigo": lic.get("codigo") or caso_id,
        "nombre": lic.get("nombre"),
        "mandante": lic.get("mandante"),
        "unidad_compra": lic.get("unidad_compra"),
        "tipo_mandante": lic.get("tipo_mandante"),
        "tipo_licitacion": lic.get("tipo_licitacion"),
        "region": lic.get("region"),
        "fecha_publicacion": fecha_pub,
        "monto_estimado_clp": int(monto_ficha) if monto_ficha is not None else None,
        "moneda": lic.get("moneda"),
        "moneda_codigo": lic.get("moneda_codigo"),
        "monto_estimado_original": lic.get("monto_estimado_original"),
        "conversion_moneda": lic.get("conversion_moneda"),
        "division_ipmic": {"codigo": div_cod, "glosa": div_glosa},
        "tiene_itemizado_valorizado": bool(partidas_valorizadas) and total_itemizado > 0,
        "partidas_invalidas": partidas_invalidas,
        "n_partidas_valorizadas": len(partidas_valorizadas),
        "n_partidas_sin_precio": n_sin_precio,
        "total_itemizado_clp": _q_clp(total_itemizado) if partidas_valorizadas else None,
        "capitulos": capitulos_nombres,
        "partidas": partidas_valorizadas,
        "cuadratura_ficha_itemizado": cuadratura,
        "fechas_base_detectadas": fechas_doc,
        "banderas_calidad": validacion["banderas"],
        "referencia_historica_mop": _buscar_referencia_mop(lic),
    }


def actualizar_presupuesto_global(
    monto_clp: int | float | Decimal,
    fecha_base: str,
    fecha_destino: str | None = None,
    division: str = "42",
    grupo: str | None = None,
    ipmic: dict | None = None,
) -> dict:
    datos = ipmic or cargar_ipmic()
    monto_d = _validar_numero_finito("monto_clp", monto_clp)
    if monto_d <= 0:
        raise ValueError("El monto del presupuesto debe ser mayor a cero.")

    avisos: list[str] = []
    ym_base, av_b = normalizar_anio_mes(fecha_base)
    avisos.extend(av_b)
    if fecha_destino:
        ym_dest, av_d = normalizar_anio_mes(fecha_destino)
        avisos.extend(av_d)
    else:
        ym_dest = datos["metadata"]["ultimo_mes"]

    idx_base = obtener_valor_indice(ym_base, division=division, grupo=grupo, ipmic=datos)
    idx_dest = obtener_valor_indice(ym_dest, division=division, grupo=grupo, ipmic=datos)
    avisos.extend(idx_base["avisos"])
    avisos.extend(idx_dest["avisos"])

    if idx_base["nivel"] != idx_dest["nivel"] or idx_base["codigo_serie"] != idx_dest["codigo_serie"]:
        idx_base = obtener_valor_indice(ym_base, division=None, grupo=None, ipmic=datos)
        idx_dest = obtener_valor_indice(ym_dest, division=None, grupo=None, ipmic=datos)
        avisos.append(
            "Para mantener consistencia de serie entre fecha base y destino se utilizó el índice general IPMIC."
        )

    factor = idx_dest["valor"] / idx_base["valor"]
    actualizado = monto_d * factor
    delta = actualizado - monto_d
    delta_pct = (factor - Decimal(1)) * Decimal(100)
    meses_desf = meses_entre(idx_base["anio_mes_usado"], idx_dest["anio_mes_usado"])
    if meses_desf < 0:
        avisos.append(
            f"La fecha base ({idx_base['anio_mes_usado']}) es posterior a la fecha destino "
            f"({idx_dest['anio_mes_usado']}); se aplicó deflactación hacia atrás."
        )

    return {
        "modo": "global",
        "monto_original_clp": _q_clp(monto_d),
        "monto_actualizado_clp": _q_clp(actualizado),
        "delta_clp": _q_clp(delta),
        "delta_pct": _q_dec(delta_pct, 2),
        "factor": _q_dec(factor, 4),
        "fecha_base_solicitada": ym_base,
        "fecha_base_usada": idx_base["anio_mes_usado"],
        "fecha_destino_solicitada": ym_dest,
        "fecha_destino_usada": idx_dest["anio_mes_usado"],
        "meses_desfase": meses_desf,
        "serie": {
            "nivel": idx_dest["nivel"],
            "codigo": idx_dest["codigo_serie"],
            "glosa": idx_dest["glosa"],
            "indice_base": float(idx_base["valor"]),
            "indice_destino": float(idx_dest["valor"]),
        },
        "avisos": list(dict.fromkeys(avisos)),
    }


def actualizar_itemizado(
    partidas: list[dict],
    fecha_base: str,
    fecha_destino: str | None = None,
    division: str = "42",
    capitulos_nombres: dict[str, str] | None = None,
    ipmic: dict | None = None,
) -> dict:
    datos = ipmic or cargar_ipmic()
    if not partidas:
        raise ValueError("No hay partidas valorizadas para actualizar.")

    avisos: list[str] = []
    ym_base, av_b = normalizar_anio_mes(fecha_base)
    avisos.extend(av_b)
    if fecha_destino:
        ym_dest, av_d = normalizar_anio_mes(fecha_destino)
        avisos.extend(av_d)
    else:
        ym_dest = datos["metadata"]["ultimo_mes"]

    total_orig = Decimal(0)
    total_act = Decimal(0)
    por_capitulo: dict[str, dict] = {}
    pesos_grupos: dict[str, Decimal] = {}
    detalle: list[dict] = []
    n_por_grupo = 0
    n_por_division = 0
    n_por_general = 0

    for p in partidas:
        cant = _validar_numero_finito("cantidad", p["cantidad"])
        pu = _validar_numero_finito("precio_unitario", p["precio_unitario"])
        if cant < 0 or pu < 0:
            raise ValueError(f"La partida {p.get('codigo')} tiene cantidad o precio unitario negativo.")
        tot_orig = cant * pu
        clasif = p.get("clasificacion_ipmic") or clasificar_partida_ipmic(
            p["descripcion"], division_defecto=division, ipmic=datos
        )
        grp = clasif["codigo_serie"] if clasif["nivel"] == "grupo" else None
        div = division if grp is None else None

        # Calcular factor con monto de referencia (permite partidas en $0 o cantidad 0 sin fallar)
        res = actualizar_presupuesto_global(
            tot_orig if tot_orig > 0 else Decimal(1),
            ym_base, ym_dest, division=div or division, grupo=grp, ipmic=datos,
        )
        avisos.extend(res["avisos"])

        factor = Decimal(str(res["serie"]["indice_destino"])) / Decimal(str(res["serie"]["indice_base"]))
        pu_act = pu * factor
        tot_act = tot_orig * factor
        delta = tot_act - tot_orig

        total_orig += tot_orig
        total_act += tot_act

        clave_peso = f"{res['serie']['nivel']}:{res['serie']['codigo']}"
        pesos_grupos[clave_peso] = pesos_grupos.get(clave_peso, Decimal(0)) + tot_orig
        if res["serie"]["nivel"] == "grupo":
            n_por_grupo += 1
        elif res["serie"]["nivel"] == "division":
            n_por_division += 1
        else:
            n_por_general += 1

        cap = str(p.get("capitulo") or str(p["codigo"]).split(".")[0])
        c_obj = por_capitulo.setdefault(cap, {
            "codigo": cap,
            "descripcion": (capitulos_nombres or {}).get(cap, f"Capítulo {cap}"),
            "original": Decimal(0),
            "actualizado": Decimal(0),
            "n_partidas": 0,
        })
        c_obj["original"] += tot_orig
        c_obj["actualizado"] += tot_act
        c_obj["n_partidas"] += 1

        detalle.append({
            "codigo": p["codigo"],
            "capitulo": cap,
            "descripcion": p["descripcion"],
            "unidad": p.get("unidad"),
            "cantidad": str(cant),
            "precio_unitario_original_clp": _q_clp(pu),
            "precio_unitario_actualizado_clp": _q_clp(pu_act),
            "total_original_clp": _q_clp(tot_orig),
            "total_actualizado_clp": _q_clp(tot_act),
            "delta_clp": _q_clp(delta),
            "delta_pct": res["delta_pct"],
            "factor": res["factor"],
            "ipmic_aplicado": {
                "nivel": res["serie"]["nivel"],
                "codigo": res["serie"]["codigo"],
                "glosa": res["serie"]["glosa"],
                "palabra_clave": clasif.get("palabra_clave"),
                "indice_base": res["serie"]["indice_base"],
                "indice_destino": res["serie"]["indice_destino"],
            },
        })

    if total_orig <= 0:
        raise ValueError("El total del itemizado es cero; no hay montos positivos para actualizar.")
    factor_compuesto = total_act / total_orig
    delta_total = total_act - total_orig
    delta_pct_total = (factor_compuesto - Decimal(1)) * Decimal(100)

    capitulos_salida = []
    for cap in sorted(por_capitulo, key=lambda x: (int(x) if x.isdigit() else 9999, x)):
        c = por_capitulo[cap]
        f_cap = (c["actualizado"] / c["original"]) if c["original"] > 0 else Decimal(1)
        capitulos_salida.append({
            "codigo": c["codigo"],
            "descripcion": c["descripcion"],
            "n_partidas": c["n_partidas"],
            "original_clp": _q_clp(c["original"]),
            "actualizado_clp": _q_clp(c["actualizado"]),
            "delta_clp": _q_clp(c["actualizado"] - c["original"]),
            "delta_pct": _q_dec((f_cap - Decimal(1)) * Decimal(100), 2),
        })

    top_impulsores = sorted(detalle, key=lambda x: abs(x["delta_clp"]), reverse=True)[:5]
    pesos_norm = {
        k: _q_dec(v / total_orig, 4) for k, v in sorted(pesos_grupos.items())
    } if total_orig > 0 else {}

    ym_base_usado = obtener_valor_indice(ym_base, division=division, ipmic=datos)["anio_mes_usado"]
    ym_dest_usado = obtener_valor_indice(ym_dest, division=division, ipmic=datos)["anio_mes_usado"]

    return {
        "modo": "por_partida",
        "monto_original_clp": _q_clp(total_orig),
        "monto_actualizado_clp": _q_clp(total_act),
        "delta_clp": _q_clp(delta_total),
        "delta_pct": _q_dec(delta_pct_total, 2),
        "factor": _q_dec(factor_compuesto, 4),
        "fecha_base_solicitada": ym_base,
        "fecha_base_usada": ym_base_usado,
        "fecha_destino_solicitada": ym_dest,
        "fecha_destino_usada": ym_dest_usado,
        "meses_desfase": meses_entre(ym_base_usado, ym_dest_usado),
        "cobertura_clasificacion": {
            "n_partidas_totales": len(detalle),
            "n_por_grupo_material": n_por_grupo,
            "n_por_division": n_por_division,
            "n_por_general": n_por_general,
            "pesos_canasta": pesos_norm,
        },
        "por_capitulo": capitulos_salida,
        "top_impulsores_desfase": [
            {
                "codigo": x["codigo"],
                "descripcion": x["descripcion"],
                "grupo_ipmic": x["ipmic_aplicado"]["glosa"],
                "delta_clp": x["delta_clp"],
                "delta_pct": x["delta_pct"],
            }
            for x in top_impulsores
        ],
        "partidas": detalle,
        "avisos": list(dict.fromkeys(avisos)),
    }


def prueba_estres_costos(
    monto_actualizado_clp: int | float | Decimal,
    division: str = "42",
    pesos_canasta: dict[str, float] | None = None,
    plazo_meses: int = 12,
    cobertura_reajuste_polinomico: float = 0.80,
    peso_materiales_en_costo: float = 0.55,
    ipmic: dict | None = None,
) -> dict:
    datos = ipmic or cargar_ipmic()
    monto_d = _validar_numero_finito("monto_actualizado_clp", monto_actualizado_clp)
    if monto_d <= 0:
        raise ValueError("El monto actualizado debe ser mayor a cero.")
    plazo = max(1, int(_validar_numero_finito("plazo_meses", plazo_meses)))
    if pesos_canasta:
        # Pesos que no suman 1 (0,6 + 0,6) escalaban el shock: se normalizan.
        pesos = {k: float(_validar_numero_finito(f"peso {k}", v)) for k, v in pesos_canasta.items()}
        if any(v < 0 for v in pesos.values()):
            raise ValueError("Los pesos de la canasta no pueden ser negativos.")
        total = sum(pesos.values())
        if total <= 0:
            raise ValueError("La suma de los pesos de la canasta debe ser mayor a cero.")
        pesos_canasta = {k: v / total for k, v in pesos.items() if v > 0}

    if pesos_canasta:
        shock_12m_pct = Decimal(0)
        detalle_shock = []
        for clave, peso in pesos_canasta.items():
            nivel, cod = clave.split(":", 1)
            obj = datos["grupos"].get(cod) if nivel == "grupo" else datos["divisiones"].get(cod)
            obj = obj or datos["general"]
            peor = obj.get("peor_12m") or datos["general"]["peor_12m"]
            var = Decimal(str(peor["variacion_pct"]))
            shock_12m_pct += Decimal(str(peso)) * var
            detalle_shock.append({
                "serie": obj["glosa"],
                "peso": peso,
                "peor_12m_pct": peor["variacion_pct"],
                "ventana": f"{peor['desde']} a {peor['hasta']}",
            })
        origen_shock = "canasta_ponderada_itemizado"
        ventana_ref = "Peor ventana de 12 meses por cada grupo INE de la canasta"
    else:
        obj = datos["divisiones"].get(division) or datos["general"]
        peor = obj["peor_12m"]
        shock_12m_pct = Decimal(str(peor["variacion_pct"]))
        origen_shock = f"division:{division}"
        ventana_ref = f"{peor['desde']} a {peor['hasta']} ({obj['glosa']})"
        detalle_shock = [{
            "serie": obj["glosa"],
            "peso": 1.0,
            "peor_12m_pct": peor["variacion_pct"],
            "ventana": f"{peor['desde']} a {peor['hasta']}",
        }]

    plazo_efectivo = min(plazo, 24)
    factor_plazo = Decimal(plazo_efectivo) / Decimal(12)
    alza_materiales_plazo_pct = shock_12m_pct * factor_plazo

    exposicion_obra_pct = (
        alza_materiales_plazo_pct * Decimal("0.5") * Decimal(str(peso_materiales_en_costo))
    )
    impacto_sin_reajuste_clp = monto_d * (exposicion_obra_pct / Decimal(100))

    fraccion_no_cubierta = Decimal(1) - Decimal(str(cobertura_reajuste_polinomico))
    exposicion_con_reajuste_pct = exposicion_obra_pct * fraccion_no_cubierta
    impacto_con_reajuste_clp = monto_d * (exposicion_con_reajuste_pct / Decimal(100))

    return {
        "origen_shock": origen_shock,
        "ventana_referencia": ventana_ref,
        "plazo_meses": plazo,
        "peor_alza_12m_materiales_pct": _q_dec(shock_12m_pct, 2),
        "alza_materiales_en_plazo_pct": _q_dec(alza_materiales_plazo_pct, 2),
        "supuestos": {
            "peso_materiales_en_presupuesto": peso_materiales_en_costo,
            "factor_curva_ejecucion": 0.5,
            "cobertura_reajuste_polinomico": cobertura_reajuste_polinomico,
        },
        "suma_alzada_sin_reajuste": {
            "sobrecosto_esperado_clp": _q_clp(impacto_sin_reajuste_clp),
            "erosion_margen_pp": _q_dec(exposicion_obra_pct, 2),
        },
        "con_reajuste_polinomico": {
            "sobrecosto_esperado_clp": _q_clp(impacto_con_reajuste_clp),
            "erosion_margen_pp": _q_dec(exposicion_con_reajuste_pct, 2),
        },
        "detalle_series": detalle_shock,
    }


def tabla_sensibilidad_rezago(
    monto_clp: int | float | Decimal,
    fecha_destino: str | None = None,
    division: str = "42",
    rezagos_meses: tuple[int, ...] = (6, 12, 18, 24),
    partidas: list[dict] | None = None,
    capitulos_nombres: dict[str, str] | None = None,
    ipmic: dict | None = None,
    fecha_ancla_rezago: str | None = None,
) -> list[dict]:
    """Monto actualizado bajo distintos rezagos supuestos.

    Sin ancla, el rezago se cuenta hacia atrás desde el destino. Con fecha_ancla_rezago (la
    publicación, en un caso), se cuenta desde esa fecha y se actualiza hasta el destino: así la
    fila del rezago por defecto coincide con el caso base (A03-09)."""
    datos = ipmic or cargar_ipmic()
    ym_dest = normalizar_anio_mes(fecha_destino)[0] if fecha_destino else datos["metadata"]["ultimo_mes"]
    ultimo = datos["metadata"]["ultimo_mes"]
    ym_ancla = min(ym_dest, ultimo)
    desde = min(normalizar_anio_mes(fecha_ancla_rezago)[0], ultimo) if fecha_ancla_rezago else ym_ancla
    hasta = ym_dest if fecha_ancla_rezago else ym_ancla

    filas = []
    for r in rezagos_meses:
        ym_base = restar_meses(desde, r)
        if partidas:
            res = actualizar_itemizado(
                partidas, ym_base, hasta, division=division,
                capitulos_nombres=capitulos_nombres, ipmic=datos
            )
        else:
            res = actualizar_presupuesto_global(
                monto_clp, ym_base, hasta, division=division, ipmic=datos
            )
        filas.append({
            "rezago_meses": r,
            "fecha_base_supuesta": ym_base,
            "fecha_destino_usada": res["fecha_destino_usada"],
            "monto_actualizado_clp": res["monto_actualizado_clp"],
            "delta_clp": res["delta_clp"],
            "delta_pct": res["delta_pct"],
            "factor": res["factor"],
        })
    return filas


def actualizar_presupuesto_caso(
    indice,
    caso_id: str,
    fecha_base: str | None = None,
    fecha_destino: str | None = None,
    rezago_meses_defecto: int = 12,
    plazo_meses: int = 12,
    ipmic: dict | None = None,
    peso_materiales_en_costo: float = 0.55,
) -> dict:
    if rezago_meses_defecto < 0:
        raise ValueError("rezago_meses_defecto no puede ser negativo.")
    if plazo_meses < 1 or plazo_meses > 120:
        raise ValueError("plazo_meses debe estar entre 1 y 120 meses.")
    datos_ipmic = ipmic or cargar_ipmic()
    extraccion = extraer_datos_presupuesto(indice, caso_id)
    div_cod = extraccion["division_ipmic"]["codigo"]

    # Moneda: un presupuesto en UF/USD/UTM/EUR sin convertir no se trata como pesos (ni el de
    # la ficha ni la suma del itemizado, que vendría en la misma moneda).
    moneda_cod = (extraccion.get("moneda_codigo") or "CLP").upper()
    if moneda_cod != "CLP" and extraccion["monto_estimado_clp"] is None:
        original = extraccion.get("monto_estimado_original")
        raise ValueError(
            f"El presupuesto de {caso_id} está publicado en {moneda_cod}"
            + (f" ({original})" if original is not None else "")
            + " y no se pudo convertir a CLP; no se actualiza ni se suman las partidas del "
            "itemizado como si fueran pesos. Convierte el monto a CLP con el valor de la moneda "
            "a la fecha de publicación y llama a presupuesto_actualizar con monto_clp."
        )

    avisos: list[str] = []
    ym_dest = (
        normalizar_anio_mes(fecha_destino)[0]
        if fecha_destino
        else datos_ipmic["metadata"]["ultimo_mes"]
    )
    ym_ancla = min(ym_dest, datos_ipmic["metadata"]["ultimo_mes"])

    if fecha_base:
        ym_base, av = normalizar_anio_mes(fecha_base)
        avisos.extend(av)
        origen_fecha = {"tipo": "usuario", "detalle": f"Fecha base indicada explícitamente: {ym_base}."}
    elif extraccion["fechas_base_detectadas"]:
        top = extraccion["fechas_base_detectadas"][0]
        ym_base = top["anio_mes"]
        origen_fecha = {
            "tipo": "documento",
            "doc_id": top["doc_id"],
            "pagina": top["pagina"],
            "fragmento": top["fragmento"],
            "confianza": top["confianza"],
        }
    else:
        ancla_pub = ym_ancla
        if extraccion["fecha_publicacion"]:
            try:
                pub_ym, _ = normalizar_anio_mes(extraccion["fecha_publicacion"])
                ancla_pub = min(pub_ym, datos_ipmic["metadata"]["ultimo_mes"])
            except ValueError:
                pass
        ym_base = restar_meses(ancla_pub, rezago_meses_defecto)
        origen_fecha = {
            "tipo": "supuesto_rezago",
            "rezago_meses": rezago_meses_defecto,
            "detalle": (
                "ChileCompra no publica la fecha de cálculo del presupuesto y no se halló en los "
                f"documentos indexados; se aplicó un supuesto de rezago de {rezago_meses_defecto} meses "
                f"({ym_base}). Revisa la tabla de sensibilidad por rezago o indica fecha_base."
            ),
        }
        avisos.append(origen_fecha["detalle"])

    actualizacion_partidas = None
    actualizacion_global = None

    if extraccion.get("partidas_invalidas"):
        avisos.append(
            f"CALIDAD DE DATOS: {len(extraccion['partidas_invalidas'])} partida(s) del itemizado con "
            "cantidad o precio negativo o no numérico quedaron fuera de la suma: "
            + ", ".join(extraccion["partidas_invalidas"][:10]) + ".")
    if extraccion["partidas"] and not extraccion["tiene_itemizado_valorizado"]:
        avisos.append("CALIDAD DE DATOS: el itemizado suma $0; se actualiza con el monto de la ficha.")

    if extraccion["tiene_itemizado_valorizado"]:
        actualizacion_partidas = actualizar_itemizado(
            extraccion["partidas"],
            ym_base,
            ym_dest,
            division=div_cod,
            capitulos_nombres=extraccion["capitulos"],
            ipmic=datos_ipmic,
        )
        avisos.extend(actualizacion_partidas["avisos"])

    if extraccion["monto_estimado_clp"]:
        actualizacion_global = actualizar_presupuesto_global(
            extraccion["monto_estimado_clp"],
            ym_base,
            ym_dest,
            division=div_cod,
            ipmic=datos_ipmic,
        )
        avisos.extend(actualizacion_global["avisos"])

    # Freno de cuadratura (D9): si existe ficha e itemizado pero el itemizado no cuadra
    # con la ficha (fuera de [0,80, 1,22], es decir ni coincide ni es diferencia de IVA),
    # no simular sobre una fracción de la obra: usar el monto oficial de la ficha como base
    # principal conservando el desglose de partidas como referencia de canasta IPMIC.
    cuad = extraccion["cuadratura_ficha_itemizado"]
    freno_cuadratura = False
    if actualizacion_partidas and actualizacion_global and cuad is not None:
        razon_cuad = float(cuad.get("razon_itemizado_sobre_ficha") or 0.0)
        if razon_cuad < 0.80 or razon_cuad > 1.22:
            freno_cuadratura = True
            cuad["freno_aplicado"] = True
            cuad["motivo_freno"] = (
                f"El itemizado ({cuad['total_itemizado_clp']:,} CLP) equivale al "
                f"{round(razon_cuad * 100, 1)}% del monto publicado en la ficha "
                f"({cuad['monto_ficha_clp']:,} CLP). Se aplicó el freno de cuadratura usando "
                "el monto oficial de ficha como base para no simular sobre una fracción de la obra; "
                "consultar esta discrepancia en el foro de Mercado Público."
            )
            avisos.append(cuad["motivo_freno"])

    principal = actualizacion_global if freno_cuadratura else (actualizacion_partidas or actualizacion_global)
    if principal is None:
        raise ValueError(
            f"El caso {caso_id} no tiene monto_estimado_clp publicado ni itemizado valorizado; "
            "no se puede actualizar el presupuesto. Pasa en cerca de 2/3 de las LP y 1/3 de las "
            "O1 (el presupuesto se conoce en la apertura). Pide al usuario el presupuesto oficial "
            "si lo sabe y vuelve a llamar con monto_clp (y fecha_base si conoce el mes de los "
            "precios), o adjunta el itemizado valorizado. No lo estimes por tu cuenta."
        )

    metodo_principal = "global_freno_cuadratura" if freno_cuadratura else principal["modo"]

    # UF convertida a CLP con la UF de una fecha posterior a la base: el monto ya viene
    # reajustado por IPC hasta esa fecha y sumarle IPMIC desde la base reajusta dos veces.
    conv = extraccion.get("conversion_moneda") or {}
    fecha_uf = str(conv.get("fecha_uf") or "")[:7]
    doble_indexacion = bool(conv.get("moneda_origen") == "CLF" and fecha_uf and ym_base < fecha_uf)
    if doble_indexacion:
        avisos.insert(0,
            f"Posible doble indexación: el presupuesto está en UF y se convirtió a CLP con la UF de "
            f"{fecha_uf}, que ya reajusta por IPC desde {ym_base}; sumar IPMIC desde {ym_base} cuenta "
            f"dos veces la inflación. Usa fecha_base={fecha_uf} o lee el delta como cota superior.")

    pesos_canasta = (
        actualizacion_partidas["cobertura_clasificacion"]["pesos_canasta"]
        if actualizacion_partidas
        else None
    )
    estres = prueba_estres_costos(
        principal["monto_actualizado_clp"],
        division=div_cod,
        pesos_canasta=pesos_canasta,
        plazo_meses=plazo_meses,
        peso_materiales_en_costo=peso_materiales_en_costo,
        ipmic=datos_ipmic,
    )

    sensibilidad = tabla_sensibilidad_rezago(
        extraccion["monto_estimado_clp"] or principal["monto_original_clp"],
        fecha_destino=ym_dest,
        division=div_cod,
        partidas=(
            extraccion["partidas"]
            if (extraccion["tiene_itemizado_valorizado"] and not freno_cuadratura)
            else None
        ),
        capitulos_nombres=extraccion["capitulos"],
        ipmic=datos_ipmic,
        fecha_ancla_rezago=ancla_pub if origen_fecha["tipo"] == "supuesto_rezago" else None,
    )

    return {
        "codigo": extraccion["codigo"],
        "nombre": extraccion["nombre"],
        "mandante": extraccion["mandante"],
        "division_ipmic": extraccion["division_ipmic"],
        "fuente_indice": datos_ipmic["metadata"]["fuente"],
        "ultimo_mes_ine": datos_ipmic["metadata"]["ultimo_mes"],
        "origen_fecha_base": origen_fecha,
        "resumen": {
            "metodo_principal": metodo_principal,
            "freno_cuadratura_aplicado": freno_cuadratura,
            "monto_original_clp": principal["monto_original_clp"],
            "monto_actualizado_clp": principal["monto_actualizado_clp"],
            "delta_clp": principal["delta_clp"],
            "delta_pct": principal["delta_pct"],
            "factor": principal["factor"],
            "fecha_base_usada": principal["fecha_base_usada"],
            "fecha_destino_usada": principal["fecha_destino_usada"],
            "meses_desfase": principal["meses_desfase"],
            "doble_indexacion_posible": doble_indexacion,
        },
        "cuadratura_ficha_itemizado": extraccion["cuadratura_ficha_itemizado"],
        "actualizacion_por_partida": actualizacion_partidas,
        "actualizacion_global": actualizacion_global,
        "sensibilidad_rezago": sensibilidad,
        "prueba_estres": estres,
        "referencia_historica_mop": extraccion["referencia_historica_mop"],
        "banderas_calidad": extraccion["banderas_calidad"],
        "avisos": list(dict.fromkeys(avisos)),
    }


def _cli():
    import argparse
    from agente.ingesta.fotos import indice_de_caso

    p = argparse.ArgumentParser(
        description="Extrae y trae al presente el presupuesto de una licitación usando INE IPMIC."
    )
    p.add_argument("--caso", help="Código de licitación ya descargada (ej. C01, 6-36-LP26).")
    p.add_argument("--monto", type=float, help="Monto directo en CLP (si no se indica --caso).")
    p.add_argument("--fecha-base", help="Mes base del presupuesto (ej. 2024-03 o 'marzo 2024').")
    p.add_argument("--fecha-destino", help="Mes destino (por defecto último mes INE publicado).")
    p.add_argument("--rezago", type=int, default=12, help="Rezago supuesto en meses (default 12).")
    p.add_argument("--plazo", type=int, default=12, help="Plazo de obra en meses para estrés (default 12).")
    p.add_argument("--division", default="42", choices=["41", "42", "43"],
                   help="División IPMIC para monto directo (41 edificios, 42 obras civiles, 43 esp.).")
    args = p.parse_args()

    if args.caso:
        indice = indice_de_caso(args.caso)
        res = res = actualizar_presupuesto_caso(
            indice,
            args.caso,
            fecha_base=args.fecha_base,
            fecha_destino=args.fecha_destino,
            rezago_meses_defecto=args.rezago,
            plazo_meses=args.plazo,
        )
    elif args.monto:
        if not args.fecha_base:
            raise SystemExit("Con --monto debes indicar --fecha-base (ej. 2023-06).")
        act = actualizar_presupuesto_global(
            args.monto, args.fecha_base, fecha_destino=args.fecha_destino, division=args.division
        )
        res = {
            "resumen": act,
            "sensibilidad_rezago": tabla_sensibilidad_rezago(
                args.monto, fecha_destino=args.fecha_destino, division=args.division
            ),
            "prueba_estres": prueba_estres_costos(
                act["monto_actualizado_clp"], division=args.division, plazo_meses=args.plazo
            ),
        }
    else:
        raise SystemExit("Indica --caso <CODIGO> o --monto <CLP> --fecha-base <AAAA-MM>.")

    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
