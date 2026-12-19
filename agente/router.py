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

El clasificador determinista (`clasificar_rapido`) es el que usa el conector MCP: la IA
de la persona razona y esto solo decide la ruta. Sin red y sin importar `anthropic` (compatible con `ClienteFalso`, `grabar`, `repetir`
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
    Intencion,
    Modo,
    ModuloDesconectado,
    SalidaCondicion1,
    SalidaCondicion2,
)


_SECCION_POR_DATO = {"fechas": "fechas", "monto": "montos", "estado": "resumen",
                     "garantias": "condiciones", "evaluacion": "evaluacion",
                     "documentos": "documentos", "licitacion": "todo", "admisibilidad": "condiciones"}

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


# El producto atiende exclusivamente al sector privado (constructora ofertante).
MODO_DEFECTO: Modo = "ofertante"
MOTIVO_SIMULACION_DIRECTA = "Simulación directa para constructora"
# Tras el tope de aclaraciones no se vuelve a preguntar: el plan sigue y pide el monto en «completar».
MOTIVO_SIN_MONTO = "sin monto tras las aclaraciones"

_RE_MONTO_MILLONES = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(mil\s+millones|millones|millon|mm\$?|mmclp)\b")
_RE_MONTO_PESOS = re.compile(r"\$\s*(\d{1,3}(?:\.\d{3}){2,}|\d{7,})(?![\d.])")
_RE_MONTO_MM_PREFIJO = re.compile(r"\bmm\$\s*(\d+(?:[.,]\d+)?)")
_RE_MONTO_UF = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(?:uf|unidades de fomento)\b")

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


MAX_ACLARACIONES = 2
MAX_CARACTERES = 2000          # para señales y consulta: lo demás no cambia la ruta
MAX_CARACTERES_CODIGOS = 100000  # los códigos se buscan en más texto (a veces van al final)
MAX_PALABRAS_CONSULTA = 12

# --- Limpieza del texto ---------------------------------------------------------------
_GUIONES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212\u00ad"), "-")
_RE_INVISIBLES = re.compile(r"[\u200b-\u200d\u2060\ufeff]")
_RE_CONTROL = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|[\x00-\x1f\x7f]")
_RE_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)


def _pre(texto) -> str:
    """Texto seguro para clasificar: NFKC, guiones y espacios raros, sin control, con tope."""
    s = unicodedata.normalize("NFKC", texto if isinstance(texto, str) else "")
    s = _RE_INVISIBLES.sub("", s.translate(_GUIONES))
    return _RE_CONTROL.sub(" ", s)[:MAX_CARACTERES_CODIGOS]


def _recortar(texto: str) -> str:
    """Pedidos larguísimos: el inicio y el final (donde suele ir la pregunta)."""
    if len(texto) <= MAX_CARACTERES:
        return texto
    return texto[:MAX_CARACTERES // 2] + " … " + texto[-MAX_CARACTERES // 2:]


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def normalizar_aclaraciones(aclaraciones) -> list[str]:
    """La IA puede mandar un texto, una lista con basura o nada: siempre lista de textos."""
    if isinstance(aclaraciones, str):
        aclaraciones = [aclaraciones]
    if not isinstance(aclaraciones, (list, tuple)):
        return []
    return [_pre(a).strip() for a in aclaraciones if isinstance(a, str) and _pre(a).strip()]


# --- Identificadores --------------------------------------------------------------------
# Código de Mercado Público: 1234-56-LP26, también «3768 - 26 - LP26», dentro de URLs o de
# nombres de archivo. SE, CM, AG y CC son órdenes de compra, no licitaciones.
_RE_CODIGO_MP = re.compile(
    r"(?<![\d.])(\d{1,7})\s*-\s*(\d{1,5})\s*-\s*((?!SE|CM|AG|CC)[A-Z][A-Z0-9])\s*(\d{2})(?![\dA-Z])",
    re.IGNORECASE)
_RE_CODIGO_BIP_EXPLICITO = re.compile(
    r"\b(?:bip|idi)(?![a-z])\s*(?:(?:n(?:[°º.]|ro\.?|o\.?|[uú]mero)?|c[oó]d(?:igo)?\.?)\s*)?(?:es\s+|=\s*)?[:#-]?\s*"
    r"(\d{1,2}\.?\d{3}\.?\d{3})(?:\s*-\s*([0-9kK])|([0-9kK]))?\b", re.IGNORECASE)
_RE_CODIGO_BIP_SUELTO = re.compile(r"(?<![\d.$])\b([2-4]\d{7})(?:-([0-9kK]))?\b(?!\s*(?:uf|clp|pesos|millones|utm)\b)",
                                   re.IGNORECASE)
_ANTES_NO_BIP = re.compile(r"\b(rut|fono|tel[eé]fono|celular|whatsapp|monto|presupuesto|mayor|menor|sobre|bajo|"
                           r"costo|m[aá]s|menos|hasta|desde|ll[aá]m\w*|contacto|al)\b[^\d]*$|\$\s*$", re.IGNORECASE)
_RE_FECHA_COMPACTA = re.compile(r"20\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])")


_RE_ORDEN_COMPRA = re.compile(r"(?<![\d.])\d{1,7}\s*-\s*\d{1,5}\s*-\s*(?:SE|CM|AG|CC)\s*\d{2}(?![\dA-Z])", re.I)


def _codigos_mp(texto: str) -> list[str]:
    vistos = []
    for a, b, c, d in _RE_CODIGO_MP.findall(texto):
        cod = f"{a}-{b}-{c.upper()}{d}"
        if cod not in vistos:
            vistos.append(cod)
    return vistos


def _codigo_bip(texto: str) -> str | None:
    m = _RE_CODIGO_BIP_EXPLICITO.search(texto)
    if m:
        dv = m.group(2) or (m.group(3) if len(m.group(1).replace(".", "")) == 8 else None)
        return m.group(1).replace(".", "") + (f"-{dv.upper()}" if dv else "")
    for m in _RE_CODIGO_BIP_SUELTO.finditer(texto):
        if _ANTES_NO_BIP.search(texto[max(0, m.start() - 25):m.start()]):
            continue                      # monto, RUT, teléfono o filtro («sobre 45000000»)
        if not m.group(2) and (_RE_FECHA_COMPACTA.fullmatch(m.group(1)) or re.fullmatch(r"(20[0-4]\d){2}", m.group(1))):
            continue
        return m.group(1) + (f"-{m.group(2).upper()}" if m.group(2) else "")
    return None


# --- Señales (se buscan por palabra completa sobre el texto normalizado) ---------------
def _rx(*partes: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(partes) + r")\b")


_VIDA_FUERTE = _rx(
    r"toda la (?:vida|historia)", r"vida del proyecto", r"ciclo de vida", r"historial\w*",
    r"(?<!de )(?<!museo )historia", r"que (?:paso|ha pasado|ocurrio|sucedio) con", r"en que (?:quedo|esta|va) (?:el|la) (?:proyecto|obra)",
    r"en que quedo", r"cuantas veces se (?:licito|ha licitado|relicito)", r"cuanto (?:costo|ha costado|se ha gastado|lleva gastado)",
    r"termino anticipado", r"modificaciones? de contrato", r"liquidacion del contrato",
    r"diagnostico (?:completo|integral)", r"evaluacion completa", r"analisis (?:integral|completo)",
    r"desde el bip", r"trazabilidad", r"(?:la|las) vez(?:es)? anterior(?:es)?", r"llamados? anteriores?",
    r"se (?:licito|ha licitado|volvio a licitar)", r"fue licitad\w*", r"linea de tiempo", r"antecedentes del proyecto",
    r"seia", r"rca", r"resolucion de calificacion", r"evaluacion ambiental", r"estudio de impacto ambiental",
)
_VIDA_DEBIL = _rx(r"desiert[oa]s?", r"relicit\w*", r"abandon\w*", r"paraliz\w*", r"se cayo", r"quebr\w*")
_RIESGO = _rx(
    r"(?:me|nos|le|les|te)? ?conv(?:iene|endria|enga)", r"vale la pena", r"riesgos?", r"margen(?:es)?",
    r"precio (?:de |de la |para la |para )?ofert\w*", r"precio (?:optimo|razonable|recomendado|competitivo|ideal)",
    r"a (?:que|cuanto) precio", r"cuanto (?:ofertar|ofertamos|oferto|ofertaria|deberia ofertar|cobrar|cobro|ofrecer)",
    r"rentab\w*", r"utilidad(?:es)?", r"probabilidad\w*", r"posibilidad(?:es)? de (?:ganar|que)",
    r"(?:quede|queden|quedar|quedaria|quedara|quedaran) desiert\w*", r"monte ?carlo", r"matriz de riesgo",
    r"valor esperado", r"meter(?:me|nos|se)", r"entrarle", r"perder plata", r"sobrecostos?",
    r"prueba de estres", r"alza de (?:costos|precios|materiales)", r"escenarios? de alza",
    r"(?:evaluar|decidir|ver|analizar) si (?:nos )?ofert\w*", r"costo propio", r"(?:bases|ficha) y (?:el )?precio",
    r"(?:nuestro|mi|el) precio", r"como (?:nos |me |le )?afecta", r"nadie (?:quiera |quiere |va a )?ofert\w*",
    r"(?:no )?(?:lleguen|llegue|haya) ofertas", r"evitar que (?:quede|nadie|no)", r"(?:que|como) ajust\w*", r"simul(?:ar\w*|acion\w*|emos|a)", r"incertidumbre",
)
_PRESUPUESTO = _rx(
    r"actualiz\w*(?: \w+){0,4} presupuesto", r"actualiz\w* a (?:hoy|pesos de hoy|valor presente|la fecha)",
    r"presupuesto(?: \w+){0,4} (?:sirve|sirva|vale todavia|sigue (?:vigente|sirviendo)|esta vigente|es suficiente|quedo corto)",
    r"presupuesto (?:de|del) (?:20\d\d|ano pasado|hace \w+ anos?)", r"presupuesto(?: \w+){0,6} (?:a hoy|al dia|actualizad\w*|desfasad\w*|al presente)",
    r"cuanto (?:seria|es|vale|equivale|serian) (?:a |al )?(?:hoy|ahora|actualmente|en pesos de hoy)",
    r"(?:seria|equivale|vale|valdria) (?:hoy|ahora)", r"presupuesto (?:a hoy|al dia|al presente|actualizado|"
    r"a valor presente|desfasado|desactualizado|esta desfasado|esta al dia|esta bien)",
    r"(?:pesos|precios|valores|moneda) (?:de hoy|actuales|del dia|de este mes)", r"a valor presente", r"desfas\w*",
    r"desactualiz\w*", r"ipc", r"ine", r"ipmic", r"indices? (?:de costos?|de precios|del ine|de construccion)",
    r"fecha base", r"alcanza (?:el presupuesto|para)", r"(?:subieron|subio|suben|alza de) (?:los )?materiales",
    r"inflacion", r"traer\w* (?:el presupuesto |el monto )?a (?:hoy|valor presente)", r"reajust\w* (?:el )?presupuesto",
)
_REVISION = _rx(
    r"calza\w*", r"calce", r"coincid\w*", r"cuadra[n]? con",
    r"consistencia", r"inconsisten\w*", r"contradic\w*", r"discrepan\w*",
    r"requisitos?", r"(?:que )?experiencia (?:piden|exigen|necesito|necesitamos|se pide)", r"partidas? faltantes?",
    r"cumpl\w* (?:con )?(?:los requisitos|las bases)", r"cumplimos", r"errores? (?:en|de) (?:las )?bases",
    r"(?:preparar|armar|hacer) (?:la |una |nuestra |mi )?oferta", r"maximiz\w* (?:el |mi |nuestro )?puntaje",
    r"compar\w*", r"(?:nos |me )?alcanza(?:n|ria)?", r"(?:esta|estan|son|es) (?:bien|mal) (?:calculad\w*|definid\w*|puest\w*|hech\w*)",
    r"(?:son|es|parece|parecen) (?:razonables?|suficientes?|correct\w*|adecuad\w*|exagerad\w*)",
    r"(?:analisis|diagnostico|evaluacion) (?:integral|completo|completa)",
)
# Revisión débil: solo el verbo, sin un documento que revisar («revisa las garantías» = dato).
_REVISION_VERBO = _rx(r"revis\w*", r"analiz\w*", r"chequea\w*", r"audit\w*")
_CONSISTENCIA = _rx(r"calza\w*", r"coincid\w*", r"consisten\w*", r"inconsisten\w*", r"contradic\w*", r"compar\w*",
                   r"cuadra[n]? con", r"eett", r"itemizado", r"laminas")
# Quiere ofertar o postular, sin otra pregunta: revisar para postular y ver si conviene.
_INTENCION_OFERTAR = _rx(
    r"(?:quiero|queremos|quiere|quieren|quisiera|quisieramos|me interesa|nos interesa|pensamos|evaluamos|vamos a) "
    r"(?:postular|ofertar|participar|presentar\w*|meter\w*)",
)
_INTEGRAL = _rx(r"(?:analisis|diagnostico|evaluacion) (?:integral|completo|completa)", r"todo (?:el analisis|lo que se pueda)")
_BUSQUEDA_OBJETO = _rx(
    r"licitaciones (?:abiertas|vigentes|publicadas|disponibles|desiertas|adjudicadas|nuevas|activas|de|del|en|para|sobre|que)",
    r"(?:que|cuales|cuantas) licitaciones", r"licitaciones",
    r"obras (?:abiertas|vigentes|disponibles|publicadas|nuevas|menores|mayores|grandes|chicas|de|del|en|para|que|sobre)",
    r"(?:que|cuales) (?:obras|proyectos)", r"hay (?:alguna|algunas|algun|obras|licitaciones|pega|trabajo|proyectos)",
    r"oportunidades", r"(?:mas de|sobre|bajo|menos de|menores a|mayores a|hasta|entre) \$? ?\d[\d.,]* ?(?:millones|mm|utm|uf|pesos|mil)",
    r"que cierr\w+", r"(?:este|proximo) mes", r"para postular", r"hay algo (?:de|en|para)", r"hay (?:alguna|algun) obra",
    r"obras? \w* ?abiert\w*", r"(?:proyectos|obras|licitaciones) (?:\w+ ){0,3}(?:abandonad|paralizad|desiert|relicitad)\w*",
    r"obras (?:viales|civiles|sanitarias|hidraulicas|portuarias|de arte|menores|publicas)", r"ver (?:las )?obras",
)
_BUSQUEDA_VERBO = _rx(r"busca\w*", r"buscame", r"muestra\w*", r"mostrar", r"lista\w*", r"encuentra\w*",
                      r"dame (?:las|un listado|una lista)")

# Dato puntual: evaluacion va antes de estado («criterios de adjudicación»).
_SEÑALES_DATO_ESPECIFICO: tuple[tuple[str, re.Pattern], ...] = (
    ("admisibilidad", _rx(r"admisib\w*", r"inadmisib\w*", r"antes de enviar", r"revis\w* (?:mi|nuestra) oferta",
                          r"(?:mi|nuestra) oferta queda", r"(?:queda|quedar|quedaria|quede) fuera de bases",
                          r"fuera de bases", r"causal(?:es)? de rechazo")),
    ("evaluacion", _rx(r"criterios?", r"ponderaci\w*", r"puntajes?", r"como (?:se )?evalua\w*", r"pauta de evaluacion")),
    ("fechas", _rx(r"cuando (?:cierra|cierran|vence|es|termina|abre|se abre|publican|adjudican|se adjudica)",
                   r"cierr\w*", r"venc\w*", r"fechas?", r"plazos?", r"cronograma", r"calendario", r"foro",
                   r"(?:preguntas|consultas) (?:hasta|al foro)", r"hasta cuando", r"visita (?:a |de )?terreno",
                   r"apertura", r"cuantos dias quedan")),
    ("garantias", _rx(r"garantia\w*", r"boletas?", r"polizas?", r"seriedad de la oferta", r"fiel cumplimiento")),
    ("monto", _rx(r"montos?", r"presupuesto (?:oficial|disponible|estimado|referencial|de la licitacion|de la obra)",
                  r"cual es el presupuesto", r"cuanto es el presupuesto", r"cuanto (?:es|cuesta|sale|vale)(?! la pena)",
                  r"cuanta plata", r"valor (?:de la|estimado|referencial|de la obra|total)", r"presupuesto")),
    ("estado", _rx(r"estado", r"sigue (?:abierta|vigente)", r"esta (?:abierta|vigente|cerrada|adjudicada|desierta)",
                   r"(?:fue|ya fue) adjudicad\w*", r"se adjudic\w*", r"adjudic(?:aron|o)", r"quien (?:gano|se la adjudico|se la gano)",
                   r"ganador\w*", r"gano", r"se la dieron", r"cuant[ao]s (?:empresas|ofertas|oferentes|postularon|ofertaron)",
                   r"quienes (?:postularon|ofertaron)", r"oferentes")),
    ("documentos", _rx(r"adjuntos?", r"anexos?", r"que documentos", r"documentos?", r"bases(?: tecnicas| administrativas)?",
                       r"eett", r"itemizado", r"laminas", r"planos", r"especificaciones tecnicas")),
    ("licitacion", _rx(r"ficha", r"resumen de la licitacion", r"datos? (?:de la licitacion|especifico)", r"de que se trata")),
)
# «una licitación de jardín infantil publicada»: todavía no eligió cuál, hay que buscarla primero.
_SIN_ELEGIR = _rx(r"publicad[ao]s?", r"vigentes?", r"abiert[ao]s?", r"(?:una|alguna|cualquier) (?:licitacion|obra)",
                  r"en cualquier region")
# Análisis de cliente: la constructora pregunta cómo se comporta un organismo comprador
# (aplaza plazos, paga a tiempo, deja desiertas, es confiable). Ruta propia: cliente_analizar.
_ORGANISMO = (r"(?:(?:i |ilustre )?(?:municipalidad|municipio|muni)|serviu|gobierno regional|gore|mop|minvu|junji|"
              r"ministerio de obras publicas|direccion de (?:vialidad|arquitectura|obras hidraulicas|obras portuarias)|"
              r"vialidad|servicio de salud|hospital)")
_CLIENTE = _rx(
    r"(?:analiz\w*|evalu\w*|perfil\w*|revis\w*|investig\w*|estudi\w*|historial|comportamiento|antecedentes|"
    r"trayectoria|patron(?:es)?|reputacion|cuentame|que sabes|informacion|como es|como se comporta|que tal es)"
    r" (?:\w+ ){0,3}(?:cliente|mandante|organismo(?: comprador)?|comprador|contraparte)",
    r"como (?:cliente|pagador|contraparte)",          # «como mandante» es el rol de quien escribe
    r"(?:es|sera|son|seria) (?:un |una )?(?:cliente |mandante |organismo )?(?:confiable|serio|seria|cumplidor\w*|"
    r"buen pagador|mal pagador|buena paga|mala paga)",
    r"(?:suele|suelen|acostumbra|acostumbran|tiende a|tienden a) (?:\w+ )?(?:aplazar|atrasar|postergar|retrasar|pagar|"
    r"declarar|dejar|cambiar|modificar|alargar|ampliar|revocar|suspender|adjudicar|cumplir)",
    r"paga(?:n)? (?:a tiempo|tarde|mal|bien|puntual\w*|atrasad\w*|al dia)",
    r"(?:aplaza|atrasa|posterga|retrasa|cambia)(?:n)? (?:los |las |sus )?(?:plazos|pagos|fechas|adjudicaciones|cierres)",
    r"(?:reclamos|demoras?|atrasos?) (?:de|en|por) (?:el )?pagos?",
    r"(?:analiz\w*|evalu\w*|perfil(?:a|ame)?|investig\w*) (?:a |al |a la )?(?:la |el )?" + _ORGANISMO + r"\b",
)
_PARADA_CLIENTE = (r"(?=$|[,.;:?!|¿]| (?:es|son|sera|seria|suele|suelen|paga|pagan|aplaza|atrasa|posterga|como|cliente|"
                   r"mandante|cumple|y|en|para|por|que|si|tiene|tienen|ha|han|a la hora|con)\b)")
_RE_ORGANISMO_NOMBRADO = re.compile(
    r"\b(?:la |el )?(" + _ORGANISMO + r"(?: (?:de |del |de la |de los |region de |region del )?[a-zñ'][a-zñ' ]{1,40}?)??)"
    + _PARADA_CLIENTE)
_RE_CLIENTE_NOMBRADO = re.compile(
    r"\b(?:cliente|mandante|organismo(?: comprador)?|comprador) (?:es |seria |llamado )?(?:la |el )?"
    r"([a-zñ][a-zñ' ]{2,40}?)" + _PARADA_CLIENTE)
_NO_CLIENTE = {"cliente", "mandante", "organismo", "comprador", "este", "ese", "esta", "esa", "mi", "nuestro",
               "nuestra", "un", "una", "el", "la"}
MAX_PALABRAS_CLIENTE = 8

_EXCLUSIVO = _rx(r"solo", r"solamente", r"unicamente", r"nada mas", r"no (?:quiero|necesito) (?:la |el |toda la |todo el )?"
                 r"(?:historia|historial|analisis|revision|todo)")

_MANDANTE = _rx(
    r"como mandante", r"(?:soy|somos) (?:el |la )?mandante", r"(?:voy|vamos) a (?:publicar|licitar|relicitar|subir)",
    r"publicaremos", r"licitaremos", r"antes de (?:publicar|subir|licitar|relicitar)", r"nuestr[ao]s? (?:licitacion\w*|bases|llamado)",
    r"preparando (?:las|nuestras) bases", r"(?:queremos|necesitamos) relicitar",
    r"(?:soy|somos|trabajo|trabajamos|hablo|escribo|vengo)(?: de| del| en| desde)?(?: la| el| una)? "
    r"(?:mop|municipalidad|municipio|muni|serviu|minvu|direccion de|doh|dap|vialidad|gobierno regional|gore|secplan|"
    r"unidad tecnica|ministerio|servicio de salud|seremi|delegacion)",
    r"de parte de la (?:municipalidad|direccion|seremi)", r"unidad (?:tecnica|licitante|mandante)", r"secplan",
    r"^(?:del |de la |desde el |desde la )?(?:gobierno regional|gore|municipalidad|direccion de \w+|serviu|seremi)\b"
    r"(?: de(?: la| los| las)? [a-z]+(?: [a-z]+)?)?(?= ?:)",
)
_OFERTANTE = _rx(
    r"como (?:ofertante|oferente|constructora|contratista|empresa)", r"(?:soy|somos) (?:un |una |el |la )?(?:ofertante|oferente|"
    r"contratista|constructora|empresa|pyme|consultora)\w*", r"(?:soy|trabajo|trabajamos) (?:de|en) una (?:constructora|empresa|contratista)",
    r"mi empresa", r"nuestra empresa", r"nuestra oferta", r"empresa constructora", r"(?:mi|nuestra) constructora",
    r"(?:quiero|queremos|quisiera|me conviene|nos conviene|vale la pena|conviene|pensamos|podemos|podriamos) "
    r"(?:postular|ofertar|participar|presentar\w*|meter\w*)",
    r"postul(?:o|amos|e|ar|aremos|ando|ariamos)", r"ofert(?:o|amos|ar|aremos|ando|ariamos)", r"presentar (?:una |la )?oferta",
    r"meter(?:me|nos) a",
)
_NEGACION_MODO = re.compile(r"\bno (?:soy|somos) (?:un |una |el |la )?\w+")

# Palabras que no nombran una obra ni un lugar: si solo queda esto, falta qué buscar.
_PALABRAS_VACIAS_CONSULTA = set("""
hola ola buenas buenos dias tardes noches oye ey hey porfa porfavor favor gracias saludos cachai po
ayuda ayudame ayudar ayudarme ayudes puedes podrias podria necesito necesita necesitamos quiero queremos quisiera
saber ver dime dame decir decirme cuentame contar muestrame mostrar explicame explica busca buscame buscar
revisa revisar revisame analiza analizar consulta consultar pregunta tengo tenemos tiene hay hacer haz
que cual cuales cuando cuanto cuanta cuantos cuantas donde como quien quienes porque por para con sin sobre entre
desde hasta hacia segun una uno unos unas el la los las lo de del al en es son esta estan este esto eso esa ese ese
mi mis tu su sus nuestro nuestra nos me te se le les ya aun todavia tambien solo mas muy bien mal algo alguna
alguno nada todo toda todos todas otra otro y o u ni pero si no tal vez
proyecto proyectos obra obras licitacion licitaciones llamado concurso dato datos informacion info tema caso cosa
codigo numero nro bip idi mercado publico mercadopublico chilecompra
mop serviu minvu municipalidad municipio muni gobierno regional gore direccion ministerio
mandante ofertante oferente constructora contratista empresa pyme consultora
historia historial vida pasado paso fechas fecha cierre cierra monto estado garantias bases
test prueba probando hora tiempo clima poema chiste
soy somos quedo sirve rut fono telefono celular llamame llamar quiere quieren evaluamos estoy cerca respecto seria hoy ahora ido
""".split())
# Sustantivos de obra pública: con uno de estos, el texto nombra algo buscable.
_RE_OBRA = _rx(
    r"hospital\w*", r"cesfam", r"cecosf", r"sapu", r"sar", r"consultorio", r"posta", r"liceo", r"escuela", r"colegio",
    r"jardin\w*", r"sala cuna", r"universidad", r"internado", r"puentes?", r"pasarela", r"caminos?", r"rutas?", r"carretera",
    r"autopista", r"avenida", r"calles?", r"pavimentaci\w*", r"pavimentos?", r"asfalto", r"veredas?", r"ciclovias?",
    r"tunel", r"embalse", r"canal\w*", r"tranque", r"apr", r"ssr", r"agua potable", r"alcantarillado", r"colector\w*",
    r"aguas lluvias", r"planta", r"estanque", r"pozos?", r"muelle", r"caleta", r"puerto", r"rampa", r"aerodromo", r"aeropuerto",
    r"costanera", r"borde costero", r"defensas? fluvial\w*", r"edificio\w*", r"cuartel", r"comisaria", r"reten", r"carcel",
    r"gimnasio", r"estadio", r"canchas?", r"multicancha", r"polideportivo", r"piscina", r"plaza", r"parque", r"museo",
    r"biblioteca", r"teatro", r"centro cultural", r"iglesia", r"terminal", r"viviendas?", r"condominio", r"villa",
    r"sede social", r"cementerio", r"relleno sanitario", r"semaforo\w*", r"demarcaci\w*", r"senalizaci\w*",
    r"luminarias?", r"alumbrado", r"electrificaci\w*", r"riego", r"mercado(?! publico)", r"reposicion", r"mejoramiento",
    r"construccion", r"conservacion", r"ampliacion", r"habilitacion", r"normalizacion", r"restauracion", r"diseno",
)
_TIPEOS = (
    (re.compile(r"\bkuando\b"), "cuando"), (re.compile(r"\bcuandocierra\b"), "cuando cierra"),
    (re.compile(r"\bcuando sierra(n)?\b"), r"cuando cierra\1"), (re.compile(r"\bsierra la\b"), "cierra la"),
    (re.compile(r"\blicitasion(es)?\b"), r"licitacion\1"), (re.compile(r"\bkien(es)?\b"), r"quien\1"),
    (re.compile(r"\b(?:ke|q|k)\b"), "que"), (re.compile(r"\bay\b"), "hay"), (re.compile(r"\bpa\b"), "para"),
    (re.compile(r"\bd (?=cierre|la|el)"), "de "), (re.compile(r"\bxq\b"), "porque"),
    (re.compile(r"([a-z])\1{2,}"), r"\1"),
)


def _norm_señales(texto: str) -> str:
    s = _norm(texto)
    for rx, rep in _TIPEOS:
        s = rx.sub(rep, s)
    return s


def _lugares() -> set[str]:
    try:
        from pathlib import Path
        datos = json.loads((Path(__file__).resolve().parent.parent / "extractor" / "comunas.json").read_text("utf-8"))
        lugares = set(datos["comunas"])
    except (OSError, ValueError, KeyError):
        lugares = set()
    return lugares | {"chiloe", "los lagos", "los rios", "biobio", "bio bio", "araucania", "maule", "nuble", "atacama",
                      "coquimbo", "valparaiso", "metropolitana", "tarapaca", "antofagasta", "aysen", "magallanes",
                      "arica", "o'higgins", "ohiggins", "patagonia", "santiago", "rm", "norte grande", "sur"}


_LUGARES = _lugares()
_RE_TOKEN = re.compile(r"\w+(?:['’-]\w+)*")
_RE_MONTO = re.compile(r"\$?\s*(\d{1,3}(?:[.\s]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil millones|millones|mm|mill\b)?", re.IGNORECASE)
_MESES = {m: i for i, m in enumerate(("enero febrero marzo abril mayo junio julio agosto septiembre octubre "
                                      "noviembre diciembre").split(), 1)}
_RE_FECHA_BASE = re.compile(r"\b(" + "|".join(_MESES) + r"|setiembre)\s+(?:de(?:l)?\s+)?(20\d{2})\b|\b(20\d{2})-(0[1-9]|1[0-2])\b")


def _monto_y_fecha(norm: str) -> tuple[int | None, str | None]:
    """Monto en CLP y mes base escritos en el pedido («850 millones de marzo 2024»)."""
    monto = None
    m_mm = _RE_MONTO_MM_PREFIJO.search(norm)
    if m_mm:
        monto = int(round(float(m_mm.group(1).replace(",", ".")) * 1_000_000))
    for m in ([] if monto else _RE_MONTO.finditer(norm)):
        if re.match(r"\s*(?:uf|unidades de fomento)\b", norm[m.end():]):
            continue
        num, escala = m.group(1), (m.group(2) or "").lower()
        separado = re.fullmatch(r"\d{1,3}(?:[.\s]\d{3}){2,}", num)
        if not escala and "$" not in m.group(0) and not separado:
            continue
        try:
            valor = float(re.sub(r"[.\s]", "", num) if re.fullmatch(r"\d{1,3}(?:[.\s]\d{3})+", num) else num.replace(",", "."))
        except ValueError:
            continue
        valor *= {"mil millones": 1e9, "millones": 1e6, "mm": 1e6, "mill": 1e6}.get(escala, 1)
        if valor >= 1e6:
            monto = int(valor)
            break
    if monto is None:
        m_suf = re.search(r"(?<![\d.])(\d{1,3}(?:\.\d{3}){2,}|\d{7,})\s*(?:pesos|clp)\b", norm)
        monto = int(m_suf.group(1).replace(".", "")) if m_suf else None
    f = _RE_FECHA_BASE.search(norm)
    fecha = None
    if f:
        fecha = (f"{f.group(2)}-{_MESES.get(f.group(1), 9):02d}" if f.group(1) else f"{f.group(3)}-{f.group(4)}")
    return monto, fecha


def _sin_datos_personales(texto: str) -> str:
    from agente.ingesta.pii import EMAIL, RUT, TELEFONO, _es_bip
    texto = RUT.sub(lambda m: m.group() if _es_bip(texto, m.start()) else " ", texto)
    texto = EMAIL.sub(" ", TELEFONO.sub(" ", texto))
    texto = re.sub(r"\b(?:fono|tel[eé]fono|celular|whatsapp|wsp)\s*:?\s*\+?[\d\s-]{7,15}", " ", texto, flags=re.IGNORECASE)
    # «soy Juan Pérez», «me llamo …»: el nombre de la persona no es una obra
    return re.sub(r"\b(?i:soy|me llamo|mi nombre es|habla|atte\.?)\s+((?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s*){1,4})",
                  lambda m: m.group(0).replace(m.group(1), " ") if not _RE_OBRA.search(_norm(m.group(1))) else m.group(0),
                  texto)


def _consulta(texto: str, spans_excluir: list[re.Pattern]) -> tuple[str | None, bool, bool]:
    """Nombre de obra o lugar para buscar, si es buscable (obra, lugar o nombre propio) y si
    es solo un lugar («somos una constructora de Osorno» no nombra ninguna obra)."""
    piezas, norm_txt = [], ""
    for m in _RE_TOKEN.finditer(texto):
        n = _norm_señales(m.group())
        ini = len(norm_txt) + (1 if norm_txt else 0)
        norm_txt = f"{norm_txt} {n}" if norm_txt else n
        piezas.append((m.group(), n, ini, len(norm_txt), m.start()))
    cubiertos = set()
    for rx in spans_excluir:
        for mm in rx.finditer(norm_txt):
            cubiertos |= {i for i, p in enumerate(piezas) if p[2] < mm.end() and mm.start() < p[3]}
    quedan, anterior = [], ""
    for i, (orig, n, _a, _b, pos) in enumerate(piezas):
        if i in cubiertos or n in _PALABRAS_VACIAS_CONSULTA:
            anterior = n
            continue
        if n.isdigit() and anterior not in {"ruta", "liceo", "escuela", "colegio", "km", "kilometro", "sector", "villa",
                                            "lote", "region", "etapa", "tramo", "camino"}:
            anterior = n
            continue
        if len(n) < 3 and not (n.isdigit() or "-" in n or n in {"rm"}):
            anterior = n
            continue
        quedan.append((orig, n, pos))
        anterior = n
    if not quedan:
        return None, False, False
    quedan = quedan[:MAX_PALABRAS_CONSULTA]
    texto_n = " ".join(n for _o, n, _p in quedan)
    en_lugar = set()
    for i in range(len(quedan)):
        for largo in (3, 2, 1):
            if " ".join(n for _o, n, _p in quedan[i:i + largo]) in _LUGARES:
                en_lugar |= set(range(i, i + largo))
                break
    nombres_propios = any(o[:1].isupper() and not o.isupper() and p > 0 and i not in en_lugar
                          for i, (o, _n, p) in enumerate(quedan))
    obra = bool(_RE_OBRA.search(texto_n))
    buscable = obra or bool(en_lugar) or nombres_propios
    solo_lugar = bool(en_lugar) and not obra and not nombres_propios
    return " ".join(o for o, _n, _p in quedan), buscable, solo_lugar


def _pregunta(n_aclaraciones: int, dato: str | None, orden_compra: str | None = None) -> str:
    if orden_compra:
        return (f"{orden_compra} es una orden de compra, no una licitación. ¿Me das el código de la licitación "
                "(ej. 3768-26-LP26) o el nombre de la obra?")
    if n_aclaraciones == 0:
        que = f" para darte {'las ' if dato == 'fechas' else 'el '}{dato}" if dato in ("fechas", "monto", "estado") else ""
        return (f"¿Qué licitación u obra{que}? Dame el código de Mercado Público (ej. 3768-26-LP26), el código BIP "
                "o el nombre de la obra y su comuna.")
    return "Sin un código o un nombre de obra no puedo buscar. ¿Me das al menos el nombre de la obra y la comuna?"


def _cliente_en_texto(norm: str, aclaraciones: list[str]) -> str | None:
    """Nombre del organismo comprador que nombra el pedido («municipalidad de castro»).

    Primero un organismo con su tipo; si no, lo que sigue a «cliente/mandante»; si no, la última
    aclaración corta (la respuesta a «¿qué organismo?» suele ser solo el nombre)."""
    def propio(texto: str) -> bool:      # nombra algo, no solo «de la» o «ese cliente»
        return any(w not in _PALABRAS_VACIAS_CONSULTA and w not in _NO_CLIENTE and len(w) >= 3
                   for w in re.findall(r"[a-zñ0-9']+", texto))

    for parte in reversed(norm.split(" | ")):          # la última aclaración manda
        m = _RE_ORGANISMO_NOMBRADO.search(parte)
        if m:
            return " ".join(m.group(1).split()[:MAX_PALABRAS_CLIENTE])
        m = _RE_CLIENTE_NOMBRADO.search(parte)
        if m and propio(m.group(1)):
            return " ".join(m.group(1).split()[:MAX_PALABRAS_CLIENTE])
    if aclaraciones:
        # «Castro, en Chiloé»: el nombre va antes de la coma o del «en»; el lugar lo filtra la región.
        ultima = re.split(r"[,;:]| en (?:la |el )?", _norm_señales(aclaraciones[-1]))[0]
        ultima = re.sub(r"\s+", " ", re.sub(r"[¿?¡!.]+", " ", ultima)).strip()
        if propio(ultima) and len(ultima.split()) <= MAX_PALABRAS_CLIENTE:
            return ultima
    return None


def _ruta_cliente(norm: str, aclaraciones: list[str], codigo_mp: str | None, codigo_bip: str | None,
                  modo: Modo) -> DecisionRuta:
    """Análisis de cliente: identificar al organismo comprador (con aclaraciones si falta)."""
    n_aclaraciones = len(aclaraciones)
    cliente = _cliente_en_texto(norm, aclaraciones)
    con_ancla = bool(cliente or codigo_mp)
    necesita = not con_ancla and n_aclaraciones < MAX_ACLARACIONES
    if necesita:
        pregunta = ("¿Qué organismo comprador quieres analizar? Dame su nombre (ej. «Municipalidad de Castro», "
                    "«SERVIU Los Lagos») o el código de una de sus licitaciones (ej. 3768-26-LP26)."
                    if n_aclaraciones == 0 else
                    "Sin el nombre del organismo no puedo buscarlo. ¿Es una municipalidad, un SERVIU, el MOP, un "
                    "gobierno regional…? Dime cuál y de qué comuna o región.")
    else:
        pregunta = None
    motivo = ("Pide analizar a un organismo comprador como cliente (plazos, pagos, desiertas, confiabilidad): "
              "primero se identifica en Mercado Público." if con_ancla else
              ("Pide analizar a un cliente pero no dice cuál organismo." if necesita else
               "Sin organismo identificable tras las aclaraciones."))
    return DecisionRuta(
        condicion="condicion_1_vida_proyecto", necesita_aclaracion=necesita, pregunta_usuario=pregunta, modo=modo,
        codigo_mp=codigo_mp, codigo_bip=codigo_bip, consulta_proyecto=cliente, dato_solicitado=None,
        fuentes=["MP", "BIP"], motivo=motivo, intenciones=["cliente"], cliente=cliente,
        region=_detectar_region(norm))


def clasificar_rapido(prompt: str, aclaraciones: list[str] | None = None) -> DecisionRuta:
    """Clasificador determinista sin LLM (0 ms): extrae códigos, modo, intención y condición.

    Es el que usa el conector MCP: la IA de la persona razona, esto solo decide la ruta.
    """
    aclaraciones = normalizar_aclaraciones(aclaraciones)
    n_aclaraciones = len(aclaraciones)
    partes = [p for p in (_pre(prompt).strip(), *aclaraciones) if p]
    combinado = " | ".join(partes)

    # Códigos: la última aclaración manda («perdón, era la 6-36-LE25»).
    codigos: list[str] = []
    for p in reversed(partes):
        codigos += [c for c in _codigos_mp(p) if c not in codigos]
    codigo_mp = codigos[0] if codigos else None
    codigo_bip = next((b for b in (_codigo_bip(p) for p in reversed(partes)) if b), None)

    m_oc = _RE_ORDEN_COMPRA.search(combinado)
    orden_compra = re.sub(r"\s+", "", m_oc.group()).upper() if m_oc and not codigo_mp else None
    sin_ids = _RE_URL.sub(" ", combinado)
    sin_ids = _RE_CODIGO_MP.sub(" ", sin_ids)
    sin_ids = _RE_CODIGO_BIP_EXPLICITO.sub(" ", sin_ids)
    if codigo_bip:
        sin_ids = re.sub(re.escape(codigo_bip.split("-")[0]) + r"(?:-[\dkK])?", " ", sin_ids)
    sin_ids = _sin_datos_personales(" | ".join(_recortar(p) for p in sin_ids.split(" | ")))
    norm = _norm_señales(sin_ids)

    # El producto atiende solo a la constructora privada: el modo siempre es ofertante. Las
    # señales de mandante y ofertante sirven para limpiar la consulta, no para decidir el modo.
    modo: Modo = MODO_DEFECTO

    if _CLIENTE.search(norm):
        return _ruta_cliente(norm, aclaraciones, codigo_mp, codigo_bip, modo)

    dato = next((nombre for nombre, rx in _SEÑALES_DATO_ESPECIFICO if rx.search(norm)), None)
    intenciones: list[Intencion] = []
    # «sin riesgo» o «no quiero el análisis de riesgo» niega la intención, no la pide (A02-09)
    norm_intencion = re.sub(r"\b(?:sin|no quiero(?: el| la| los)?(?: analisis de)?)\s+(?:el |la )?"
                            r"(?:riesgos?|analisis|historia|simulacion)\b", " ", norm)
    if _RIESGO.search(norm_intencion):
        intenciones.append("riesgo")
    if _PRESUPUESTO.search(norm):
        intenciones.append("presupuesto")
    if _INTEGRAL.search(norm):
        intenciones += ["riesgo", "presupuesto", "revision"]
    dato_previo = next((nombre for nombre, rx in _SEÑALES_DATO_ESPECIFICO if rx.search(norm)), None)
    revision_verbo = bool(_REVISION_VERBO.search(norm)) and not (dato_previo and dato_previo != "documentos")
    if (_REVISION.search(norm) or revision_verbo) and "revision" not in intenciones:
        intenciones.append("revision")
    if dato_previo == "admisibilidad" and "revision" in intenciones and not _CONSISTENCIA.search(norm):
        intenciones.remove("revision")   # «¿mi oferta queda admisible?» es el checklist, no F4
    solo_ofertar = False             # «quiero postular a obras de APR en Coquimbo» sigue siendo búsqueda
    if _INTENCION_OFERTAR.search(norm) and not dato_previo:
        solo_ofertar = not intenciones
        intenciones += [i for i in ("revision", "riesgo") if i not in intenciones]
    vida_fuerte, vida_debil = bool(_VIDA_FUERTE.search(norm)), bool(_VIDA_DEBIL.search(norm))
    busqueda_obj, busqueda_verbo = bool(_BUSQUEDA_OBJETO.search(norm)), bool(_BUSQUEDA_VERBO.search(norm))

    excluir = [_VIDA_FUERTE, _VIDA_DEBIL, _RIESGO, _PRESUPUESTO, _REVISION, _REVISION_VERBO, _INTENCION_OFERTAR,
               _BUSQUEDA_OBJETO, _BUSQUEDA_VERBO,
               _MANDANTE, _OFERTANTE, _EXCLUSIVO, *(rx for _n, rx in _SEÑALES_DATO_ESPECIFICO)]
    consulta, buscable, solo_lugar = _consulta(sin_ids, excluir)
    monto, fecha_base = _monto_y_fecha(norm) if {"presupuesto", "riesgo"} & set(intenciones) else (None, None)
    if monto is None and {"presupuesto", "riesgo"} & set(intenciones):
        monto = _detectar_monto_clp(norm)
    monto_uf = (_detectar_monto_uf(norm) if monto is None and {"presupuesto", "riesgo"} & set(intenciones)
                else None)
    institucion = _detectar_institucion(norm)

    # «No quiero la historia, solo la fecha de cierre»: manda el dato puntual.
    if dato and _EXCLUSIVO.search(norm) and not ({"riesgo", "presupuesto"} & set(intenciones)):
        intenciones = []
        vida_fuerte = vida_debil = False

    sin_codigo = not codigo_mp and not codigo_bip
    es_busqueda = sin_codigo and (busqueda_obj or (busqueda_verbo and buscable)) and not vida_fuerte \
        and (solo_ofertar or not ({"riesgo", "presupuesto", "revision"} & set(intenciones)))
    analisis_directo = bool({"presupuesto", "riesgo"} & set(intenciones)) and (
        bool(monto) or bool(monto_uf) or n_aclaraciones >= MAX_ACLARACIONES)   # simular con monto_clp: la IA pide monto y fecha
    if solo_lugar and sin_codigo and not es_busqueda and not intenciones and not dato \
            and not (vida_fuerte or vida_debil):
        buscable = False                 # un lugar sin pedir nada: ¿qué obra, o buscar en ese lugar?
    con_ancla = (not sin_codigo) or buscable or es_busqueda or analisis_directo

    if not con_ancla:
        necesita = n_aclaraciones < MAX_ACLARACIONES
        return DecisionRuta(
            condicion="condicion_2_dato_especifico", necesita_aclaracion=necesita,
            pregunta_usuario=_pregunta(n_aclaraciones, dato, orden_compra) if necesita else None,
            modo=modo, codigo_mp=None, codigo_bip=None, consulta_proyecto=None, dato_solicitado=dato,
            fuentes=["MP"], intenciones=[], institucion=institucion,
            motivo=("Falta un código de licitación, un código BIP o el nombre de una obra para buscar."
                    if necesita else "Sin identificador tras las aclaraciones: no hay nada que buscar."))

    if es_busqueda:
        intenciones = ["busqueda"]
    elif vida_fuerte or (vida_debil and not sin_codigo) or (vida_debil and buscable):
        intenciones.insert(0, "vida")
    if dato and "busqueda" not in intenciones:
        intenciones.append("dato")

    pesadas = {"vida", "revision", "riesgo", "presupuesto"} & set(intenciones)
    simulacion = (sin_codigo and not es_busqueda and pesadas <= {"riesgo", "presupuesto"} and bool(pesadas)
                  and (monto is not None or monto_uf is not None or (analisis_directo and not buscable)))
    if simulacion:
        condicion = "condicion_1_vida_proyecto"
        motivo = (f"{MOTIVO_SIMULACION_DIRECTA}: se simula presupuesto al presente, margen y riesgo con el "
                  "monto entregado sin abrir licitación." if monto is not None or monto_uf is not None else
                  f"{MOTIVO_SIMULACION_DIRECTA}, {MOTIVO_SIN_MONTO}: pide el presupuesto estimado al usuario "
                  "y simula con él.")
    elif pesadas:
        condicion = "condicion_1_vida_proyecto"
        motivo = {
            "riesgo": "Pide evaluar riesgo o conveniencia de ofertar: análisis completo (riesgo_hibrido_evaluar).",
            "presupuesto": "Pide actualizar o juzgar el presupuesto: análisis completo (presupuesto_actualizar).",
            "revision": "Pide revisar documentos de la licitación: revisión documental con verificación F4.",
            "vida": "Pide la historia o la vida completa del proyecto (BIP + Mercado Público + SEIA).",
        }[next(i for i in ("riesgo", "presupuesto", "revision", "vida") if i in pesadas)]
    elif "busqueda" in intenciones:
        condicion = "condicion_2_dato_especifico"
        motivo = "Pide buscar licitaciones por tema, lugar u organismo: búsqueda en Mercado Público."
    elif dato:
        condicion = "condicion_2_dato_especifico"
        motivo = f"Pide un dato puntual ({dato}) sin análisis: fast-path."
    elif codigo_mp:
        condicion = "condicion_2_dato_especifico"
        intenciones.append("dato")
        motivo = "Entrega un código de licitación sin pedir análisis: muestra la ficha (fast-path)."
    else:
        condicion = "condicion_1_vida_proyecto"
        intenciones.insert(0, "vida")
        motivo = ("Entrega un código BIP sin pedir un dato puntual: trazabilidad completa." if codigo_bip
                  else "Nombra una obra o proyecto sin pedir un dato puntual: historia completa (BIP + MP + SEIA).")

    if simulacion:
        fuentes: list[FuenteSugerida] = ["BIP"] if codigo_bip else []
    elif condicion == "condicion_1_vida_proyecto":
        fuentes = (["MP", "BIP", "SEIA"] if "vida" in intenciones
                   else (["MP", "BIP"] if codigo_bip else ["MP"]))
    else:
        fuentes = (["MP", "BIP"] if codigo_mp and codigo_bip else ["BIP"] if codigo_bip and not codigo_mp else ["MP"])

    # Búsqueda: el plan parte por licitaciones_buscar (sola en Condición 2; antes del análisis en la 1).
    buscar = sin_codigo and not simulacion and (
        es_busqueda or (bool(pesadas - {"vida"}) and (busqueda_obj or bool(_SIN_ELEGIR.search(norm)))))
    region = comprador = zona = None
    terminos: list[str] = []
    if buscar:
        region, comprador, terminos = _detectar_busqueda(norm, _norm(_recortar(partes[0])))
        zona = "chiloe" if re.search(r"\bchiloe\b", norm) else None
    elif simulacion:
        region = _detectar_region(norm)      # mercado_consultar compara en la región de la obra
    return DecisionRuta(
        condicion=condicion, necesita_aclaracion=False, pregunta_usuario=None, modo=modo,
        codigo_mp=codigo_mp, codigo_bip=codigo_bip, consulta_proyecto=consulta,
        dato_solicitado=dato if "dato" in intenciones else None, fuentes=fuentes, motivo=motivo,
        intenciones=intenciones, codigos_mp_adicionales=codigos[1:],
        codigos_mp=codigos if len(codigos) > 1 else None, monto_clp=monto, monto_uf=monto_uf, zona=zona,
        fecha_base=fecha_base, institucion=institucion, buscar_licitacion=buscar, region=region,
        comprador=comprador, terminos_busqueda=terminos or None)

def _detectar_institucion(texto_norm: str) -> str | None:
    """Institución para el semáforo M7 (solo se usa en la simulación sin licitación)."""
    if re.search(r"\b(mop|vialidad|obras publicas|direccion de arquitectura|obras hidraulicas)\b", texto_norm):
        return "MOP"
    if re.search(r"\bserviu\b", texto_norm):
        return "SERVIU"
    if re.search(r"\bminvu\b", texto_norm):
        return "MINVU Subsecretaría"
    if re.search(r"\b(municipalidad|municipio|municipal\w*|gore|gobierno regional|junji|secplan)\b", texto_norm):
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
    m = _RE_MONTO_PESOS.search(texto_norm)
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


def _detectar_region(texto_norm: str) -> str | None:
    return next((r for r in _REGIONES if r in texto_norm), None)


def _detectar_busqueda(texto_norm: str, institucion_txt: str) -> tuple[str | None, str | None, list[str]]:
    region = _detectar_region(texto_norm)
    comprador = next((c for c in _COMPRADORES if re.search(rf"\b{re.escape(c)}\b", texto_norm)), None)
    # Mismo tokenizador que los términos: «o'higgins» no debe dejar «higgins» como palabra (A02-08).
    quitar = set(_NO_TERMINO) | set(re.findall(r"[a-zñ0-9]+", region or "")) \
        | set(re.findall(r"[a-zñ0-9]+", comprador or "")) | {"chiloe", "constructora", "constructoras",
                                                             "empresa", "empresas"} \
        | set(_PALABRAS_VACIAS_CONSULTA) | {"o1", "o2", "lp", "le", "lq", "lr", "l1"}
    terminos = [w for w in re.findall(r"[a-zñ0-9]+", institucion_txt)
                if w not in quitar and len(w) >= 4]
    return region, comprador, terminos[:4]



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
    aclaraciones = normalizar_aclaraciones(aclaraciones)
    base = clasificar_rapido(prompt, aclaraciones)
    if cliente is None or "cliente" in base.intenciones:
        # El esquema del LLM solo conoce las dos condiciones: el análisis de cliente lo decide
        # siempre la regla, para que no se pierda el organismo ni el bucle de aclaración.
        return base

    n_aclaraciones = len(aclaraciones)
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
    completar = {k: getattr(base, k) for k in ("monto_clp", "institucion", "fecha_base")
                 if getattr(decision, k) is None and getattr(base, k) is not None}
    if decision.modo != MODO_DEFECTO:
        completar["modo"] = MODO_DEFECTO
    if not decision.intenciones and base.intenciones:
        completar["intenciones"] = base.intenciones
    # Nunca inventar códigos: solo valen los que están en el texto del usuario
    for k in ("codigo_mp", "codigo_bip"):
        if getattr(decision, k) and getattr(decision, k) != getattr(base, k):
            completar[k] = getattr(base, k)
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
    argumentos nunca llevan textos de relleno («<monto en pesos>») que rompan el esquema (A02-06)."""
    paso = {"herramienta": herramienta, "argumentos": argumentos or {}, "motivo": motivo}
    if si:
        paso["si"] = si
    if completar:
        paso["completar"] = completar
    return paso


_COMPLETAR_CODIGO = {"codigo": "código de la licitación elegida en licitaciones_buscar"}


def _paso_admisibilidad() -> dict:
    return _paso("oferta_revisar_admisibilidad",
                 "Checklist de garantías, anexos y causales de rechazo; si el usuario dio datos de "
                 "su oferta (monto y vencimiento de la garantía, anexos, total), pásalos en «oferta».",
                 {"oferta": None})


def _paso_buscar(ruta: DecisionRuta, motivo: str) -> dict:
    palabras = ruta.terminos_busqueda or ([ruta.consulta_proyecto] if ruta.consulta_proyecto else None)
    busqueda = {"estado": "publicada", "categoria": "obras", "region": ruta.region, "zona": ruta.zona,
                "comprador": ruta.comprador, "palabras": palabras, "max_resultados": 10}
    return _paso("licitaciones_buscar", motivo, {k: v for k, v in busqueda.items() if v is not None})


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
              si="Mercado Público o el BIP responden (si hay error de conexión, sigue sin historia y dilo)",
              completar=None if ruta.codigo_bip else {
                  "consulta": "código BIP que trae la ficha (licitacion_ver) o el nombre de la licitación"}),
        _paso("seia_expediente", "Hitos de la evaluación ambiental.",
              {"expediente": None},
              si="proyecto_historial trae un expediente SEIA guardado",
              completar={"expediente": "número de expediente que trae proyecto_historial"}),
        *([_paso("docs_mapa", "Ver qué es cada documento y sus secciones.", {"doc_id": None},
                 si="hay documentos adjuntos"),
           _paso("docs_temas", "Ubicar las cláusulas críticas sin leer los documentos enteros.",
                 {"temas": [], "fragmentos_por_tema": 2}, si="hay documentos adjuntos"),
           _paso("docs_buscar", "Revisar bases, EETT, itemizado y láminas contra lo que pidió el usuario; "
                 "resolver cada candidato con hallazgo_registrar (F4, cita textual) o candidato_descartar.",
                 {"consulta": None, "doc_id": None, "max_resultados": 10},
                 completar={"consulta": "tema que pidió revisar el usuario"})]
          if "revision" in ruta.intenciones else []),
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


def _plan_cliente(ruta: DecisionRuta, base: dict) -> dict:
    """Análisis de cliente: identificar, universo, historial, métricas y patrones verificados."""
    if not (ruta.cliente or ruta.codigo_mp):
        return {**base, "accion": "sin_entender", "pasos": [], "modulos_conectados": [],
                "modulos_desconectados": [],
                "nota": ("Tras las aclaraciones no hay un organismo comprador: explica que sirve su nombre "
                         "(ej. Municipalidad de Castro) o el código de una de sus licitaciones.")}
    return {
        **base,
        "accion": "analisis_cliente",
        "pasos": [_paso("cliente_analizar",
                        "Identificar al organismo comprador en Mercado Público (y su nombre en el BIP). Si "
                        "estado es «ambiguo», muestra los candidatos al usuario y vuelve a llamar con "
                        "comprador_id = el id que elija; no elijas por él.",
                        {"nombre": ruta.cliente, "codigo_mp": ruta.codigo_mp, "region": ruta.region,
                         "comprador_id": None},
                        completar={"comprador_id": "solo tras una respuesta «ambiguo»: id elegido por el usuario"}),
                  _paso("cliente_patrones_registrar",
                        "Con las métricas y señales de cliente_analizar, redactar los patrones del cliente y "
                        "registrarlos: la herramienta verifica cifras, códigos y juicios contra las métricas.",
                        {"ids": None, "metricas_id": None, "patrones": None, "sintesis": None},
                        si="cliente_analizar devolvió métricas (etapa «metricas»)",
                        completar={"ids": "identidad.ids de cliente_analizar",
                                   "metricas_id": "metricas_id de cliente_analizar",
                                   "patrones": "hasta 8 {tema, afirmacion, cifras, codigos}",
                                   "sintesis": "cierre breve; aquí, y solo aquí, un juicio global"})],
        "modulos_conectados": ["identificacion_cliente", "universo_licitaciones", "historial_licitaciones",
                               "metricas_cliente", "patrones_llm"],
        "modulos_desconectados": [],
        "nota": ("Análisis de cliente (5 etapas): identifica al organismo, reúne sus licitaciones de obras de "
                 "5 años (Mercado Público y BIP), descarga en segundo plano el historial de cada una, calcula "
                 "métricas con n y códigos, y la IA redacta los patrones, que cliente_patrones_registrar "
                 "verifica. Si universo.avance.completo es false, vuelve a llamar cliente_analizar con los "
                 "mismos argumentos. Mientras baja el historial solo hay avance; al llegar a la muestra salen "
                 "métricas PRELIMINARES (cobertura n de N) y los patrones también lo son. Presenta solo los "
                 "patrones aceptados; no inventes cifras ni juicios."),
    }


def plan_ejecucion(ruta: DecisionRuta) -> dict:
    """Traduce la `DecisionRuta` en pasos concretos (con argumentos) para el conector MCP."""
    plan = _plan_ejecucion(ruta)
    if ruta.codigos_mp and len(ruta.codigos_mp) > 1:
        plan["aviso"] = (f"El pedido nombra {len(ruta.codigos_mp)} licitaciones "
                         f"({', '.join(ruta.codigos_mp)}); el plan revisa {ruta.codigo_mp}. Repite los "
                         "pasos para cada una si el usuario quiere compararlas (A02-04).")
    return plan


def _plan_ejecucion(ruta: DecisionRuta) -> dict:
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

    if "cliente" in ruta.intenciones:
        return _plan_cliente(ruta, base)

    if ruta.condicion == "condicion_2_dato_especifico":
        pasos = []
        sin_ancla = not (ruta.codigo_mp or ruta.codigo_bip or ruta.consulta_proyecto or ruta.buscar_licitacion)
        if sin_ancla:
            return {
                **base,
                "accion": "sin_entender",
                "pasos": [_paso("casos_listar", "Mostrar las licitaciones ya descargadas, por si el usuario "
                                "se refiere a una de ellas.")],
                "modulos_conectados": [],
                "modulos_desconectados": [],
                "nota": ("Tras las aclaraciones no hay código de licitación, código BIP ni nombre de obra: "
                         "explica qué datos sirven (ej. 1234-56-LP25, BIP 30123456 o el nombre de la obra) "
                         "y no inventes una licitación."),
            }
        if ruta.buscar_licitacion:
            pasos = [_paso_buscar(ruta, "Buscar licitaciones que calcen con el pedido y mostrarlas en lista "
                                        "(nombre, código, organismo, cierre y monto). No abras ninguna salvo "
                                        "que el usuario la elija.")]
        elif ruta.codigo_mp:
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
        elif ruta.dato_solicitado and not ruta.codigo_bip:
            elegido = None
            pasos = [
                _paso("licitaciones_buscar", "Encontrar la licitación por su nombre; si hay varias, "
                      "pregunta al usuario cuál.", {"palabras": [ruta.consulta_proyecto], "estado": "todas",
                                                    "max_resultados": 10}),
                _paso("licitacion_descargar", "Traer ficha pública y OCDS de la elegida.", {"codigo": elegido},
                      completar=_COMPLETAR_CODIGO),
                _paso("caso_abrir", "Indexar foto local y exponer secciones.",
                      {"codigo": elegido, "modo": MODO_DEFECTO}, completar=_COMPLETAR_CODIGO),
                _paso("licitacion_ver", f"Leer dato puntual ({ruta.dato_solicitado}).",
                      {"seccion": _SECCION_POR_DATO.get(ruta.dato_solicitado, "todo")}),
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

    # Simulación directa con monto (constructora sin código MP todavía)
    if not ruta.codigo_mp and not ruta.buscar_licitacion and (
            ruta.monto_clp is not None or ruta.monto_uf is not None
            or ruta.motivo.startswith(MOTIVO_SIMULACION_DIRECTA)):
        if ruta.monto_clp is None and ruta.monto_uf is None and MOTIVO_SIN_MONTO not in ruta.motivo:
            # Sin monto no hay simulación: se pregunta en vez de llenar el argumento con relleno.
            return {
                **base,
                "accion": "preguntar_usuario",
                "pregunta": ("¿Cuál es el presupuesto estimado de la obra (en pesos o UF)? Con eso "
                             "simulo el presupuesto al presente y el riesgo de ofertar."),
                "pasos": [],
                "modulos_conectados": [],
                "modulos_desconectados": [],
            }
        monto = ruta.monto_clp
        completar_monto = None
        if monto is None and ruta.monto_uf is None:
            completar_monto = {"monto_clp": "presupuesto estimado de la obra en pesos: pídeselo al usuario"}
        elif monto is None:
            completar_monto = {"monto_clp": f"{ruta.monto_uf:g} UF × valor de la UF del día que trae "
                                            "mercado_consultar (macro), en pesos"}
        pasos = []
        if ruta.monto_uf is not None and monto is None:
            # La UF del día viene de mercado_consultar: va primero para convertir el monto.
            pasos.append(_paso("mercado_consultar", "Traer la UF del día para convertir el monto a pesos "
                               "(y comparar con obras parecidas adjudicadas hace poco).",
                               {"comprador": None, "region": ruta.region}))
        if ruta.codigo_bip:
            pasos.append(_paso("proyecto_historial", "Antecedentes del proyecto en el BIP.",
                               {"consulta": ruta.codigo_bip}))
        pasos += [
            _paso("presupuesto_actualizar",
                  "Traer el presupuesto al presente con INE IPMIC, sensibilidad por rezago y estrés.",
                  {"monto_clp": monto, "fecha_base": ruta.fecha_base, "division": None},
                  si=("pon en fecha_base el mes de los precios si el usuario lo dio (AAAA-MM); con "
                      "null se supone un rezago de 12 meses y la respuesta lo marca como supuesto"),
                  completar=completar_monto),
            _paso("riesgo_hibrido_evaluar",
                  "Semáforo de desierta, Monte Carlo de margen, valor esperado y matriz de riesgo.",
                  {"monto_clp": monto, "fecha_base": ruta.fecha_base,
                   "institucion": ruta.institucion, "division": None},
                  completar=completar_monto),
        ]
        if not (ruta.monto_uf is not None and monto is None):
            pasos.append(_paso("mercado_consultar", "Comparar con obras parecidas adjudicadas hace poco (usa red).",
                               {"comprador": None, "region": ruta.region},
                               si="la constructora quiere comparar con el mercado"))
        return {
            **base,
            "accion": "output_1_simulacion_ofertante",
            "preguntar_antes": [],
            "pasos": pasos,
            "modulos_conectados": MODULOS_CONDICION_1,
            "modulos_desconectados": [],
            "nota": ("Simulación directa para constructora: los cálculos con monto directo dejan "
                     "calculo_id solo si hay una licitación abierta; si no, cita las cifras tal como "
                     "las devuelve la herramienta. " + NOTA_CIFRAS_CONDICION_1),
        }

    # Condición 1 con licitación: primero la licitación, después la historia y el riesgo
    if ruta.codigo_mp:
        pasos = _pasos_caso(ruta, ruta.codigo_mp)
    elif ruta.buscar_licitacion:
        pasos = [_paso_buscar(ruta, "Encontrar obras publicadas que calcen con el pedido. Descarta las que "
                                    "el aviso marca sin el término en el nombre si no son lo pedido; muestra "
                                    "la lista y elige con el usuario (o la primera pertinente si pidió cualquiera).")]
        pasos += _pasos_caso(ruta, None)
    else:
        pasos = [
            _paso("proyecto_historial", "Reconstruir línea de tiempo BIP + licitaciones MP + SEIA.",
                  {"consulta": ruta.codigo_bip or ruta.consulta_proyecto}),
            _paso("licitaciones_buscar", "Encontrar la licitación vigente o la última del proyecto.",
                  {"palabras": [ruta.consulta_proyecto] if ruta.consulta_proyecto else None, "estado": "todas"},
                  si="proyecto_historial no trae el código de la licitación que interesa",
                  completar={"palabras": "nombre de la obra y sinónimos (ajusta con lo que trae "
                                         "proyecto_historial)"}),
        ]
        pasos += [p for p in _pasos_caso(ruta, None) if p["herramienta"] != "proyecto_historial"]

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
