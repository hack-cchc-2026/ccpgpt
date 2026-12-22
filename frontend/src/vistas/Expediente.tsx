import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  api,
  useCorrida,
  usePeticion,
  type ConversacionGuardada,
  type EntradaRiesgo,
  type HistoriaBIP,
  type Licitacion,
  type ElegibilidadDS127,
  type PaquetePostulacion,
  type PreparacionRevision,
  type ResultadoRiesgo,
} from '../api.ts'
import { casosIlustrativos, documentosOferta } from '../datos/ilustrativos.ts'
import { buscarFicha, type FichaMP } from '../datos/mercado.ts'
import { useDecisiones } from '../decisiones.ts'
import { capitalizar, diasHasta, fechaCorta, formatoEntero, montoCorto, nombrePropio, TIPO_LICITACION } from '../formato.ts'
import { CasoContext, type CasoCtx } from '../ui/contexto.ts'
import { guardarDesdeRENAC, minvuVigente, useEmpresaMOP } from '../ui/empresa.ts'
import { etiquetaInscripcionMINVU, topesCategoria } from '../ui/minvu.ts'
import { escribirMemoria, leerMemoria, useMemoria } from '../ui/memoria.ts'
import { abrirChat } from '../ui/chats.ts'
import {
  OPCIONES_ETAPA,
  valorEtapa,
  actualizarCobertura,
  agregarItemChecklist,
  coberturaDesdeHallazgos,
  dejarDeSeguir,
  guardarNotasProyecto,
  moverEtapa,
  proximoHito,
  seguirProyecto,
  toggleChecklistProyecto,
  tonoClasificacionDS75,
  useProyectosSeguidos,
  type ClienteAnalizado,
  type EtapaProyecto,
  type FechasProyecto,
  type TonoCobertura,
} from '../ui/seguimiento.ts'
import { HallazgosGlass } from './Hallazgos.tsx'
import { HistoriaProyecto } from './HistoriaProyecto.tsx'
import { PasoCliente } from './PasoCliente.tsx'
import { Oferta } from './Oferta.tsx'
import { Presupuesto } from './Presupuesto.tsx'
import { AnalisisRiesgo } from './Riesgo.tsx'

type PasoId = 'resumen' | 'historia' | 'bases' | 'cliente' | 'precio' | 'postulacion'

const PASOS: { id: PasoId; num: string; titulo: string; sub: string }[] = [
  { id: 'resumen', num: '1', titulo: 'Resumen y MOP', sub: '¿Puedo postular?' },
  { id: 'historia', num: '2', titulo: 'Historia BIP/SEIA', sub: '¿Tiene bandera roja?' },
  { id: 'bases', num: '3', titulo: 'Bases y hallazgos', sub: '¿Qué trampas hay?' },
  { id: 'cliente', num: '4', titulo: 'Análisis de cliente y competidores', sub: '¿Cómo se comporta?' },
  { id: 'precio', num: '5', titulo: 'Precio y riesgo', sub: '¿A cuánto oferto?' },
  { id: 'postulacion', num: '6', titulo: 'Postulación y foro', sub: '¿Qué entrego?' },
]

const urlMercado = (codigo: string) =>
  `https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idlicitacion=${encodeURIComponent(codigo)}`

const str = (v: unknown): string => (typeof v === 'string' ? v : '')
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

/**
 * Expediente unificado de una licitación o proyecto.
 * Reúne en 6 pasos ordenados: Ficha + DS 75, Historia BIP/SEIA, Bases y hallazgos F4, Análisis del cliente,
 * Simulador de precio/riesgo + Comparables, y Paquete de postulación + Foro + Checklist.
 */
export function Expediente() {
  const params = useParams<{ codigo?: string; caso?: string }>()
  const identificador = params.codigo ?? params.caso ?? ''   // el router ya lo decodifica
  const [searchParams, setSearchParams] = useSearchParams()
  const navegar = useNavigate()

  const proyectos = useProyectosSeguidos()
  const { rut, perfil: perfilMOP } = useEmpresaMOP()
  const { datos: casosReales, error: errorCasos } = usePeticion(api.casos)

  // Resuelve todas las fuentes posibles para el mismo proyecto
  const casoIlustrativo = useMemo(
    () => casosIlustrativos.find((c) => c.caso === identificador || c.licitacion.codigo === identificador) ?? null,
    [identificador],
  )
  const casoReal = useMemo(
    () => (casosReales ?? []).find((c) => c.caso === identificador || c.licitacion.codigo === identificador) ?? null,
    [casosReales, identificador],
  )
  const codigoCanonico = casoReal?.licitacion.codigo ?? casoIlustrativo?.licitacion.codigo ?? identificador
  const fichaMP: FichaMP | null = useMemo(() => buscarFicha(codigoCanonico), [codigoCanonico])
  const seguido = useMemo(
    () => proyectos.find((p) => p.codigo === codigoCanonico || p.casoId === identificador) ?? null,
    [proyectos, codigoCanonico, identificador],
  )

  // Si el código no está ni en mercado.json ni en casos ni en seguimiento, intentamos cargarlo en vivo
  const [fichaViva, setFichaViva] = useState<PreparacionRevision | null>(null)
  const [errorViva, setErrorViva] = useState<string | null>(null)

  const sinFuente = !fichaMP && !casoReal && !casoIlustrativo && !seguido && !!codigoCanonico
  // espera la lista de casos: puede que ya esté descargada y no haga falta ir a Mercado Público
  const necesitaViva = sinFuente && (casosReales !== null || errorCasos !== null)
  useEffect(() => {
    if (!necesitaViva) return
    let activo = true
    setErrorViva(null)
    api
      .prepararRevision(codigoCanonico)
      .then((r) => {
        if (activo) setFichaViva(r)
      })
      .catch((e: Error) => {
        if (activo) setErrorViva(e.message)
      })
    return () => {
      activo = false
    }
  }, [necesitaViva, codigoCanonico])

  // Análisis del organismo comprador, si ya se hizo (con cliente_analizar en el copiloto)
  const organismo = casoReal?.licitacion.mandante ?? fichaMP?.organismo ?? seguido?.organismo ?? fichaViva?.mandante ?? ''
  const [clienteMemoria, setClienteMemoria] = useState<ClienteAnalizado | null>(null)
  useEffect(() => {
    setClienteMemoria(null)
    if (casoIlustrativo || !codigoCanonico) return
    let activo = true
    api
      .clienteDe(codigoCanonico, organismo)
      .then((r) => {
        if (activo) setClienteMemoria(r.cliente)
      })
      .catch(() => {})
    return () => {
      activo = false
    }
  }, [codigoCanonico, organismo, casoIlustrativo])
  const cliente = casoIlustrativo ? null : (clienteMemoria ?? seguido?.cliente ?? null)

  // Paso activo en la URL (?paso=...)
  const pasoParam = searchParams.get('paso') as PasoId | null
  const pasoDefault: PasoId = casoReal || casoIlustrativo ? 'bases' : 'resumen'
  const paso: PasoId = PASOS.some((p) => p.id === pasoParam) ? (pasoParam as PasoId) : pasoDefault
  const elegirPaso = (p: PasoId) => setSearchParams({ paso: p }, { replace: true })

  // Construimos un objeto unificado de la licitación
  const casoId = casoReal?.caso ?? casoIlustrativo?.caso ?? seguido?.casoId ?? codigoCanonico
  const esReal = !casoIlustrativo
  const nombre =
    casoReal?.licitacion.nombre ??
    casoIlustrativo?.licitacion.nombre ??
    fichaMP?.nombre ??
    seguido?.nombre ??
    fichaViva?.nombre ??
    `Licitación ${codigoCanonico}`
  const mandante =
    casoReal?.licitacion.mandante ??
    casoIlustrativo?.licitacion.mandante ??
    fichaMP?.organismo ??
    seguido?.organismo ??
    fichaViva?.mandante ??
    '—'
  const comuna = casoReal?.licitacion.comuna ?? fichaMP?.comuna ?? seguido?.comuna ?? null
  const region = casoReal?.licitacion.region ?? fichaMP?.region ?? seguido?.region ?? null
  const monto =
    casoReal?.licitacion.monto_estimado_clp ??
    casoIlustrativo?.licitacion.monto_estimado_clp ??
    (fichaMP?.moneda === 'CLP' ? fichaMP.monto_estimado : null) ??
    seguido?.monto ??
    fichaViva?.monto_clp ??
    null
  const codigoBip = fichaMP?.codigo_bip ?? seguido?.codigoBip ?? null
  const fechas: FechasProyecto = useMemo(
    () => ({
      publicacion: casoReal?.licitacion.fechas?.publicacion ?? casoIlustrativo?.licitacion.fechas?.publicacion ?? fichaMP?.fechas.publicacion ?? seguido?.fechas.publicacion ?? fichaViva?.publicacion ?? null,
      visita_terreno: fichaMP?.fechas.visita_terreno ?? seguido?.fechas.visita_terreno ?? null,
      cierre_foro: casoReal?.licitacion.fechas?.cierre_foro ?? casoIlustrativo?.licitacion.fechas?.cierre_foro ?? fichaMP?.fechas.preguntas_fin ?? seguido?.fechas.cierre_foro ?? fichaViva?.cierre_foro ?? null,
      respuestas: fichaMP?.fechas.respuestas ?? seguido?.fechas.respuestas ?? null,
      cierre_ofertas: casoReal?.licitacion.fechas?.cierre_ofertas ?? casoIlustrativo?.licitacion.fechas?.cierre_ofertas ?? fichaMP?.fechas.cierre ?? seguido?.fechas.cierre_ofertas ?? fichaViva?.cierre ?? null,
      adjudicacion: fichaMP?.fechas.adjudicacion_estimada ?? seguido?.fechas.adjudicacion ?? null,
    }),
    [casoReal, casoIlustrativo, fichaMP, seguido, fichaViva],
  )

  const licitacionUnificada: Licitacion = useMemo(
    () => ({
      codigo: codigoCanonico,
      nombre,
      mandante,
      tipo_mandante: casoReal?.licitacion.tipo_mandante ?? casoIlustrativo?.licitacion.tipo_mandante ?? 'Obra pública',
      tipo_licitacion: casoReal?.licitacion.tipo_licitacion ?? casoIlustrativo?.licitacion.tipo_licitacion ?? fichaMP?.tipo ?? undefined,
      monto_estimado_clp: monto,
      fechas: {
        publicacion: fechas.publicacion ?? undefined,
        cierre_foro: fechas.cierre_foro ?? undefined,
        cierre_ofertas: fechas.cierre_ofertas ?? undefined,
      },
      documentos: casoReal?.licitacion.documentos ?? casoIlustrativo?.licitacion.documentos ?? [],
    }),
    [codigoCanonico, nombre, mandante, casoReal, casoIlustrativo, fichaMP, monto, fechas],
  )

  // Corrida y decisiones (para Hallazgos, Presupuesto y Oferta)
  const corrida = useCorrida(casoId)
  const decisiones = useDecisiones(casoId)
  const hallazgos = useMemo(
    () =>
      esReal
        ? corrida.hallazgos.length > 0 || corrida.estado !== 'inactiva'
          ? corrida.hallazgos
          : (casoReal?.hallazgos ?? [])
        : (casoIlustrativo?.hallazgos ?? []),
    [esReal, corrida.hallazgos, corrida.estado, casoReal?.hallazgos, casoIlustrativo?.hallazgos],
  )
  const revisados = hallazgos.filter((h) => decisiones.de(h.hallazgo_id)).length

  const casoCtx: CasoCtx = useMemo(
    () => ({
      perfil: 'ofertante',
      caso: casoId,
      licitacion: licitacionUnificada,
      esReal,
      origen: casoReal?.origen,
      hallazgos,
      corrida,
      decisiones,
    }),
    [casoId, licitacionUnificada, esReal, casoReal?.origen, hallazgos, corrida, decisiones],
  )

  // Paquete de postulación (DS 75 + Garantías + Anexos) compartido entre Paso 1 y Paso 5
  const clavePaquete = `expediente:paquete:${codigoCanonico}:${rut.trim()}`
  const [paquete, setPaquete] = useMemoria<PaquetePostulacion | null>(clavePaquete, null)
  const [cargandoPaquete, setCargandoPaquete] = useState(false)
  const [errorPaquete, setErrorPaquete] = useState<string | null>(null)

  const cargarPaquete = useCallback(async () => {
    if (!codigoCanonico || cargandoPaquete) return
    setCargandoPaquete(true)
    setErrorPaquete(null)
    try {
      const res = await api.prepararPostulacion(codigoCanonico, rut.trim() || undefined)
      setPaquete(res)
      escribirMemoria(clavePaquete, res)

      // Actualiza automáticamente la cobertura en Seguimiento si la obra está seguida
      const adm = (res.admisibilidad ?? {}) as Record<string, unknown>
      const checklist = (adm.checklist ?? {}) as Record<string, unknown>
      const garantias = Array.isArray(checklist.garantias) ? checklist.garantias.length : 0
      const anexos = Array.isArray(checklist.anexos_exigidos) ? checklist.anexos_exigidos.length : 0
      const avisos = Array.isArray(adm.avisos) ? adm.avisos.length : 0
      // En obras SERVIU/MINVU manda el Registro MINVU (DS 127); en el resto, el MOP (DS 75).
      const ds75 = res.elegibilidad_ds127 ?? res.elegibilidad_ds75
      if (res.elegibilidad_ds127?.perfil_renac) guardarDesdeRENAC(res.elegibilidad_ds127.perfil_renac)

      actualizarCobertura(codigoCanonico, {
        ...(ds75
          ? {
              mop: {
                estado: tonoClasificacionDS75(ds75.clasificacion),
                clasificacion: ds75.clasificacion,
                etiqueta: ds75.etiqueta,
                motivo: ds75.motivo,
              },
            }
          : {}),
        paquete: {
          estado: avisos > 0 ? 'media' : 'ok',
          garantias,
          anexos,
          avisos,
        },
      })
    } catch (err) {
      setErrorPaquete((err as Error).message)
    } finally {
      setCargandoPaquete(false)
    }
  }, [codigoCanonico, rut, cargandoPaquete, clavePaquete, setPaquete])

  // Sincroniza hallazgos si el proyecto está seguido
  useEffect(() => {
    if (!seguido || !hallazgos.length) return
    const cob = coberturaDesdeHallazgos(hallazgos, revisados)
    if (cob) actualizarCobertura(codigoCanonico, { bases: cob })
  }, [seguido, hallazgos, revisados, codigoCanonico])

  // Consulta BIP editable en Paso 2
  const consultaBipInicial = codigoBip || [nombre, comuna].filter(Boolean).join(' ')
  const [consultaBip, setConsultaBip] = useState(consultaBipInicial)
  const [consultaBipActiva, setConsultaBipActiva] = useState(consultaBipInicial)

  useEffect(() => {
    const base = codigoBip || [nombre, comuna].filter(Boolean).join(' ')
    setConsultaBip(base)
    setConsultaBipActiva(base)
  }, [codigoCanonico, codigoBip, nombre, comuna])

  const alCargarBIP = useCallback(
    (h: HistoriaBIP | null) => {
      if (!h || h.estado !== 'ok' || !h.proyecto) return
      const lics = h.licitaciones ?? []
      const desiertas = lics.filter((l) => /desiert/i.test(l.estado)).length
      const anios = `${h.obra?.desde ?? h.proyecto.desde}–${h.obra?.hasta ?? h.proyecto.hasta}`
      actualizarCobertura(codigoCanonico, {
        bip: {
          estado: desiertas > 0 ? 'alta' : 'ok',
          codigoBip: h.proyecto.codigo_bip,
          desiertas,
          anios,
          etiqueta: desiertas > 0 ? `BIP ${h.proyecto.codigo_bip} · ${desiertas} desierta${desiertas > 1 ? 's' : ''}` : `BIP ${h.proyecto.codigo_bip} (${anios})`,
        },
      })
    },
    [codigoCanonico],
  )

  const alCalcularRiesgo = useCallback(
    (r: ResultadoRiesgo | null) => {
      if (!r) return
      const tono: TonoCobertura =
        r.semaforo_integrado === 'favorable' ? 'ok' : r.semaforo_integrado === 'alto_riesgo' ? 'alta' : 'media'
      actualizarCobertura(codigoCanonico, {
        riesgo: {
          estado: tono,
          semaforo: r.semaforo_integrado.replace('_', ' '),
          margenPct: r.monte_carlo_oferta.margen_esperado_pct,
          optimoClp: r.recomendaciones_precio.optimo_valor_esperado.oferta_clp,
        },
      })
    },
    [codigoCanonico],
  )

  // Entrada base para AnalisisRiesgo
  const entradaRiesgo = useMemo<EntradaRiesgo>(
    () => ({
      codigo: codigoCanonico,
      monto,
      moneda: fichaMP?.moneda ?? 'CLP',
      organismo: mandante,
      nombre,
      publicacion: fechas.publicacion ?? null,
    }),
    [codigoCanonico, monto, fichaMP?.moneda, mandante, nombre, fechas.publicacion],
  )

  const asegurarSeguimiento = (etapa: EtapaProyecto = 'estudio') => {
    return seguirProyecto({
      codigo: codigoCanonico,
      casoId: casoReal?.caso ?? casoIlustrativo?.caso ?? null,
      nombre,
      organismo: mandante,
      comuna,
      region,
      monto,
      moneda: fichaMP?.moneda ?? 'CLP',
      codigoBip,
      fechas,
      etapa,
      origen: casoIlustrativo ? 'ejemplo' : casoReal ? 'caso' : 'mercado',
      ficticia: !!casoIlustrativo,
      cobertura: hallazgos.length ? { bases: coberturaDesdeHallazgos(hallazgos, revisados) } : undefined,
    })
  }

  const abrirEnCopiloto = (prompt: string) => {
    navegar('/consulta', { state: { promptInicial: prompt } })
  }

  // Notas locales (si aún no está seguido, escribir las guarda y sigue el proyecto)
  const [notas, setNotas] = useState(seguido?.notas ?? '')
  useEffect(() => {
    setNotas(seguido?.notas ?? '')
  }, [seguido?.notas, codigoCanonico])

  // Estado y resumen corto de cada paso en el roadmap
  const resumenPaso = (id: PasoId): { tono: TonoCobertura | null; detalle: string } => {
    const cob = seguido?.cobertura
    if (id === 'resumen') {
      const ds = paquete?.elegibilidad_ds127 ?? paquete?.elegibilidad_ds75   // en obras SERVIU/MINVU manda el DS 127
      if (ds) return { tono: tonoClasificacionDS75(ds.clasificacion), detalle: ds.etiqueta }
      if (cob?.mop) return { tono: cob.mop.estado, detalle: cob.mop.etiqueta }
      return { tono: null, detalle: rut ? 'Cruzar DS 75' : 'Sin RUT MOP' }
    }
    if (id === 'historia') {
      if (cob?.bip) return { tono: cob.bip.estado, detalle: cob.bip.etiqueta }
      const mem = leerMemoria<HistoriaBIP>(`historia:res:${consultaBipActiva}`)
      if (mem?.estado === 'ok' && mem.proyecto) return { tono: 'ok', detalle: `BIP ${mem.proyecto.codigo_bip}` }
      return { tono: null, detalle: 'Sin consultar' }
    }
    if (id === 'bases') {
      if (hallazgos.length > 0) {
        const altas = hallazgos.filter((h) => h.severidad === 'alta').length
        return {
          tono: altas > 0 ? 'alta' : 'media',
          detalle: `${hallazgos.length} hallazgo${hallazgos.length === 1 ? '' : 's'}`,
        }
      }
      if (cob?.bases) return { tono: cob.bases.estado, detalle: `${cob.bases.total} hallazgos` }
      return { tono: null, detalle: 'Pendiente' }
    }
    if (id === 'cliente') {
      if (!cliente?.con_metricas) return { tono: null, detalle: 'Sin analizar' }
      return { tono: cliente.preliminar ? 'media' : 'ok', detalle: `${cliente.licitaciones ?? 0} licitaciones` }
    }
    if (id === 'precio') {
      if (cob?.riesgo) {
        return {
          tono: cob.riesgo.estado,
          detalle: cob.riesgo.margenPct != null ? `Margen ${cob.riesgo.margenPct.toFixed(1)}%` : cob.riesgo.semaforo,
        }
      }
      return { tono: null, detalle: 'Sin simular' }
    }
    if (cob?.paquete) {
      return {
        tono: cob.paquete.estado,
        detalle: `${cob.paquete.garantias} gar. · ${cob.paquete.anexos} anex.`,
      }
    }
    if (paquete) return { tono: 'ok', detalle: 'Paquete listo' }
    return { tono: null, detalle: 'Pendiente' }
  }

  const indicePaso = PASOS.findIndex((p) => p.id === paso)
  const pasoAnterior = indicePaso > 0 ? PASOS[indicePaso - 1] : null
  const pasoSiguiente = indicePaso < PASOS.length - 1 ? PASOS[indicePaso + 1] : null
  const pasosConDato = PASOS.filter((item) => resumenPaso(item.id).tono !== null).length
  const progresoPct = (indicePaso / (PASOS.length - 1)) * 100

  const hito = proximoHito(fechas)

  if (sinFuente && !fichaViva && !errorViva) {
    return (
      <section className="tarjeta vidrio" aria-busy="true">
        <h2 className="tarjeta__t">Cargando expediente {codigoCanonico}…</h2>
        <p className="tenue">Consultando la ficha en Mercado Público…</p>
        <div className="riesgo__esqueleto" />
      </section>
    )
  }

  if (errorViva && !seguido && !fichaMP && !casoReal && !casoIlustrativo) {
    return (
      <section className="tarjeta vidrio">
        <Link to="/" className="volver">← Volver a Seguimiento</Link>
        <h2 className="tarjeta__t" style={{ marginTop: 12 }}>No pudimos abrir la licitación {codigoCanonico}</h2>
        <p className="aviso aviso--caja">{errorViva}</p>
      </section>
    )
  }

  return (
    <div className="expediente">
      {/* ENCABEZADO UNIFICADO */}
      <section className="encabezado exp-cab">
        <div className="exp-cab__info">
          <div className="exp-cab__ruta">
            <Link to="/" className="volver">← Seguimiento</Link>
            <span className="tenue">·</span>
            <Link to="/explorar" className="volver">Explorar obras</Link>
          </div>
          <h1>{capitalizar(nombre)}</h1>
          <p>
            <span className="mono">{codigoCanonico}</span> · {nombrePropio(mandante)}
            {comuna && ` · ${comuna}`}
            {region && `, ${region}`}
            {!esReal && <span title="Datos ficticios para la demostración"> · ejemplo</span>}
          </p>
          {esReal && <CharlasLicitacion codigo={codigoCanonico} />}
        </div>

        <div className="exp-cab__controles">
          {seguido ? (
            <div className="exp-seguido-ctrl">
              <select
                className="campo exp-etapa-sel"
                aria-label="Etapa del proyecto"
                value={valorEtapa(seguido)}
                onChange={(e) => {
                  const op = OPCIONES_ETAPA.find((o) => o.valor === e.target.value)
                  if (op) moverEtapa(codigoCanonico, op.etapa, op.resultado)
                }}
              >
                {OPCIONES_ETAPA.map((op) => (
                  <option key={op.valor} value={op.valor}>
                    Etapa: {op.titulo}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                title="Quitar de tu cartera de seguimiento"
                onClick={(e) => { if (e.detail <= 1) dejarDeSeguir(codigoCanonico) }}
              >
                Siguiendo ✓
              </button>
            </div>
          ) : (
            <button type="button" className="btn btn--primary btn--sm" onClick={(e) => { if (e.detail <= 1) asegurarSeguimiento('estudio') }}>
              + Seguir proyecto
            </button>
          )}

          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() =>
              abrirEnCopiloto(
                `Analiza la licitación ${codigoCanonico} (${capitalizar(nombre)})${
                  rut.trim() ? ` para mi empresa RUT ${rut.trim()}` : ''
                }: revisa vigencia MOP/DS 75, historia BIP, presupuesto actualizado (IPMIC), riesgo y admisibilidad.`,
              )
            }
          >
            Preguntar al Copiloto →
          </button>

          {esReal && (
            <a className="btn btn--secondary btn--sm" href={urlMercado(codigoCanonico)} target="_blank" rel="noreferrer">
              Mercado Público ↗
            </a>
          )}
        </div>
      </section>

      {/* BANDA DE CONTEXTO SIEMPRE VISIBLE */}
      <section className="exp-resumen-bar vidrio">
        <div className="exp-stat">
          <span>Presupuesto oficial</span>
          <strong className="mono">{monto ? montoCorto(monto) : 'No publicado'}</strong>
        </div>
        <div className="exp-stat">
          <span>Próximo hito</span>
          <strong className={hito?.urgente ? 'urgente' : ''}>
            {hito
              ? `${hito.etiqueta} · ${hito.dias < 0 ? `hace ${Math.abs(hito.dias)}d` : hito.dias === 0 ? 'hoy' : `en ${hito.dias}d`}`
              : 'Sin fechas'}
          </strong>
        </div>
        <div className="exp-stat">
          <span>{paquete?.elegibilidad_ds127 ? 'Elegibilidad DS 127 (MINVU)' : 'Elegibilidad DS 75'}</span>
          <strong>
            {paquete?.elegibilidad_ds127?.etiqueta ?? paquete?.elegibilidad_ds75?.etiqueta ?? seguido?.cobertura.mop?.etiqueta ?? (rut ? 'Pendiente de cruce' : 'Configura tu RUT')}
          </strong>
        </div>
        <div className="exp-stat">
          <span>Revisión de bases</span>
          <strong>
            {hallazgos.length > 0 ? `${hallazgos.length} hallazgo${hallazgos.length === 1 ? '' : 's'} (${revisados} revisados)` : 'Sin revisar aún'}
          </strong>
        </div>
      </section>

      {/* ROADMAP / FLUJO CONECTADO DE 6 PASOS */}
      <nav className="roadmap vidrio" data-tour="exp-roadmap" aria-label="Flujo de decisión del expediente">
        <div className="roadmap__cab">
          <div className="roadmap__tit">
            <span className="mono roadmap__eyebrow">FLUJO DE EVALUACIÓN</span>
            <span className="nota">Paso {indicePaso + 1} de {PASOS.length} · {PASOS[indicePaso].titulo}</span>
          </div>
          <div className="roadmap__meta mono">
            {pasosConDato}/{PASOS.length} módulos con evidencia
          </div>
        </div>

        <div className="roadmap__scroll">
          <ol className="roadmap__pista">
            <li className="roadmap__riel" aria-hidden>
              <span className="roadmap__progreso" style={{ width: `${progresoPct}%` }} />
            </li>
            {PASOS.map((item, idx) => {
              const info = resumenPaso(item.id)
              const activo = paso === item.id
              const pasado = idx < indicePaso
              return (
                <li
                  key={item.id}
                  className={`roadmap__nodo${activo ? ' is-activo' : ''}${pasado ? ' is-pasado' : ''}${info.tono ? ` is-${info.tono}` : ''}`}
                >
                  <button
                    type="button"
                    className="roadmap__btn"
                    aria-current={activo ? 'step' : undefined}
                    onClick={() => elegirPaso(item.id)}
                  >
                    <span className="roadmap__circulo mono">
                      {info.tono === 'ok' && !activo ? '✓' : info.tono === 'alta' && !activo ? '!' : item.num}
                    </span>
                    <span className="roadmap__titulo">{item.titulo}</span>
                    <span className="roadmap__sub">{item.sub}</span>
                    <span className={`roadmap__chip${info.tono ? ` roadmap__chip--${info.tono}` : ''}`}>
                      {info.detalle}
                    </span>
                  </button>
                </li>
              )
            })}
          </ol>
        </div>
      </nav>

      {/* CONTENIDO DEL PASO ACTIVO */}
      <div className="pagina" key={`${codigoCanonico}-${paso}`}>
        <CasoContext.Provider value={casoCtx}>
          {paso === 'resumen' && (
            <div data-tour="exp-resumen">
              <PasoResumen
              codigo={codigoCanonico}
              fichaMP={fichaMP}
              fechas={fechas}
              rut={rut}
              perfilMOPNombre={perfilMOP?.nombre ?? null}
              paquete={paquete}
              cargandoPaquete={cargandoPaquete}
              errorPaquete={errorPaquete}
              onCruzarDS75={cargarPaquete}
              notas={notas}
              onCambiarNotas={(txt) => {
                setNotas(txt)
                if (!seguido) asegurarSeguimiento('estudio')
                guardarNotasProyecto(codigoCanonico, txt)
              }}
              onIrAPaso={elegirPaso}
              />
            </div>
          )}

          {paso === 'historia' && (
            <div className="columna" data-tour="exp-historia">
              <section className="tarjeta vidrio">
                <form
                  className="post-form-codigo"
                  style={{ maxWidth: '100%' }}
                  onSubmit={(e: FormEvent) => {
                    e.preventDefault()
                    if (consultaBip.trim()) setConsultaBipActiva(consultaBip.trim())
                  }}
                >
                  <input
                    className="campo"
                    value={consultaBip}
                    onChange={(e) => setConsultaBip(e.target.value)}
                    placeholder="Código BIP o nombre y comuna de la obra…"
                    aria-label="Consulta en BIP y SEIA"
                  />
                  <button type="submit" className="btn btn--secondary btn--sm">
                    Buscar en BIP / SEIA
                  </button>
                </form>
                <p className="nota" style={{ marginTop: 8 }}>
                  Cruza el Banco Integrado de Proyectos (BIP), licitaciones históricas en Mercado Público (incluyendo
                  desiertas y relicitaciones) y expedientes del SEIA en una sola línea de tiempo.
                </p>
              </section>
              <HistoriaProyecto consulta={consultaBipActiva} onCargada={alCargarBIP} />
            </div>
          )}

          {paso === 'bases' && (
            casoReal || casoIlustrativo ? (
              <HallazgosGlass />
            ) : (
              <BasesSinRevisar
                codigo={codigoCanonico}
                nombre={nombre}
                rut={rut}
                onAbrirCopiloto={abrirEnCopiloto}
              />
            )
          )}

          {paso === 'cliente' && (
            <PasoCliente codigo={codigoCanonico} organismo={organismo} region={region} monto={monto} rut={rut} ficticia={!!casoIlustrativo} onGuardado={setClienteMemoria} />
          )}

          {paso === 'precio' && (
            <div className="columna" style={{ gap: 22 }}>
              <AnalisisRiesgo base={entradaRiesgo} onResultado={alCalcularRiesgo} />
              <section className="exp-divisor">
                <h2 className="tarjeta__t">Referencia histórica del mercado (obras adjudicadas reales)</h2>
                <p className="nota">
                  Complemento estadístico sobre adjudicaciones reales de Mercado Público para contrastar la simulación.
                </p>
              </section>
              <Presupuesto />
            </div>
          )}

          {paso === 'postulacion' && (
            <div data-tour="exp-postulacion">
              <PasoPostulacion
              codigo={codigoCanonico}
              rut={rut}
              paquete={paquete}
              cargandoPaquete={cargandoPaquete}
              errorPaquete={errorPaquete}
              onCargarPaquete={cargarPaquete}
              tieneCaso={!!(casoReal || casoIlustrativo)}
              checklist={seguido?.checklist ?? {}}
              checklistExtra={seguido?.checklistExtra ?? []}
              onToggleChecklist={(item) => {
                if (!seguido) asegurarSeguimiento('oferta')
                toggleChecklistProyecto(codigoCanonico, item)
              }}
              onAgregarChecklist={(item) => {
                if (!seguido) asegurarSeguimiento('oferta')
                agregarItemChecklist(codigoCanonico, item)
              }}
              onAbrirCopiloto={abrirEnCopiloto}
              />
            </div>
          )}
        </CasoContext.Provider>
      </div>

      {/* BARRA DE NAVEGACIÓN DEL FLUJO (ANTERIOR / SIGUIENTE) */}
      <footer className="roadmap-pie vidrio">
        {pasoAnterior ? (
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => elegirPaso(pasoAnterior.id)}>
            ← {pasoAnterior.num}. {pasoAnterior.titulo}
          </button>
        ) : (
          <span className="nota">Inicio del flujo de evaluación</span>
        )}
        <span className="mono nota">
          {indicePaso + 1} / {PASOS.length}
        </span>
        {pasoSiguiente ? (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => elegirPaso(pasoSiguiente.id)}>
            Siguiente: {pasoSiguiente.num}. {pasoSiguiente.titulo} →
          </button>
        ) : (
          <Link to="/" className="btn btn--primary btn--sm">
            Volver a Seguimiento ✓
          </Link>
        )}
      </footer>
    </div>
  )
}

/* ============================================================================
   PASO 1: RESUMEN, CALENDARIO, CRUCE MOP DS 75 Y NOTAS
   ============================================================================ */

function PasoResumen({
  codigo,
  fichaMP,
  fechas,
  rut,
  perfilMOPNombre,
  paquete,
  cargandoPaquete,
  errorPaquete,
  onCruzarDS75,
  notas,
  onCambiarNotas,
  onIrAPaso,
}: {
  codigo: string
  fichaMP: FichaMP | null
  fechas: FechasProyecto
  rut: string
  perfilMOPNombre: string | null
  paquete: PaquetePostulacion | null
  cargandoPaquete: boolean
  errorPaquete: string | null
  onCruzarDS75: () => void
  notas: string
  onCambiarNotas: (v: string) => void
  onIrAPaso: (p: PasoId) => void
}) {
  const hitos = [
    { t: 'Publicación', d: fechas.publicacion },
    { t: 'Visita a terreno', d: fechas.visita_terreno },
    { t: 'Cierre de preguntas (foro)', d: fechas.cierre_foro },
    { t: 'Respuestas del foro', d: fechas.respuestas },
    { t: 'Cierre de ofertas', d: fechas.cierre_ofertas, clave: true },
    { t: 'Adjudicación estimada', d: fechas.adjudicacion },
  ]
    .filter((h): h is { t: string; d: string; clave?: boolean } => !!h.d)
    .sort((a, b) => a.d.localeCompare(b.d))

  const proximo = hitos.find((h) => diasHasta(h.d) >= 0)
  const ds75 = paquete?.elegibilidad_ds75

  return (
    <div className="ficha-grid">
      <div className="columna">
        {/* CALENDARIO */}
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Calendario de hitos</h2>
          {proximo && (
            <p className="calendario__proximo">
              {proximo.t}{' '}
              <b>
                {diasHasta(proximo.d) === 0
                  ? 'hoy'
                  : `en ${diasHasta(proximo.d)} ${diasHasta(proximo.d) === 1 ? 'día' : 'días'}`}
              </b>
            </p>
          )}
          {hitos.length > 0 ? (
            <ol className="calendario">
              {hitos.map((h) => {
                const pasado = diasHasta(h.d) < 0
                return (
                  <li
                    key={h.t}
                    className={`hito ${pasado ? 'hito--pasado' : ''} ${h === proximo ? 'hito--proximo' : ''} ${h.clave ? 'hito--clave' : ''}`}
                  >
                    <span className="hito__punto" />
                    <span className="hito__t">{h.t}</span>
                    <span className="hito__d mono">{fechaCorta(h.d, h.clave)}</span>
                  </li>
                )
              })}
            </ol>
          ) : (
            <p className="nota">Esta licitación no tiene fechas detalladas en la muestra local.</p>
          )}
        </section>

        {/* QUÉ SE CONTRATA + DATOS TÉCNICOS */}
        {fichaMP?.descripcion && (
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">Qué se contrata</h2>
            <p className="texto">{fichaMP.descripcion}</p>
          </section>
        )}

        {fichaMP && (
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">Datos de la ficha</h2>
            <dl className="datos">
              {fichaMP.plazo && (
                <div>
                  <dt>Plazo de ejecución</dt>
                  <dd>{`${fichaMP.plazo.valor} ${fichaMP.plazo.unidad ?? ''}`.trim()}</dd>
                </div>
              )}
              {fichaMP.tipo && (
                <div>
                  <dt>Tipo</dt>
                  <dd>{TIPO_LICITACION[fichaMP.tipo] ?? fichaMP.tipo}</dd>
                </div>
              )}
              {fichaMP.financiamiento && (
                <div>
                  <dt>Financiamiento</dt>
                  <dd>{nombrePropio(fichaMP.financiamiento)}</dd>
                </div>
              )}
              <div>
                <dt>Subcontratación</dt>
                <dd>{fichaMP.subcontratacion ? 'Permitida' : 'No permitida'}</dd>
              </div>
              {fichaMP.reclamos_organismo != null && (
                <div>
                  <dt>Reclamos contra el organismo</dt>
                  <dd>{fichaMP.reclamos_organismo}</dd>
                </div>
              )}
              {fichaMP.codigo_bip && (
                <div>
                  <dt>Código BIP</dt>
                  <dd className="mono">{fichaMP.codigo_bip}</dd>
                </div>
              )}
            </dl>
          </section>
        )}
      </div>

      <div className="columna">
        {/* CRUCE AUTOMÁTICO DS 75 */}
        <section className="tarjeta vidrio">
          <div className="riesgo__cabeza">
            <h2 className="tarjeta__t">{paquete?.elegibilidad_ds127 ? 'Elegibilidad: MOP (DS 75) y MINVU (DS 127)' : 'Elegibilidad MOP (DS 75)'}</h2>
            {ds75 && (
              <span className={`veredicto veredicto--${tonoClasificacionDS75(ds75.clasificacion)}`}>
                {ds75.etiqueta}
              </span>
            )}
          </div>

          {rut ? (
            <>
              <p className="nota">
                Empresa activa:{' '}
                {perfilMOPNombre ? (
                  <>
                    <b>{perfilMOPNombre}</b> (<span className="mono">{rut}</span>)
                  </>
                ) : (
                  <b className="mono">{rut}</b>
                )}
                .
              </p>
              {ds75 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 10 }}>
                  <p className="texto">{ds75.motivo}</p>
                  {(ds75.requisitos_ds75.registro ||
                    ds75.requisitos_ds75.especialidades.length > 0 ||
                    ds75.requisitos_ds75.categoria) && (
                    <div className="post-ds75-tags">
                      {ds75.requisitos_ds75.registro && (
                        <span className="fuente-pill">Registro: {ds75.requisitos_ds75.registro}</span>
                      )}
                      {ds75.requisitos_ds75.especialidades.map((e) => (
                        <span key={e} className="fuente-pill mono">Esp. {e}</span>
                      ))}
                      {ds75.requisitos_ds75.categoria && (
                        <span className="fuente-pill">Cat. {ds75.requisitos_ds75.categoria}</span>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <p className="texto" style={{ marginTop: 8 }}>
                  Cruza esta licitación en vivo contra tu certificado MOP para verificar registro, especialidades y
                  categoría exigidas.
                </p>
              )}
              {errorPaquete && <p className="aviso aviso--caja" style={{ marginTop: 10 }}>{errorPaquete}</p>}
              <div className="post-lic__acciones" style={{ marginTop: 12 }}>
                <button
                  type="button"
                  className="btn btn--primary btn--sm"
                  disabled={cargandoPaquete}
                  onClick={onCruzarDS75}
                >
                  {cargandoPaquete ? 'Consultando ficha y registros…' : ds75 || paquete?.elegibilidad_ds127 ? 'Volver a cruzar' : 'Cruzar elegibilidad'}
                </button>
                <button type="button" className="btn btn--secondary btn--sm" onClick={() => onIrAPaso('historia')}>
                  Siguiente: Historia BIP →
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="texto">
                Ingresa tu RUT una sola vez en <b>Mi empresa</b> para comprobar automáticamente si cumples registro,
                especialidad y categoría MOP en esta licitación.
              </p>
              <div className="post-lic__acciones" style={{ marginTop: 12 }}>
                <Link to="/perfil" className="btn btn--primary btn--sm">
                  Configurar RUT en Mi empresa →
                </Link>
              </div>
            </>
          )}
          <NotaRegistroMINVU ds127={paquete?.elegibilidad_ds127 ?? null} />
        </section>

        {/* NOTAS DEL EQUIPO */}
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Notas del equipo de estudio</h2>
          <p className="nota">Decisiones internas, dudas para visita a terreno o supuestos de costo para {codigo}.</p>
          <textarea
            className="campo exp-notas"
            rows={5}
            value={notas}
            onChange={(e) => onCambiarNotas(e.target.value)}
            placeholder="Ej.: Confirmar acceso de camiones en visita a terreno; revisar si el hormigón H30 tiene reajuste polinómico…"
          />
        </section>

        {/* ACCESOS DIRECTOS AL RESTO DEL EXPEDIENTE */}
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Continuar revisión</h2>
          <div className="panel-acciones" style={{ marginTop: 8 }}>
            <button type="button" className="btn-chip btn-chip--analizar" onClick={() => onIrAPaso('historia')}>
              <span>2. Ver historia BIP y desiertas</span>
              <span aria-hidden>→</span>
            </button>
            <button type="button" className="btn-chip btn-chip--analizar" onClick={() => onIrAPaso('bases')}>
              <span>3. Revisar bases y hallazgos</span>
              <span aria-hidden>→</span>
            </button>
            <button type="button" className="btn-chip btn-chip--analizar" onClick={() => onIrAPaso('cliente')}>
              <span>4. Analizar al cliente</span>
              <span aria-hidden>→</span>
            </button>
            <button type="button" className="btn-chip btn-chip--analizar" onClick={() => onIrAPaso('precio')}>
              <span>5. Simular precio y margen</span>
              <span aria-hidden>→</span>
            </button>
            <button type="button" className="btn-chip btn-chip--seleccionar" onClick={() => onIrAPaso('postulacion')}>
              <span>6. Armar postulación y foro</span>
              <span aria-hidden>→</span>
            </button>
          </div>
        </section>
      </div>
    </div>
  )
}

/* ============================================================================
   PASO 3 (ESTADO VACÍO ACCIONABLE): BASES AÚN NO ANALIZADAS
   ============================================================================ */

function BasesSinRevisar({
  codigo,
  nombre,
  rut,
  onAbrirCopiloto,
}: {
  codigo: string
  nombre: string
  rut: string
  onAbrirCopiloto: (prompt: string) => void
}) {
  const [prep, setPrep] = useState<PreparacionRevision | null>(null)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function verDocumentos() {
    setCargando(true)
    setError(null)
    try {
      const r = await api.prepararRevision(codigo)
      setPrep(r)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setCargando(false)
    }
  }

  return (
    <section className="tarjeta vidrio exp-bases-vacio">
      <h2 className="tarjeta__t">Las bases de {codigo} todavía no han sido revisadas</h2>
      <p className="texto">
        Para detectar inconsistencias entre bases administrativas, especificaciones técnicas e itemizado (con cita
        verificada página por página), el agente necesita leer los documentos adjuntos de la licitación.
      </p>

      <div className="post-lic__acciones" style={{ marginTop: 12 }}>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() =>
            onAbrirCopiloto(
              `Descarga y revisa la licitación ${codigo} (${capitalizar(nombre)})${
                rut.trim() ? ` para mi empresa RUT ${rut.trim()}` : ''
              }: detecta riesgos de admisibilidad, inconsistencias en bases e itemizado y propón preguntas para el foro.`,
            )
          }
        >
          Pedir revisión en el Copiloto →
        </button>
        <button type="button" className="btn btn--secondary" disabled={cargando} onClick={verDocumentos}>
          {cargando ? 'Consultando ficha…' : 'Ver documentos detectados en Mercado Público'}
        </button>
      </div>

      {error && <p className="aviso aviso--caja" style={{ marginTop: 12 }}>{error}</p>}

      {prep && (
        <div className="post-perfil" style={{ marginTop: 16 }}>
          <div className="post-perfil__cab">
            <strong>Documentos en la ficha ({prep.documentos.length})</strong>
            {prep.url_ficha && (
              <a className="enlace" href={prep.url_ficha} target="_blank" rel="noreferrer">
                Abrir ficha oficial ↗
              </a>
            )}
          </div>
          {prep.documentos.length > 0 ? (
            <ul className="panel-lista">
              {prep.documentos.map((d, i) => (
                <li key={i} className="panel-item panel-item--ok">
                  <b>{d.tipo || 'Documento'}</b>
                  <p>{d.nombre || 'Sin nombre'}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="nota">
              Los adjuntos de Mercado Público requieren resolver CAPTCHA humano; usa la extensión de Chrome para bajarlos
              a tu carpeta local y luego pide la revisión.
            </p>
          )}
        </div>
      )}
    </section>
  )
}

/* ============================================================================
   PASO 5: PAQUETE REAL DE POSTULACIÓN + FORO + CHECKLIST PERSISTENTE
   ============================================================================ */

function PasoPostulacion({
  codigo,
  rut,
  paquete,
  cargandoPaquete,
  errorPaquete,
  onCargarPaquete,
  tieneCaso,
  checklist,
  checklistExtra,
  onToggleChecklist,
  onAgregarChecklist,
  onAbrirCopiloto,
}: {
  codigo: string
  rut: string
  paquete: PaquetePostulacion | null
  cargandoPaquete: boolean
  errorPaquete: string | null
  onCargarPaquete: () => void
  tieneCaso: boolean
  checklist: Record<string, boolean>
  checklistExtra: string[]
  onToggleChecklist: (item: string) => void
  onAgregarChecklist: (item: string) => void
  onAbrirCopiloto: (prompt: string) => void
}) {
  const [nuevoItem, setNuevoItem] = useState('')

  const { garantias, anexos, avisos } = useMemo(() => {
    const adm = (paquete?.admisibilidad ?? {}) as Record<string, unknown>
    const checklistAdm = (adm.checklist ?? {}) as Record<string, unknown>
    return {
      garantias: Array.isArray(checklistAdm.garantias) ? (checklistAdm.garantias as Record<string, unknown>[]) : [],
      anexos: Array.isArray(checklistAdm.anexos_exigidos) ? (checklistAdm.anexos_exigidos as unknown[]) : [],
      avisos: Array.isArray(adm.avisos) ? (adm.avisos as string[]) : [],
    }
  }, [paquete])

  const itemsChecklist = useMemo(() => {
    const base: string[] = []
    garantias.forEach((g) => {
      const desc = [str(g.tipo) || 'Garantía', str(g.monto) || (num(g.monto) ? montoCorto(num(g.monto)) : null), str(g.unidad)]
        .filter(Boolean)
        .join(' · ')
      if (desc) base.push(`Garantía: ${desc}`)
    })
    anexos.slice(0, 10).forEach((a) => {
      const txt = typeof a === 'string' ? a : JSON.stringify(a)
      if (txt) base.push(txt)
    })
    if (base.length === 0) base.push(...documentosOferta)
    checklistExtra.forEach((x) => {
      if (!base.includes(x)) base.push(x)
    })
    return base
  }, [garantias, anexos, checklistExtra])

  const marcados = itemsChecklist.filter((it) => checklist[it]).length

  return (
    <div className="columna" style={{ gap: 20 }}>
      {/* PAQUETE REAL DE ADMISIBILIDAD (GARANTÍAS + ANEXOS + AVISOS) */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">Paquete de postulación (Garantías, anexos y admisibilidad)</h2>
            <p className="nota">
              Extrae directamente desde la ficha pública de Mercado Público las garantías, anexos exigidos y brechas de
              elegibilidad DS 75.
            </p>
          </div>
          <button
            type="button"
            className="btn btn--primary btn--sm"
            disabled={cargandoPaquete}
            onClick={onCargarPaquete}
          >
            {cargandoPaquete ? 'Generando paquete…' : paquete ? 'Actualizar paquete' : 'Generar paquete en vivo'}
          </button>
        </div>

        {errorPaquete && <p className="aviso aviso--caja">{errorPaquete}</p>}

        {paquete ? (
          <div className="post-paquete">
            <div className="post-paquete__grid">
              <div className="post-paquete__col">
                <h4>Garantías detectadas ({garantias.length})</h4>
                {garantias.length === 0 ? (
                  <p className="nota">Sin garantías estructuradas en la ficha pública; confirmar en bases administrativas.</p>
                ) : (
                  <ul className="panel-lista">
                    {garantias.map((g, i) => (
                      <li key={i} className="panel-item panel-item--ok">
                        <b>{str(g.tipo) || 'Garantía'}</b>
                        <p>
                          {[
                            str(g.monto) || (num(g.monto) ? montoCorto(num(g.monto)) : null),
                            str(g.unidad),
                            str(g.vencimiento) ? `Vence: ${fechaCorta(str(g.vencimiento))}` : null,
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                        {str(g.glosa) && <p>Glosa: {str(g.glosa)}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="post-paquete__col">
                <h4>Anexos y requisitos de oferta ({anexos.length})</h4>
                {anexos.length === 0 ? (
                  <p className="nota">Sin anexos estructurados en la ficha pública; revisar bases PDF.</p>
                ) : (
                  <ul className="panel-lista">
                    {anexos.slice(0, 10).map((a, i) => (
                      <li key={i} className="panel-item panel-item--ok">
                        <p>{typeof a === 'string' ? a : JSON.stringify(a)}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            {avisos.length > 0 && (
              <div className="post-paquete__avisos">
                <h4>Qué falta por verificar antes de enviar</h4>
                <ul className="panel-lista">
                  {avisos.map((a, i) => (
                    <li key={i} className="panel-item panel-item--falta">
                      <p>{a}</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <p className="aviso">
            Pulsa <b>Generar paquete en vivo</b> para traer las garantías y anexos reales de <span className="mono">{codigo}</span>{' '}
            {rut ? `y cruzarlos con tu RUT ${rut}` : '(puedes guardar tu RUT en Mi empresa para cruzar DS 75 a la vez)'}.
          </p>
        )}
      </section>

      {/* CHECKLIST PERSISTENTE DE ENTREGA */}
      <section className="tarjeta vidrio">
        <div className="riesgo__cabeza">
          <h2 className="tarjeta__t">
            Checklist de entrega <span className="tenue">{marcados} de {itemsChecklist.length} listos</span>
          </h2>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() =>
              onAbrirCopiloto(
                `Revisa la admisibilidad completa de la licitación ${codigo}${
                  rut ? ` para mi empresa RUT ${rut}` : ''
                } y dime qué documentos o garantías podrían dejarnos fuera de bases.`,
              )
            }
          >
            Revisar admisibilidad con Copiloto →
          </button>
        </div>

        <ul className="checklist" style={{ marginTop: 10 }}>
          {itemsChecklist.map((item) => (
            <li key={item}>
              <label>
                <input
                  type="checkbox"
                  checked={!!checklist[item]}
                  onChange={() => onToggleChecklist(item)}
                />
                <span>{item}</span>
              </label>
            </li>
          ))}
        </ul>

        <form
          className="post-form-codigo"
          style={{ marginTop: 14, maxWidth: 560 }}
          onSubmit={(e) => {
            e.preventDefault()
            if (!nuevoItem.trim()) return
            onAgregarChecklist(nuevoItem)
            setNuevoItem('')
          }}
        >
          <input
            className="campo"
            value={nuevoItem}
            onChange={(e) => setNuevoItem(e.target.value)}
            placeholder="Agregar otro documento o tarea pendiente…"
            aria-label="Nuevo ítem del checklist"
          />
          <button type="submit" className="btn btn--secondary btn--sm" disabled={!nuevoItem.trim()}>
            + Agregar
          </button>
        </form>
      </section>

      {/* PREGUNTAS PARA EL FORO (cuando el caso tiene hallazgos) */}
      {tieneCaso && <Oferta ocultarChecklist />}
    </div>
  )
}

/** Las charlas con el copiloto sobre esta licitación, a un clic desde su expediente. */
function CharlasLicitacion({ codigo }: { codigo: string }) {
  const [charlas, setCharlas] = useState<ConversacionGuardada[]>([])
  const ir = useNavigate()
  useEffect(() => {
    api.conversaciones(4, { codigo }).then(setCharlas).catch(() => setCharlas([]))
  }, [codigo])
  if (!charlas.length) return null
  return (
    <div className="charlas-caso">
      <span>Charlas sobre esta licitación:</span>
      {charlas.slice(0, 3).map((c) => (
        <button key={c.sesion_id} type="button" className="charlas-caso__item" title={c.titulo ?? undefined}
          onClick={() => { abrirChat(c.sesion_id); ir('/consulta') }}>
          {c.titulo ?? 'Conversación'}
        </button>
      ))}
      <Link to={`/charlas?codigo=${encodeURIComponent(codigo)}`}>{charlas.length > 3 ? 'Ver todas →' : 'Buscar en las charlas →'}</Link>
    </div>
  )
}

/** Si la empresa declaró registro MINVU (DS 127), lo muestra junto al cruce DS 75 del MOP. */
function NotaRegistroMINVU({ ds127 }: { ds127: ElegibilidadDS127 | null }) {
  const { minvu } = useEmpresaMOP()
  if (!ds127 && (!minvu || minvu.inscripciones.length === 0)) return null
  const vigente = minvuVigente(minvu)
  return (
    <div className="post-ins" style={{ marginTop: 14 }}>
      <div className="post-ins__top">
        <div>
          <h3>{ds127 ? 'Elegibilidad MINVU (DS 127)' : 'Registro MINVU (DS 127)'}</h3>
          <p className="nota">
            {ds127
              ? 'Obra SERVIU/MINVU: se exige el Registro Nacional de Contratistas MINVU, no el DS 75. Cruce contra tu inscripción MINVU (RENAC o declarada).'
              : 'Si el mandante es SERVIU o MINVU, lo que se exige es este registro, no el DS 75. Confirma en las bases el registro y la categoría pedidos.'}
          </p>
        </div>
        {ds127 ? (
          <span className={`veredicto veredicto--${tonoClasificacionDS75(ds127.clasificacion)}`}>{ds127.etiqueta}</span>
        ) : (
          <span className={`veredicto veredicto--${vigente ? 'ok' : 'alta'}`}>{vigente ? 'Declarado' : 'Certificado vencido'}</span>
        )}
      </div>
      {ds127 && <p className="texto" style={{ marginTop: 8 }}>{ds127.motivo}</p>}
      {ds127 && !minvu && (
        <div className="post-lic__acciones" style={{ marginTop: 8 }}>
          <Link to="/perfil" className="btn btn--secondary btn--sm">
            Declarar registro MINVU →
          </Link>
        </div>
      )}
      <div className="post-ds75-tags" style={{ marginTop: 8 }}>
        {ds127?.monto_uf != null && (
          <span className="fuente-pill mono">Obra {formatoEntero(Math.round(ds127.monto_uf))} UF</span>
        )}
        {(minvu?.inscripciones ?? []).map((ins, i) => {
          const tope = topesCategoria(ins).monto_max_uf
          return (
            <span key={i} className="fuente-pill">
              {etiquetaInscripcionMINVU(ins)} · tope {tope === null ? 'sin límite' : `${formatoEntero(tope)} UF`}
            </span>
          )
        })}
      </div>
    </div>
  )
}
