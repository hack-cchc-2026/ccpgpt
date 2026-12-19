"""Servidor MCP de ccpgpt: la IA de la persona (Claude, ChatGPT/Codex, Copilot…) usa sus
propias cuentas y este servidor le da las herramientas del harness, con F4 incluido.

Uso: .venv/bin/python -m conector            (stdio, como lo lanzan las apps de IA)

stdout es el canal del protocolo: nada de print aquí; los registros van a stderr.
"""
import asyncio
import json
import logging
import sys
import traceback

import mcp.types as t
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from agente.ciclo import ErrorHerramienta
from agente.contexto.armado import SYSTEM_COMUN, herramientas_disponibles
from conector.sesion import MODOS, ErrorConector, Sesion

log = logging.getLogger("ccpgpt.conector")

INSTRUCCIONES = SYSTEM_COMUN + """
Cómo trabajar con este conector:
- licitaciones_buscar busca en Mercado Público (estado, región, comunas, tipo, texto).
  licitacion_descargar baja la ficha y los datos de una licitación por su código.
- casos_listar muestra las licitaciones descargadas. caso_abrir prepara una (índice local,
  reglas y candidatos) y entrega la ficha, los documentos y los candidatos. Pregunta al
  usuario si revisa como mandante (quien publica) u ofertante (quien postula) si no lo dijo.
- Las demás herramientas trabajan sobre la licitación abierta.
- hallazgo_registrar verifica cada cita contra el documento: si la rechaza, lee el mensaje,
  vuelve a leer la página y corrige. Nunca inventes una cita para que pase.
- Al terminar, usa hallazgos_ver y entrega un resumen corto al usuario.
"""

_OBJ = {"type": "object", "additionalProperties": False}
PROPIAS = [
    {"name": "casos_listar",
     "description": "Lista las licitaciones ya descargadas (con licitacion_descargar o el extractor): "
                    "código, nombre, documentos, estado de los adjuntos y hallazgos ya "
                    "registrados. No usa la red. Úsala primero para saber qué se puede revisar.",
     "inputSchema": {**_OBJ, "properties": {}, "required": []},
     "annotations": {"readOnlyHint": True}},
    {"name": "caso_abrir",
     "description": "Abre una licitación para revisarla: la indexa si hace falta (texto por "
                    "página, OCR de escaneados, borrado de datos personales), corre las reglas "
                    "y devuelve ficha, documentos, candidatos e instrucciones del modo. Las "
                    "demás herramientas trabajan sobre la licitación abierta. Si no está "
                    "descargada, usa antes licitacion_descargar.",
     "inputSchema": {**_OBJ, "properties": {
         "codigo": {"type": "string", "description": "Código de Mercado Público, ej. 6-36-LP26."},
         "modo": {"type": "string", "enum": list(MODOS),
                  "description": "mandante: quien publica. ofertante: quien evalúa postular."}},
         "required": ["codigo", "modo"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}},
    {"name": "licitaciones_buscar",
     "description": "Busca licitaciones en el buscador público de Mercado Público. Filtra por "
                    "estado (por defecto publicada, es decir abierta), región, comunas, tipo y "
                    "texto. El buscador no filtra por comuna: con comunas se busca cada una "
                    "como texto y solo deja las que la nombran (en el nombre, la descripción o "
                    "el organismo). Para Chiloé usa zona='chiloe'. Para obras, agrega en "
                    "texto palabras como construcción, mejoramiento, conservación u obra. "
                    "Devuelve código, nombre, organismo, monto, fechas, compras y reclamos por "
                    "pago del organismo en 12 meses. Solo lee; tarda unos segundos por página.",
     "inputSchema": {**_OBJ, "properties": {
         "texto": {"type": ["string", "null"], "description": "Palabras a buscar."},
         "region": {"type": ["string", "null"],
                    "description": "Nombre de la región (ej. Los Lagos) o su número."},
         "comunas": {"type": ["array", "null"], "items": {"type": "string"}},
         "zona": {"type": ["string", "null"], "enum": ["chiloe", None],
                  "description": "Atajo a las comunas de la zona."},
         "estado": {"type": ["string", "null"], "enum": ["publicada", "cerrada", "desierta",
                                                          "adjudicada", "revocada", "suspendida",
                                                          "todas", None]},
         "tipo": {"type": ["string", "null"], "description": "L1, LE, LP, LQ, LR, LS, O1…"},
         "orden": {"type": ["string", "null"],
                   "enum": ["cierre", "relevancia", "monto_mayor", "monto_menor", None]},
         "max_resultados": {"type": ["integer", "null"], "description": "1 a 100, por defecto 20."}},
         "required": []},
     "annotations": {"readOnlyHint": True, "openWorldHint": True}},
    {"name": "licitacion_descargar",
     "description": "Descarga de Mercado Público la ficha pública y los datos OCDS de una "
                    "licitación por su código y la deja lista para caso_abrir (unos 2 s). Trae "
                    "montos, fechas, criterios, garantías y condiciones, y marca discrepancias "
                    "entre fuentes. Los adjuntos (bases, EETT) piden CAPTCHA: no se bajan aquí.",
     "inputSchema": {**_OBJ, "properties": {
         "codigo": {"type": "string", "description": "Código, ej. 6-36-LP26."}},
         "required": ["codigo"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
                     "openWorldHint": True}},
    {"name": "hallazgos_ver",
     "description": "Muestra los hallazgos registrados (todos pendientes de aprobación humana) "
                    "y el estado de los candidatos de la licitación abierta. Úsala al terminar "
                    "para armar el resumen.",
     "inputSchema": {**_OBJ, "properties": {}, "required": []},
     "annotations": {"readOnlyHint": True}},
]
ESCRIBEN = {"hallazgo_registrar", "candidato_descartar"}


def catalogo() -> list[t.Tool]:
    del_harness = [{"name": h["name"], "description": h["description"],
                    "inputSchema": h["input_schema"],
                    "annotations": ({"readOnlyHint": False, "destructiveHint": False}
                                    if h["name"] in ESCRIBEN else {"readOnlyHint": True})}
                   for h in herramientas_disponibles()]
    return [t.Tool.model_validate(x) for x in PROPIAS + del_harness]


def ejecutar(sesion: Sesion, nombre: str, args: dict) -> tuple[str, bool]:
    """Devuelve (texto, es_error). Nunca lanza: un error vuelve a la IA como texto."""
    try:
        if nombre == "casos_listar":
            return json.dumps(sesion.listar(), ensure_ascii=False), False
        if nombre == "caso_abrir":
            return json.dumps(sesion.abrir(args.get("codigo", ""), args.get("modo", "")),
                              ensure_ascii=False), False
        if nombre == "licitaciones_buscar":
            return json.dumps(sesion.buscar(args), ensure_ascii=False), False
        if nombre == "licitacion_descargar":
            return json.dumps(sesion.descargar(args.get("codigo", "")), ensure_ascii=False), False
        if nombre == "hallazgos_ver":
            return json.dumps(sesion.revision(), ensure_ascii=False), False
        return sesion.herramientas()(nombre, args), False
    except (ErrorHerramienta, ErrorConector) as e:
        return str(e), True
    except Exception:
        log.error("error interno en %s:\n%s", nombre, traceback.format_exc())
        return (f"{nombre} tuvo un error interno y no respondió. No es un problema de tu "
                "llamada: no la repitas igual; sigue con otra herramienta."), True


def crear_servidor(sesion: Sesion) -> Server:
    async def listar(ctx, params):
        return t.ListToolsResult(tools=catalogo())

    async def llamar(ctx, params):
        texto, error = await asyncio.to_thread(ejecutar, sesion, params.name,
                                               params.arguments or {})
        return t.CallToolResult(content=[t.TextContent(type="text", text=texto)], is_error=error)

    return Server("ccpgpt", version="0.1.0", title="ccpgpt · revisor de licitaciones",
                  instructions=INSTRUCCIONES, on_list_tools=listar, on_call_tool=llamar)


async def _main():
    servidor = crear_servidor(Sesion())
    async with stdio_server() as (lectura, escritura):
        await servidor.run(lectura, escritura, servidor.create_initialization_options())


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
