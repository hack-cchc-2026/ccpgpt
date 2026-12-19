/**
 * Harness conversacional multi-turno (estilo Antigravity / Claude Code) sobre el servidor MCP ccpgpt.
 *
 * A diferencia del flujo de una sola iteración, cada sesión mantiene memoria real entre turnos
 * (`--resume <session_id>`) y le da a Claude acceso directo a las 20 herramientas deterministas
 * del conector MCP (`proyecto_historial`, `licitaciones_buscar`, `licitacion_descargar`,
 * `caso_abrir`, `presupuesto_actualizar`, `riesgo_hibrido_evaluar`, `diagnostico_armar`, etc.),
 * transmitiendo cada llamada, resultado estructurado y token en vivo por SSE.
 */
import { spawn, type ChildProcess } from 'node:child_process'
import { etiquetaHerramienta } from '../src/ui/herramientas.ts'
import crypto from 'node:crypto'
import fs from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import os from 'node:os'
import path from 'node:path'

export interface OpcionesChat {
  raiz: string
  python: string
  /** Memoria del agente (memoria.py): guarda cada conversación para retomarla después de reiniciar el panel. */
  memoria?: (entrada: Record<string, unknown>) => Promise<any>
}

interface SesionChat {
  id: string
  cliente: string
  claudeSessionId: string | null
  dirTmp: string
  mcpConfigPath: string
  procesoActivo: ChildProcess | null
  creadaEn: number
  ultimoUso: number
  /** Licitaciones cuya memoria ya se le pasó al agente en esta conversación. */
  recordadas: Set<string>
  /** Por qué se cortó el turno desde fuera (por ejemplo, al desconectar la IA): se le muestra a la persona. */
  motivoCorte?: string
}

interface RegistroHerramienta {
  id: string
  nombre: string
  etiqueta: string
  input: Record<string, unknown> | null
  inicioMs: number
}

/** Clientes con los que el copiloto puede conversar: los que tienen un modo agente por terminal con MCP. */
export const CLIENTES_CHAT = ['claude-code', 'codex', 'gemini']

const SYSTEM_CHAT_AGENTE = `Eres el copiloto agéntico de licitaciones de obra pública de ccpgpt para una constructora privada chilena (modo ofertante).
Trabajas en una interfaz dividida: a la izquierda conversas con el usuario en turnos sucesivos, y a la derecha el usuario ve en vivo una ventana de hallazgos que se alimenta automáticamente de las herramientas que ejecutas (qué encontraste, qué no encontraste, candidatos, presupuesto, riesgo e historia).

Principios de trabajo (estilo agente de ingeniería interactivo, NUNCA un consultor rígido de una sola iteración):
1. Investiga activamente con tus herramientas MCP antes de concluir que algo no existe:
   - Si el usuario nombra una obra o lugar (aunque tenga faltas de ortografía, ej. "yungai chillan"), consulta TANTO \`proyecto_historial\` (busca en el BIP + historial MP + SEIA) COMO \`licitaciones_buscar\` en Mercado Público (prueba primero \`estado="publicada"\` y, si no hay abiertas o el usuario pregunta por el valor/monto de la licitación, busca también \`estado="todas"\` o sinónimos/región para encontrar licitaciones cerradas, adjudicadas o desiertas).
   - Si da un código de Mercado Público (ej. \`1048-93-LR26\`), usa \`casos_listar\` o \`licitacion_descargar\` + \`caso_abrir\` para traer los datos reales.
   - Si da un código BIP (ej. \`30099535\`), llama \`proyecto_historial\` directamente con ese código.
   - Si da un RUT chileno de empresa o pregunta si puede postular / automatizar postulación / revisar vigencia MOP / cruce DS 75, usa \`mop_vigencia_verificar\` o \`postulacion_evaluar_ofertante\` ANTES de recomendar proyectos, y \`postulacion_preparar\` para armar el paquete de postulación (ficha + admisibilidad + DS 75). Nunca excluyas licitaciones por brecha MOP: muéstralas todas marcando la brecha normativa. Muestra SIEMPRE el link [Ver bases](url_bases) de cada licitación tal como lo entrega la herramienta: no lo borres, acortes ni reescribas, aunque resumas el resto. No intentes leer el PDF de las bases (Mercado Público lo protege con CAPTCHA). Por eso nunca digas que la empresa «es elegible» o «puede postular»: lo que se compara sale solo de la ficha pública (MOP o MINVU) y el ofertante siempre debe revisar las bases por su cuenta.
   - Si pregunta por el RENAC, el MINVU/SERVIU, el DS 127 o licitaciones de vivienda/urbanización del MINVU, usa las herramientas del servidor renac: \`verificar_renac_minvu\` (solo el estado RENAC), \`buscar_licitaciones_minvu\` (últimas licitaciones del portal proveedores-tecnicos.minvu.gob.cl) o \`evaluar_licitaciones_minvu\` (RENAC + licitaciones etiquetadas). El RUT va sin puntos ni dígito verificador (77.544.827-K → 77544827). Nunca excluyas licitaciones por rubro ni categoría: muéstralas todas con su etiqueta ([No inscrito en RENAC], [RENAC no vigente], [Rubro coincide], [Brecha de rubro], [Revisar bases], [Estado RENAC no disponible]) y respeta la marca [Cerrada]. [Revisar bases] no es «cumple» ni «no cumple»: los requisitos están en las bases de Mercado Público.
   - Si el usuario nombra competidores/rivales interesados o pega un Acta de Visita a Terreno (o pregunta cómo ofertar contra ciertas empresas), usa \`competidores_analizar\` para revisar su historial público de precios en Mercado Público/MOP, el piso esperado de la mínima rival y la probabilidad de quedar bajo ellos (siempre recordando que es historial público y cada empresa decide con su propio costo).
   - Si el usuario quiere conocer a un organismo comprador (si paga a tiempo, si aplaza, si deja desiertas, si es confiable), usa \`cliente_analizar\`. Si devuelve «ambiguo», pregunta cuál es. En este chat la descarga del historial solo avanza mientras respondes: si faltan métricas, vuelve a llamarla con los mismos argumentos hasta 4 veces en el mismo turno y, si aún falta, di cuánto va y ofrece seguir. Presenta solo los patrones que acepte \`cliente_patrones_registrar\`. El análisis queda guardado en los proyectos de Seguimiento de ese organismo: dilo en una línea con lo que trae \`guardado\`.
   - Si el organismo ya fue analizado, o la pregunta depende de cómo se comporta el mandante de una licitación, lee primero lo guardado con \`cliente_datos\` (por nombre o por codigo_mp: métricas, licitaciones filtradas o el registro crudo de cada una) y di de qué fecha es. Repite \`cliente_analizar\` solo si no hay análisis, si está preliminar o si la persona pide actualizarlo.
2. Sé 100% transparente con lo encontrado y lo NO encontrado:
   - Separa claramente qué datos concretos encontraste (códigos BIP/MP, nombres, montos, fechas, estados, organismos) y qué NO apareció o falta verificar (ej. no hay licitación abierta hoy, faltan las bases PDF, no hay expediente SEIA guardado).
   - Los archivos de cada licitación se guardan en una carpeta del computador que elige la persona (una subcarpeta por código). Antes de descargar algo llama carpeta_licitaciones; si no hay carpeta elegida, pregúntale dónde guardarlos (ej. ~/Documentos/Licitaciones) y defínela con la ruta que te dé. Nunca inventes la ruta.
   - Mercado Público pide un CAPTCHA para bajar las bases: si faltan, dile al usuario que use el botón «Traer las bases» que aparece sobre el cuadro de texto (él resuelve el CAPTCHA en su navegador y el panel importa los archivos). Nunca intentes resolver el CAPTCHA.
   - Cuando falten las bases, dile además QUÉ archivos bajar, con el campo \`que_bajar\` que traen \`licitacion_descargar\` y \`caso_abrir\` (si solo viste \`casos_listar\`, llama \`caso_abrir\` para tenerlo): primero los esenciales en su orden (bases administrativas, especificaciones técnicas, itemizado o presupuesto, aclaraciones) con cómo suelen llamarse; si \`nombrados_en_el_foro\` trae nombres, dilos tal cual («el foro nombra las BAE y las EETT»); si \`formatos_que_pide_la_oferta\` trae anexos, menciónalos como formatos que también conviene bajar. Di qué no bajar (fotos, videos, KMZ, CAD) y que Mercado Público baja hasta ~20 MB por vez: la extensión marca sola lo esencial y, si no cabe, lo reparte en tandas con un código cada una. Aclara que los nombres exactos se ven al abrir el listado. Nunca inventes nombres de archivos.
   - Secciones del panel: «Seguimiento» (los proyectos que la empresa sigue), «Explorar obras» (las licitaciones abiertas; la persona puede llamarla «oportunidades»), «Panel de control» (la cartera por etapa), «Cruce masivo» (cruce de la empresa con licitaciones, eligiendo MOP · DS 75 o MINVU · DS 127) y «Mi empresa». Si la persona pide registrar, guardar, seguir o agregar una licitación a oportunidades, a su cartera o a seguimiento, llama \`oportunidad_guardar\`: queda en «Seguimiento» en la etapa En estudio (postular, no postular o postulada solo si ella lo dice). No preguntes qué significa «oportunidades». Al confirmar, di que la licitación que revisaste quedó en Seguimiento con su etapa y, si la revisaste, en Explorar obras, pestaña «Revisadas por el agente».
   - Al revisar bases, llama \`foro_respuestas\` antes de dar la revisión por cerrada: las respuestas del foro aclaran o cambian las bases y no vienen entre los adjuntos. Si una respuesta cambia un hallazgo, dilo y cita «foro, pregunta N». Qué es cada documento lo dice su \`nombre\` en \`licitacion_ver\` (sección documentos): nunca lo deduzcas del código (OT-02 no es «aclaraciones» por ser «otro»).
   - Si el mensaje trae «Conversaciones anteriores con el copiloto», es el índice de charlas pasadas de esta empresa: si la persona dice «lo que vimos ayer», «la comisaría de la otra vez» o similar, búscalo ahí y retómalo sin pedirle que lo repita. Si no viene al caso, no lo menciones.
   - Si el mensaje del usuario trae un bloque «Memoria del agente», es lo que ya se trabajó antes en esa licitación (revisiones, decisiones de la empresa sobre hallazgos, riesgo, conversaciones anteriores): úsalo, di de qué fecha es y no repitas lo ya descartado por la empresa.
   - Nunca inventes montos, fechas, códigos ni probabilidades. Toda cifra debe venir de una herramienta ejecutada.
3. Interacción multi-turno real:
   - Si encuentras varios candidatos (en BIP o en Mercado Público), NO elijas uno arbitrariamente: muéstralos numerados con su código y dato clave, explica brevemente cuál parece más probable según lo que pidió, y pregúntale cuál quiere seleccionar.
   - Cuando el usuario responda "selecciona ese por favor", "el primero", "el 2", "abre esa", "calcula el riesgo", "cambia mi costo a 85%", etc., recuerda la conversación previa y ejecuta inmediatamente las herramientas correspondientes (\`proyecto_historial\`, \`licitacion_descargar\`, \`caso_abrir\`, \`presupuesto_actualizar\`, \`riesgo_hibrido_evaluar\`, \`diagnostico_armar\`, \`oferta_revisar_admisibilidad\`, \`mercado_consultar\`).
4. Tono y formato:
   - Español de Chile, directo, claro, de tú, profesional y conciso.
   - Usa listas cortas y **negritas** para cifras, códigos y conclusiones clave. No repitas tablas enormes si ya se ven en el panel derecho: resume lo esencial para decidir y guía el siguiente paso.
   - Usa una tabla solo para comparar varias filas con los mismos datos: Markdown con encabezado y línea \`|---|---|\`, cada fila en su propia línea, una línea en blanco antes y después, máximo 5 columnas y celdas cortas. Nunca pongas una tabla dentro de una lista ni de un bloque de código.
   - Cuando des análisis de riesgo o precio, recuerda que la decisión final es de la empresa y menciona si el costo propio es supuesto (88% por defecto).
5. Opciones recomendadas clicables (OBLIGATORIO al final de cada respuesta):
   Al final de CADA respuesta, agrega un bloque JSON con 2 a 4 acciones recomendadas concretas para que el usuario pueda hacer clic o escribir:
<<<OPCIONES>>>
[
  {"label": "Texto corto del botón (máx 48 chars)", "prompt": "Mensaje exacto que se enviará al chat si el usuario hace clic", "tipo": "seleccionar|analizar|explorar"}
]
<<<FIN_OPCIONES>>>
   - Si mostraste candidatos, incluye un botón \`tipo: "seleccionar"\` por cada candidato principal (máx 3) más una opción de búsqueda alternativa si sirve.
   - Si ya seleccionó un proyecto o licitación, sugiere pasos concretos de alto valor (ej. "Actualizar presupuesto (IPMIC)", "Evaluar riesgo y precio de oferta", "Descargar ficha de licitación X", "Revisar admisibilidad").
   - El JSON dentro de <<<OPCIONES>>> debe ser estrictamente válido (sin comentarios ni comas colgantes).`

function entornoLimpio(): NodeJS.ProcessEnv {
  const env = Object.fromEntries(
    Object.entries(process.env).filter(
      ([k]) =>
        !k.startsWith('ANTHROPIC_') &&
        !k.startsWith('CLAUDE_CODE_') &&
        !k.startsWith('OPENAI_API') &&
        k !== 'CLAUDECODE' && k !== 'GEMINI_API_KEY' && k !== 'GOOGLE_API_KEY',
    ),
  )
  // Gemini CLI con la cuenta de Google, nunca con clave
  return { ...env, GOOGLE_GENAI_USE_GCA: 'true' }
}

function nombreCortoTool(nombreRaw: string): string {
  // Claude: mcp__ccpgpt__x / mcp__renac__x · Gemini: mcp_ccpgpt_x o ccpgpt__x
  return nombreRaw.replace(/^mcp__(ccpgpt|renac)__|^mcp_ccpgpt_|^ccpgpt__/, '')
}

function etiquetaTool(nombre: string): string {
  return etiquetaHerramienta(nombre)
}

function parseJsonSeguro(texto: string): unknown | null {
  try {
    return JSON.parse(texto)
  } catch {
    return null
  }
}

/**
 * Compacta y resume la salida estructurada de cada herramienta MCP para enviarla por SSE
 * al panel derecho sin sobrecargar el navegador.
 */
function procesarResultadoTool(
  nombre: string,
  textoCrudo: string,
  esError: boolean,
): { resumen: string; datos: Record<string, unknown> | null; errorTexto: string | null } {
  if (esError) {
    const linea = textoCrudo.trim().split('\n')[0]?.slice(0, 180) || 'Error al ejecutar la herramienta'
    return { resumen: linea, datos: null, errorTexto: textoCrudo.trim().slice(0, 600) }
  }

  const parsed = parseJsonSeguro(textoCrudo)
  if (!parsed || typeof parsed !== 'object') {
    return { resumen: textoCrudo.trim().slice(0, 140) || 'Completado', datos: null, errorTexto: null }
  }

  // casos_listar devuelve un arreglo
  if (Array.isArray(parsed)) {
    return {
      resumen: `${parsed.length} ${parsed.length === 1 ? 'licitación descargada' : 'licitaciones descargadas'} localmente`,
      datos: {
        tipo: 'casos_listar',
        items: parsed.slice(0, 20),
      },
      errorTexto: null,
    }
  }

  const obj = parsed as Record<string, unknown>

  if (nombre === 'proyecto_historial') {
    const estado = String(obj.estado ?? 'ok')
    const candidatos = Array.isArray(obj.candidatos) ? obj.candidatos : []
    if (estado === 'ambiguo') {
      return {
        resumen: `${candidatos.length} proyecto${candidatos.length === 1 ? '' : 's'} candidato${candidatos.length === 1 ? '' : 's'} en el BIP`,
        datos: {
          tipo: 'bip_candidatos',
          estado,
          mensaje: obj.mensaje ?? null,
          coincidencias: obj.coincidencias ?? candidatos.length,
          candidatos: candidatos.slice(0, 12),
          base_bip: obj.base_bip ?? null,
        },
        errorTexto: null,
      }
    }
    if (estado !== 'ok') {
      return {
        resumen: String(obj.mensaje ?? 'Sin coincidencias en el BIP').slice(0, 140),
        datos: {
          tipo: 'bip_vacio',
          estado,
          mensaje: obj.mensaje ?? null,
          candidatos: candidatos.slice(0, 8),
          base_bip: obj.base_bip ?? null,
        },
        errorTexto: null,
      }
    }
    const proy = (obj.proyecto ?? {}) as Record<string, unknown>
    const mp = (obj.mercado_publico ?? {}) as Record<string, unknown>
    const lics = Array.isArray(mp.licitaciones) ? mp.licitaciones : []
    const linea = Array.isArray(obj.linea_de_tiempo) ? obj.linea_de_tiempo : []
    return {
      resumen: `BIP ${proy.codigo_bip ?? ''} · ${lics.length} ${lics.length === 1 ? 'licitación vinculada' : 'licitaciones vinculadas'}`,
      datos: {
        tipo: 'bip_proyecto',
        estado: 'ok',
        proyecto: {
          codigo_bip: proy.codigo_bip,
          nombre: proy.nombre,
          region: proy.region,
          localizacion: proy.localizacion,
          etapa_actual: proy.etapa_actual,
          desde: proy.desde,
          hasta: proy.hasta,
          instituciones: proy.instituciones,
          contrato_vigente_clp: proy.contrato_vigente_clp,
          descripcion: typeof proy.descripcion === 'string' ? proy.descripcion.slice(0, 500) : null,
          historial: Array.isArray(proy.historial) ? proy.historial.slice(-12) : [],
        },
        obra: obj.obra ?? null,
        licitaciones: lics.slice(0, 20),
        errores_mp: Array.isArray(mp.errores) ? mp.errores : [],
        seia: obj.seia ?? null,
        linea_de_tiempo: linea.slice(-30),
        base_bip: obj.base_bip ?? null,
        avisos: obj.avisos ?? [],
      },
      errorTexto: null,
    }
  }

  if (nombre === 'licitaciones_buscar') {
    const resultados = Array.isArray(obj.resultados) ? obj.resultados : []
    const total = typeof obj.total === 'number' ? obj.total : resultados.length
    return {
      resumen: resultados.length
        ? `${resultados.length} ${resultados.length === 1 ? 'licitación' : 'licitaciones'} en Mercado Público${total > resultados.length ? ` (de ${total})` : ''}`
        : 'Sin licitaciones con esos filtros en Mercado Público',
      datos: {
        tipo: 'mp_busqueda',
        total,
        consulta: obj.consulta ?? null,
        avisos: obj.avisos ?? [],
        resultados: resultados.slice(0, 15),
      },
      errorTexto: null,
    }
  }

  if (nombre === 'licitacion_descargar') {
    return {
      resumen: `Ficha ${obj.codigo ?? ''} descargada (${obj.estado ?? 'ok'})`,
      datos: {
        tipo: 'mp_descarga',
        codigo: obj.codigo,
        nombre: obj.nombre,
        estado: obj.estado,
        mandante: obj.mandante,
        monto_estimado_clp: obj.monto_estimado_clp,
        fechas: obj.fechas,
        adjuntos: obj.adjuntos,
        discrepancias: obj.discrepancias,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'caso_abrir') {
    const docs = Array.isArray(obj.documentos) ? obj.documentos : []
    const cands = Array.isArray(obj.candidatos) ? obj.candidatos : []
    return {
      resumen: `Caso ${obj.caso ?? ''} abierto · ${docs.length} doc${docs.length === 1 ? '' : 's'} · ${cands.length} alerta${cands.length === 1 ? '' : 's'}`,
      datos: {
        tipo: 'caso_abierto',
        caso: obj.caso,
        modo: obj.modo,
        ficha: obj.ficha,
        documentos: docs.slice(0, 20),
        candidatos: cands.slice(0, 20),
        hallazgos_registrados: obj.hallazgos_registrados ?? 0,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'presupuesto_actualizar') {
    const res = (obj.resumen ?? obj.actualizacion ?? obj) as Record<string, unknown>
    const delta = typeof res.delta_pct === 'number' ? `${res.delta_pct >= 0 ? '+' : ''}${res.delta_pct.toFixed(1)}%` : null
    return {
      resumen: delta ? `Presupuesto al presente (${delta} INE IPMIC)` : 'Presupuesto actualizado (INE IPMIC)',
      datos: {
        tipo: 'presupuesto',
        calculo_id: obj.calculo_id ?? null,
        modo_consulta: obj.modo_consulta ?? null,
        supuesto_fecha_base: obj.supuesto_fecha_base ?? null,
        resumen: obj.resumen ?? obj.actualizacion ?? null,
        sensibilidad_rezago: obj.sensibilidad_rezago ?? null,
        prueba_estres: obj.prueba_estres ?? null,
        freno_cuadratura: obj.freno_cuadratura ?? null,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'riesgo_hibrido_evaluar') {
    const sem = String(obj.semaforo_integrado ?? '')
    const mc = (obj.monte_carlo_oferta ?? {}) as Record<string, unknown>
    const mEsp = typeof mc.margen_esperado_pct === 'number' ? `${mc.margen_esperado_pct.toFixed(1)}%` : null
    return {
      resumen: `Semáforo ${sem || 'evaluado'}${mEsp ? ` · margen esp. ${mEsp}` : ''}`,
      datos: {
        tipo: 'riesgo',
        calculo_id: obj.calculo_id ?? null,
        codigo: obj.codigo ?? null,
        semaforo_integrado: obj.semaforo_integrado ?? null,
        presupuesto_al_presente: obj.presupuesto_al_presente ?? null,
        parametros_simulacion: obj.parametros_simulacion ?? null,
        desierta_m7: obj.desierta_m7 ?? null,
        probabilidad_ganar: obj.probabilidad_ganar ?? null,
        monte_carlo_oferta: obj.monte_carlo_oferta ?? null,
        valor_esperado_oferta: obj.valor_esperado_oferta ?? null,
        recomendaciones_precio: obj.recomendaciones_precio ?? null,
        curva_valor_esperado: Array.isArray(obj.curva_valor_esperado) ? obj.curva_valor_esperado : [],
        matriz_riesgo: obj.matriz_riesgo ?? null,
        advertencias: Array.isArray(obj.advertencias) ? obj.advertencias : [],
      },
      errorTexto: null,
    }
  }

  if (nombre === 'oferta_revisar_admisibilidad') {
    const estado = String(obj.estado ?? obj.veredicto ?? 'revisado')
    return {
      resumen: `Admisibilidad: ${estado}`,
      datos: {
        tipo: 'admisibilidad',
        calculo_id: obj.calculo_id ?? null,
        ...obj,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'diagnostico_armar') {
    return {
      resumen: 'Diagnóstico integral consolidado (Output 1)',
      datos: {
        tipo: 'diagnostico',
        calculo_id: obj.calculo_id ?? null,
        semaforo_integrado: obj.semaforo_integrado ?? (obj.riesgo_hibrido as Record<string, unknown> | undefined)?.semaforo_integrado ?? null,
        riesgo_hibrido: obj.riesgo_hibrido ?? null,
        presupuesto: obj.presupuesto ?? null,
        admisibilidad: obj.admisibilidad ?? null,
        supuestos_activos: obj.supuestos_activos ?? null,
        preguntas_foro: obj.preguntas_foro ?? null,
        advertencias: obj.advertencias ?? null,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'mercado_consultar') {
    const comps = (obj.comparables as Record<string, unknown> | undefined)?.muestra
    const n = Array.isArray(comps) ? comps.length : 0
    return {
      resumen: `Indicadores macro + ${n} comparable${n === 1 ? '' : 's'} adjudicado${n === 1 ? '' : 's'}`,
      datos: {
        tipo: 'mercado',
        indicadores: obj.indicadores ?? null,
        ipmic: obj.ipmic ?? null,
        comparables: obj.comparables ?? null,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'hallazgos_ver') {
    const h = Array.isArray(obj.hallazgos) ? obj.hallazgos : []
    return {
      resumen: `${h.length} hallazgo${h.length === 1 ? '' : 's'} registrado${h.length === 1 ? '' : 's'}`,
      datos: {
        tipo: 'hallazgos',
        caso: obj.caso ?? null,
        hallazgos: h.slice(0, 30),
        candidatos: Array.isArray(obj.candidatos) ? obj.candidatos.slice(0, 20) : [],
      },
      errorTexto: null,
    }
  }

  if (nombre === 'mop_vigencia_verificar') {
    const est = String(obj.estado ?? 'error')
    const ins = Array.isArray(obj.inscripciones) ? obj.inscripciones : []
    return {
      resumen:
        est === 'inscrito'
          ? `MOP vigente (${ins.length} inscripción${ins.length === 1 ? '' : 'es'})`
          : est === 'sin_inscripcion'
            ? 'RUT sin inscripción en el Registro MOP'
            : est === 'no_habilitada'
              ? 'Inscripción MOP no habilitada'
              : String(obj.mensaje_error ?? 'No se pudo consultar el portal MOP').slice(0, 140),
      datos: {
        tipo: 'mop_vigencia',
        ...obj,
      },
      errorTexto: est === 'error' ? String(obj.mensaje_error ?? 'Error en portal MOP') : null,
    }
  }

  if (nombre === 'postulacion_evaluar_ofertante') {
    const res = (obj.resumen ?? {}) as Record<string, unknown>
    const tot = Number(res.total ?? 0)
    const eleg = Number(res.elegibles ?? 0)
    return {
      resumen: `${tot} licitación${tot === 1 ? '' : 'es'} cruzada${tot === 1 ? '' : 's'} (DS 75) · ${eleg} elegible${eleg === 1 ? '' : 's'}`,
      datos: {
        tipo: 'postulacion_cruce',
        perfil_mop: obj.perfil_mop ?? null,
        resumen: res,
        filtros: obj.filtros ?? null,
        licitaciones: Array.isArray(obj.licitaciones) ? obj.licitaciones.slice(0, 20) : [],
        error_mercado_publico: obj.error_mercado_publico ?? null,
        advertencia_ds75: obj.advertencia_ds75 ?? null,
      },
      errorTexto: obj.error_mercado_publico ? String(obj.error_mercado_publico) : null,
    }
  }

  if (nombre === 'postulacion_preparar') {
    const ds75 = (obj.elegibilidad_ds75 ?? {}) as Record<string, unknown>
    return {
      resumen: `Paquete de postulación ${obj.codigo ?? ''}${ds75.etiqueta ? ` · ${ds75.etiqueta}` : ''}`,
      datos: {
        tipo: 'postulacion_paquete',
        codigo: obj.codigo ?? null,
        ficha: obj.ficha ?? null,
        admisibilidad: obj.admisibilidad ?? null,
        perfil_mop: obj.perfil_mop ?? null,
        elegibilidad_ds75: obj.elegibilidad_ds75 ?? null,
      },
      errorTexto: null,
    }
  }

  if (nombre === 'cliente_datos') {
    const c = (obj.cliente ?? null) as Record<string, unknown> | null
    const n = typeof obj.total === 'number' ? ` · ${obj.total} licitaciones` : ''
    return {
      resumen: c ? `${c.nombre}${n}` : obj.estado === 'lista' ? 'Organismos ya analizados' : 'Sin análisis guardado',
      datos: { tipo: 'generico', herramienta: nombre, detalle: { cliente: c, total: obj.total ?? null, por_estado: obj.por_estado ?? null } },
      errorTexto: null,
    }
  }

  if (nombre === 'cliente_analizar') {
    const identidad = (obj.identidad ?? null) as Record<string, unknown> | null
    const universo = ((obj.universo as Record<string, unknown> | undefined)?.avance ?? null) as Record<string, unknown> | null
    const historial = ((obj.historial as Record<string, unknown> | undefined)?.avance ?? null) as Record<string, unknown> | null
    const candidatos = Array.isArray(obj.candidatos) ? obj.candidatos.length : 0
    const avance = historial
      ? ` · ${historial.listas} de ${historial.total} licitaciones revisadas`
      : universo
        ? ` · ${universo.licitaciones} licitaciones encontradas`
        : ''
    return {
      resumen: identidad
        ? `${identidad.nombre}${avance}`
        : obj.estado === 'ambiguo'
          ? `${candidatos} organismos posibles`
          : 'No se encontró el organismo',
      datos: {
        tipo: 'generico',
        herramienta: nombre,
        detalle: {
          identidad,
          candidatos: identidad ? [] : (obj.candidatos ?? []),
          historial,
          senales: obj.senales ?? [],
        },
      },
      errorTexto: null,
    }
  }

  if (nombre === 'competidores_analizar') {
    const r = (obj.resumen ?? {}) as Record<string, unknown>
    const piso = (obj.piso_rivales ?? null) as Record<string, unknown> | null
    const nId = Number(r.n_identificados ?? 0)
    const presion = r.nivel_presion_competitiva ? ` · presión ${r.nivel_presion_competitiva}` : ''
    const delta =
      piso && typeof piso.delta_vs_oficial_mediana_pct === 'number'
        ? ` · piso ${piso.delta_vs_oficial_mediana_pct > 0 ? '+' : ''}${piso.delta_vs_oficial_mediana_pct}% vs oficial`
        : ''
    return {
      resumen: nId > 0 ? `${nId} rival${nId === 1 ? '' : 'es'} identificado${nId === 1 ? '' : 's'}${presion}${delta}` : 'Sin competidores en historial',
      datos: {
        tipo: 'generico',
        herramienta: nombre,
        detalle: {
          resumen: obj.resumen ?? null,
          piso_rivales: obj.piso_rivales ?? null,
          evaluacion_oferta_propia: obj.evaluacion_oferta_propia ?? null,
          competidores: Array.isArray(obj.competidores) ? obj.competidores : [],
          no_encontrados: Array.isArray(obj.no_encontrados) ? obj.no_encontrados : [],
          alertas: Array.isArray(obj.alertas) ? obj.alertas : [],
        },
      },
      errorTexto: null,
    }
  }

  return {
    resumen: 'Datos recibidos',
    datos: { tipo: 'generico', herramienta: nombre, detalle: obj },
    errorTexto: null,
  }
}

export function crearGestorChat(opciones: OpcionesChat) {
  const sesiones = new Map<string, SesionChat>()

  const guardar = (entrada: Record<string, unknown>) =>
    opciones.memoria?.(entrada).catch((e) => console.warn('[memoria] chat:', e))

  /**
   * Carpeta fija por conversación: Claude Code guarda cada sesión según la carpeta desde la que corre, así que
   * para retomarla con --resume después de reiniciar el panel hay que volver a la misma carpeta.
   */
  function prepararSesion(id: string, cliente: string, claudeSessionId: string | null, creadaEn = Date.now()): SesionChat {
    const dirTmp = path.join(os.tmpdir(), 'ccpgpt-chat', id)
    fs.mkdirSync(dirTmp, { recursive: true })
    const mcpConfigPath = path.join(dirTmp, 'mcp.json')
    // renac-minvu (RENAC/DS 127 y licitaciones MINVU) corre con su propio entorno (Playwright);
    // se agrega solo si ese entorno existe, para no romper el chat en equipos sin él.
    const dirRenac = path.join(opciones.raiz, 'renac-minvu')
    const pythonRenac = path.join(dirRenac, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
    const renac = fs.existsSync(pythonRenac)
      ? { renac: { command: pythonRenac, args: [path.join(dirRenac, 'server.py')], cwd: dirRenac, env: { PYTHONUTF8: '1' } } }
      : {}
    const mcpConfig = {
      mcpServers: {
        ...renac,
        ccpgpt: {
          command: opciones.python,
          args: ['-m', 'conector'],
          cwd: opciones.raiz,
          env: {
            PYTHONPATH: opciones.raiz,
            PYTHONUTF8: '1',
          },
        },
      },
    }
    fs.writeFileSync(mcpConfigPath, JSON.stringify(mcpConfig, null, 2), 'utf-8')
    // Gemini CLI: el mismo servidor en .gemini/settings.json de esta carpeta (sin env: bloquea PYTHONPATH)
    fs.mkdirSync(path.join(dirTmp, '.gemini'), { recursive: true })
    fs.writeFileSync(path.join(dirTmp, '.gemini', 'settings.json'), JSON.stringify({
      mcpServers: { ccpgpt: { command: opciones.python, args: ['-m', 'conector'], cwd: opciones.raiz, env: { PYTHONUTF8: '1' }, trust: true, timeout: 600_000 } },
      tools: { exclude: ['run_shell_command', 'write_file', 'replace', 'edit', 'web_fetch', 'google_web_search'] },
    }, null, 2), 'utf-8')
    const s: SesionChat = {
      id,
      cliente,
      claudeSessionId,
      dirTmp,
      mcpConfigPath,
      procesoActivo: null,
      creadaEn,
      ultimoUso: Date.now(),
      recordadas: new Set(),
    }
    sesiones.set(id, s)
    return s
  }

  function crearSesion(cliente = 'claude-code'): SesionChat {
    const id = `chat-${Date.now()}-${crypto.randomBytes(3).toString('hex')}`
    const s = prepararSesion(id, cliente, null)
    guardar({ op: 'chat_guardar_sesion', sesion_id: id, ia_cliente: cliente })
    return s
  }

  function obtenerSesion(id: string): SesionChat | undefined {
    return sesiones.get(id)
  }

  /** Sesión en curso o, si el panel se reinició, la misma conversación leída de la memoria del agente. */
  async function obtenerORestaurar(id: string): Promise<SesionChat | undefined> {
    const viva = sesiones.get(id)
    if (viva || !opciones.memoria || !/^chat-[\w-]{1,60}$/.test(id)) return viva
    const guardada = await opciones.memoria({ op: 'chat_ver', sesion_id: id })
    if (!guardada || guardada.error) return undefined
    return prepararSesion(id, String(guardada.ia_cliente ?? 'claude-code'), guardada.claude_session_id ?? null,
      Date.parse(guardada.creada_en) || Date.now())
  }

  function detenerTurno(id: string): boolean {
    const s = sesiones.get(id)
    if (!s?.procesoActivo) return false
    s.procesoActivo.kill('SIGTERM')
    s.procesoActivo = null
    return true
  }

  function eliminarSesion(id: string): void {
    const s = sesiones.get(id)
    if (!s) return
    if (s.procesoActivo) {
      s.procesoActivo.kill('SIGTERM')
      s.procesoActivo = null
    }
    // La carpeta y la conversación guardada se conservan: la charla se puede retomar después.
    sesiones.delete(id)
  }

  /**
   * La charla sigue con otra IA (la suya se desconectó en «Conecta tu IA»). La nueva no puede retomar el hilo de la
   * anterior, así que parte de cero y recibe la conversación previa como contexto en su primer turno.
   */
  function cambiarCliente(sesion: SesionChat, cliente: string): void {
    sesion.cliente = cliente
    sesion.claudeSessionId = null
    sesion.recordadas.delete('*')
    // el documento del cliente (paso 4 del expediente) también hay que pasárselo a la nueva
    for (const r of sesion.recordadas) if (r.startsWith('cliente:')) sesion.recordadas.delete(r)
    guardar({ op: 'chat_guardar_sesion', sesion_id: sesion.id, ia_cliente: cliente, cambiar_ia: true })
  }

  /** Corta los turnos en curso de un cliente (al desconectarlo en «Conecta tu IA»). Devuelve cuántos cortó. */
  function detenerCliente(cliente: string): number {
    let n = 0
    for (const s of sesiones.values()) {
      if (s.cliente === cliente && s.procesoActivo) {
        s.motivoCorte = 'Se desconectó esta IA en «Conecta tu IA», así que la respuesta se detuvo.'
        s.procesoActivo.kill('SIGTERM')
        s.procesoActivo = null
        n++
      }
    }
    return n
  }

  function detenerTodo(): void {
    for (const id of [...sesiones.keys()]) {
      eliminarSesion(id)
    }
  }

  /**
   * Ejecuta un turno conversacional real contra Claude Code CLI + servidor MCP ccpgpt
   * y transmite todos los eventos (inicio, pensando, herramienta_inicio/args/fin, texto, fin) por SSE.
   */
  function ejecutarTurnoSSE(
    sesion: SesionChat,
    mensaje: string,
    req: IncomingMessage,
    res: ServerResponse,
    /** Memoria del agente sobre las licitaciones nombradas; va al modelo, no se muestra ni se guarda como mensaje. */
    contexto = '',
  ): void {
    if (sesion.procesoActivo) {
      res.statusCode = 409
      res.setHeader('Content-Type', 'application/json; charset=utf-8')
      res.end(JSON.stringify({ error: 'Ya hay una respuesta en curso en esta conversación.' }))
      return
    }

    if (!CLIENTES_CHAT.includes(sesion.cliente)) {
      res.statusCode = 400
      res.setHeader('Content-Type', 'application/json; charset=utf-8')
      res.end(
        JSON.stringify({
          error: 'El copiloto funciona con Claude Code, Codex (ChatGPT) o Gemini CLI, con sesión iniciada.',
        }),
      )
      return
    }
    const esCodex = sesion.cliente === 'codex'
    const esGemini = sesion.cliente === 'gemini'
    const nombreIA = esCodex ? 'Codex (ChatGPT)' : esGemini ? 'Gemini CLI' : 'Claude Code'

    sesion.ultimoUso = Date.now()
    const turnoId = `t-${Date.now()}-${crypto.randomBytes(2).toString('hex')}`

    res.writeHead(200, {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no',
    })

    let cerrado = false
    const herramientasHechas: Record<string, unknown>[] = []
    let guardarRespuesta: ((estado: 'listo' | 'error', texto: string, error: string | null, duracionMs: number) => void) | null = null
    const enviar = (evento: string, datos: unknown) => {
      const d = datos as Record<string, any>
      if (evento === 'herramienta_fin') herramientasHechas.push({ ...d, estado: d.ok ? 'ok' : 'error' })
      if (evento === 'fin') guardarRespuesta?.(d.ok ? 'listo' : 'error', String(d.textoFinal ?? ''), d.error ?? null, Number(d.duracionMs) || 0)
      if (evento === 'error') guardarRespuesta?.('error', '', String(d.mensaje ?? 'error'), 0)
      if (cerrado || res.writableEnded) return
      res.write(`event: ${evento}\ndata: ${JSON.stringify(datos)}\n\n`)
    }

    const prompt = contexto ? `${contexto}\n\n${mensaje}` : mensaje
    // Codex: el mismo servidor MCP ccpgpt, en solo lectura y sin la configuración personal (como --strict-mcp-config).
    // No tiene opción de system prompt: va al inicio del primer mensaje y la conversación lo conserva con resume.
    const argsCodex = (): string[] => {
      const servidor = [
        '-c', `mcp_servers.ccpgpt.command=${JSON.stringify(opciones.python)}`,
        '-c', 'mcp_servers.ccpgpt.args=["-m","conector"]',
        '-c', `mcp_servers.ccpgpt.env={PYTHONPATH=${JSON.stringify(opciones.raiz)},PYTHONUTF8="1"}`,
        '-c', 'mcp_servers.ccpgpt.tool_timeout_sec=600',
        '-c', 'sandbox_mode="read-only"',
        '--skip-git-repo-check', '--ignore-user-config', '--json',
      ]
      return sesion.claudeSessionId
        ? ['exec', 'resume', ...servidor, sesion.claudeSessionId, prompt]
        : ['exec', ...servidor, `${SYSTEM_CHAT_AGENTE}\n\nUsa solo las herramientas del servidor MCP ccpgpt (no ejecutes comandos de terminal).\n\n---\n\n${prompt}`]
    }

    // Gemini: lee ccpgpt de .gemini/settings.json en la carpeta de la charla; aprueba solo (las herramientas de
    // terminal y archivos están apagadas ahí) y retoma la última sesión de esa carpeta en los turnos siguientes.
    const argsGemini = (): string[] => [
      '--skip-trust', '--approval-mode', 'yolo', '--allowed-mcp-server-names', 'ccpgpt', '-o', 'stream-json',
      ...(sesion.claudeSessionId ? ['--resume', 'latest'] : []),
      '-p', sesion.claudeSessionId ? prompt
        : `${SYSTEM_CHAT_AGENTE}\n\nUsa solo las herramientas del servidor MCP ccpgpt.\n\n---\n\n${prompt}`,
    ]

    const args: string[] = [
      '-p',
      prompt,
      '--output-format',
      'stream-json',
      '--verbose',
      '--include-partial-messages',
      '--tools',
      '',
      '--strict-mcp-config',
      '--mcp-config',
      sesion.mcpConfigPath,
      '--allowedTools',
      'mcp__ccpgpt__*',
      'mcp__renac__*',
      '--permission-mode',
      'dontAsk',
    ]

    if (sesion.claudeSessionId) {
      args.push('--resume', sesion.claudeSessionId)
    } else {
      args.push('--system-prompt', SYSTEM_CHAT_AGENTE)
    }

    const proceso = spawn(esCodex ? 'codex' : esGemini ? 'gemini' : 'claude', esCodex ? argsCodex() : esGemini ? argsGemini() : args, {
      cwd: sesion.dirTmp,
      env: entornoLimpio(),
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    sesion.procesoActivo = proceso

    const inicioTurnoMs = Date.now()
    const herramientas = new Map<string, RegistroHerramienta>()
    const stderrLineas: string[] = []
    let buffer = ''
    let textoAcumulado = ''
    let emitioFin = false

    // Memoria: el mensaje de la persona se guarda al partir; la respuesta, con sus herramientas, al terminar.
    guardar({ op: 'chat_guardar_mensaje', sesion_id: sesion.id, rol: 'usuario', texto: mensaje })
    let guardado = false
    guardarRespuesta = (estado, texto, error, duracionMs) => {
      if (guardado) return
      guardado = true
      guardar({
        op: 'chat_guardar_mensaje', sesion_id: sesion.id, rol: 'asistente', texto, herramientas: herramientasHechas,
        estado, error, duracion_ms: duracionMs,
      })
    }

    const timeout = setTimeout(() => {
      if (!cerrado && sesion.procesoActivo === proceso) {
        proceso.kill('SIGTERM')
        enviar('error', { mensaje: 'El agente tardó más de 3 minutos en este turno. Puedes intentar afinar la consulta.' })
        emitioFin = true
        cerrado = true
        res.end()
      }
    }, 180_000)

    const procesarLinea = (linea: string) => {
      const limpia = linea.trim()
      if (!limpia.startsWith('{')) return
      let obj: Record<string, unknown>
      try {
        obj = JSON.parse(limpia) as Record<string, unknown>
      } catch {
        return
      }
      if (esCodex) return procesarCodex(obj)
      if (esGemini) return procesarGemini(obj)

      if (typeof obj.session_id === 'string' && obj.session_id) {
        if (sesion.claudeSessionId !== obj.session_id) {
          guardar({ op: 'chat_guardar_sesion', sesion_id: sesion.id, ia_cliente: sesion.cliente, claude_session_id: obj.session_id })
        }
        sesion.claudeSessionId = obj.session_id
      }

      const tipo = obj.type

      if (tipo === 'system' && obj.subtype === 'init') {
        const mcpServers = Array.isArray(obj.mcp_servers) ? obj.mcp_servers : []
        enviar('inicio', {
          turnoId,
          sessionId: sesion.id,
          claudeSessionId: sesion.claudeSessionId,
          model: obj.model ?? null,
          mcpServers,
        })
        return
      }

      if (tipo === 'stream_event') {
        const ev = (obj.event ?? {}) as Record<string, unknown>
        const evTipo = ev.type
        if (evTipo === 'content_block_start') {
          const cb = (ev.content_block ?? {}) as Record<string, unknown>
          if (cb.type === 'thinking') {
            enviar('pensando', { activo: true })
          } else if (cb.type === 'tool_use') {
            const id = String(cb.id ?? `tool-${Date.now()}`)
            const nombre = nombreCortoTool(String(cb.name ?? 'herramienta'))
            const reg: RegistroHerramienta = {
              id,
              nombre,
              etiqueta: etiquetaTool(nombre),
              input: null,
              inicioMs: Date.now(),
            }
            herramientas.set(id, reg)
            enviar('herramienta_inicio', { id, nombre, etiqueta: reg.etiqueta, input: null })
          }
        } else if (evTipo === 'content_block_delta') {
          const delta = (ev.delta ?? {}) as Record<string, unknown>
          if (delta.type === 'text_delta' && typeof delta.text === 'string') {
            textoAcumulado += delta.text
            enviar('texto', { delta: delta.text })
          } else if (delta.type === 'thinking_delta' && typeof delta.thinking === 'string' && delta.thinking) {
            enviar('pensando', { activo: true, delta: delta.thinking })
          }
        }
        return
      }

      if (tipo === 'assistant') {
        const msg = (obj.message ?? {}) as Record<string, unknown>
        const bloques = Array.isArray(msg.content) ? (msg.content as Record<string, unknown>[]) : []
        for (const b of bloques) {
          if (b.type === 'tool_use') {
            const id = String(b.id ?? '')
            const nombre = nombreCortoTool(String(b.name ?? 'herramienta'))
            const input = (b.input && typeof b.input === 'object' ? b.input : {}) as Record<string, unknown>
            const existente = herramientas.get(id)
            if (existente) {
              existente.input = input
            } else {
              herramientas.set(id, {
                id,
                nombre,
                etiqueta: etiquetaTool(nombre),
                input,
                inicioMs: Date.now(),
              })
            }
            enviar('herramienta_args', {
              id,
              nombre,
              etiqueta: etiquetaTool(nombre),
              input,
            })
          }
        }
        return
      }

      if (tipo === 'user') {
        const msg = (obj.message ?? {}) as Record<string, unknown>
        const bloques = Array.isArray(msg.content) ? (msg.content as Record<string, unknown>[]) : []
        for (const b of bloques) {
          if (b.type === 'tool_result') {
            const id = String(b.tool_use_id ?? '')
            const reg = herramientas.get(id)
            const nombre = reg?.nombre ?? 'herramienta'
            const etiqueta = reg?.etiqueta ?? etiquetaTool(nombre)
            const duracionMs = reg ? Date.now() - reg.inicioMs : 0
            const isError = Boolean(b.is_error)
            let textoCrudo = ''
            if (typeof b.content === 'string') {
              textoCrudo = b.content
            } else if (Array.isArray(b.content)) {
              textoCrudo = (b.content as Record<string, unknown>[])
                .filter((x) => x.type === 'text' && typeof x.text === 'string')
                .map((x) => String(x.text))
                .join('\n')
            }
            const { resumen, datos, errorTexto } = procesarResultadoTool(nombre, textoCrudo, isError)
            enviar('herramienta_fin', {
              id,
              nombre,
              etiqueta,
              input: reg?.input ?? null,
              ok: !isError,
              duracionMs,
              resumen,
              datos,
              errorTexto,
            })
          }
        }
        return
      }

      if (tipo === 'result') {
        emitioFin = true
        const isError = Boolean(obj.is_error)
        const resultadoTexto = typeof obj.result === 'string' ? obj.result : textoAcumulado
        enviar('fin', {
          turnoId,
          sessionId: sesion.id,
          ok: !isError,
          duracionMs: typeof obj.duration_ms === 'number' ? obj.duration_ms : Date.now() - inicioTurnoMs,
          costoUsd: typeof obj.total_cost_usd === 'number' ? obj.total_cost_usd : null,
          textoFinal: resultadoTexto,
          error: isError ? resultadoTexto || 'El agente devolvió un error.' : null,
        })
      }
    }

    /** Eventos de `gemini -o stream-json`: init, message (delta), tool_use, tool_result, error, result. */
    const procesarGemini = (obj: Record<string, unknown>) => {
      const tipo = String(obj.type ?? '')
      if (tipo === 'init') {
        const sid = typeof obj.session_id === 'string' ? obj.session_id : null
        if (sid && sesion.claudeSessionId !== sid) {
          guardar({ op: 'chat_guardar_sesion', sesion_id: sesion.id, ia_cliente: sesion.cliente, claude_session_id: sid })
        }
        if (sid) sesion.claudeSessionId = sid
        enviar('inicio', { turnoId, sessionId: sesion.id, claudeSessionId: sid, model: obj.model ?? null, mcpServers: [] })
        return
      }
      if (tipo === 'message' && obj.role === 'assistant' && typeof obj.content === 'string' && obj.content) {
        textoAcumulado += obj.content
        enviar('texto', { delta: obj.content })
        return
      }
      if (tipo === 'tool_use') {
        const id = String(obj.tool_id ?? `tool-${Date.now()}`)
        const nombre = nombreCortoTool(String(obj.tool_name ?? 'herramienta'))
        const input = (obj.parameters && typeof obj.parameters === 'object' ? obj.parameters : {}) as Record<string, unknown>
        herramientas.set(id, { id, nombre, etiqueta: etiquetaTool(nombre), input, inicioMs: Date.now() })
        enviar('herramienta_inicio', { id, nombre, etiqueta: etiquetaTool(nombre), input: null })
        enviar('herramienta_args', { id, nombre, etiqueta: etiquetaTool(nombre), input })
        return
      }
      if (tipo === 'tool_result') {
        const id = String(obj.tool_id ?? '')
        const reg = herramientas.get(id)
        const nombre = reg?.nombre ?? 'herramienta'
        const isError = obj.status === 'error'
        const err = obj.error as Record<string, unknown> | undefined
        const textoCrudo = typeof obj.output === 'string' ? obj.output : String(err?.message ?? '')
        const { resumen, datos, errorTexto } = procesarResultadoTool(nombre, textoCrudo, isError)
        enviar('herramienta_fin', {
          id, nombre, etiqueta: etiquetaTool(nombre), input: reg?.input ?? null, ok: !isError,
          duracionMs: reg ? Date.now() - reg.inicioMs : 0, resumen, datos, errorTexto,
        })
        return
      }
      if (tipo === 'result' || (tipo === 'error' && obj.severity !== 'warning')) {
        if (emitioFin) return
        emitioFin = true
        const err = (obj.error ?? {}) as Record<string, unknown>
        const fallo = tipo === 'error' || obj.status === 'error'
        enviar('fin', {
          turnoId, sessionId: sesion.id, ok: !fallo, duracionMs: Date.now() - inicioTurnoMs, costoUsd: null,
          textoFinal: textoAcumulado, error: fallo ? String(err.message ?? obj.message ?? 'Gemini devolvió un error.') : null,
        })
      }
    }

    /** Eventos de `codex exec --json`: thread.started, item.started/completed (mcp_tool_call, agent_message, reasoning), turn.completed/failed. */
    const procesarCodex = (obj: Record<string, unknown>) => {
      const tipo = String(obj.type ?? '')
      if (tipo === 'thread.started' && typeof obj.thread_id === 'string') {
        if (sesion.claudeSessionId !== obj.thread_id) {
          guardar({ op: 'chat_guardar_sesion', sesion_id: sesion.id, ia_cliente: sesion.cliente, claude_session_id: obj.thread_id })
        }
        sesion.claudeSessionId = obj.thread_id
        enviar('inicio', { turnoId, sessionId: sesion.id, claudeSessionId: obj.thread_id, model: null, mcpServers: [] })
        return
      }
      const item = (obj.item ?? {}) as Record<string, unknown>
      if (item.type === 'mcp_tool_call') {
        const id = String(item.id ?? `tool-${Date.now()}`)
        const nombre = nombreCortoTool(String(item.tool ?? 'herramienta'))
        const input = (item.arguments && typeof item.arguments === 'object' ? item.arguments : {}) as Record<string, unknown>
        if (tipo === 'item.started') {
          herramientas.set(id, { id, nombre, etiqueta: etiquetaTool(nombre), input, inicioMs: Date.now() })
          enviar('herramienta_inicio', { id, nombre, etiqueta: etiquetaTool(nombre), input: null })
          enviar('herramienta_args', { id, nombre, etiqueta: etiquetaTool(nombre), input })
        } else if (tipo === 'item.completed') {
          const reg = herramientas.get(id)
          const resultado = (item.result ?? {}) as Record<string, unknown>
          const contenido = Array.isArray(resultado.content) ? (resultado.content as Record<string, unknown>[]) : []
          const errorObj = item.error as Record<string, unknown> | string | null | undefined
          const isError = Boolean(errorObj) || item.status === 'failed'
          const textoCrudo = contenido.filter((x) => x.type === 'text').map((x) => String(x.text ?? '')).join('\n')
            || (typeof errorObj === 'string' ? errorObj : String(errorObj?.message ?? ''))
          const { resumen, datos, errorTexto } = procesarResultadoTool(nombre, textoCrudo, isError)
          enviar('herramienta_fin', {
            id, nombre, etiqueta: etiquetaTool(nombre), input: reg?.input ?? input, ok: !isError,
            duracionMs: reg ? Date.now() - reg.inicioMs : 0, resumen, datos, errorTexto,
          })
        }
        return
      }
      if (tipo === 'item.completed' && item.type === 'agent_message' && typeof item.text === 'string' && item.text) {
        const delta = (textoAcumulado ? '\n\n' : '') + item.text
        textoAcumulado += delta
        enviar('texto', { delta })
        return
      }
      if (tipo === 'item.completed' && item.type === 'reasoning' && typeof item.text === 'string') {
        enviar('pensando', { activo: true, delta: item.text })
        return
      }
      if (tipo === 'turn.completed' || tipo === 'turn.failed' || tipo === 'error') {
        if (emitioFin) return
        emitioFin = true
        const err = (obj.error ?? {}) as Record<string, unknown>
        const mensajeError = tipo === 'turn.completed' ? null : String(err.message ?? obj.message ?? 'Codex devolvió un error.')
        enviar('fin', {
          turnoId, sessionId: sesion.id, ok: !mensajeError, duracionMs: Date.now() - inicioTurnoMs, costoUsd: null,
          textoFinal: textoAcumulado, error: mensajeError,
        })
      }
    }

    proceso.stdout?.on('data', (chunk: Buffer) => {
      buffer += chunk.toString('utf-8')
      let idx: number
      while ((idx = buffer.indexOf('\n')) !== -1) {
        const linea = buffer.slice(0, idx)
        buffer = buffer.slice(idx + 1)
        procesarLinea(linea)
      }
    })

    proceso.stderr?.on('data', (chunk: Buffer) => {
      const partes = chunk.toString('utf-8').split('\n').filter(Boolean)
      stderrLineas.push(...partes)
      if (stderrLineas.length > 30) stderrLineas.splice(0, stderrLineas.length - 30)
    })

    proceso.on('error', (err) => {
      clearTimeout(timeout)
      if (sesion.procesoActivo === proceso) sesion.procesoActivo = null
      if (!cerrado) {
        enviar('error', { mensaje: `No se pudo iniciar ${nombreIA}: ${err.message}` })
        cerrado = true
        res.end()
      }
    })

    proceso.on('close', (codigo) => {
      clearTimeout(timeout)
      if (sesion.procesoActivo === proceso) sesion.procesoActivo = null
      if (buffer.trim()) procesarLinea(buffer)
      // Turno cortado (Detener, cambio de pestaña o cierre): lo que alcanzó a escribir también queda guardado.
      if (cerrado && !emitioFin) {
        guardarRespuesta?.(textoAcumulado ? 'listo' : 'error', textoAcumulado || '_Respuesta detenida._', null, Date.now() - inicioTurnoMs)
      }
      const motivo = sesion.motivoCorte
      sesion.motivoCorte = undefined
      if (!cerrado && motivo && !emitioFin) {
        enviar('error', { mensaje: motivo })
        cerrado = true
        res.end()
        return
      }
      if (!cerrado) {
        if (!emitioFin) {
          if (codigo !== 0 && !textoAcumulado) {
            const detalle = stderrLineas.slice(-3).join(' · ') || `El proceso terminó con código ${codigo}`
            enviar('error', { mensaje: detalle })
          } else {
            enviar('fin', {
              turnoId,
              sessionId: sesion.id,
              ok: codigo === 0,
              duracionMs: Date.now() - inicioTurnoMs,
              costoUsd: null,
              textoFinal: textoAcumulado,
              error: codigo === 0 ? null : stderrLineas.slice(-2).join(' · '),
            })
          }
        }
        cerrado = true
        res.end()
      }
    })

    req.on('close', () => {
      clearTimeout(timeout)
      cerrado = true
      if (sesion.procesoActivo === proceso && !emitioFin) {
        proceso.kill('SIGTERM')
        sesion.procesoActivo = null
      }
    })
  }

  return {
    crearSesion,
    obtenerSesion,
    obtenerORestaurar,
    detenerTurno,
    eliminarSesion,
    detenerTodo,
    detenerCliente,
    cambiarCliente,
    ejecutarTurnoSSE,
  }
}
