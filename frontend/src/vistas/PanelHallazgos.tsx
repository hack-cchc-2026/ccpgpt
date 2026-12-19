import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { HerramientaChat, OpcionRecomendada, Severidad } from '../api.ts'
import { capitalizar, fechaCorta, montoCorto, nombrePropio } from '../formato.ts'
import {
  coberturaDesdeHallazgos,
  seguirProyecto,
  useProyectosSeguidos,
  type CoberturaProyecto,
} from '../ui/seguimiento.ts'
import { detalleHerramienta, etiquetaHerramienta, resultadoHerramienta } from '../ui/herramientas.ts'

export interface CandidatoPanel {
  id: string
  origen: 'BIP' | 'Mercado Público' | 'Local'
  codigo: string
  nombre: string
  subtitulo: string
  estado: string | null
  monto: number | null
  promptSeleccion: string
  rutaLocal?: string
}

interface ItemEstado {
  id: string
  titulo: string
  detalle: string
  fuente: string
  accion?: OpcionRecomendada
}

interface ResumenEstadoFuentes {
  clave: string
  nombre: string
  estado: 'sin_usar' | 'corriendo' | 'encontro' | 'vacio' | 'error'
}

interface EstadoPanel {
  fuentes: ResumenEstadoFuentes[]
  encontrado: ItemEstado[]
  noEncontrado: ItemEstado[]
  candidatos: CandidatoPanel[]
  proyectoActivo: Record<string, unknown> | null
  licitacionesProyecto: Record<string, unknown>[]
  lineaTiempo: Record<string, unknown>[]
  presupuesto: Record<string, unknown> | null
  riesgo: Record<string, unknown> | null
  admisibilidad: Record<string, unknown> | null
  hallazgos: Record<string, unknown>[]
  casoAbierto: Record<string, unknown> | null
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

/** Construye el estado estructurado del panel derecho a partir de TODAS las herramientas ejecutadas en la sesión. */
export function derivarEstadoPanel(herramientas: HerramientaChat[]): EstadoPanel {
  const encontrado: ItemEstado[] = []
  const noEncontrado: ItemEstado[] = []
  const candidatosMap = new Map<string, CandidatoPanel>()

  let proyectoActivo: Record<string, unknown> | null = null
  let licitacionesProyecto: Record<string, unknown>[] = []
  let lineaTiempo: Record<string, unknown>[] = []
  let presupuesto: Record<string, unknown> | null = null
  let riesgo: Record<string, unknown> | null = null
  let admisibilidad: Record<string, unknown> | null = null
  let hallazgos: Record<string, unknown>[] = []
  let casoAbierto: Record<string, unknown> | null = null

  const estadoFuente: Record<string, ResumenEstadoFuentes['estado']> = {
    BIP: 'sin_usar',
    MP: 'sin_usar',
    MOP: 'sin_usar',
    SEIA: 'sin_usar',
    IPMIC: 'sin_usar',
    RIESGO: 'sin_usar',
  }

  const marcarFuente = (clave: string, nuevo: ResumenEstadoFuentes['estado']) => {
    const prioridad = { sin_usar: 0, corriendo: 1, vacio: 2, error: 3, encontro: 4 }
    if (prioridad[nuevo] >= prioridad[estadoFuente[clave]]) {
      estadoFuente[clave] = nuevo
    }
  }

  for (const h of herramientas) {
    if (h.estado === 'corriendo') {
      if (h.nombre === 'proyecto_historial') marcarFuente('BIP', 'corriendo')
      if (h.nombre === 'licitaciones_buscar' || h.nombre === 'licitacion_descargar' || h.nombre === 'caso_abrir') marcarFuente('MP', 'corriendo')
      if (h.nombre === 'mop_vigencia_verificar' || h.nombre === 'postulacion_evaluar_ofertante' || h.nombre === 'postulacion_preparar') marcarFuente('MOP', 'corriendo')
      if (h.nombre === 'seia_expediente') marcarFuente('SEIA', 'corriendo')
      if (h.nombre === 'presupuesto_actualizar') marcarFuente('IPMIC', 'corriendo')
      if (h.nombre === 'riesgo_hibrido_evaluar' || h.nombre === 'diagnostico_armar') marcarFuente('RIESGO', 'corriendo')
      continue
    }

    if (h.estado === 'error') {
      if (h.nombre === 'proyecto_historial') marcarFuente('BIP', 'error')
      if (h.nombre === 'licitaciones_buscar' || h.nombre === 'licitacion_descargar') marcarFuente('MP', 'error')
      if (h.nombre === 'seia_expediente') marcarFuente('SEIA', 'error')
      noEncontrado.push({
        id: `err-${h.id}`,
        titulo: `${etiquetaHerramienta(h.nombre)}: sin resultado`,
        detalle: 'No se pudo completar este paso; Blueprint siguió con lo demás.',
        fuente: h.nombre === 'proyecto_historial' ? 'BIP' : h.nombre === 'seia_expediente' ? 'SEIA' : h.nombre.startsWith('licitacion') ? 'MP' : 'Blueprint',
      })
      continue
    }

    const d = (h.datos ?? {}) as Record<string, unknown>
    const tipo = str(d.tipo)

    if (tipo === 'bip_candidatos') {
      const cands = Array.isArray(d.candidatos) ? (d.candidatos as Record<string, unknown>[]) : []
      if (cands.length > 0) {
        marcarFuente('BIP', 'encontro')
        encontrado.push({
          id: `bip-cands-${h.id}`,
          titulo: `${cands.length} proyecto${cands.length === 1 ? '' : 's'} en el BIP`,
          detalle: str(d.mensaje) || 'Varios proyectos coinciden con tu búsqueda; selecciona uno para abrir su historial y licitaciones.',
          fuente: 'BIP',
        })
        for (const c of cands) {
          const cod = str(c.codigo_bip)
          const nom = str(c.nombre)
          if (!cod) continue
          const loc = [str(c.comuna), str(c.region)].filter(Boolean).join(', ')
          const anios = c.desde && c.hasta ? `${c.desde}–${c.hasta}` : ''
          candidatosMap.set(`BIP:${cod}`, {
            id: `BIP:${cod}`,
            origen: 'BIP',
            codigo: `BIP ${cod}`,
            nombre: capitalizar(nom),
            subtitulo: [loc, anios].filter(Boolean).join(' · ') || 'Banco Integrado de Proyectos',
            estado: Array.isArray(c.codigos) && c.codigos.length > 1 ? `${c.codigos.length} códigos unidos` : 'Proyecto BIP',
            monto: null,
            promptSeleccion: `Selecciona el proyecto BIP ${cod} (${capitalizar(nom)}) y muéstrame su historial, licitaciones en Mercado Público y montos.`,
          })
        }
      } else {
        marcarFuente('BIP', 'vacio')
      }
    } else if (tipo === 'bip_vacio') {
      marcarFuente('BIP', 'vacio')
      noEncontrado.push({
        id: `bip-vacio-${h.id}`,
        titulo: 'Sin coincidencia directa en el BIP',
        detalle: str(d.mensaje) || `No aparecieron proyectos BIP para ${detalleHerramienta(h.input) || 'esa consulta'}.`,
        fuente: 'BIP',
      })
    } else if (tipo === 'bip_proyecto') {
      marcarFuente('BIP', 'encontro')
      const p = (d.proyecto ?? {}) as Record<string, unknown>
      proyectoActivo = p
      const lics = Array.isArray(d.licitaciones) ? (d.licitaciones as Record<string, unknown>[]) : []
      licitacionesProyecto = lics
      lineaTiempo = Array.isArray(d.linea_de_tiempo) ? (d.linea_de_tiempo as Record<string, unknown>[]) : []

      const cod = str(p.codigo_bip)
      const nom = capitalizar(str(p.nombre))
      encontrado.push({
        id: `bip-ok-${h.id}`,
        titulo: `Proyecto BIP ${cod}: ${nom}`,
        detalle: [str(p.region), str(p.etapa_actual) ? `Etapa: ${str(p.etapa_actual)}` : '', p.desde && p.hasta ? `${p.desde}–${p.hasta}` : '']
          .filter(Boolean)
          .join(' · '),
        fuente: 'BIP',
      })

      if (lics.length > 0) {
        marcarFuente('MP', 'encontro')
        encontrado.push({
          id: `bip-mp-${h.id}`,
          titulo: `${lics.length} ${lics.length === 1 ? 'licitación vinculada' : 'licitaciones vinculadas'} en Mercado Público`,
          detalle: lics
            .slice(0, 2)
            .map((l) => `${str(l.codigo)} (${str(l.estado) || 'MP'})`)
            .join(' · '),
          fuente: 'Mercado Público',
        })
        for (const l of lics) {
          const lcod = str(l.codigo)
          if (!lcod) continue
          candidatosMap.set(`MP:${lcod}`, {
            id: `MP:${lcod}`,
            origen: 'Mercado Público',
            codigo: lcod,
            nombre: capitalizar(str(l.nombre)),
            subtitulo: [l.fecha_publicacion ? `Publicada ${fechaCorta(str(l.fecha_publicacion))}` : '', str(l.confianza) ? `vínculo ${str(l.confianza)}` : '']
              .filter(Boolean)
              .join(' · '),
            estado: str(l.estado) || null,
            monto: num(l.monto),
            promptSeleccion: `Descarga la licitación ${lcod} (${capitalizar(str(l.nombre))}), ábrela y dime su monto, fechas y análisis de riesgo.`,
          })
        }
      } else {
        noEncontrado.push({
          id: `bip-sin-mp-${h.id}`,
          titulo: `Sin licitaciones vinculadas automáticamente para BIP ${cod}`,
          detalle: 'El proyecto existe en el BIP pero no se encontraron licitaciones en Mercado Público con su nombre o código.',
          fuente: 'Mercado Público',
          accion: {
            label: 'Buscar en MP con palabras amplias',
            prompt: `Busca en Mercado Público licitaciones en estado "todas" relacionadas con "${nom}" usando sinónimos y región ${str(p.region) || ''}.`,
            tipo: 'explorar',
          },
        })
      }

      const seia = (d.seia ?? {}) as Record<string, unknown>
      if (seia.declarado_en_bip || (Array.isArray(seia.expedientes) && seia.expedientes.length > 0)) {
        marcarFuente('SEIA', 'encontro')
      } else if (seia.estado === 'sin_consultar' || seia.estado === 'no_aplica') {
        marcarFuente('SEIA', 'vacio')
        noEncontrado.push({
          id: `seia-sin-${h.id}`,
          titulo: 'Sin expediente SEIA descargado',
          detalle: 'No hay evaluación ambiental guardada localmente para este proyecto.',
          fuente: 'SEIA',
        })
      }
    } else if (tipo === 'mp_busqueda') {
      const resultados = Array.isArray(d.resultados) ? (d.resultados as Record<string, unknown>[]) : []
      const consulta = (d.consulta ?? {}) as Record<string, unknown>
      const filtroEstado = str((h.input ?? {}).estado) || str(consulta.estado) || 'publicada'
      if (resultados.length > 0) {
        marcarFuente('MP', 'encontro')
        encontrado.push({
          id: `mp-busq-${h.id}`,
          titulo: `${resultados.length} ${resultados.length === 1 ? 'licitación' : 'licitaciones'} en Mercado Público (${filtroEstado})`,
          detalle: detalleHerramienta(h.input) || 'Búsqueda en vivo en mercadopublico.cl',
          fuente: 'Mercado Público',
        })
        for (const r of resultados) {
          const cod = str(r.codigo)
          if (!cod) continue
          const fechas = (r.fechas ?? {}) as Record<string, unknown>
          const cierre = str(fechas.cierre ?? r.fecha_cierre)
          const org = nombrePropio(str(r.organismo ?? r.comprador))
          candidatosMap.set(`MP:${cod}`, {
            id: `MP:${cod}`,
            origen: 'Mercado Público',
            codigo: cod,
            nombre: capitalizar(str(r.nombre)),
            subtitulo: [org, cierre ? `Cierra ${fechaCorta(cierre)}` : ''].filter(Boolean).join(' · '),
            estado: str(r.estado) || filtroEstado,
            monto: num(r.monto_clp ?? r.monto_estimado_clp ?? r.monto),
            promptSeleccion: `Selecciona la licitación ${cod} (${capitalizar(str(r.nombre))}): descarga su ficha, dime cuánto pagan, fechas clave y evalúa si conviene ofertar.`,
          })
        }
      } else {
        marcarFuente('MP', 'vacio')
        noEncontrado.push({
          id: `mp-vacio-${h.id}`,
          titulo: `Sin licitaciones (${filtroEstado}) en Mercado Público`,
          detalle: `Búsqueda sin resultados para: ${detalleHerramienta(h.input) || 'esos filtros'}.`,
          fuente: 'Mercado Público',
          accion:
            filtroEstado === 'publicada'
              ? {
                  label: 'Buscar en todas (cerradas/adjudicadas)',
                  prompt: 'Amplía la búsqueda en Mercado Público incluyendo licitaciones cerradas, adjudicadas y desiertas (estado="todas") y sinónimos.',
                  tipo: 'explorar',
                }
              : undefined,
        })
      }
    } else if (tipo === 'mp_descarga') {
      marcarFuente('MP', 'encontro')
      const cod = str(d.codigo)
      encontrado.push({
        id: `mp-desc-${h.id}`,
        titulo: `Ficha descargada: ${cod}`,
        detalle: [capitalizar(str(d.nombre)), num(d.monto_estimado_clp) ? montoCorto(num(d.monto_estimado_clp)) : 'monto no publicado']
          .filter(Boolean)
          .join(' · '),
        fuente: 'Mercado Público',
      })
      if (d.adjuntos && str(d.adjuntos) !== 'descargados') {
        noEncontrado.push({
          id: `mp-adj-${h.id}`,
          titulo: `Bases y anexos (PDF) de ${cod} pendientes`,
          detalle: 'Mercado Público exige CAPTCHA para bajar los PDF de bases. Usa la extensión de Chrome si necesitas revisar cláusulas internas.',
          fuente: 'Mercado Público',
        })
      }
    } else if (tipo === 'caso_abierto') {
      marcarFuente('MP', 'encontro')
      casoAbierto = d
      const cod = str(d.caso)
      const docs = Array.isArray(d.documentos) ? d.documentos.length : 0
      encontrado.push({
        id: `caso-${h.id}`,
        titulo: `Licitación abierta en el harness: ${cod}`,
        detalle: `${docs} documento${docs === 1 ? '' : 's'} indexado${docs === 1 ? '' : 's'} · ${num(d.hallazgos_registrados) ?? 0} hallazgos F4.`,
        fuente: 'Mercado Público',
      })
    } else if (tipo === 'presupuesto') {
      marcarFuente('IPMIC', 'encontro')
      presupuesto = d
      const r = (d.resumen ?? {}) as Record<string, unknown>
      const act = num(r.monto_actualizado_clp)
      const delta = num(r.delta_pct)
      encontrado.push({
        id: `pres-${h.id}`,
        titulo: `Presupuesto al presente: ${act ? montoCorto(act) : 'calculado'}`,
        detalle:
          delta !== null
            ? `Variación INE IPMIC ${delta >= 0 ? '+' : ''}${delta.toFixed(1)}% (${str(r.fecha_base_usada)} → ${str(r.fecha_destino_usada)}).`
            : 'Actualizado con índices oficiales INE IPMIC.',
        fuente: 'INE IPMIC',
      })
      if (d.supuesto_fecha_base) {
        noEncontrado.push({
          id: `pres-sup-${h.id}`,
          titulo: 'Fecha de cálculo del presupuesto no publicada',
          detalle: str(d.supuesto_fecha_base),
          fuente: 'INE IPMIC',
        })
      }
    } else if (tipo === 'riesgo' || tipo === 'diagnostico') {
      marcarFuente('RIESGO', 'encontro')
      const rObj = tipo === 'diagnostico' ? ((d.riesgo_hibrido ?? d) as Record<string, unknown>) : d
      riesgo = rObj
      if (tipo === 'diagnostico' && d.presupuesto) presupuesto = d.presupuesto as Record<string, unknown>
      if (tipo === 'diagnostico' && d.admisibilidad) admisibilidad = d.admisibilidad as Record<string, unknown>
      const sem = str(rObj.semaforo_integrado)
      const mc = (rObj.monte_carlo_oferta ?? {}) as Record<string, unknown>
      encontrado.push({
        id: `riesgo-${h.id}`,
        titulo: `Evaluación de riesgo: ${sem ? sem.replace('_', ' ') : 'completa'}`,
        detalle:
          num(mc.margen_esperado_pct) !== null
            ? `Margen esperado ${num(mc.margen_esperado_pct)?.toFixed(1)}% · Prob. pérdida ${num(mc.prob_perdida_pct)?.toFixed(1)}% (Monte Carlo).`
            : 'Simulación de riesgo, M7 y curva de valor esperado listas.',
        fuente: 'Motor de riesgo',
      })
      const advs = Array.isArray(rObj.advertencias) ? (rObj.advertencias as unknown[]) : []
      if (advs.length > 0) {
        noEncontrado.push({
          id: `riesgo-adv-${h.id}`,
          titulo: 'Supuestos activos del modelo de riesgo',
          detalle: str(advs[0]),
          fuente: 'Motor de riesgo',
        })
      }
    } else if (tipo === 'admisibilidad') {
      admisibilidad = d
      encontrado.push({
        id: `adm-${h.id}`,
        titulo: 'Checklist de admisibilidad revisado',
        detalle: h.resumen || 'Garantías, anexos y cierre contrastados.',
        fuente: 'Admisibilidad',
      })
    } else if (tipo === 'hallazgos') {
      hallazgos = Array.isArray(d.hallazgos) ? (d.hallazgos as Record<string, unknown>[]) : []
      if (hallazgos.length > 0) {
        encontrado.push({
          id: `hall-${h.id}`,
          titulo: `${hallazgos.length} hallazgo${hallazgos.length === 1 ? '' : 's'} verificado${hallazgos.length === 1 ? '' : 's'} (F4)`,
          detalle: 'Pendientes de aprobación humana.',
          fuente: 'Revisión F4',
        })
      }
    } else if (tipo === 'mop_vigencia') {
      const est = str(d.estado)
      if (est === 'inscrito') {
        marcarFuente('MOP', 'encontro')
        encontrado.push({
          id: `mop-${h.id}`,
          titulo: `Registro MOP vigente: ${str(d.nombre) || str(d.rut)}`,
          detalle: str(d.resumen_texto) || 'Certificado MOP verificado.',
          fuente: 'Registro MOP',
        })
      } else {
        marcarFuente('MOP', est === 'error' ? 'error' : 'vacio')
        noEncontrado.push({
          id: `mop-no-${h.id}`,
          titulo: est === 'sin_inscripcion' ? 'RUT sin inscripción en el Registro MOP' : 'Registro MOP no habilitado',
          detalle: str(d.resumen_texto) || str(d.mensaje_error) || 'No se pudo verificar vigencia MOP.',
          fuente: 'Registro MOP',
        })
      }
    } else if (tipo === 'postulacion_cruce') {
      marcarFuente('MOP', 'encontro')
      marcarFuente('MP', 'encontro')
      const lics = Array.isArray(d.licitaciones) ? (d.licitaciones as Record<string, unknown>[]) : []
      const res = (d.resumen ?? {}) as Record<string, unknown>
      encontrado.push({
        id: `post-cruce-${h.id}`,
        titulo: `Cruce DS 75: ${num(res.total) ?? lics.length} licitaciones evaluadas (${num(res.elegibles) ?? 0} elegibles)`,
        detalle: `${num(res.con_brecha) ?? 0} con brecha normativa · ${num(res.revisar_bases) ?? 0} para confirmar en bases.`,
        fuente: 'Postulación MOP',
      })
      for (const l of lics) {
        const cod = str(l.codigo)
        if (!cod) continue
        candidatosMap.set(`MP:${cod}`, {
          id: `MP:${cod}`,
          origen: 'Mercado Público',
          codigo: cod,
          nombre: capitalizar(str(l.nombre)),
          subtitulo: `${str(l.etiqueta)} · ${str(l.motivo)}`,
          estado: str(l.etiqueta) || str(l.estado) || null,
          monto: num(l.monto_estimado_clp),
          promptSeleccion: `Prepara el paquete de postulación para la licitación ${cod} (${capitalizar(str(l.nombre))}) y revisa su admisibilidad y riesgo.`,
        })
      }
    } else if (tipo === 'postulacion_paquete') {
      marcarFuente('MOP', 'encontro')
      marcarFuente('MP', 'encontro')
      if (d.admisibilidad && typeof d.admisibilidad === 'object') {
        admisibilidad = d.admisibilidad as Record<string, unknown>
      }
      const ds75 = (d.elegibilidad_ds75 ?? {}) as Record<string, unknown>
      encontrado.push({
        id: `post-paq-${h.id}`,
        titulo: `Paquete de postulación listo: ${str(d.codigo)}`,
        detalle: ds75.etiqueta ? `DS 75: ${str(ds75.etiqueta)} (${str(ds75.motivo)})` : 'Ficha y checklist de admisibilidad generados.',
        fuente: 'Postulación MOP',
      })
    } else if (tipo === 'casos_listar') {
      const items = Array.isArray(d.items) ? (d.items as Record<string, unknown>[]) : []
      if (items.length > 0) {
        for (const it of items) {
          const cod = str(it.codigo)
          if (!cod || candidatosMap.has(`MP:${cod}`)) continue
          candidatosMap.set(`LOCAL:${cod}`, {
            id: `LOCAL:${cod}`,
            origen: 'Local',
            codigo: cod,
            nombre: capitalizar(str(it.nombre)),
            subtitulo: `${num(it.documentos) ?? 0} doc${num(it.documentos) === 1 ? '' : 's'} · ${num(it.hallazgos_registrados) ?? 0} hallazgos`,
            estado: str(it.adjuntos) || 'Descargada',
            monto: null,
            promptSeleccion: `Abre la licitación local ${cod} (${capitalizar(str(it.nombre))}) y muéstrame su resumen, presupuesto actualizado y riesgo.`,
            rutaLocal: `/caso/${cod}`,
          })
        }
      }
    }
  }

  const fuentes: ResumenEstadoFuentes[] = [
    { clave: 'MP', nombre: 'Mercado Público', estado: estadoFuente.MP },
    { clave: 'MOP', nombre: 'Registro MOP', estado: estadoFuente.MOP },
    { clave: 'BIP', nombre: 'BIP', estado: estadoFuente.BIP },
    { clave: 'SEIA', nombre: 'SEIA', estado: estadoFuente.SEIA },
    { clave: 'IPMIC', nombre: 'INE IPMIC', estado: estadoFuente.IPMIC },
    { clave: 'RIESGO', nombre: 'Riesgo', estado: estadoFuente.RIESGO },
  ]

  return {
    fuentes,
    encontrado,
    noEncontrado,
    candidatos: [...candidatosMap.values()],
    proyectoActivo,
    licitacionesProyecto,
    lineaTiempo,
    presupuesto,
    riesgo,
    admisibilidad,
    hallazgos,
    casoAbierto,
  }
}

type PestanaPanel = 'resumen' | 'candidatos' | 'analisis' | 'trazas'

export function PanelHallazgos({
  herramientas,
  opcionesActivas,
  ocupado,
  onEnviarPrompt,
  onCerrar,
}: {
  herramientas: HerramientaChat[]
  opcionesActivas: OpcionRecomendada[]
  ocupado: boolean
  onEnviarPrompt: (prompt: string) => void
  onCerrar: () => void
}) {
  const [pestana, setPestana] = useState<PestanaPanel>('resumen')
  const estado = useMemo(() => derivarEstadoPanel(herramientas), [herramientas])

  const tieneAnalisis = Boolean(estado.proyectoActivo || estado.presupuesto || estado.riesgo || estado.admisibilidad || estado.casoAbierto)
  const corriendo = herramientas.filter((h) => h.estado === 'corriendo')

  const pestanaVisible: PestanaPanel =
    pestana === 'candidatos' && estado.candidatos.length === 0 && !corriendo.length
      ? 'resumen'
      : pestana === 'analisis' && !tieneAnalisis
        ? 'resumen'
        : pestana

  return (
    <aside className="panel-hallazgos vidrio" aria-label="Ventana de hallazgos del agente">
      <div className="panel-hallazgos__cab">
        <div className="panel-hallazgos__tit">
          <span className={`punto${corriendo.length ? ' punto--trabajando' : estado.encontrado.length ? '' : ' punto--apagado'}`} />
          <div>
            <h2>Hallazgos en vivo</h2>
            <p className="nota">
              {corriendo.length
                ? `${etiquetaHerramienta(corriendo[corriendo.length - 1].nombre)}…`
                : `${estado.encontrado.length} encontrado${estado.encontrado.length === 1 ? '' : 's'} · ${estado.noEncontrado.length} sin dato`}
            </p>
          </div>
        </div>
        <button type="button" className="panel-hallazgos__cerrar" onClick={onCerrar} aria-label="Ocultar panel derecho" title="Ocultar panel">
          ✕
        </button>
      </div>

      {/* Cobertura de fuentes */}
      <div className="panel-fuentes" aria-label="Fuentes consultadas">
        {estado.fuentes.map((f) => (
          <span key={f.clave} className={`fuente-pill fuente-pill--${f.estado}`}>
            <i aria-hidden />
            {f.nombre}
          </span>
        ))}
      </div>

      {/* Pestañas del panel derecho */}
      <div className="panel-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={pestanaVisible === 'resumen'}
          className="panel-tab"
          onClick={() => setPestana('resumen')}
        >
          Resumen
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={pestanaVisible === 'candidatos'}
          className="panel-tab"
          onClick={() => setPestana('candidatos')}
          disabled={estado.candidatos.length === 0}
        >
          Candidatos {estado.candidatos.length > 0 && <span className="panel-tab__n">{estado.candidatos.length}</span>}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={pestanaVisible === 'analisis'}
          className="panel-tab"
          onClick={() => setPestana('analisis')}
          disabled={!tieneAnalisis}
        >
          Análisis
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={pestanaVisible === 'trazas'}
          className="panel-tab"
          onClick={() => setPestana('trazas')}
        >
          Actividad {herramientas.length > 0 && <span className="panel-tab__n">{herramientas.length}</span>}
        </button>
      </div>

      <div className="panel-cuerpo">
        {herramientas.length === 0 ? (
          <div className="panel-vacio">
            <p className="panel-vacio__t">Aquí verás lo que el agente encuentra y lo que falta</p>
            <p className="nota">
              Cada búsqueda en Mercado Público, BIP, SEIA, INE IPMIC y Monte Carlo aparece acá estructurada para que puedas
              seleccionar proyectos o licitaciones con un clic.
            </p>
          </div>
        ) : pestanaVisible === 'resumen' ? (
          <div className="panel-stack">
            {/* QUÉ ENCONTRÓ */}
            <section className="panel-bloque">
              <div className="panel-bloque__cab">
                <h3 className="panel-bloque__t panel-bloque__t--ok">Qué encontró</h3>
                <span className="mono panel-bloque__n">{estado.encontrado.length}</span>
              </div>
              {estado.encontrado.length === 0 ? (
                <p className="nota">
                  {corriendo.length ? 'Consultando fuentes…' : 'Todavía no hay coincidencias confirmadas en las fuentes consultadas.'}
                </p>
              ) : (
                <ul className="panel-lista">
                  {estado.encontrado.map((it) => (
                    <li key={it.id} className="panel-item panel-item--ok">
                      <div className="panel-item__top">
                        <b>{it.titulo}</b>
                        <span className="panel-item__tag">{it.fuente}</span>
                      </div>
                      <p>{it.detalle}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* QUÉ NO ENCONTRÓ */}
            <section className="panel-bloque">
              <div className="panel-bloque__cab">
                <h3 className="panel-bloque__t panel-bloque__t--falta">Qué no encontró o falta verificar</h3>
                <span className="mono panel-bloque__n">{estado.noEncontrado.length}</span>
              </div>
              {estado.noEncontrado.length === 0 ? (
                <p className="nota">Sin brechas detectadas hasta ahora en las herramientas ejecutadas.</p>
              ) : (
                <ul className="panel-lista">
                  {estado.noEncontrado.map((it) => (
                    <li key={it.id} className="panel-item panel-item--falta">
                      <div className="panel-item__top">
                        <b>{it.titulo}</b>
                        <span className="panel-item__tag">{it.fuente}</span>
                      </div>
                      <p>{it.detalle}</p>
                      {it.accion && (
                        <button
                          type="button"
                          className="btn-chip btn-chip--sutil"
                          disabled={ocupado}
                          onClick={() => onEnviarPrompt(it.accion!.prompt)}
                        >
                          → {it.accion.label}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* CANDIDATOS RÁPIDOS PARA SELECCIONAR */}
            {estado.candidatos.length > 0 && (
              <section className="panel-bloque">
                <div className="panel-bloque__cab">
                  <h3 className="panel-bloque__t">Obras y licitaciones para seleccionar</h3>
                  {estado.candidatos.length > 4 && (
                    <button type="button" className="panel-link" onClick={() => setPestana('candidatos')}>
                      Ver todos ({estado.candidatos.length})
                    </button>
                  )}
                </div>
                <div className="panel-candidatos">
                  {estado.candidatos.slice(0, 4).map((c) => (
                    <TarjetaCandidato key={c.id} c={c} ocupado={ocupado} onSeleccionar={() => onEnviarPrompt(c.promptSeleccion)} />
                  ))}
                </div>
              </section>
            )}

            {/* OPCIONES RECOMENDADAS DEL ÚLTIMO TURNO */}
            {opcionesActivas.length > 0 && (
              <section className="panel-bloque">
                <div className="panel-bloque__cab">
                  <h3 className="panel-bloque__t">Siguientes pasos recomendados</h3>
                </div>
                <div className="panel-acciones">
                  {opcionesActivas.map((op, idx) => (
                    <button
                      key={`${op.label}-${idx}`}
                      type="button"
                      className={`btn-chip btn-chip--${op.tipo ?? 'explorar'}`}
                      disabled={ocupado}
                      onClick={() => onEnviarPrompt(op.prompt)}
                    >
                      <span>{op.label}</span>
                      <span aria-hidden>→</span>
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>
        ) : pestanaVisible === 'candidatos' ? (
          <div className="panel-candidatos">
            {estado.candidatos.map((c) => (
              <TarjetaCandidato key={c.id} c={c} ocupado={ocupado} onSeleccionar={() => onEnviarPrompt(c.promptSeleccion)} />
            ))}
          </div>
        ) : pestanaVisible === 'analisis' ? (
          <VistaAnalisisPanel estado={estado} ocupado={ocupado} onEnviarPrompt={onEnviarPrompt} />
        ) : (
          <ol className="panel-trazas">
            {herramientas.map((h) => (
              <li key={h.id} className={`traza-item traza-item--${h.estado}`}>
                <div className="traza-item__cab">
                  <span className="traza-item__estado">
                    {h.estado === 'corriendo' ? '⟳' : h.estado === 'ok' ? '✓' : '!'}
                  </span>
                  <b>{etiquetaHerramienta(h.nombre)}</b>
                  {h.duracionMs != null && <span className="mono traza-item__ms">{(h.duracionMs / 1000).toFixed(1)}s</span>}
                </div>
                {detalleHerramienta(h.input) && <p className="traza-item__args">{detalleHerramienta(h.input)}</p>}
                {resultadoHerramienta(h) && <p className="traza-item__res">{resultadoHerramienta(h)}</p>}
              </li>
            ))}
          </ol>
        )}
      </div>
    </aside>
  )
}

function TarjetaCandidato({
  c,
  ocupado,
  onSeleccionar,
}: {
  c: CandidatoPanel
  ocupado: boolean
  onSeleccionar: () => void
}) {
  const seguidos = useProyectosSeguidos()
  const esLicitacion = c.origen === 'Mercado Público' || c.origen === 'Local'
  const yaSeguida = esLicitacion && seguidos.some((p) => p.codigo === c.codigo)

  return (
    <article className="cand-card">
      <div className="cand-card__top">
        <span className={`cand-card__origen cand-card__origen--${c.origen === 'BIP' ? 'bip' : c.origen === 'Local' ? 'local' : 'mp'}`}>
          {c.origen}
        </span>
        <span className="mono cand-card__cod">{c.codigo}</span>
        {c.estado && <span className="cand-card__est">{estadoLegible(c.estado)}</span>}
      </div>
      <h4 className="cand-card__nom">{c.nombre}</h4>
      <p className="cand-card__sub">
        {c.subtitulo}
        {c.monto ? ` · ${montoCorto(c.monto)}` : ''}
      </p>
      <div className="cand-card__pie">
        <button type="button" className="btn-seleccionar" disabled={ocupado} onClick={onSeleccionar}>
          Seleccionar en el chat →
        </button>
        {esLicitacion && (
          <button
            type="button"
            className={`btn-seguir btn-seguir--sm${yaSeguida ? ' btn-seguir--activo' : ''}`}
            onClick={() =>
              seguirProyecto({
                codigo: c.codigo,
                nombre: c.nombre,
                organismo: c.subtitulo || 'Mercado Público',
                monto: c.monto,
                etapa: 'estudio',
                origen: 'copiloto',
              })
            }
          >
            {yaSeguida ? 'En seguimiento ✓' : '+ Seguir'}
          </button>
        )}
        {esLicitacion && (
          <Link to={`/proyecto/${encodeURIComponent(c.codigo)}`} className="panel-link">
            Expediente →
          </Link>
        )}
      </div>
    </article>
  )
}

function VistaAnalisisPanel({
  estado,
  ocupado,
  onEnviarPrompt,
}: {
  estado: EstadoPanel
  ocupado: boolean
  onEnviarPrompt: (prompt: string) => void
}) {
  const seguidos = useProyectosSeguidos()
  const pres = (estado.presupuesto?.resumen ?? estado.riesgo?.presupuesto_al_presente ?? null) as Record<string, unknown> | null
  const riesgo = estado.riesgo
  const mc = (riesgo?.monte_carlo_oferta ?? null) as Record<string, unknown> | null
  const m7 = (riesgo?.desierta_m7 ?? null) as Record<string, unknown> | null
  const recs = (riesgo?.recomendaciones_precio ?? null) as Record<string, unknown> | null
  const opt = (recs?.optimo_valor_esperado ?? null) as Record<string, unknown> | null
  const cons = (recs?.conservador_max_15pct_perdida ?? null) as Record<string, unknown> | null
  const curva = Array.isArray(riesgo?.curva_valor_esperado)
    ? (riesgo.curva_valor_esperado as Record<string, unknown>[])
    : []
  const maxAbsVe = Math.max(1, ...curva.map((p) => Math.abs(num(p.valor_esperado_clp) ?? 0)))

  const proy = estado.proyectoActivo
  const codigoActivo =
    str(riesgo?.codigo) ||
    str(estado.casoAbierto?.codigo) ||
    estado.candidatos.find((c) => c.origen !== 'BIP')?.codigo ||
    ''
  const nombreActivo =
    str(estado.casoAbierto?.nombre) ||
    str(proy?.nombre) ||
    estado.candidatos.find((c) => c.codigo === codigoActivo)?.nombre ||
    (codigoActivo ? `Licitación ${codigoActivo}` : '')
  const yaEnSeguimiento = !!codigoActivo && seguidos.some((p) => p.codigo === codigoActivo)

  const guardarAnalisisEnSeguimiento = () => {
    if (!codigoActivo) return
    const cobertura: CoberturaProyecto = {}
    if (riesgo) {
      const sem = str(riesgo.semaforo_integrado)
      cobertura.riesgo = {
        estado: sem === 'favorable' ? 'ok' : sem === 'alto_riesgo' ? 'alta' : 'media',
        semaforo: sem.replace('_', ' ') || 'evaluado',
        margenPct: num(mc?.margen_esperado_pct) ?? undefined,
        optimoClp: num(opt?.oferta_clp) ?? undefined,
      }
    }
    if (proy) {
      const desiertas = estado.licitacionesProyecto.filter((l) => /desiert/i.test(str(l.estado))).length
      cobertura.bip = {
        estado: desiertas > 0 ? 'alta' : 'ok',
        codigoBip: str(proy.codigo_bip) || undefined,
        desiertas,
        etiqueta: str(proy.codigo_bip) ? `BIP ${str(proy.codigo_bip)}` : 'BIP consultado',
      }
    }
    if (estado.hallazgos.length > 0) {
      const hs = estado.hallazgos.map((h) => ({
        severidad: (['alta', 'media', 'baja'].includes(str(h.severidad)) ? str(h.severidad) : 'media') as Severidad,
      }))
      cobertura.bases = coberturaDesdeHallazgos(hs)
    }
    seguirProyecto({
      codigo: codigoActivo,
      nombre: nombreActivo || codigoActivo,
      organismo: str(estado.casoAbierto?.mandante) || 'Mercado Público',
      monto: num(pres?.monto_original_clp ?? pres?.monto_publicado_clp) ?? null,
      codigoBip: str(proy?.codigo_bip) || null,
      etapa: 'estudio',
      origen: 'copiloto',
      cobertura,
    })
  }

  return (
    <div className="panel-stack">
      {codigoActivo && (
        <section className="panel-bloque panel-bloque--puente">
          <div>
            <span className="mono cand-card__cod">{codigoActivo}</span>
            <p className="nota" style={{ margin: '2px 0 0' }}>
              Lleva este análisis del Copiloto directo a tu tablero de Seguimiento.
            </p>
          </div>
          <div className="panel-acciones" style={{ marginTop: 8 }}>
            <button
              type="button"
              className={`btn-seguir${yaEnSeguimiento ? ' btn-seguir--activo' : ''}`}
              onClick={guardarAnalisisEnSeguimiento}
            >
              {yaEnSeguimiento ? 'Actualizar en Seguimiento ✓' : '+ Guardar en Seguimiento'}
            </button>
            <Link to={`/proyecto/${encodeURIComponent(codigoActivo)}`} className="panel-link">
              Abrir expediente →
            </Link>
          </div>
        </section>
      )}
      {pres && (
        <section className="panel-bloque">
          <div className="panel-bloque__cab">
            <h3 className="panel-bloque__t">Presupuesto al presente (INE IPMIC)</h3>
          </div>
          <div className="panel-kpis">
            <div className="panel-kpi">
              <span>Publicado</span>
              <strong className="mono">{montoCorto(num(pres.monto_original_clp ?? pres.monto_publicado_clp))}</strong>
            </div>
            <div className="panel-kpi panel-kpi--dest">
              <span>Actualizado</span>
              <strong className="mono">{montoCorto(num(pres.monto_actualizado_clp))}</strong>
            </div>
            <div className="panel-kpi">
              <span>Variación</span>
              <strong className="mono">
                {num(pres.delta_pct) !== null ? `${(num(pres.delta_pct) ?? 0) >= 0 ? '+' : ''}${num(pres.delta_pct)?.toFixed(1)}%` : '—'}
              </strong>
            </div>
          </div>
          {str(pres.fecha_base_usada) && (
            <p className="nota">
              Base {str(pres.fecha_base_usada)} → {str(pres.fecha_destino_usada)}
            </p>
          )}
        </section>
      )}

      {riesgo && (
        <section className="panel-bloque">
          <div className="panel-bloque__cab">
            <h3 className="panel-bloque__t">Riesgo y oferta (M7 + Monte Carlo)</h3>
            {str(riesgo.semaforo_integrado) && (
              <span
                className={`veredicto veredicto--${
                  str(riesgo.semaforo_integrado) === 'favorable'
                    ? 'ok'
                    : str(riesgo.semaforo_integrado) === 'alto_riesgo'
                      ? 'alta'
                      : 'media'
                }`}
              >
                {str(riesgo.semaforo_integrado).replace('_', ' ')}
              </span>
            )}
          </div>
          <div className="panel-kpis panel-kpis--2">
            {m7 && (
              <div className="panel-kpi">
                <span>Riesgo desierta (M7)</span>
                <strong className="mono">{((num(m7.probabilidad) ?? 0) * 100).toFixed(1)}%</strong>
                <small>{str(m7.nivel)}</small>
              </div>
            )}
            {mc && (
              <>
                <div className="panel-kpi">
                  <span>Margen esperado</span>
                  <strong className="mono">{num(mc.margen_esperado_pct)?.toFixed(1) ?? '—'}%</strong>
                  <small>P10: {num(mc.margen_p10_pct)?.toFixed(1) ?? '—'}%</small>
                </div>
                <div className="panel-kpi">
                  <span>Prob. de pérdida</span>
                  <strong className="mono">{num(mc.prob_perdida_pct)?.toFixed(1) ?? '—'}%</strong>
                  <small>CVaR10: {num(mc.cvar_10_pct)?.toFixed(1) ?? '—'}%</small>
                </div>
              </>
            )}
            {opt && (
              <div className="panel-kpi panel-kpi--dest">
                <span>Óptimo valor esperado</span>
                <strong className="mono">{montoCorto(num(opt.oferta_clp))}</strong>
                <small>
                  {((num(opt.razon_sobre_presupuesto_actualizado) ?? 0) * 100).toFixed(0)}% del actualizado
                </small>
              </div>
            )}
          </div>

          {cons && (
            <p className="nota">
              Alternativa conservadora (≤15% pérdida): <strong className="mono">{montoCorto(num(cons.oferta_clp))}</strong> (margen esp.{' '}
              {num(cons.margen_esperado_pct)?.toFixed(1)}%).
            </p>
          )}

          {curva.length > 0 && (
            <div className="mini-curva" aria-label="Curva de valor esperado por precio">
              <p className="nota">Valor esperado según razón oferta / presupuesto actualizado:</p>
              <div className="mini-curva__barras">
                {curva.map((pt, i) => {
                  const ve = num(pt.valor_esperado_clp) ?? 0
                  const pct = Math.max(8, Math.round((Math.abs(ve) / maxAbsVe) * 100))
                  const esOpt = opt && num(opt.oferta_clp) === num(pt.oferta_clp)
                  return (
                    <div
                      key={i}
                      className={`mini-curva__col${esOpt ? ' es-opt' : ''}`}
                      title={`Oferta ${montoCorto(num(pt.oferta_clp))} · VE ${montoCorto(ve)} · P(ganar) ${num(pt.prob_ganar_pct)?.toFixed(0)}%`}
                    >
                      <div className={`mini-curva__bar${ve < 0 ? ' neg' : ''}`} style={{ height: `${pct}%` }} />
                      <span className="mono">{Math.round((num(pt.razon_sobre_presupuesto_actualizado) ?? 0) * 100)}%</span>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          <div className="panel-acciones" style={{ marginTop: 12 }}>
            <button
              type="button"
              className="btn-chip btn-chip--analizar"
              disabled={ocupado}
              onClick={() => onEnviarPrompt('Recalcula el riesgo asumiendo que mi costo propio es 84% del presupuesto actualizado y plazo de 14 meses.')}
            >
              <span>Sensibilizar con mi costo propio</span>
              <span aria-hidden>→</span>
            </button>
          </div>
        </section>
      )}

      {proy && (
        <section className="panel-bloque">
          <div className="panel-bloque__cab">
            <h3 className="panel-bloque__t">Historia del proyecto (BIP {str(proy.codigo_bip)})</h3>
          </div>
          <p className="cand-card__nom">{capitalizar(str(proy.nombre))}</p>
          <p className="nota">
            {[str(proy.region), str(proy.etapa_actual), proy.desde && proy.hasta ? `${proy.desde}–${proy.hasta}` : '']
              .filter(Boolean)
              .join(' · ')}
          </p>

          {estado.lineaTiempo.length > 0 && (
            <ol className="panel-linea">
              {estado.lineaTiempo.slice(-12).map((h, i) => (
                <li key={i}>
                  <span className="mono">{str(h.fecha).slice(0, 10) || '—'}</span>
                  <span className="panel-linea__f">{str(h.fuente)}</span>
                  <span>{str(h.hecho)}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      {estado.hallazgos.length > 0 && (
        <section className="panel-bloque">
          <div className="panel-bloque__cab">
            <h3 className="panel-bloque__t">Hallazgos verificados F4 ({estado.hallazgos.length})</h3>
          </div>
          <ul className="panel-lista">
            {estado.hallazgos.map((h, i) => (
              <li key={i} className="panel-item panel-item--ok">
                <div className="panel-item__top">
                  <b>{str(h.tipo)}</b>
                  <span className="panel-item__tag">{str(h.severidad)}</span>
                </div>
                <p>{str(h.explicacion)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

/** Los estados llegan como claves internas («pendiente_humano»): se muestran en palabras. */
const ESTADOS_LEGIBLES: Record<string, string> = {
  pendiente_humano: 'Por revisar',
  registrados: 'Con hallazgos',
  sin_bases: 'Sin bases',
  sin_consultar: 'Sin consultar',
  no_aplica: 'No aplica',
}

function estadoLegible(estado: string): string {
  const conocido = ESTADOS_LEGIBLES[estado]
  if (conocido) return conocido
  const texto = estado.replaceAll('_', ' ')
  return texto.charAt(0).toUpperCase() + texto.slice(1)
}
