"""Inteligencia competitiva sobre historial público de oferentes en obra pública.

Usa exclusivamente librería estándar de Python y la base local auditable
``agente/datos/competidores_mop.json`` (construida desde registros públicos de
Mercado Público, obras de todos los organismos desde 2019). Sin acceso a red.

Permite a una constructora:
1. Buscar el perfil histórico de precio de uno o más competidores (por RUT o nombre).
2. Extraer competidores mencionados en un Acta de Visita a Terreno (texto pegado o
   documentos indexados de un caso abierto).
3. Estimar el piso de precio esperado de esos rivales y la probabilidad analítica de
   quedar bajo la oferta mínima de esos competidores ``P(mi_oferta < min(rivales))``,
   integrando el choque común de obra mediante cuadratura normal determinista.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import unicodedata
from functools import lru_cache
from pathlib import Path

from agente.datos.construir_competidores import normalizar_rut

RUTA_BASE_COMPETIDORES = Path(__file__).resolve().parent.parent / "datos" / "competidores_mop.json"

_NORMAL = statistics.NormalDist()
_N_CUADRATURA = 15
_Z_CUADRATURA = tuple(
    _NORMAL.inv_cdf((i + 0.5) / _N_CUADRATURA) for i in range(_N_CUADRATURA)
)

_GRILLA_RAZONES = (0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15)

_STOPWORDS_EMPRESA = frozenset({
    "spa", "ltda", "limitada", "sa", "eirl", "cia", "compania", "sociedad",
    "empresa", "constructora", "construcciones", "construccion", "ingenieria",
    "servicios", "comercial", "inversiones", "inmobiliaria", "obras", "civiles",
    "viales", "montajes", "proyectos", "consultora", "consultores", "industrial",
    "arquitectura", "tecnologia", "gestion", "integral", "hermanos", "asociados",
    "y", "e", "de", "del", "la", "el", "los", "las", "en", "para", "por", "s", "a",
})

# RUT chileno con guión (7-8 dígitos + DV)
_RE_RUT = re.compile(r"(?<![0-9A-Za-z-])(\d{1,2}\.?\d{3}\.?\d{3}-[\dkK])(?![0-9A-Za-z-])")
# Contexto que indica que un número con guión NO es un RUT (código BIP o código MP)
_RE_PREFIJO_NO_RUT = re.compile(r"(?:bip|c[oó]digo\s+bip|id|licitaci[oó]n)\s*[:#n°º.-]*\s*$", re.IGNORECASE)

AVISO_LIBRE_COMPETENCIA = (
    "Análisis elaborado exclusivamente con registros históricos públicos de Mercado Público "
    "y actas públicas de visita a terreno. Cada empresa define su precio de forma independiente "
    "según su propia estructura de costos."
)


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z0-9\s]", " ", s).lower()
    return re.sub(r"\s+", " ", s).strip()


def _tokens_nucleo(texto: str) -> list[str]:
    toks = _norm(texto).split()
    filtrados = [t for t in toks if t not in _STOPWORDS_EMPRESA and len(t) >= 2]
    return filtrados or [t for t in toks if len(t) >= 2]


@lru_cache(maxsize=2)
def cargar_base_competidores(ruta: str | None = None) -> dict:
    p = Path(ruta) if ruta else RUTA_BASE_COMPETIDORES
    if not p.exists():
        raise FileNotFoundError(
            f"No existe la base de competidores en {p}. "
            "Ejecuta: .venv/bin/python -m extractor.ofertas"
        )
    return json.loads(p.read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def _indice_busqueda(ruta: str | None = None) -> tuple[dict[str, dict], list[dict]]:
    base = cargar_base_competidores(ruta)
    empresas = base.get("empresas") or {}
    entradas = []
    for rut, ficha in empresas.items():
        nombre = ficha.get("nombre") or rut
        norm_full = _norm(nombre)
        toks = _tokens_nucleo(nombre)
        entradas.append({
            "rut": rut,
            "nombre": nombre,
            "norm_full": norm_full,
            "norm_nucleo": " ".join(toks),
            "tokens": frozenset(toks),
            "ficha": ficha,
        })
    return empresas, entradas


def buscar_competidor(
    consulta: str,
    limite: int = 5,
    region: str | None = None,
    ruta_base: str | None = None,
) -> list[dict]:
    """Busca empresas en la base histórica por RUT o nombre aproximado.

    Devuelve coincidencias ordenadas por confianza descendente con ``match_tipo``,
    ``match_confianza`` y la ``ficha`` completa.
    """
    if not consulta or not str(consulta).strip():
        return []
    empresas, entradas = _indice_busqueda(ruta_base)
    texto = str(consulta).strip()

    # 1) Intento directo por RUT
    rut_norm = normalizar_rut(texto)
    if rut_norm and rut_norm in empresas:
        return [{
            "rut": rut_norm,
            "nombre": empresas[rut_norm]["nombre"],
            "match_tipo": "rut_exacto",
            "match_confianza": 1.0,
            "ficha": empresas[rut_norm],
        }]

    # Si la consulta trae un RUT incrustado junto al nombre ("Constructora X 76.509.732-0")
    m_rut = _RE_RUT.search(texto)
    if m_rut:
        rut_emb = normalizar_rut(m_rut.group(1))
        if rut_emb and rut_emb in empresas:
            return [{
                "rut": rut_emb,
                "nombre": empresas[rut_emb]["nombre"],
                "match_tipo": "rut_en_texto",
                "match_confianza": 1.0,
                "ficha": empresas[rut_emb],
            }]

    q_full = _norm(texto)
    q_toks = _tokens_nucleo(texto)
    q_set = frozenset(q_toks)
    q_nucleo = " ".join(q_toks)
    reg_norm = _norm(region) if region else ""

    if not q_full or (len(q_full) < 3 and not q_set):
        return []

    candidatos: list[tuple[float, int, str, dict]] = []
    for e in entradas:
        ficha = e["ficha"]
        n_full = e["norm_full"]
        n_nuc = e["norm_nucleo"]
        e_set = e["tokens"]
        if not n_full or n_full == _norm(e["rut"]):
            continue

        score = 0.0
        tipo = ""
        if q_full == n_full:
            score = 1.0
            tipo = "nombre_exacto"
        elif q_nucleo and q_nucleo == n_nuc:
            score = 0.96
            tipo = "nucleo_exacto"
        elif q_nucleo and len(q_nucleo) >= 4 and (
            f" {q_nucleo} " in f" {n_full} " or f" {q_nucleo} " in f" {n_nuc} "
        ):
            # Coincidencia de frase completa como palabra(s) enteras
            cobertura = len(q_set & e_set) / max(1, len(e_set))
            score = 0.80 + 0.14 * cobertura
            tipo = "frase_exacta"
        elif q_set and e_set:
            inter = q_set & e_set
            if inter:
                rec_q = len(inter) / len(q_set)
                rec_e = len(inter) / len(e_set)
                # Exigir alta cobertura de los tokens buscados para evitar falsos positivos
                if rec_q >= 0.75 or (len(inter) >= 2 and rec_q >= 0.60):
                    score = 0.55 * rec_q + 0.30 * rec_e
                    tipo = "tokens"
            else:
                # Prefijo de palabra única larga (ej. "hydroproj" -> "hydroproject")
                if len(q_toks) == 1 and len(q_toks[0]) >= 5:
                    if any(t.startswith(q_toks[0]) for t in e_set):
                        score = 0.72
                        tipo = "prefijo"

        if score < 0.62:
            continue

        # Desempate suave por región coincidente y trayectoria
        bonus_reg = 0.03 if (reg_norm and any(reg_norm in _norm(r) for r in ficha.get("regiones_top", []))) else 0.0
        n_of = int(ficha.get("n_ofertas") or 0)
        bonus_n = min(0.02, 0.005 * math.log1p(n_of))
        score_final = min(0.99 if score < 1.0 else 1.0, score + bonus_reg + bonus_n)
        candidatos.append((score_final, n_of, tipo, e))

    candidatos.sort(key=lambda x: (-x[0], -x[1], x[3]["rut"]))
    salida = []
    for sc, _, tipo, e in candidatos[: max(1, limite)]:
        salida.append({
            "rut": e["rut"],
            "nombre": e["nombre"],
            "match_tipo": tipo,
            "match_confianza": round(sc, 3),
            "ficha": e["ficha"],
        })
    return salida


def _parece_rut_empresa(rut_norm: str) -> bool:
    """Valida dígito verificador módulo 11 de RUT chileno."""
    limpio = re.sub(r"[^0-9K]", "", rut_norm.upper())
    if len(limpio) < 7:
        return False
    cuerpo, dv = limpio[:-1], limpio[-1]
    suma = 0
    mult = 2
    for ch in reversed(cuerpo):
        suma += int(ch) * mult
        mult = 2 if mult == 7 else mult + 1
    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    return dv == esperado


def extraer_competidores_de_texto(
    texto: str,
    ruta_base: str | None = None,
    max_empresas: int = 25,
) -> list[dict]:
    """Extrae posibles empresas competidoras desde un Acta de Visita a Terreno o lista pegada.

    1) Detecta RUTs chilenos válidos (módulo 11, descartando códigos BIP) y los cruza contra la base.
    2) Busca también razones sociales conocidas en el texto (clave cuando el acta omite RUTs o
       cuando el índice local anonimizó los RUTs como ``[rut]``).
    """
    if not texto or not str(texto).strip():
        return []

    empresas, entradas = _indice_busqueda(ruta_base)
    vistos_rut: set[str] = set()
    encontrados: list[dict] = []

    # 1) RUTs presentes en el texto
    for m in _RE_RUT.finditer(texto):
        prefijo = texto[max(0, m.start() - 25): m.start()]
        if _RE_PREFIJO_NO_RUT.search(prefijo):
            continue
        rut = normalizar_rut(m.group(1))
        if not rut or rut in vistos_rut or not _parece_rut_empresa(rut):
            continue
        vistos_rut.add(rut)
        if rut in empresas:
            encontrados.append({
                "consulta_origen": rut,
                "rut": rut,
                "nombre": empresas[rut]["nombre"],
                "match_tipo": "rut_en_acta",
                "match_confianza": 1.0,
                "ficha": empresas[rut],
            })
        else:
            # Captura contexto de la línea para reportarlo como no encontrado en historial
            ini_l = texto.rfind("\n", 0, m.start()) + 1
            fin_l = texto.find("\n", m.end())
            linea = texto[ini_l: fin_l if fin_l != -1 else len(texto)].strip()
            encontrados.append({
                "consulta_origen": linea[:120] or rut,
                "rut": rut,
                "nombre": None,
                "match_tipo": "rut_sin_historial",
                "match_confianza": 0.0,
                "ficha": None,
            })
        if len(encontrados) >= max_empresas:
            return encontrados

    # 2) Nombres de empresas conocidas presentes en el texto (resiste [rut] redactado)
    texto_norm = f" {_norm(texto)} "
    if len(texto_norm) > 5:
        coincidencias_nom: list[tuple[int, int, dict]] = []
        for e in entradas:
            if e["rut"] in vistos_rut:
                continue
            nuc = e["norm_nucleo"]
            full = e["norm_full"]
            if not nuc or full == _norm(e["rut"]):
                continue
            # Evitar falsos positivos con palabras sueltas cortas/genéricas
            toks = nuc.split()
            es_distintivo = (len(toks) >= 2 and len(nuc) >= 8) or (len(toks) == 1 and len(nuc) >= 8)
            if not es_distintivo:
                continue
            if f" {full} " in texto_norm:
                coincidencias_nom.append((len(full) + 10, int(e["ficha"].get("n_ofertas") or 0), e))
            elif f" {nuc} " in texto_norm:
                coincidencias_nom.append((len(nuc), int(e["ficha"].get("n_ofertas") or 0), e))

        # Priorizar coincidencias más largas/específicas y con mayor historial
        coincidencias_nom.sort(key=lambda x: (-x[0], -x[1], x[2]["rut"]))
        for _, _, e in coincidencias_nom:
            if e["rut"] in vistos_rut:
                continue
            vistos_rut.add(e["rut"])
            encontrados.append({
                "consulta_origen": e["nombre"],
                "rut": e["rut"],
                "nombre": e["nombre"],
                "match_tipo": "nombre_en_acta",
                "match_confianza": 0.9,
                "ficha": e["ficha"],
            })
            if len(encontrados) >= max_empresas:
                break

    return encontrados


def _prob_ser_menor_que_rivales(
    ratio_propia: float,
    rivales: list[dict],
    sigma_obra: float,
    prob_oferte: float,
) -> float:
    """Calcula P(mi_oferta < min(rivales)) vía cuadratura normal de 15 puntos.

    Modela ``ln(R_i) = mu_i + U + e_i``, donde ``U ~ N(0, sigma_obra^2)`` es el choque
    común del presupuesto oficial de la obra y ``e_i ~ N(0, sigma_ind_i^2)`` es la
    dispersión idiosincrática de cada rival alrededor de su tendencia histórica.
    """
    if not rivales or ratio_propia <= 0:
        return 1.0
    x = math.log(ratio_propia)
    q = max(0.05, min(1.0, float(prob_oferte)))

    params = []
    for r in rivales:
        eb_ratio = float(r.get("eb_ratio_oficial") or 1.10)
        mu_i = math.log(max(0.3, eb_ratio))
        sig_i = float(r.get("sigma_log_rel") or 0.15)
        sig_i = max(0.06, min(0.30, sig_i))
        params.append((mu_i, sig_i))

    total = 0.0
    for z in _Z_CUADRATURA:
        choque = sigma_obra * z
        prod_gana = 1.0
        for mu_i, sig_i in params:
            # P(rival_i oferta < mi_oferta | choque)
            p_rival_menor = _NORMAL.cdf((x - (mu_i + choque)) / sig_i)
            # Rival no me gana si no postula (1 - q) o si oferta >= mi_oferta
            prod_gana *= (1.0 - q) + q * (1.0 - p_rival_menor)
        total += prod_gana
    return max(0.0, min(1.0, total / len(_Z_CUADRATURA)))


def _cuantil_minimo_rivales(
    cuantil_p: float,
    rivales: list[dict],
    sigma_obra: float,
    prob_oferte: float,
) -> float:
    """Invierte la función de supervivencia condicional S(r | >=1 rival) = 1 - cuantil_p.

    Devuelve el ratio ``oferta / presupuesto_oficial`` tal que con probabilidad ``cuantil_p``
    el rival más barato oferta por debajo de ese nivel.
    """
    q = max(0.05, min(1.0, float(prob_oferte)))
    p_ninguno = (1.0 - q) ** len(rivales)
    denom = max(1e-9, 1.0 - p_ninguno)
    objetivo_s = 1.0 - cuantil_p

    lo, hi = 0.35, 2.50
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        s_total = _prob_ser_menor_que_rivales(mid, rivales, sigma_obra, q)
        s_cond = max(0.0, min(1.0, (s_total - p_ninguno) / denom))
        # s_cond es estrictamente decreciente en mid
        if s_cond > objetivo_s:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _resumir_ficha_rival(
    item: dict,
    presupuesto_oficial_clp: float | None,
) -> dict:
    ficha = item["ficha"]
    eb_ratio = float(ficha["eb_ratio_oficial"])
    p25_r = ficha.get("p25_ratio_oficial")
    p75_r = ficha.get("p75_ratio_oficial")

    rango_clp = None
    if presupuesto_oficial_clp and presupuesto_oficial_clp > 0:
        rango_clp = {
            "esperado_clp": round(presupuesto_oficial_clp * eb_ratio),
            "p25_clp": round(presupuesto_oficial_clp * p25_r) if p25_r else None,
            "p75_clp": round(presupuesto_oficial_clp * p75_r) if p75_r else None,
        }

    advs = []
    if (ficha.get("n_con_rivales") or 0) < 5:
        advs.append(f"Historial acotado ({ficha.get('n_ofertas', 0)} ofertas): estimación suavizada hacia el promedio de mercado.")
    if ficha.get("fuente_oficial") and ficha["fuente_oficial"] != "mop_o1":
        advs.append("Razón contra presupuesto oficial proviene de obras fuera de MOP O1; usar el sesgo contra rivales como referencia principal.")

    return {
        "consulta": item.get("consulta_origen"),
        "rut": ficha["rut"],
        "nombre": ficha["nombre"],
        "match_tipo": item["match_tipo"],
        "match_confianza": item["match_confianza"],
        "fuente": ficha["fuente"],
        "fuente_oficial": ficha.get("fuente_oficial"),
        "perfil": ficha["perfil"],
        "n_ofertas": ficha["n_ofertas"],
        "n_con_rivales": ficha["n_con_rivales"],
        "anios": ficha.get("anios", []),
        "eb_sesgo_vs_rivales_pct": ficha.get("eb_sesgo_vs_rivales_pct"),
        "med_vs_rivales_pct": ficha.get("med_vs_rivales_pct"),
        "rango_vs_rivales_pct": (
            [ficha["p25_vs_rivales_pct"], ficha["p75_vs_rivales_pct"]]
            if ficha.get("p25_vs_rivales_pct") is not None else None
        ),
        "eb_ratio_oficial": ficha["eb_ratio_oficial"],
        "med_ratio_oficial": ficha.get("med_ratio_oficial"),
        "rango_ratio_oficial": ([p25_r, p75_r] if p25_r is not None and p75_r is not None else None),
        "rango_esperado_clp": rango_clp,
        "tasa_mas_barato_pct": round(ficha["tasa_mas_barato"] * 100, 1) if ficha.get("tasa_mas_barato") is not None else None,
        "tasa_admisible_pct": round(ficha["tasa_admisible"] * 100, 1) if ficha.get("tasa_admisible") is not None else None,
        "tasa_gana_adjudicadas_pct": (
            round(ficha["tasa_gana_adjudicadas"] * 100, 1)
            if ficha.get("tasa_gana_adjudicadas") is not None else None
        ),
        "regiones_top": ficha.get("regiones_top", []),
        "advertencias": advs,
    }


def analizar_competidores(
    competidores: list[str] | None = None,
    texto_acta: str | None = None,
    presupuesto_oficial_clp: float | None = None,
    oferta_propia_clp: float | None = None,
    costo_estimado_clp: float | None = None,
    region: str | None = None,
    prob_asistente_oferte: float | None = None,
    excluir_rut: str | None = None,
    ruta_base: str | None = None,
) -> dict:
    """Analiza una lista de competidores interesados y estima el piso de precio rival.

    Acepta nombres/RUTs explícitos (``competidores``) y/o texto de un Acta de Visita a
    Terreno (``texto_acta``). Devuelve el perfil histórico de cada rival, el piso esperado
    de la mínima oferta rival (en razón vs oficial y en CLP) y, si se entrega
    ``oferta_propia_clp``, la probabilidad de quedar bajo todos esos rivales.
    """
    base = cargar_base_competidores(ruta_base)
    meta = base.get("metadatos") or {}
    sigma_obra = float(meta.get("sigma_choque_obra") or 0.14)

    for nombre_p, val in (
        ("presupuesto_oficial_clp", presupuesto_oficial_clp),
        ("oferta_propia_clp", oferta_propia_clp),
        ("costo_estimado_clp", costo_estimado_clp),
    ):
        if val is not None:
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)) or float(val) <= 0:
                raise ValueError(f"{nombre_p} debe ser un número positivo.")

    if prob_asistente_oferte is None:
        # Si viene de acta de visita a terreno, no todos los asistentes ofertan (~75%)
        prob_oferte = 0.75 if (texto_acta and not competidores) else 1.0
    else:
        if isinstance(prob_asistente_oferte, bool) or not isinstance(prob_asistente_oferte, (int, float)):
            raise ValueError("prob_asistente_oferte debe ser numérico entre 0,05 y 1,0.")
        prob_oferte = float(prob_asistente_oferte)
        if not (0.05 <= prob_oferte <= 1.0):
            raise ValueError("prob_asistente_oferte debe estar entre 0,05 y 1,0.")

    rut_excluir = normalizar_rut(excluir_rut) if excluir_rut else None

    identificados: list[dict] = []
    no_encontrados: list[dict] = []
    vistos_rut: set[str] = set()

    # 1) Competidores explícitos
    for raw in competidores or []:
        q = str(raw).strip()
        if not q:
            continue
        rut_q = normalizar_rut(q)
        if rut_excluir and rut_q == rut_excluir:
            continue
        hits = buscar_competidor(q, limite=3, region=region, ruta_base=ruta_base)
        if not hits:
            no_encontrados.append({"consulta": q, "motivo": "sin_coincidencia_en_historial"})
            continue
        mejor = hits[0]
        if rut_excluir and mejor["rut"] == rut_excluir:
            continue
        if mejor["rut"] in vistos_rut:
            continue
        vistos_rut.add(mejor["rut"])
        identificados.append({
            "consulta_origen": q,
            "alternativas": [
                {"rut": h["rut"], "nombre": h["nombre"], "confianza": h["match_confianza"]}
                for h in hits[1:] if h["match_confianza"] >= 0.70
            ],
            **mejor,
        })

    # 2) Extracción desde texto de acta de visita a terreno
    if texto_acta and str(texto_acta).strip():
        extraidos = extraer_competidores_de_texto(texto_acta, ruta_base=ruta_base)
        for item in extraidos:
            if rut_excluir and item.get("rut") == rut_excluir:
                continue
            if item["ficha"] is None:
                no_encontrados.append({
                    "consulta": item["consulta_origen"],
                    "rut": item.get("rut"),
                    "motivo": "rut_detectado_en_acta_sin_historial_previo",
                })
                continue
            if item["rut"] in vistos_rut:
                continue
            vistos_rut.add(item["rut"])
            identificados.append({**item, "alternativas": []})

    fichas_raw = [x["ficha"] for x in identificados]
    tarjetas = [_resumir_ficha_rival(x, presupuesto_oficial_clp) for x in identificados]
    # Ordenar del más agresivo (menor eb_ratio_oficial) al más conservador
    tarjetas.sort(key=lambda t: (t["eb_ratio_oficial"], -(t["n_ofertas"] or 0)))

    alertas: list[str] = []
    if not identificados:
        return {
            "resumen": {
                "n_consultados": len(competidores or []),
                "n_identificados": 0,
                "n_no_encontrados": len(no_encontrados),
                "n_agresivos": 0,
                "rival_mas_agresivo": None,
                "prob_asistente_oferte": prob_oferte,
                "nivel_presion_competitiva": "sin_datos",
            },
            "competidores": [],
            "no_encontrados": no_encontrados,
            "piso_rivales": None,
            "evaluacion_oferta_propia": None,
            "curva_precio_vs_rivales": [],
            "alertas": [
                "No se encontraron empresas con historial en la base local para los nombres/RUTs indicados."
            ],
            "metodologia": meta.get("validacion_out_of_time_mop_o1"),
            "aviso_libre_competencia": AVISO_LIBRE_COMPETENCIA,
        }

    # Piso esperado de la mínima oferta entre estos rivales
    r_p25 = _cuantil_minimo_rivales(0.25, fichas_raw, sigma_obra, prob_oferte)
    r_med = _cuantil_minimo_rivales(0.50, fichas_raw, sigma_obra, prob_oferte)
    r_p75 = _cuantil_minimo_rivales(0.75, fichas_raw, sigma_obra, prob_oferte)
    prob_al_menos_uno = 1.0 - (1.0 - prob_oferte) ** len(fichas_raw)

    piso_rivales = {
        "ratio_p25": round(r_p25, 4),
        "ratio_mediana": round(r_med, 4),
        "ratio_p75": round(r_p75, 4),
        "delta_vs_oficial_p25_pct": round((r_p25 - 1.0) * 100, 1),
        "delta_vs_oficial_mediana_pct": round((r_med - 1.0) * 100, 1),
        "delta_vs_oficial_p75_pct": round((r_p75 - 1.0) * 100, 1),
        "prob_al_menos_un_rival_pct": round(prob_al_menos_uno * 100, 1),
    }
    if presupuesto_oficial_clp:
        piso_rivales["p25_clp"] = round(presupuesto_oficial_clp * r_p25)
        piso_rivales["mediana_clp"] = round(presupuesto_oficial_clp * r_med)
        piso_rivales["p75_clp"] = round(presupuesto_oficial_clp * r_p75)

    # Curva de precio vs probabilidad de ser menor que estos rivales
    curva = []
    for r in _GRILLA_RAZONES:
        p_menor = _prob_ser_menor_que_rivales(r, fichas_raw, sigma_obra, prob_oferte)
        punto = {
            "ratio_vs_oficial": r,
            "delta_vs_oficial_pct": round((r - 1.0) * 100, 1),
            "prob_menor_que_rivales_pct": round(p_menor * 100, 1),
        }
        if presupuesto_oficial_clp:
            monto = round(presupuesto_oficial_clp * r)
            punto["oferta_clp"] = monto
            if costo_estimado_clp:
                punto["margen_sobre_oferta_pct"] = round(((monto - costo_estimado_clp) / monto) * 100, 1)
        curva.append(punto)

    # Evaluación de la oferta propia (si la dieron junto al presupuesto oficial)
    eval_propia = None
    if oferta_propia_clp and presupuesto_oficial_clp:
        ratio_propia = oferta_propia_clp / presupuesto_oficial_clp
        p_gana_precio = _prob_ser_menor_que_rivales(ratio_propia, fichas_raw, sigma_obra, prob_oferte)
        brecha_piso = (ratio_propia / r_med - 1.0) * 100.0
        eval_propia = {
            "oferta_propia_clp": round(oferta_propia_clp),
            "ratio_vs_oficial": round(ratio_propia, 4),
            "delta_vs_oficial_pct": round((ratio_propia - 1.0) * 100, 1),
            "prob_menor_que_rivales_pct": round(p_gana_precio * 100, 1),
            "brecha_vs_piso_mediana_pct": round(brecha_piso, 1),
        }
        if costo_estimado_clp:
            margen_propio = ((oferta_propia_clp - costo_estimado_clp) / oferta_propia_clp) * 100.0
            piso_med_clp = presupuesto_oficial_clp * r_med
            margen_en_piso = ((piso_med_clp - costo_estimado_clp) / piso_med_clp) * 100.0
            eval_propia["margen_propio_pct"] = round(margen_propio, 1)
            eval_propia["margen_si_igualas_piso_rival_pct"] = round(margen_en_piso, 1)
            if margen_en_piso < 0:
                alertas.append(
                    f"Alerta de margen: igualar el piso esperado de estos rivales ({round(piso_med_clp):,} CLP) "
                    f"deja margen negativo ({margen_en_piso:.1f}%) frente a tu costo estimado. "
                    "Evalúa no postular para ahorrar el costo de estudio."
                )
            elif margen_en_piso < 5.0:
                alertas.append(
                    f"Margen estrecho ({margen_en_piso:.1f}%) si igualas el piso esperado de estos rivales."
                )
    elif oferta_propia_clp and not presupuesto_oficial_clp:
        alertas.append("Falta presupuesto_oficial_clp para evaluar oferta_propia_clp contra el piso de los rivales.")

    agresivos = [t for t in tarjetas if t["perfil"] == "agresivo"]
    mas_agresivo = tarjetas[0]
    if agresivos:
        nombres_agr = ", ".join(f"{t['nombre']} ({t['eb_sesgo_vs_rivales_pct']:+.1f}% vs rivales)" for t in agresivos[:3])
        alertas.append(f"Rival(es) históricamente agresivo(s) detectado(s): {nombres_agr}.")
    if prob_oferte < 1.0:
        alertas.append(
            f"Lista ponderada con prob_asistente_oferte={prob_oferte:.0%} (en visitas a terreno no todos los asistentes ofertan)."
        )
    if no_encontrados:
        alertas.append(
            f"{len(no_encontrados)} competidor(es) no tienen historial en la base local y no entran en el cálculo del piso."
        )

    if len(agresivos) >= 2 or r_med <= 0.92:
        presion = "alta"
    elif len(agresivos) == 1 or r_med <= 1.00 or len(tarjetas) >= 5:
        presion = "media"
    else:
        presion = "baja"

    return {
        "resumen": {
            "n_consultados": len(competidores or []),
            "n_identificados": len(tarjetas),
            "n_no_encontrados": len(no_encontrados),
            "n_agresivos": len(agresivos),
            "rival_mas_agresivo": {
                "rut": mas_agresivo["rut"],
                "nombre": mas_agresivo["nombre"],
                "perfil": mas_agresivo["perfil"],
                "eb_sesgo_vs_rivales_pct": mas_agresivo["eb_sesgo_vs_rivales_pct"],
                "eb_ratio_oficial": mas_agresivo["eb_ratio_oficial"],
            },
            "prob_asistente_oferte": prob_oferte,
            "nivel_presion_competitiva": presion,
        },
        "competidores": tarjetas,
        "no_encontrados": no_encontrados,
        "piso_rivales": piso_rivales,
        "evaluacion_oferta_propia": eval_propia,
        "curva_precio_vs_rivales": curva,
        "alertas": alertas,
        "metodologia": meta.get("validacion_out_of_time_mop_o1"),
        "aviso_libre_competencia": AVISO_LIBRE_COMPETENCIA,
    }


def analizar_competidores_caso(
    indice,
    caso_id: str,
    competidores: list[str] | None = None,
    texto_acta: str | None = None,
    presupuesto_oficial_clp: float | None = None,
    oferta_propia_clp: float | None = None,
    costo_estimado_clp: float | None = None,
    prob_asistente_oferte: float | None = None,
    excluir_rut: str | None = None,
    buscar_acta_en_caso: bool = True,
    ruta_base: str | None = None,
) -> dict:
    """Ejecuta ``analizar_competidores`` enriquecido con el caso abierto (presupuesto, región y acta)."""
    lic = indice.licitacion(caso_id) or {}
    pres = presupuesto_oficial_clp
    if pres is None:
        m = lic.get("monto_estimado_clp")
        if isinstance(m, (int, float)) and not isinstance(m, bool) and m > 0:
            pres = float(m)
    region = lic.get("region")

    fuentes_acta: list[dict] = []
    texto_combinado = texto_acta or ""
    if buscar_acta_en_caso and not texto_acta and not competidores:
        # Busca automáticamente menciones a visita a terreno / asistencia en documentos del caso
        paginas_vistas: set[tuple[str, int]] = set()
        fragmentos: list[str] = []
        for consulta in ("visita a terreno", "acta asistencia", "asistentes"):
            hits = indice.buscar(caso_id, consulta, None, 5)
            for h in hits:
                clave = (h["doc_id"], int(h["pagina"]))
                if clave in paginas_vistas:
                    continue
                paginas_vistas.add(clave)
                lote = indice.paginas_lote(caso_id, h["doc_id"], [int(h["pagina"])])
                txt_pag, _ = lote.get(int(h["pagina"]), (None, None))
                if txt_pag:
                    fragmentos.append(txt_pag)
                    fuentes_acta.append({"doc_id": h["doc_id"], "pagina": int(h["pagina"])})
        texto_combinado = "\n".join(fragmentos)

    res = analizar_competidores(
        competidores=competidores,
        texto_acta=texto_combinado or None,
        presupuesto_oficial_clp=pres,
        oferta_propia_clp=oferta_propia_clp,
        costo_estimado_clp=costo_estimado_clp,
        region=region,
        prob_asistente_oferte=prob_asistente_oferte,
        excluir_rut=excluir_rut,
        ruta_base=ruta_base,
    )
    res["caso"] = caso_id
    if fuentes_acta:
        res["paginas_acta_revisadas"] = fuentes_acta
    return res
