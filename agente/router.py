"""Router único de intención (Condición 1 vs Condición 2) y plan de herramientas.

Enfocado 100% en la constructora privada (ofertante) que evalúa y prepara ofertas a
obras públicas:
- Condición 1 (`condicion_1_vida_proyecto`): toda la vida del proyecto o la decisión de
  ofertar (MP + BIP + SEIA + revisión documental F0/F2/F3/F4 + presupuesto al presente +
  riesgo híbrido + admisibilidad + diagnóstico consolidado Output 1). Si la constructora
  pide simular con un monto directo sin código MP, va por `output_1_simulacion_ofertante`.
- Condición 2 (`condicion_2_dato_especifico`): fast-path para un dato puntual
  (licitación, fechas, monto, estado, garantías, admisibilidad o bases) sin correr el
  pipeline completo.

Sin red y sin importar `anthropic` (compatible con `ClienteFalso`, `grabar`, `repetir`
y `vivo`, y con modo determinista `cliente=None` para el conector MCP).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable

from pydantic import ValidationError

from agente import config
from agente.ingesta.pii import ErrorPII, encontrar_pii_en, tapar_contactos
from agente.tipos import (
    DecisionRuta,
    EstadoRevision,
    FuenteSugerida,
    Modo,
    ModuloDesconectado,
    SalidaCondicion1,
    SalidaCondicion2,
)

MAX_ACLARACIONES = 2

_RE_CODIGO_MP = re.compile(r"\b(\d{1,7}-\d{1,5}-[A-Z][A-Z0-9]\d{2})\b", re.IGNORECASE)
_RE_CODIGO_BIP_EXPLICITO = re.compile(r"\bbip\s*(?:n[°ºo.]?\s*)?(\d{6,8}(?:-[0-9kK])?)\b", re.IGNORECASE)
# BIP sin prefijo: 8 dígitos (con DV opcional) que no sean un monto ("35000000 pesos") ni una
# fecha AAAAMMDD. Los RUT se tapan antes (tapar_contactos) y no llegan aquí (A02-03).
_RE_CODIGO_BIP_SUELTO = re.compile(
    r"(?<![$\d.])\b(?!20[0-3]\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\b(?!-))"
    r"([1-5]\d{7}(?:-[0-9kK])?)\b(?!\s*(?:pesos|clp|\$|millones|uf\b))", re.IGNORECASE)

_SEÑALES_VIDA_PROYECTO = (
    "toda la vida", "vida del proyecto", "ciclo de vida", "historia", "historial",
    "que paso con", "cuantas veces se licito", "relicitacion", "relicitaciones",
    "desierta", "desiertas", "abandono", "paralizada", "paralizadas",
    "riesgo completo", "diagnostico completo", "diagnostico integral",
    "evaluacion completa", "analisis integral", "analisis completo",
    "desde el bip", "evaluar proyecto", "trazabilidad", "seia", "rca",
)

_SEÑALES_DATO_ESPECIFICO: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("admisibilidad", ("admisibilidad", "admisible", "inadmisible", "anexos obligatorios", "antes de enviar", "revisa mi oferta",
                       "revisar mi oferta", "mi oferta queda", "queda fuera de bases", "fuera de bases")),
    ("fechas", ("cuando cierra", "fecha de cierre", "fechas", "cronograma", "plazo de cierre", "foro")),
    ("monto", ("cual es el monto", "cuanto es el monto", "presupuesto oficial", "solo el presupuesto", "monto estimado")),
    ("estado", ("estado de la", "esta abierta", "fue adjudicada", "quien gano", "adjudicacion")),
    ("garantias", ("garantia", "garantias", "boleta de garantia", "boleta de seriedad",
                   "seriedad de la oferta", "fiel cumplimiento", "vale vista", "poliza de garantia")),
    ("evaluacion", ("criterios de evaluacion", "ponderacion", "puntaje")),
    ("documentos", ("adjuntos", "bases tecnicas", "bases administrativas", "eett", "itemizado", "laminas")),
    ("licitacion", ("solo la licitacion", "ficha de la licitacion", "resumen de la licitacion", "dato especifico")),
)

# Sección de licitacion_ver que responde cada dato puntual.
_SECCION_POR_DATO = {"fechas": "fechas", "monto": "montos", "estado": "resumen",
                     "garantias": "condiciones", "evaluacion": "evaluacion",
                     "documentos": "documentos", "licitacion": "todo", "admisibilidad": "condiciones"}

# Pedido de búsqueda (sin código ni BIP): primero hay que encontrar la licitación.
_SEÑALES_BUSQUEDA = ("busca", "buscar", "encuentra", "encontrar", "hay licitaciones",
                     "alguna licitacion", "alguna obra", "publicada", "publicadas", "abierta",
                     "abiertas", "vigente", "vigentes", "en cualquier region")
_REGIONES = ("arica y parinacota", "tarapaca", "antofagasta", "atacama", "coquimbo", "valparaiso",
             "metropolitana", "o'higgins", "ohiggins", "maule", "nuble", "biobio", "araucania",
             "los rios", "los lagos", "aysen", "magallanes")
_COMPRADORES = ("junji", "vialidad", "serviu", "arquitectura", "obras hidraulicas",
                "obras portuarias", "municipalidad", "gobierno regional", "minvu", "mop")
_NO_TERMINO = {"busca", "buscar", "encuentra", "obras", "obra", "licitaciones", "licitacion",
               "publicada", "publicadas", "abierta", "abiertas", "vigente", "vigentes", "dime", "conviene",
               "ofertar", "postular", "quiero", "alguna", "alguno", "riesgo", "tiene", "que", "cualquier",
               "region", "dame", "matriz", "monte", "carlo", "constructora", "soy", "como", "vale",
               "pena", "una", "uno", "mas", "y", "si", "hay", "cual", "cuales", "constructoras",
               "empresa", "empresas", "chiloe"}

# Riesgo, presupuesto y decisión de ofertar: lo que responde el motor híbrido (Condición 1).
_SEÑALES_RIESGO = (
    "riesgo", "riesgos", "matriz", "monte carlo", "simulacion", "margen", "rentab",
    "vale la pena", "conviene", "cuanto ofertar", "cuanto deberia ofertar", "precio de oferta",
    "precio optimo", "valor esperado", "probabilidad de ganar", "perdida", "incertidumbre",
    "presupuesto actualizado", "actualizar el presupuesto", "actualiza el presupuesto",
    "traer al presente", "desfase", "desfasado", "ipmic", "alza de materiales", "sobrecosto",
    "a que precio", "que precio", "bases y precio", "decidir si ofert", "evaluar si ofert",
    "si ofertamos", "costo propio", "estudiar oferta", "estudiar la licitacion",
)
# El producto atiende exclusivamente al sector privado (constructora ofertante).
MODO_DEFECTO: Modo = "ofertante"
MOTIVO_SIMULACION_DIRECTA = "Simulación directa para constructora"

_RE_MONTO_MILLONES = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(mil\s+millones|millones|millon|mm\$?|mmclp)(?![\w$])")
_RE_MONTO_MM_PREFIJO = re.compile(r"\bmm\$\s*(\d+(?:[.,]\d+)?)")
_RE_MONTO_PESOS = re.compile(r"\$\s*(\d{1,3}(?:\.\d{3}){2,}|\d{7,})(?![\d.])")
_RE_MONTO_PESOS_SUFIJO = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{3}){2,}|\d{7,})\s*(?:pesos|clp)\b")
_RE_MONTO_UF = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(?:uf|unidades de fomento)\b")

_PALABRAS_VACIAS_CONSULTA = {
    "hola", "ayuda", "ayudame", "revisa", "revisar", "revisame", "analiza", "analizar",
    "ver", "dime", "quiero", "saber", "sobre", "una", "un", "el", "la", "los", "las",
    "de", "del", "en", "con", "por", "para", "esto", "eso", "proyecto", "obra", "licitacion",
    "ofertar", "postular", "participar", "estudiar", "cotizar", "conviene", "puedo", "podemos",
}
# Solo nombrar al mandante («una obra del MOP») no identifica una obra: se pide aclaración.
_SOLO_ORGANISMO = {"mop", "serviu", "minvu", "junji", "gore", "municipalidad", "municipio",
                   "municipal", "vialidad", "dop", "doh", "dap", "secplan", "gobierno", "regional"}

_SYSTEM_ROUTER = """Eres el enrutador de entrada de ccpgpt, copiloto para constructoras privadas
que evalúan y preparan ofertas a licitaciones de obras públicas en Chile.
Tu única tarea es clasificar el pedido del usuario en UNA de dos condiciones y devolver
EXCLUSIVAMENTE un objeto JSON válido (sin markdown ni texto extra) que cumpla el esquema:

- "condicion_1_vida_proyecto": el usuario pide entender toda la vida del proyecto,
  su historia en BIP/Mercado Público/SEIA, relicitaciones, desiertas o un diagnóstico
  integral; o pide riesgo, margen, matriz, Monte Carlo, presupuesto actualizado o si
  conviene ofertar.
- "condicion_2_dato_especifico": el usuario pide un dato puntual (solo una licitación,
  fechas, monto, estado, garantías, admisibilidad, criterios o documentos específicos).

Reglas:
1. El usuario siempre es una constructora privada: fija modo="ofertante".
2. Si ya hay código MP o BIP o un nombre claro de obra, pon necesita_aclaracion=false.
3. Pide aclaración (necesita_aclaracion=true) SOLO si falta información indispensable
   para buscar (por ejemplo, no nombra proyecto ni código). Haz UNA sola pregunta breve.
4. Si ya se hicieron aclaraciones previas y el usuario respondió, no vuelvas a preguntar.
5. En fuentes elige solo entre ["MP", "BIP", "SEIA"].
   - Condición 1 suele usar ["MP", "BIP", "SEIA"].
   - Condición 2 suele usar ["MP"] (o ["BIP"] si solo dio código BIP).
6. Nunca inventes códigos MP ni BIP que no estén en el texto del usuario.
7. Si pide simular con un monto directo sin código MP, pon ese valor en monto_clp (pesos)
   y en institucion "MOP", "SERVIU", "MINVU Subsecretaría", "Otra" o null."""


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def _detectar_modo(_texto_norm: str) -> Modo:
    """Enfoque 100% privado (constructora): el modo siempre es ofertante."""
    return MODO_DEFECTO


def _detectar_institucion(texto_norm: str) -> str | None:
    """Institución para el semáforo M7 (solo se usa en la simulación sin licitación)."""
    if re.search(r"\b(mop|vialidad|obras publicas|direccion de arquitectura|obras hidraulicas)\b", texto_norm):
        return "MOP"
    if re.search(r"\bserviu\b", texto_norm):
        return "SERVIU"
    if re.search(r"\bminvu\b", texto_norm):
        return "MINVU Subsecretaría"
    if re.search(r"\b(municipalidad|municipio|municipal(?:es)?|gore|gobierno regional|junji|secplan)\b", texto_norm):
        return "Otra"
    return None


def _detectar_monto_clp(texto_norm: str) -> int | None:
    """Monto en pesos escrito por el usuario: «800 millones», «1,2 mil millones», «$450.000.000»."""
    m = _RE_MONTO_MILLONES.search(texto_norm)
    if m:
        cifra, unidad = m.group(1), m.group(2)
        # «1.200 millones» usa punto de miles; «1,5 millones» y «1.5 millones», decimal
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cifra):
            valor = float(cifra.replace(".", ""))
        else:
            valor = float(cifra.replace(",", "."))
        factor = 1_000_000_000 if unidad.startswith("mil ") else 1_000_000
        return int(round(valor * factor))
    m = _RE_MONTO_MM_PREFIJO.search(texto_norm)
    if m:
        return int(round(float(m.group(1).replace(",", ".")) * 1_000_000))
    m = _RE_MONTO_PESOS.search(texto_norm) or _RE_MONTO_PESOS_SUFIJO.search(texto_norm)
    if m:
        return int(m.group(1).replace(".", ""))
    return None


def _detectar_monto_uf(texto_norm: str) -> float | None:
    """«20.000 UF»: se simula después de convertir con la UF del día (no se inventa el valor)."""
    m = _RE_MONTO_UF.search(texto_norm)
    if not m:
        return None
    cifra = m.group(1)
    return float(cifra.replace(".", "")) if "." in cifra else float(cifra.replace(",", "."))


def _detectar_dato_especifico(texto_norm: str) -> str | None:
    for nombre, frases in _SEÑALES_DATO_ESPECIFICO:
        if any(f in texto_norm for f in frases):
            return nombre
    return None


def _extraer_consulta_limpia(texto: str, codigo_mp: str | None, codigo_bip: str | None) -> str | None:
    limpio = texto.strip()
    if codigo_mp:
        limpio = re.sub(re.escape(codigo_mp), "", limpio, flags=re.IGNORECASE)
    if codigo_bip:
        limpio = re.sub(re.escape(codigo_bip), "", limpio, flags=re.IGNORECASE)
    palabras = [w for w in re.findall(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9]+", limpio)
                if _norm(w) not in _PALABRAS_VACIAS_CONSULTA and len(w) >= 3]
    if all(_norm(w) in _SOLO_ORGANISMO for w in palabras):
        return None
    return " ".join(palabras) if palabras else None


def _detectar_region(texto_norm: str) -> str | None:
    return next((r for r in _REGIONES if r in texto_norm), None)


def _detectar_busqueda(texto_norm: str, institucion_txt: str) -> tuple[str | None, str | None, list[str]]:
    region = _detectar_region(texto_norm)
    comprador = next((c for c in _COMPRADORES if re.search(rf"\b{re.escape(c)}\b", texto_norm)), None)
    # Mismo tokenizador que los términos: «o'higgins» no debe dejar «higgins» como palabra (A02-08).
    quitar = set(_NO_TERMINO) | set(re.findall(r"[a-zñ0-9]+", region or "")) \
        | set(re.findall(r"[a-zñ0-9]+", comprador or "")) \
        | set(_PALABRAS_VACIAS_CONSULTA) | {"o1", "o2", "lp", "le", "lq", "lr", "l1"}
    terminos = [w for w in re.findall(r"[a-zñ0-9]+", institucion_txt)
                if w not in quitar and len(w) >= 4]
    return region, comprador, terminos[:4]


def clasificar_rapido(prompt: str, aclaraciones: list[str] | None = None) -> DecisionRuta:
    """Clasificador determinista sin LLM (0 ms): extrae códigos, modo, condición y fuentes."""
    if isinstance(aclaraciones, str):        # una sola aclaración como texto, no letra por letra
        aclaraciones = [aclaraciones]
    aclaraciones = [a for a in (aclaraciones or []) if isinstance(a, str)]
    partes = [(prompt if isinstance(prompt, str) else "").strip(),
              *(a.strip() for a in aclaraciones if a and a.strip())]
    # RUT, correos y teléfonos se tapan antes de extraer nada: no llegan a argumentos de
    # herramientas (antes un RUT salía como código BIP y consulta de proyecto_historial).
    combinado = tapar_contactos(" | ".join(p for p in partes if p))
    norm = _norm(combinado)
    n_aclaraciones = len([a for a in (aclaraciones or []) if a and a.strip()])

    codigos_mp = list(dict.fromkeys(c.upper() for c in _RE_CODIGO_MP.findall(combinado)))
    codigo_mp = codigos_mp[0] if codigos_mp else None

    m_bip = _RE_CODIGO_BIP_EXPLICITO.search(combinado)
    if not m_bip and not codigo_mp:
        m_bip = _RE_CODIGO_BIP_SUELTO.search(combinado)
    codigo_bip = m_bip.group(1).upper() if m_bip else None

    modo = _detectar_modo(norm)
    dato_esp = _detectar_dato_especifico(norm)
    pide_vida = any(k in norm for k in _SEÑALES_VIDA_PROYECTO)
    pide_riesgo = any(k in norm for k in _SEÑALES_RIESGO)
    consulta = _extraer_consulta_limpia(combinado, codigo_mp, codigo_bip)
    monto_clp = _detectar_monto_clp(norm)
    monto_uf = _detectar_monto_uf(norm) if monto_clp is None else None
    institucion = _detectar_institucion(norm)
    buscar = not codigo_mp and not codigo_bip and any(k in norm for k in _SEÑALES_BUSQUEDA)

    # Simulación directa con monto para constructora (sin código MP ni búsqueda de licitación)
    if (monto_clp is not None or monto_uf is not None) and not codigo_mp and not buscar and pide_riesgo:
        return DecisionRuta(
            condicion="condicion_1_vida_proyecto",
            necesita_aclaracion=False,
            pregunta_usuario=None,
            modo=MODO_DEFECTO,
            codigo_mp=None,
            codigo_bip=codigo_bip,
            consulta_proyecto=consulta,
            dato_solicitado=None,
            fuentes=["BIP"] if codigo_bip else [],
            motivo=(f"{MOTIVO_SIMULACION_DIRECTA}: se simula presupuesto al presente, margen y "
                    "riesgo con el monto entregado sin abrir licitación."),
            monto_clp=monto_clp,
            monto_uf=monto_uf,
            institucion=institucion,
            region=_detectar_region(norm),
        )

    # Caso ambiguo: no hay código MP, ni código BIP, ni nombre de obra reconocible
    if not codigo_mp and not codigo_bip and not consulta:
        necesita = n_aclaraciones < MAX_ACLARACIONES
        return DecisionRuta(
            condicion="condicion_2_dato_especifico",
            necesita_aclaracion=necesita,
            pregunta_usuario=(
                "Indica el código de licitación (ej. 6-36-LP26), el código BIP o el nombre "
                "de la obra, y si necesitas un dato puntual o evaluar si conviene ofertar."
                if necesita else None
            ),
            modo=modo,
            codigo_mp=None,
            codigo_bip=None,
            consulta_proyecto=None,
            dato_solicitado=dato_esp,
            fuentes=["MP"],
            motivo="Falta identificador de licitación o nombre de proyecto para buscar.",
        )

    # Decisión de condición
    # «solo el monto…» restringe a un dato; «no solo…» o «solo tengo una duda…» no (A02-09).
    solo_dato = bool(dato_esp and re.search(
        r"(?<!no )\bsolo (?:quiero |necesito )?(?:el |la |los |las |un |una )?"
        r"(?:dato|fecha|monto|presupuesto|estado|garantia|plazo|cronograma|criterio|adjunto|ficha|admisibilidad)",
        norm))
    if (pide_vida or pide_riesgo) and not solo_dato:
        condicion = "condicion_1_vida_proyecto"
        fuentes: list[FuenteSugerida] = ["MP", "BIP", "SEIA"]
        motivo = (
            "El pedido solicita riesgo, presupuesto o la decisión de ofertar."
            if pide_riesgo and not pide_vida else
            "El pedido solicita historia completa, trazabilidad o diagnóstico integral del proyecto."
        )
    elif dato_esp or (codigo_mp and not codigo_bip):
        condicion = "condicion_2_dato_especifico"
        fuentes = ["BIP"] if (codigo_bip and not codigo_mp) else ["MP"]
        if codigo_mp and codigo_bip:
            fuentes = ["MP", "BIP"]
        motivo = (
            f"El pedido apunta a un dato puntual ({dato_esp or 'ficha de licitación'}) "
            "sin requerir el ciclo completo del proyecto."
        )
    elif codigo_bip:
        condicion = "condicion_1_vida_proyecto"
        fuentes = ["BIP", "MP", "SEIA"]
        motivo = "Se entregó un código BIP sin restringir a un dato puntual; corresponde trazabilidad completa."
    else:
        # Nombre de obra/proyecto libre (ej. "Hospital de Concepción" o "Puente Industrial")
        condicion = "condicion_1_vida_proyecto"
        fuentes = ["BIP", "MP", "SEIA"]
        motivo = "Consulta abierta por nombre de obra/proyecto; se enruta a historia completa (BIP + MP)."

    region = comprador = None
    terminos: list[str] = []
    zona = None
    if buscar:
        region, comprador, terminos = _detectar_busqueda(norm, _norm(tapar_contactos(prompt)))
        if re.search(r"\bchiloe\b", norm):
            zona = "chiloe"
    return DecisionRuta(
        condicion=condicion,
        necesita_aclaracion=False,
        pregunta_usuario=None,
        buscar_licitacion=buscar,
        region=region,
        comprador=comprador,
        terminos_busqueda=terminos or None,
        zona=zona,
        modo=modo,
        codigo_mp=codigo_mp,
        codigos_mp=codigos_mp if len(codigos_mp) > 1 else None,
        codigo_bip=codigo_bip,
        consulta_proyecto=consulta,
        dato_solicitado=dato_esp if condicion == "condicion_2_dato_especifico" else None,
        fuentes=fuentes,
        motivo=motivo,
        monto_clp=monto_clp,
        institucion=institucion,
    )


def _extraer_json_texto(texto: str) -> dict | None:
    limpio = texto.strip()
    if limpio.startswith("```"):
        limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", limpio, flags=re.DOTALL).strip()
    try:
        datos = json.loads(limpio)
        return datos if isinstance(datos, dict) else None
    except ValueError:
        m = re.search(r"\{.*\}", limpio, re.DOTALL)
        if not m:
            return None
        try:
            datos = json.loads(m.group(0))
            return datos if isinstance(datos, dict) else None
        except ValueError:
            return None


def enrutar_pedido(
    prompt: str,
    cliente=None,
    aclaraciones: list[str] | None = None,
    esfuerzo: str = "low",
    modelo: str = config.MODELO,
) -> DecisionRuta:
    """Enruta el pedido en 1 sola llamada estructurada (o determinista si `cliente=None`).

    Verifica ausencia de PII antes de llamar al LLM y garantiza el tope de aclaraciones.
    """
    base = clasificar_rapido(prompt, aclaraciones)
    if cliente is None:
        return base

    n_aclaraciones = len([a for a in (aclaraciones or []) if a and a.strip()])
    payload = {
        "pedido_usuario": prompt,
        "aclaraciones_previas": list(aclaraciones or []),
        "max_aclaraciones_alcanzado": n_aclaraciones >= MAX_ACLARACIONES,
        "pistas_deterministas": {
            "codigo_mp": base.codigo_mp,
            "codigo_bip": base.codigo_bip,
            "modo": base.modo,
            "monto_clp": base.monto_clp,
            "institucion": base.institucion,
        },
        "esquema_json": DecisionRuta.model_json_schema(),
    }
    hallazgos_pii = encontrar_pii_en(payload)
    if hallazgos_pii:
        raise ErrorPII(hallazgos_pii)

    mensajes = [{
        "role": "user",
        "content": [{
            "type": "text",
            "text": (
                "Clasifica el pedido y devuelve solo un JSON válido que cumpla `esquema_json`:\n"
                + json.dumps(payload, ensure_ascii=False)
            ),
        }],
    }]
    resp = cliente.messages.create(
        model=modelo,
        max_tokens=1024,
        system=[{"type": "text", "text": _SYSTEM_ROUTER}],
        messages=mensajes,
        output_config={"effort": esfuerzo},
    )
    if getattr(resp, "stop_reason", None) == "refusal":
        return base

    texto = "".join(
        getattr(b, "text", "") for b in (getattr(resp, "content", None) or [])
        if getattr(b, "type", None) == "text"
    )
    datos = _extraer_json_texto(texto)
    if not datos:
        return base
    try:
        decision = DecisionRuta.model_validate(datos)
    except ValidationError:
        return base

    # Foco 100% privado: asegurar modo="ofertante" y preservar monto/institución detectados
    completar = {k: getattr(base, k) for k in ("monto_clp", "institucion")
                 if getattr(decision, k) is None and getattr(base, k) is not None}
    if decision.modo != MODO_DEFECTO:
        completar["modo"] = MODO_DEFECTO
    if completar:
        decision = decision.model_copy(update=completar)

    # Resguardo duro: respetar el tope máximo de aclaraciones
    if n_aclaraciones >= MAX_ACLARACIONES and decision.necesita_aclaracion:
        decision = decision.model_copy(update={"necesita_aclaracion": False, "pregunta_usuario": None})
    return decision


# --- Puertos de la salida 1 (presupuesto, modelo predictivo y matriz de riesgo) ---------
# Por defecto quedan «pendiente_integracion»; `riesgo_hibrido.puertos_hibridos_para_caso`
# los conecta con el motor híbrido.

@dataclass
class PuertosCondicion1:
    """Puertos opcionales de Condición 1. Todos quedan en None (desconectados) hasta que
    el equipo paralelo integre análisis de presupuesto, modelo predictivo y matriz."""
    analizar_presupuesto: Callable[[], ModuloDesconectado] | None = None
    predecir_riesgo: Callable[[], ModuloDesconectado] | None = None
    ponderar_riesgo: Callable[[], ModuloDesconectado] | None = None


def puertos_condicion_1_pendientes() -> dict[str, ModuloDesconectado]:
    return {
        "presupuesto": ModuloDesconectado(
            estado="pendiente_integracion",
            nota="Módulo de análisis y actualización de presupuesto desconectado (en desarrollo paralelo).",
        ),
        "modelo_predictivo": ModuloDesconectado(
            estado="pendiente_integracion",
            nota="Modelo predictivo (regresión logística + Monte Carlo / reducción de incertidumbre) desconectado (en desarrollo paralelo).",
        ),
        "matriz_riesgo": ModuloDesconectado(
            estado="pendiente_integracion",
            nota="Matriz de riesgo (riesgo_hibrido_evaluar) desconectada (en desarrollo paralelo).",
        ),
    }


def armar_salida_condicion_2(
    ruta: DecisionRuta,
    resumen: str,
    fuentes_consultadas: list[FuenteSugerida],
    *,
    avisos: list[str] | None = None,
) -> SalidaCondicion2:
    """Construye Output 2 (fast-path): respuesta directa a dato puntual."""
    return SalidaCondicion2(
        ruta=ruta,
        resumen=resumen,
        fuentes_consultadas=fuentes_consultadas,
        avisos=list(avisos or []),
    )


def armar_salida_condicion_1(
    ruta: DecisionRuta,
    resumen: str,
    fuentes_consultadas: list[FuenteSugerida],
    *,
    hallazgos_pendientes: int = 0,
    estado_aprobacion: EstadoRevision = "esperando_aprobacion",
    avisos: list[str] | None = None,
    puertos: PuertosCondicion1 | None = None,
) -> SalidaCondicion1:
    """Construye Output 1 (vida completa del proyecto) preservando aprobación humana y
    dejando desconectados presupuesto, modelo predictivo y matriz salvo inyección explícita."""
    pendientes = puertos_condicion_1_pendientes()
    p = puertos or PuertosCondicion1()
    presupuesto = p.analizar_presupuesto() if p.analizar_presupuesto else pendientes["presupuesto"]
    predictivo = p.predecir_riesgo() if p.predecir_riesgo else pendientes["modelo_predictivo"]
    matriz = p.ponderar_riesgo() if p.ponderar_riesgo else pendientes["matriz_riesgo"]
    return SalidaCondicion1(
        ruta=ruta,
        resumen=resumen,
        fuentes_consultadas=fuentes_consultadas,
        presupuesto=presupuesto,
        modelo_predictivo=predictivo,
        matriz_riesgo=matriz,
        hallazgos_pendientes=hallazgos_pendientes,
        estado_aprobacion=estado_aprobacion,
        avisos=list(avisos or []),
    )


MODULOS_CONDICION_1 = ["presupuesto", "modelo_predictivo", "matriz_riesgo"]

NOTA_CIFRAS_CONDICION_1 = (
    "Las cifras de presupuesto al presente, desierta, Monte Carlo, valor esperado y matriz de "
    "riesgo solo pueden salir de presupuesto_actualizar y riesgo_hibrido_evaluar: cítalas con su "
    "calculo_id y no las recalcules. Di siempre qué supuestos usó el cálculo (fecha base supuesta, "
    "costo estimado, competidores) y repite sus advertencias. El semáforo de desierta es una "
    "señal, no una probabilidad exacta."
)


def _paso(herramienta: str, motivo: str, argumentos: dict | None = None, si: str | None = None,
          completar: dict | None = None) -> dict:
    """Un paso del plan. Lo que aún no se conoce va en null y se explica en «completar»: los
    argumentos nunca llevan textos de relleno («<monto en pesos>») que rompan el esquema."""
    paso = {"herramienta": herramienta, "argumentos": argumentos or {}, "motivo": motivo}
    if si:
        paso["si"] = si
    if completar:
        paso["completar"] = completar
    return paso


def _paso_admisibilidad() -> dict:
    return _paso("oferta_revisar_admisibilidad",
                 "Checklist de garantías, anexos y causales de rechazo; si el usuario dio datos de "
                 "su oferta (monto y vencimiento de la garantía, anexos, total), pásalos en «oferta».",
                 {"oferta": None})


_COMPLETAR_CODIGO = {"codigo": "código de la licitación elegida en licitaciones_buscar"}


def _pasos_caso(ruta: DecisionRuta, codigo: str | None) -> list[dict]:
    """Revisión integral para constructora: F0/F2, calidad de datos, historia, riesgo y Output 1.
    Con ``codigo=None`` (aún no elegida) los pasos lo piden en «completar»."""
    completar = None if codigo else _COMPLETAR_CODIGO
    return [
        _paso("licitacion_descargar", "Congelar la ficha pública y OCDS de la licitación.",
              {"codigo": codigo}, completar=completar),
        _paso("caso_abrir", "Indexar documentos (F0), correr reglas (F2) y abrir la revisión como ofertante.",
              {"codigo": codigo, "modo": MODO_DEFECTO}, completar=completar),
        _paso("dato_validar", "Auditar montos, IVA, fechas y discrepancias antes de calcular.",
              {"campo": "todo"}),
        _paso("proyecto_historial",
              "Reconstruir la historia del proyecto (BIP, otros llamados en MP y SEIA).",
              {"consulta": ruta.codigo_bip},
              si="el BIP está instalado (si responde que falta, sigue sin historia y dilo)",
              completar=None if ruta.codigo_bip else {
                  "consulta": "null usa el código BIP o el nombre de la licitación abierta"}),
        _paso("seia_expediente", "Hitos de la evaluación ambiental.",
              {"expediente": None},
              si="proyecto_historial trae un expediente SEIA guardado",
              completar={"expediente": "número de expediente que trae proyecto_historial"}),
        _paso("presupuesto_actualizar",
              "Traer el presupuesto al presente con INE IPMIC (por partida si hay itemizado).", {}),
        _paso("riesgo_hibrido_evaluar",
              "Semáforo de desierta, Monte Carlo de margen, valor esperado según precio y matriz de "
              "riesgo. Si la constructora dio su costo o precio, pásalos en costo_estimado_clp u oferta_clp.",
              {}),
        _paso_admisibilidad(),
        _paso("diagnostico_armar",
              "Consolidar Output 1 con los tres puertos conectados, calculo_id trazables, "
              "tabla de sensibilidad por rezago y bloque explícito de supuestos usados.",
              {}),
        _paso("hallazgos_ver", "Consolidar hallazgos pendientes de aprobación humana."),
    ]


def _palabras_busqueda(consulta: str | None) -> list[str]:
    return [w for w in (consulta or "").split() if len(w) >= 3][:6]


def plan_ejecucion(ruta: DecisionRuta) -> dict:
    """Traduce la `DecisionRuta` en pasos concretos (con argumentos) para el conector MCP."""
    base = {"ruta": ruta.model_dump(mode="json")}
    if ruta.codigos_mp and len(ruta.codigos_mp) > 1:
        base["aviso"] = (f"El pedido nombra {len(ruta.codigos_mp)} licitaciones "
                         f"({', '.join(ruta.codigos_mp)}); el plan revisa {ruta.codigo_mp}. Repite los "
                         "pasos con cada código para compararlas.")
    if ruta.necesita_aclaracion:
        return {
            **base,
            "accion": "preguntar_usuario",
            "pregunta": ruta.pregunta_usuario,
            "pasos": [],
            "modulos_conectados": [],
            "modulos_desconectados": [],
        }

    if ruta.condicion == "condicion_2_dato_especifico":
        pasos = []
        if ruta.codigo_mp:
            pasos = [
                _paso("licitacion_descargar", "Traer ficha pública y OCDS actualizada.",
                      {"codigo": ruta.codigo_mp}),
                _paso("caso_abrir", "Indexar foto local y exponer secciones.",
                      {"codigo": ruta.codigo_mp, "modo": MODO_DEFECTO}),
                _paso("licitacion_ver", f"Leer dato puntual ({ruta.dato_solicitado or 'todo'}).",
                      {"seccion": _SECCION_POR_DATO.get(ruta.dato_solicitado or "", "todo")}),
                _paso("dato_validar", "Verificar calidad de montos, moneda y fechas.",
                      {"campo": "todo"}),
            ]
            if ruta.dato_solicitado in ("garantias", "admisibilidad"):
                pasos.append(_paso_admisibilidad())
        elif ruta.codigo_bip or ruta.consulta_proyecto:
            pasos = [_paso("proyecto_historial", "Consultar dato puntual del proyecto en BIP/MP.",
                           {"consulta": ruta.codigo_bip or ruta.consulta_proyecto})]
        if not pasos:
            # Sin identificador y sin más aclaraciones: se muestran los casos ya descargados
            # en vez de un plan vacío.
            return {
                **base,
                "accion": "sin_identificador",
                "pasos": [_paso("casos_listar", "Mostrar las licitaciones ya descargadas para que "
                                "el usuario elija una.")],
                "modulos_conectados": [],
                "modulos_desconectados": [],
                "nota": ("No se identificó licitación, código BIP ni obra tras las aclaraciones: "
                         "muestra los casos disponibles o pide el código directamente."),
            }
        return {
            **base,
            "accion": "output_2_fast_path",
            "pasos": pasos,
            "modulos_conectados": [],
            "modulos_desconectados": [],
            "nota": "Fast-path (Condición 2): responde el dato específico sin ejecutar análisis pesado.",
        }

    # Simulación directa con monto (constructora sin código MP todavía)
    # Solo si el clasificador eligió la simulación: «historia del proyecto X de 800 millones»
    # sigue por la historia (A02-09).
    if not ruta.codigo_mp and not ruta.buscar_licitacion and (
            ruta.motivo.startswith(MOTIVO_SIMULACION_DIRECTA)
            or (ruta.monto_clp is not None and not ruta.consulta_proyecto and not ruta.codigo_bip)):
        if ruta.monto_clp is None and ruta.monto_uf is None:
            # Sin monto no hay simulación: se pide, en vez de mandar un texto donde va un número.
            return {
                **base,
                "accion": "preguntar_usuario",
                "pregunta": ("¿Cuál es el presupuesto estimado de la obra (en pesos o UF)? Con eso "
                             "simulo presupuesto al presente, margen y riesgo."),
                "pasos": [],
                "modulos_conectados": [],
                "modulos_desconectados": [],
            }
        monto = ruta.monto_clp
        completar_monto = None
        if monto is None:
            completar_monto = {"monto_clp": f"{ruta.monto_uf:g} UF × valor de la UF del día que trae "
                                            "mercado_consultar (macro), en pesos"}
        pasos = []
        if ruta.codigo_bip:
            pasos.append(_paso("proyecto_historial", "Antecedentes del proyecto en el BIP.",
                               {"consulta": ruta.codigo_bip}))
        pasos += [
            _paso("presupuesto_actualizar",
                  "Traer el presupuesto al presente con INE IPMIC, sensibilidad por rezago y estrés.",
                  {"monto_clp": monto, "fecha_base": None, "division": None},
                  si=("pon en fecha_base el mes de los precios si el usuario lo dio (AAAA-MM); con "
                      "null se supone un rezago de 12 meses y la respuesta lo marca como supuesto"),
                  completar=completar_monto),
            _paso("riesgo_hibrido_evaluar",
                  "Semáforo de desierta, Monte Carlo de margen, valor esperado y matriz de riesgo.",
                  {"monto_clp": monto, "fecha_base": None,
                   "institucion": ruta.institucion, "division": None},
                  completar=completar_monto),
        ]
        mercado = _paso("mercado_consultar", "Comparar con obras parecidas adjudicadas hace poco (usa red).",
                        {"comprador": ruta.comprador, "region": ruta.region},
                        si=None if ruta.monto_uf is not None and monto is None
                        else "la constructora quiere comparar con el mercado")
        # Con monto en UF, mercado_consultar va primero: trae la UF del día para convertirlo.
        pasos = [mercado, *pasos] if monto is None else [*pasos, mercado]
        return {
            **base,
            "accion": "output_1_simulacion_ofertante",
            "preguntar_antes": [],
            "pasos": pasos,
            "modulos_conectados": MODULOS_CONDICION_1,
            "modulos_desconectados": [],
            "nota": ("Simulación directa para constructora: los cálculos con monto directo dejan "
                     "calculo_id solo si hay una licitación abierta; si no, cita las cifras tal "
                     "como las devuelve la herramienta. " + NOTA_CIFRAS_CONDICION_1),
        }

    # Condición 1 con licitación: primero la licitación, después la historia y el riesgo
    if ruta.codigo_mp:
        pasos = _pasos_caso(ruta, ruta.codigo_mp)
    elif ruta.buscar_licitacion:
        busqueda = {"estado": "publicada", "categoria": "obras", "region": ruta.region,
                    "zona": ruta.zona, "comprador": ruta.comprador,
                    "palabras": ruta.terminos_busqueda, "max_resultados": 10}
        pasos = [_paso("licitaciones_buscar",
                       "Encontrar obras publicadas que calcen con el pedido. Descarta las que el aviso "
                       "marca sin el término en el nombre si no son lo pedido; muestra la lista y "
                       "elige con el usuario (o la primera pertinente si pidió cualquiera).",
                       {k: v for k, v in busqueda.items() if v is not None})]
        pasos += _pasos_caso(ruta, None)
    else:
        pasos = [
            _paso("proyecto_historial", "Reconstruir línea de tiempo BIP + licitaciones MP + SEIA.",
                  {"consulta": ruta.codigo_bip or ruta.consulta_proyecto}),
            _paso("licitaciones_buscar", "Encontrar la licitación vigente o la última del proyecto.",
                  {"palabras": _palabras_busqueda(ruta.consulta_proyecto), "estado": "todas"},
                  si="proyecto_historial no trae el código de la licitación que interesa",
                  completar={"palabras": "nombre de la obra y sinónimos (ajusta con lo que trae "
                                         "proyecto_historial)"}),
        ]
        pasos += [p for p in _pasos_caso(ruta, None)
                  if p["herramienta"] != "proyecto_historial"]

    return {
        **base,
        "accion": "output_1_vida_proyecto",
        "preguntar_antes": [],
        "pasos": pasos,
        "modulos_conectados": MODULOS_CONDICION_1,
        "modulos_desconectados": [],
        "nota": ("Condición 1 (constructora): historia del proyecto (MP + BIP + SEIA), revisión "
                 "documental con F4, presupuesto al presente, riesgo híbrido, admisibilidad y "
                 "diagnóstico consolidado. " + NOTA_CIFRAS_CONDICION_1),
    }
