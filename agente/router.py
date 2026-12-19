"""Router único de intención (Condición 1 vs Condición 2) y puertos desconectados.

Reemplaza el bucle de múltiples subagentes por 1 sola decisión estructurada:
- Condición 1 (`condicion_1_vida_proyecto`): toda la vida del proyecto (MP + BIP + SEIA
  + revisión documental F0/F2/F3/F4). Deja desconectados los puertos de análisis de
  presupuesto, modelo predictivo (regresión logística + Monte Carlo) y matriz de riesgo
  para que se conecten sin conflictos cuando termine el desarrollo paralelo.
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
    ("fechas", ("cuando cierra", "fecha de cierre", "fechas", "cronograma", "plazo de cierre", "foro")),
    ("monto", ("cual es el monto", "cuanto es el monto", "presupuesto oficial", "solo el presupuesto", "monto estimado")),
    ("estado", ("estado de la", "esta abierta", "fue adjudicada", "quien gano", "adjudicacion")),
    ("garantias", ("garantia", "garantias", "boleta de garantia")),
    ("evaluacion", ("criterios de evaluacion", "ponderacion", "puntaje")),
    ("documentos", ("adjuntos", "bases tecnicas", "bases administrativas", "eett", "itemizado", "laminas")),
    ("licitacion", ("solo la licitacion", "ficha de la licitacion", "resumen de la licitacion", "dato especifico")),
)

_SEÑALES_MANDANTE = ("como mandante", "soy mandante", "voy a publicar", "antes de publicar", "servicio publico", "municipalidad", "mop", "serviu")
_SEÑALES_OFERTANTE = ("como ofertante", "como constructora", "quiero postular", "vale la pena ofertar", "ofertar", "postular", "mi empresa")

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
  integral del proyecto.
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
5. Nunca inventes códigos MP ni BIP que no estén en el texto del usuario."""


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def _detectar_modo(texto_norm: str) -> Modo | None:
    if any(k in texto_norm for k in _SEÑALES_OFERTANTE):
        return "ofertante"
    if any(k in texto_norm for k in ("como mandante", "soy mandante", "voy a publicar", "antes de publicar")):
        return "mandante"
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
    pide_vida = any(k in norm for k in _SEÑALES_VIDA_PROYECTO)
    consulta = _extraer_consulta_limpia(combinado, codigo_mp, codigo_bip)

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
    if pide_vida and not (dato_esp and "solo " in norm):
        condicion = "condicion_1_vida_proyecto"
        fuentes: list[FuenteSugerida] = ["MP", "BIP", "SEIA"]
        motivo = "El pedido solicita historia completa, trazabilidad o diagnóstico integral del proyecto."
    elif dato_esp or (codigo_mp and not codigo_bip and not pide_vida):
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

    return DecisionRuta(
        condicion=condicion,
        necesita_aclaracion=False,
        pregunta_usuario=None,
        modo=modo,
        codigo_mp=codigo_mp,
        codigo_bip=codigo_bip,
        consulta_proyecto=consulta,
        dato_solicitado=dato_esp if condicion == "condicion_2_dato_especifico" else None,
        fuentes=fuentes,
        motivo=motivo,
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

    # Resguardo duro: respetar el tope máximo de aclaraciones
    if n_aclaraciones >= MAX_ACLARACIONES and decision.necesita_aclaracion:
        decision = decision.model_copy(update={"necesita_aclaracion": False, "pregunta_usuario": None})
    return decision


# --- Puertos desconectados para desarrollo paralelo (presupuesto y modelo predictivo) ---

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


def plan_ejecucion(ruta: DecisionRuta) -> dict:
    """Traduce la `DecisionRuta` en pasos concretos para el conector MCP o el orquestador."""
    if ruta.necesita_aclaracion:
        return {
            "ruta": ruta.model_dump(mode="json"),
            "accion": "preguntar_usuario",
            "pregunta": ruta.pregunta_usuario,
            "pasos": [],
            "modulos_desconectados": ["presupuesto", "modelo_predictivo", "matriz_riesgo"],
        }

    if ruta.condicion == "condicion_2_dato_especifico":
        pasos = []
        if ruta.codigo_mp:
            pasos.append({"herramienta": "licitacion_descargar", "motivo": "Traer ficha pública y OCDS actualizada."})
            pasos.append({"herramienta": "caso_abrir", "motivo": "Indexar foto local y exponer secciones."})
            pasos.append({"herramienta": "licitacion_ver", "motivo": f"Leer dato puntual ({ruta.dato_solicitado or 'todo'})."})
            pasos.append({"herramienta": "dato_validar", "motivo": "Verificar calidad de montos, moneda y fechas."})
        elif ruta.codigo_bip or ruta.consulta_proyecto:
            pasos.append({"herramienta": "proyecto_historial", "motivo": "Consultar dato puntual del proyecto en BIP/MP."})
        return {
            "ruta": ruta.model_dump(mode="json"),
            "accion": "output_2_fast_path",
            "pasos": pasos,
            "modulos_desconectados": [],
            "nota": "Fast-path (Condición 2): responde el dato específico sin ejecutar análisis pesado.",
        }

    # Condición 1: toda la vida del proyecto (presupuesto y ML explícitamente desconectados)
    pasos = [
        {"herramienta": "proyecto_historial", "motivo": "Reconstruir línea de tiempo BIP + licitaciones MP + SEIA."},
    ]
    if ruta.codigo_mp:
        pasos.append({"herramienta": "licitacion_descargar", "motivo": "Congelar foto local de la licitación."})
        pasos.append({"herramienta": "caso_abrir", "motivo": "Correr F0/F2 y abrir revisión con verificación F4."})
        pasos.append({"herramienta": "dato_validar", "motivo": "Auditar calidad de datos, monedas y discrepancias."})
        pasos.append({"herramienta": "hallazgos_ver", "motivo": "Consolidar hallazgos pendientes de aprobación humana."})
    else:
        pasos.append({"herramienta": "licitaciones_buscar", "motivo": "Complementar licitaciones activas o previas en MP si faltan."})
        pasos.append({"herramienta": "licitacion_descargar", "motivo": "Descargar la licitación principal detectada para revisión."})

    return {
        "ruta": ruta.model_dump(mode="json"),
        "accion": "output_1_vida_proyecto",
        "pasos": pasos,
        "puertos_pendientes": {k: v.model_dump(mode="json") for k, v in puertos_condicion_1_pendientes().items()},
        "modulos_desconectados": ["presupuesto", "modelo_predictivo", "matriz_riesgo"],
        "nota": (
            "Condición 1 (vida del proyecto): conecta MP + BIP + SEIA y revisión documental F4. "
            "Análisis de presupuesto, modelo predictivo y matriz de riesgo están desconectados "
            "(desarrollo paralelo): no inventes proyecciones ni puntajes."
        ),
    }
