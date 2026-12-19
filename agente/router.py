"""Router único de intención (Condición 1 vs Condición 2) y plan de herramientas.

Reemplaza el bucle de múltiples subagentes por 1 sola decisión estructurada:
- Condición 1 (`condicion_1_vida_proyecto`): toda la vida del proyecto o la decisión de
  ofertar/publicar (MP + BIP + SEIA + revisión documental F0/F2/F3/F4 + presupuesto al
  presente, modelo predictivo y matriz de riesgo con `riesgo_hibrido_evaluar`). Un mandante
  que todavía no publica va por la simulación con `monto_clp`, sin licitación.
- Condición 2 (`condicion_2_dato_especifico`): fast-path para un dato puntual
  (licitación, fechas, monto, estado, garantías o bases) sin correr el pipeline pesado.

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
from agente.ingesta.pii import ErrorPII, encontrar_pii_en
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
_RE_CODIGO_BIP_SUELTO = re.compile(r"\b([1-5]\d{7}(?:-[0-9kK])?)\b")

_SEÑALES_VIDA_PROYECTO = (
    "toda la vida", "vida del proyecto", "ciclo de vida", "historia", "historial",
    "que paso con", "cuantas veces se licito", "relicitacion", "relicitaciones",
    "desierta", "desiertas", "abandono", "paralizada", "paralizadas",
    "riesgo completo", "diagnostico completo", "diagnostico integral",
    "evaluacion completa", "analisis integral", "analisis completo",
    "desde el bip", "evaluar proyecto", "trazabilidad", "seia", "rca",
)

_SEÑALES_DATO_ESPECIFICO: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("admisibilidad", ("admisible", "inadmisible", "antes de enviar", "revisa mi oferta",
                       "revisar mi oferta", "mi oferta queda", "queda fuera de bases", "fuera de bases")),
    ("fechas", ("cuando cierra", "fecha de cierre", "fechas", "cronograma", "plazo de cierre", "foro")),
    ("monto", ("cual es el monto", "cuanto es el monto", "presupuesto oficial", "solo el presupuesto", "monto estimado")),
    ("estado", ("estado de la", "esta abierta", "fue adjudicada", "quien gano", "adjudicacion")),
    ("garantias", ("garantia", "garantias", "boleta de garantia")),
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
               "pena", "una", "uno", "mas", "y", "si", "hay", "cual", "cuales"}

# Riesgo, presupuesto y decisión de ofertar: lo que responde el motor híbrido (Condición 1).
_SEÑALES_RIESGO = (
    "riesgo", "riesgos", "matriz", "monte carlo", "simulacion", "margen", "rentab",
    "vale la pena", "conviene", "cuanto ofertar", "cuanto deberia ofertar", "precio de oferta",
    "precio optimo", "valor esperado", "probabilidad de ganar", "perdida", "incertidumbre",
    "presupuesto actualizado", "actualizar el presupuesto", "actualiza el presupuesto",
    "traer al presente", "desfase", "desfasado", "ipmic", "alza de materiales", "sobrecosto",
)
# Quién habla. Primero la identidad explícita; después la intención.
_IDENTIDAD_OFERTANTE = ("como ofertante", "como constructora", "como contratista", "soy constructora",
                        "somos una constructora", "mi constructora", "nuestra constructora", "mi empresa")
_IDENTIDAD_MANDANTE = ("como mandante", "soy mandante", "somos mandante", "como servicio publico",
                       "como municipalidad", "como municipio")
_RE_SOY_DE_MANDANTE = re.compile(
    r"\b(soy|somos|trabajo|trabajamos)\s+(?:en\s+|para\s+)?(?:el\s+|la\s+|del?\s+|de\s+la\s+)?"
    r"(mop|serviu|minvu|municipalidad|municipio|gore|gobierno regional|junji|vialidad|"
    r"direccion de arquitectura|direccion de obras|secplan)\b")
_INTENCION_MANDANTE = ("voy a publicar", "vamos a publicar", "antes de publicar", "voy a licitar",
                       "vamos a licitar", "antes de licitar", "nuestro presupuesto", "mi presupuesto oficial")
_INTENCION_OFERTANTE = ("quiero postular", "vale la pena ofertar", "ofertar", "postular", "presentar oferta")
_PRE_PUBLICACION = ("voy a publicar", "vamos a publicar", "antes de publicar", "voy a licitar",
                    "vamos a licitar", "antes de licitar", "por publicar", "por licitar")

MOTIVO_PRE_PUBLICACION = "Mandante antes de publicar"

_RE_MONTO_MILLONES = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(mil\s+millones|millones|millon|mm\$?|mmclp)\b")
_RE_MONTO_PESOS = re.compile(r"\$\s*(\d{1,3}(?:\.\d{3}){2,})")

_PALABRAS_VACIAS_CONSULTA = {
    "hola", "ayuda", "ayudame", "revisa", "revisar", "revisame", "analiza", "analizar",
    "ver", "dime", "quiero", "saber", "sobre", "una", "un", "el", "la", "los", "las",
    "de", "del", "en", "con", "por", "para", "esto", "eso", "proyecto", "obra", "licitacion",
}

_SYSTEM_ROUTER = """Eres el enrutador de entrada de ccpgpt para obras públicas en Chile.
Tu única tarea es clasificar el pedido del usuario en UNA de dos condiciones y devolver
EXCLUSIVAMENTE un objeto JSON válido (sin markdown ni texto extra) que cumpla el esquema:

- "condicion_1_vida_proyecto": el usuario pide entender toda la vida del proyecto,
  su historia en BIP/Mercado Público/SEIA, relicitaciones, desiertas o un diagnóstico
  integral; o pide riesgo, margen, matriz, Monte Carlo, presupuesto actualizado o si
  conviene ofertar o publicar.
- "condicion_2_dato_especifico": el usuario pide un dato puntual (solo una licitación,
  fechas, monto, estado, garantías, criterios o documentos específicos).

Reglas:
1. Si ya hay código MP o BIP o un nombre claro de obra, pon necesita_aclaracion=false.
2. Pide aclaración (necesita_aclaracion=true) SOLO si falta información indispensable
   para buscar (por ejemplo, no nombra proyecto ni código). Haz UNA sola pregunta breve.
3. Si ya se hicieron aclaraciones previas y el usuario respondió, no vuelvas a preguntar.
4. En fuentes elige solo entre ["MP", "BIP", "SEIA"].
   - Condición 1 suele usar ["MP", "BIP", "SEIA"].
   - Condición 2 suele usar ["MP"] (o ["BIP"] si solo dio código BIP).
5. Nunca inventes códigos MP ni BIP que no estén en el texto del usuario.
6. Si quien habla es el mandante y todavía no publica (no hay código MP), usa
   condicion_1_vida_proyecto, modo "mandante" y pon en monto_clp el monto en pesos que dio
   (null si no lo dio). institucion: "MOP", "SERVIU", "MINVU Subsecretaría", "Otra" o null."""


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def _detectar_modo(texto_norm: str) -> Modo | None:
    """Identidad explícita primero («como constructora», «soy del MOP»); luego la intención.

    Nombrar al organismo no basta («licitación de la Municipalidad de Lota» la pide una
    constructora): hace falta hablar en primera persona desde él.
    """
    if any(k in texto_norm for k in _IDENTIDAD_OFERTANTE):
        return "ofertante"
    if any(k in texto_norm for k in _IDENTIDAD_MANDANTE) or _RE_SOY_DE_MANDANTE.search(texto_norm):
        return "mandante"
    if any(k in texto_norm for k in _INTENCION_MANDANTE):
        return "mandante"
    if any(k in texto_norm for k in _INTENCION_OFERTANTE):
        return "ofertante"
    return None


def _detectar_institucion(texto_norm: str) -> str | None:
    """Institución para el semáforo M7 (solo se usa en la simulación sin licitación)."""
    if re.search(r"\b(mop|vialidad|obras publicas|direccion de arquitectura|obras hidraulicas)\b", texto_norm):
        return "MOP"
    if re.search(r"\bserviu\b", texto_norm):
        return "SERVIU"
    if re.search(r"\bminvu\b", texto_norm):
        return "MINVU Subsecretaría"
    if re.search(r"\b(municipalidad|municipio|gore|gobierno regional|junji|secplan)\b", texto_norm):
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
    m = _RE_MONTO_PESOS.search(texto_norm)
    if m:
        return int(m.group(1).replace(".", ""))
    return None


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
    return " ".join(palabras) if palabras else None


def _detectar_busqueda(texto_norm: str, institucion_txt: str) -> tuple[str | None, str | None, list[str]]:
    region = next((r for r in _REGIONES if r in texto_norm), None)
    comprador = next((c for c in _COMPRADORES if re.search(rf"\b{re.escape(c)}\b", texto_norm)), None)
    quitar = set(_NO_TERMINO) | set((region or "").split()) | set((comprador or "").split()) \
        | set(_PALABRAS_VACIAS_CONSULTA) | {"o1", "o2", "lp", "le", "lq", "lr", "l1"}
    terminos = [w for w in re.findall(r"[a-zñ0-9]+", institucion_txt)
                if w not in quitar and len(w) >= 4]
    return region, comprador, terminos[:4]


def clasificar_rapido(prompt: str, aclaraciones: list[str] | None = None) -> DecisionRuta:
    """Clasificador determinista sin LLM (0 ms): extrae códigos, modo, condición y fuentes."""
    partes = [prompt.strip(), *(a.strip() for a in (aclaraciones or []) if a and a.strip())]
    combinado = " | ".join(p for p in partes if p)
    norm = _norm(combinado)
    n_aclaraciones = len([a for a in (aclaraciones or []) if a and a.strip()])

    m_mp = _RE_CODIGO_MP.search(combinado)
    codigo_mp = m_mp.group(1).upper() if m_mp else None

    m_bip = _RE_CODIGO_BIP_EXPLICITO.search(combinado)
    if not m_bip and not codigo_mp:
        m_bip = _RE_CODIGO_BIP_SUELTO.search(combinado)
    codigo_bip = m_bip.group(1).upper() if m_bip else None

    modo = _detectar_modo(norm)
    dato_esp = _detectar_dato_especifico(norm)
    if dato_esp == "admisibilidad" and modo is None:
        modo = "ofertante"                    # solo quien oferta pregunta si su oferta queda admisible
    pide_vida = any(k in norm for k in _SEÑALES_VIDA_PROYECTO)
    pide_riesgo = any(k in norm for k in _SEÑALES_RIESGO)
    consulta = _extraer_consulta_limpia(combinado, codigo_mp, codigo_bip)
    monto_clp = _detectar_monto_clp(norm)
    institucion = _detectar_institucion(norm)

    # Mandante que todavía no publica: no hay licitación que descargar; se simula con su monto.
    if modo == "mandante" and not codigo_mp and any(k in norm for k in _PRE_PUBLICACION):
        necesita = monto_clp is None and n_aclaraciones < MAX_ACLARACIONES
        return DecisionRuta(
            condicion="condicion_1_vida_proyecto",
            necesita_aclaracion=necesita,
            pregunta_usuario=(
                "¿De cuánto es el presupuesto que vas a publicar (en pesos) y de qué mes son "
                "sus precios?" if necesita else None
            ),
            modo="mandante",
            codigo_mp=None,
            codigo_bip=codigo_bip,
            consulta_proyecto=consulta,
            dato_solicitado=None,
            fuentes=["BIP"] if codigo_bip else [],
            motivo=(f"{MOTIVO_PRE_PUBLICACION}: se simula el presupuesto y el riesgo con el "
                    "monto entregado, sin licitación en Mercado Público."),
            monto_clp=monto_clp,
            institucion=institucion,
        )

    # Caso ambiguo: no hay código MP, ni código BIP, ni nombre de obra reconocible
    if not codigo_mp and not codigo_bip and not consulta:
        necesita = n_aclaraciones < MAX_ACLARACIONES
        return DecisionRuta(
            condicion="condicion_2_dato_especifico",
            necesita_aclaracion=necesita,
            pregunta_usuario=(
                "Indica el código de licitación (ej. 6-36-LP26), el código BIP o el nombre "
                "de la obra, y si necesitas un dato puntual o la historia completa del proyecto."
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
    if (pide_vida or pide_riesgo) and not (dato_esp and "solo " in norm):
        condicion = "condicion_1_vida_proyecto"
        fuentes: list[FuenteSugerida] = ["MP", "BIP", "SEIA"]
        motivo = (
            "El pedido solicita riesgo, presupuesto o la decisión de ofertar/publicar."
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

    buscar = not codigo_mp and not codigo_bip and any(k in norm for k in _SEÑALES_BUSQUEDA)
    region = comprador = None
    terminos: list[str] = []
    if buscar:
        region, comprador, terminos = _detectar_busqueda(norm, _norm(prompt))
    return DecisionRuta(
        condicion=condicion,
        necesita_aclaracion=False,
        pregunta_usuario=None,
        buscar_licitacion=buscar,
        region=region,
        comprador=comprador,
        terminos_busqueda=terminos or None,
        modo=modo,
        codigo_mp=codigo_mp,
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

    # El monto y la institución que leyó el código no se pierden si el modelo no los copia
    completar = {k: getattr(base, k) for k in ("monto_clp", "institucion")
                 if getattr(decision, k) is None and getattr(base, k) is not None}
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
            nota="Matriz de riesgo (riesgo_ponderar) desconectada (en desarrollo paralelo).",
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


def _paso(herramienta: str, motivo: str, argumentos: dict | None = None, si: str | None = None) -> dict:
    paso = {"herramienta": herramienta, "argumentos": argumentos or {}, "motivo": motivo}
    if si:
        paso["si"] = si
    return paso


def _paso_admisibilidad() -> dict:
    return _paso("oferta_revisar_admisibilidad",
                 "Checklist de garantías, anexos y causales de rechazo; si el usuario dio datos de "
                 "su oferta (monto y vencimiento de la garantía, anexos, total), pásalos en «oferta».",
                 {"oferta": None})


def _pasos_caso(ruta: DecisionRuta, codigo: str) -> list[dict]:
    """Revisión de una licitación ya identificada: F0/F2, calidad de datos, presupuesto y riesgo."""
    modo = ruta.modo or "<mandante u ofertante>"
    riesgo_motivo = (
        "Riesgo de desierta y atraso, Monte Carlo de costos y matriz de riesgo antes de publicar."
        if ruta.modo == "mandante" else
        "Semáforo de desierta, Monte Carlo de margen, valor esperado según precio y matriz de "
        "riesgo. Si el usuario dio su costo o su precio, pásalos en costo_estimado_clp u oferta_clp."
    )
    return [
        _paso("licitacion_descargar", "Congelar la ficha pública y OCDS de la licitación.",
              {"codigo": codigo}),
        _paso("caso_abrir", "Indexar documentos (F0), correr reglas (F2) y abrir la revisión.",
              {"codigo": codigo, "modo": modo}),
        _paso("dato_validar", "Auditar montos, IVA, fechas y discrepancias antes de calcular.",
              {"campo": "todo"}),
        _paso("proyecto_historial",
              "Reconstruir la historia del proyecto (BIP, otros llamados en MP y SEIA).",
              {"consulta": ruta.codigo_bip or "<codigo_bip de la ficha o nombre de la licitación>"},
              si="el BIP está instalado (si responde que falta, sigue sin historia y dilo)"),
        _paso("seia_expediente", "Hitos de la evaluación ambiental.",
              {"expediente": "<número del expediente>"},
              si="proyecto_historial trae un expediente SEIA guardado"),
        _paso("presupuesto_actualizar",
              "Traer el presupuesto al presente con INE IPMIC (por partida si hay itemizado).", {}),
        _paso("riesgo_hibrido_evaluar", riesgo_motivo, {}),
        *([] if ruta.modo == "mandante" else [_paso_admisibilidad()]),
        _paso("hallazgos_ver", "Consolidar hallazgos pendientes de aprobación humana."),
    ]


def plan_ejecucion(ruta: DecisionRuta) -> dict:
    """Traduce la `DecisionRuta` en pasos concretos (con argumentos) para el conector MCP."""
    base = {"ruta": ruta.model_dump(mode="json")}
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
                      {"codigo": ruta.codigo_mp, "modo": ruta.modo or "<mandante u ofertante>"}),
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
        return {
            **base,
            "accion": "output_2_fast_path",
            "pasos": pasos,
            "modulos_conectados": [],
            "modulos_desconectados": [],
            "nota": "Fast-path (Condición 2): responde el dato específico sin ejecutar análisis pesado.",
        }

    preguntar = []
    if ruta.modo is None:
        preguntar.append("¿Revisas como mandante (quien publica) o como ofertante (quien postula)? "
                         "caso_abrir lo exige.")

    # Mandante antes de publicar: simulación con el monto, sin licitación
    if ruta.modo == "mandante" and not ruta.codigo_mp and (
            ruta.monto_clp is not None or ruta.motivo.startswith(MOTIVO_PRE_PUBLICACION)):
        monto = ruta.monto_clp if ruta.monto_clp is not None else "<monto en pesos>"
        pasos = []
        if ruta.codigo_bip:
            pasos.append(_paso("proyecto_historial", "Antecedentes del proyecto en el BIP.",
                               {"consulta": ruta.codigo_bip}))
        pasos += [
            _paso("presupuesto_actualizar",
                  "Traer el presupuesto al presente con INE IPMIC, sensibilidad por rezago y estrés.",
                  {"monto_clp": monto, "fecha_base": None, "division": None},
                  si=("pon en fecha_base el mes de los precios si el usuario lo dio (AAAA-MM); con "
                      "null se supone un rezago de 12 meses y la respuesta lo marca como supuesto")),
            _paso("riesgo_hibrido_evaluar",
                  "Riesgo de desierta, Monte Carlo de costos y matriz de riesgo antes de publicar.",
                  {"monto_clp": monto, "fecha_base": None,
                   "institucion": ruta.institucion, "division": None}),
            _paso("mercado_consultar", "Comparar con obras parecidas adjudicadas hace poco (usa red).",
                  {"comprador": None, "region": None},
                  si="el usuario quiere comparar con el mercado"),
        ]
        if ruta.monto_clp is None:
            preguntar.append("¿De cuánto es el presupuesto (en pesos) y de qué mes son sus precios?")
        return {
            **base,
            "accion": "output_1_simulacion_mandante",
            "preguntar_antes": preguntar,
            "pasos": pasos,
            "modulos_conectados": MODULOS_CONDICION_1,
            "modulos_desconectados": [],
            "nota": ("Mandante antes de publicar: no hay licitación que descargar. Los cálculos "
                     "con monto directo no dejan calculo_id porque no hay caso abierto. "
                     + NOTA_CIFRAS_CONDICION_1),
        }

    # Condición 1 con licitación: primero la licitación, después la historia y el riesgo
    if ruta.codigo_mp:
        pasos = _pasos_caso(ruta, ruta.codigo_mp)
    elif ruta.buscar_licitacion:
        busqueda = {"estado": "publicada", "categoria": "obras", "region": ruta.region,
                    "comprador": ruta.comprador,
                    "palabras": ruta.terminos_busqueda, "max_resultados": 10}
        pasos = [_paso("licitaciones_buscar",
                       "Encontrar obras publicadas que calcen con el pedido. Descarta las que el aviso "
                       "marca sin el término en el nombre si no son lo pedido; muestra la lista y "
                       "elige con el usuario (o la primera pertinente si pidió cualquiera).",
                       {k: v for k, v in busqueda.items() if v is not None})]
        caso = _pasos_caso(ruta, "<código de la licitación elegida>")
        for p in caso:
            if p["herramienta"] == "proyecto_historial" and not ruta.codigo_bip:
                p["argumentos"] = {"consulta": "<codigo_bip o nombre de la licitación elegida>"}
        pasos += caso
    else:
        pasos = [
            _paso("proyecto_historial", "Reconstruir línea de tiempo BIP + licitaciones MP + SEIA.",
                  {"consulta": ruta.codigo_bip or ruta.consulta_proyecto}),
            _paso("licitaciones_buscar", "Encontrar la licitación vigente o la última del proyecto.",
                  {"palabras": ["<nombre de la obra y sinónimos>"], "estado": "todas"},
                  si="proyecto_historial no trae el código de la licitación que interesa"),
        ]
        pasos += [p for p in _pasos_caso(ruta, "<código de la licitación elegida>")
                  if p["herramienta"] != "proyecto_historial"]

    return {
        **base,
        "accion": "output_1_vida_proyecto",
        "preguntar_antes": preguntar,
        "pasos": pasos,
        "modulos_conectados": MODULOS_CONDICION_1,
        "modulos_desconectados": [],
        "nota": ("Condición 1: historia del proyecto (MP + BIP + SEIA), revisión documental con F4, "
                 "presupuesto al presente y riesgo. " + NOTA_CIFRAS_CONDICION_1),
    }
