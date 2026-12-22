import { useEffect, useMemo, useState, type DragEvent, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, usePeticion } from '../api.ts'
import { buscarFicha } from '../datos/mercado.ts'
import { capitalizar, fechaCorta, montoCorto, nombrePropio } from '../formato.ts'
import { minvuVigente, useEmpresaMOP } from '../ui/empresa.ts'
import {
  ETAPAS,
  actualizarCobertura,
  coberturaDesdeHallazgos,
  contarCobertura,
  dejarDeSeguir,
  moverEtapa,
  obtenerProyectoSeguido,
  OPCIONES_ETAPA,
  valorEtapa,
  proyectoDesdeCaso,
  proyectoDesdeFicha,
  proximoHito,
  seguirProyecto,
  useProyectosSeguidos,
  type EtapaProyecto,
  type ProyectoSeguido,
  type TonoCobertura,
} from '../ui/seguimiento.ts'

type ModoVista = 'tablero' | 'cronograma' | 'lista'

const ETAPAS_ACTIVAS = ETAPAS.filter((e) => e.id !== 'cerrada')

const SEGMENTOS_ROADMAP: {
  clave: keyof ProyectoSeguido['cobertura'] | 'cliente'
  etiqueta: string
  paso: string
}[] = [
  { clave: 'mop', etiqueta: 'MOP / DS 75', paso: 'resumen' },
  { clave: 'bip', etiqueta: 'Historia BIP/SEIA', paso: 'historia' },
  { clave: 'bases', etiqueta: 'Bases y hallazgos', paso: 'bases' },
  { clave: 'cliente', etiqueta: 'Análisis de cliente y competidores', paso: 'cliente' },
  { clave: 'riesgo', etiqueta: 'Precio y riesgo', paso: 'precio' },
  { clave: 'paquete', etiqueta: 'Postulación y foro', paso: 'postulacion' },
]

function tonoSegmento(p: ProyectoSeguido, clave: keyof ProyectoSeguido['cobertura'] | 'cliente'): TonoCobertura | null {
  if (clave === 'cliente') return p.cliente?.con_metricas ? (p.cliente.preliminar ? 'media' : 'ok') : null
  return p.cobertura[clave]?.estado ?? null
}

function siguienteEtapa(actual: EtapaProyecto): EtapaProyecto | null {
  const idx = ETAPAS.findIndex((e) => e.id === actual)
  if (idx === -1 || idx >= ETAPAS.length - 1) return null
  return ETAPAS[idx + 1].id
}

function rutaExpediente(p: ProyectoSeguido, paso?: string) {
  const base = `/proyecto/${encodeURIComponent(p.codigo)}`
  return paso ? `${base}?paso=${paso}` : base
}

export function Seguimiento() {
  const navegar = useNavigate()
  const proyectos = useProyectosSeguidos()
  const { rut, perfil: perfilMOP, minvu } = useEmpresaMOP()
  const { datos: casosReales } = usePeticion(api.casos)

  const [vista, setVista] = useState<ModoVista>('tablero')
  const [mostrarCerradas, setMostrarCerradas] = useState(false)
  const [busqueda, setBusqueda] = useState('')
  const [mostrarAgregar, setMostrarAgregar] = useState(false)
  const [mostrarRevisadas, setMostrarRevisadas] = useState(false)
  const [codigoNuevo, setCodigoNuevo] = useState('')
  const [agregando, setAgregando] = useState(false)
  const [errorAgregar, setErrorAgregar] = useState<string | null>(null)
  const [arrastrando, setArrastrando] = useState<string | null>(null)
  const [sobreColumna, setSobreColumna] = useState<EtapaProyecto | null>(null)

  // Sincroniza hallazgos reales de /api/casos sobre proyectos ya seguidos
  useEffect(() => {
    if (!casosReales?.length) return
    for (const c of casosReales) {
      const hs = c.hallazgos ?? []
      if (!hs.length) continue
      // lo ya revisado se cuenta en el expediente: aquí no se vuelve a cero
      const revisados = obtenerProyectoSeguido(c.licitacion.codigo)?.cobertura.bases?.revisados ?? 0
      const cob = coberturaDesdeHallazgos(hs, Math.min(revisados, hs.length))
      if (cob) actualizarCobertura(c.licitacion.codigo, { bases: cob })
    }
  }, [casosReales])

  const casosSinSeguir = useMemo(() => {
    if (!casosReales?.length) return []
    const seguidos = new Set(proyectos.map((p) => p.codigo))
    return casosReales.filter((c) => (c.modo !== 'mandante' || c.origen === 'evals') && !seguidos.has(c.licitacion.codigo))
  }, [casosReales, proyectos])

  const activos = useMemo(() => proyectos.filter((p) => p.etapa !== 'cerrada'), [proyectos])
  const cerrados = useMemo(() => proyectos.filter((p) => p.etapa === 'cerrada'), [proyectos])
  const montoActivo = useMemo(() => activos.reduce((acc, p) => acc + (p.monto ?? 0), 0), [activos])

  const hitoMasCercano = useMemo(() => {
    const lista = activos
      .map((p) => ({ p, hito: proximoHito(p.fechas) }))
      .filter((x): x is { p: ProyectoSeguido; hito: NonNullable<ReturnType<typeof proximoHito>> } => !!x.hito && x.hito.dias >= 0)
      .sort((a, b) => a.hito.dias - b.hito.dias)
    return lista[0] ?? null
  }, [activos])

  const filtrados = useMemo(() => {
    const base = mostrarCerradas ? cerrados : activos
    const q = busqueda.trim().toLowerCase()
    if (!q) return base
    return base.filter(
      (p) =>
        p.nombre.toLowerCase().includes(q) ||
        p.codigo.toLowerCase().includes(q) ||
        p.organismo.toLowerCase().includes(q) ||
        (p.comuna ?? '').toLowerCase().includes(q),
    )
  }, [activos, cerrados, mostrarCerradas, busqueda])

  async function onAgregarPorCodigo(e: FormEvent) {
    e.preventDefault()
    const cod = codigoNuevo.trim()
    if (!cod || agregando) return
    setAgregando(true)
    setErrorAgregar(null)
    try {
      const fichaLocal = buscarFicha(cod)
      if (fichaLocal) {
        seguirProyecto(proyectoDesdeFicha(fichaLocal, 'estudio'))
        setCodigoNuevo('')
        setMostrarAgregar(false)
        return
      }
      const casoLocal = (casosReales ?? []).find((c) => c.licitacion.codigo.toLowerCase() === cod.toLowerCase())
      if (casoLocal) {
        seguirProyecto(proyectoDesdeCaso(casoLocal, 'estudio'))
        setCodigoNuevo('')
        setMostrarAgregar(false)
        return
      }
      const prep = await api.prepararRevision(cod)
      seguirProyecto({
        codigo: prep.codigo || cod,
        nombre: prep.nombre || `Licitación ${cod}`,
        organismo: prep.mandante || 'Mercado Público',
        monto: prep.monto_clp ?? null,
        moneda: prep.moneda ?? 'CLP',
        fechas: {
          publicacion: prep.publicacion ?? null,
          cierre_foro: prep.cierre_foro ?? null,
          cierre_ofertas: prep.cierre ?? null,
        },
        etapa: 'estudio',
        origen: 'mercado',
      })
      setCodigoNuevo('')
      setMostrarAgregar(false)
    } catch (err) {
      setErrorAgregar((err as Error).message || 'No se pudo encontrar ese código en Mercado Público.')
    } finally {
      setAgregando(false)
    }
  }

  function alSoltarEn(etapa: EtapaProyecto, e: DragEvent) {
    e.preventDefault()
    const codigo = e.dataTransfer.getData('text/plain') || arrastrando
    if (codigo) moverEtapa(codigo, etapa)
    setArrastrando(null)
    setSobreColumna(null)
  }

  return (
    <div className="seguimiento">
      {/* ENCABEZADO SERENO: TÍTULO + RESUMEN EN UNA LÍNEA + CONTROLES */}
      <section className="seg-cab" data-tour="seg-kpis">
        <div className="seg-cab__izq">
          <h1>Seguimiento</h1>
          <p className="seg-resumen-linea">
            <b>{activos.length}</b> {activos.length === 1 ? 'obra activa' : 'obras activas'}
            {montoActivo > 0 && (
              <>
                <span aria-hidden> · </span>
                <span className="mono">{montoCorto(montoActivo)}</span>
              </>
            )}
            {hitoMasCercano && (
              <>
                <span aria-hidden> · </span>
                <button
                  type="button"
                  className={`seg-resumen-link${hitoMasCercano.hito.urgente ? ' urgente' : ''}`}
                  onClick={() => navegar(rutaExpediente(hitoMasCercano.p))}
                  title={capitalizar(hitoMasCercano.p.nombre)}
                >
                  {hitoMasCercano.hito.etiqueta}{' '}
                  {hitoMasCercano.hito.dias === 0 ? 'hoy' : `en ${hitoMasCercano.hito.dias}d`}
                </button>
              </>
            )}
            <span aria-hidden> · </span>
            {perfilMOP?.estado === 'inscrito' ? (
              <Link to="/perfil" className="seg-resumen-ok">
                MOP vigente
              </Link>
            ) : minvuVigente(minvu) ? (
              <Link to="/perfil" className="seg-resumen-ok">
                MINVU declarado
              </Link>
            ) : (
              <Link to="/perfil" className="seg-resumen-link">
                {rut ? 'Verificar registro MOP o MINVU' : 'Configurar registro MOP o MINVU'}
              </Link>
            )}
          </p>
        </div>

        <div className="seg-acciones">
          <div className="segmentos" role="tablist" aria-label="Vista del seguimiento">
            <button type="button" role="tab" aria-selected={vista === 'tablero'} aria-pressed={vista === 'tablero'} onClick={() => setVista('tablero')}>
              Tablero
            </button>
            <button type="button" role="tab" aria-selected={vista === 'cronograma'} aria-pressed={vista === 'cronograma'} onClick={() => setVista('cronograma')}>
              Cronograma
            </button>
            <button type="button" role="tab" aria-selected={vista === 'lista'} aria-pressed={vista === 'lista'} onClick={() => setVista('lista')}>
              Lista
            </button>
          </div>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setMostrarAgregar((v) => !v)}>
            + Código
          </button>
          <Link to="/explorar" className="btn btn--primary btn--sm">
            Explorar →
          </Link>
        </div>
      </section>

      {/* BARRA DE HERRAMIENTAS COMPACTA (FILTRO + ACTIVAS/CERRADAS + REVISADAS OPCIONAL) */}
      <div className="seg-toolbar">
        <input
          className="seg-buscar-suave"
          type="search"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          placeholder="Filtrar por obra, código o mandante…"
          aria-label="Filtrar proyectos en seguimiento"
        />

        <div className="seg-toolbar__der">
          {casosSinSeguir.length > 0 && (
            <button
              type="button"
              className={`seg-chip-sutil${mostrarRevisadas ? ' is-open' : ''}`}
              onClick={() => setMostrarRevisadas((v) => !v)}
            >
              + {casosSinSeguir.length} {casosSinSeguir.length === 1 ? 'descargada' : 'descargadas'} por el agente
            </button>
          )}
          <div className="seg-estado-tabs" role="group" aria-label="Estado de cartera">
            <button
              type="button"
              className={!mostrarCerradas ? 'is-activo' : ''}
              onClick={() => setMostrarCerradas(false)}
            >
              Activas <span className="mono">{activos.length}</span>
            </button>
            <button
              type="button"
              className={mostrarCerradas ? 'is-activo' : ''}
              onClick={() => setMostrarCerradas(true)}
            >
              Cerradas <span className="mono">{cerrados.length}</span>
            </button>
          </div>
        </div>
      </div>

      {/* PANEL DESPLEGABLE: AGREGAR POR CÓDIGO */}
      {mostrarAgregar && (
        <section className="seg-drawer vidrio">
          <form className="post-form-codigo" style={{ maxWidth: '100%' }} onSubmit={onAgregarPorCodigo}>
            <input
              className="campo mono"
              value={codigoNuevo}
              onChange={(e) => setCodigoNuevo(e.target.value)}
              placeholder="Código de Mercado Público (ej. 5048-20-O126)"
              aria-label="Código de licitación"
              autoFocus
            />
            <button type="submit" className="btn btn--primary btn--sm" disabled={!codigoNuevo.trim() || agregando}>
              {agregando ? 'Buscando…' : 'Seguir'}
            </button>
            <button type="button" className="btn btn--secondary btn--sm" onClick={() => setMostrarAgregar(false)}>
              Cerrar
            </button>
          </form>
          {errorAgregar && <p className="aviso aviso--caja" style={{ marginTop: 10 }}>{errorAgregar}</p>}
        </section>
      )}

      {/* PANEL DESPLEGABLE: CASOS REVISADOS POR EL AGENTE FUERA DE SEGUIMIENTO */}
      {mostrarRevisadas && casosSinSeguir.length > 0 && (
        <section className="seg-drawer vidrio">
          <div className="seg-drawer__cab">
            <span className="nota">Licitaciones que el agente ya descargó — agrega las que quieras seguir:</span>
            <button type="button" className="enlace" onClick={() => setMostrarRevisadas(false)}>
              Ocultar
            </button>
          </div>
          <div className="seg-banner__chips">
            {casosSinSeguir.map((c) => (
              <button
                key={c.caso}
                type="button"
                className="seg-chip-sutil"
                onClick={() => seguirProyecto(proyectoDesdeCaso(c, 'estudio'))}
              >
                + <span className="mono">{c.licitacion.codigo}</span> · {recortar(capitalizar(c.licitacion.nombre), 38)}
                {c.hallazgos?.length ? <span className="tenue"> · {c.hallazgos.length} hallazgo{c.hallazgos.length === 1 ? '' : 's'}</span> : <span className="tenue"> · sin revisar</span>}
              </button>
            ))}
          </div>
        </section>
      )}

      {/* CONTENIDO PRINCIPAL */}
      {proyectos.length === 0 ? (
        <section className="tarjeta vidrio seg-vacio">
          <h2>Sin licitaciones en seguimiento</h2>
          <p className="texto">
            Explora las obras abiertas de Mercado Público o ingresa un código arriba para iniciar tu cartera.
          </p>
          <div className="post-lic__acciones">
            <Link to="/explorar" className="btn btn--primary btn--sm">
              Explorar obras abiertas →
            </Link>
            <Link to="/consulta" className="btn btn--secondary btn--sm">
              Buscar con el Copiloto
            </Link>
          </div>
        </section>
      ) : busqueda.trim() && filtrados.length === 0 ? (
        <p className="vacio">
          Ninguna licitación {mostrarCerradas ? 'cerrada' : 'activa'} coincide con «{busqueda.trim()}».{' '}
          <button type="button" className="enlace" onClick={() => setBusqueda('')}>Limpiar el filtro</button>
        </p>
      ) : mostrarCerradas ? (
        cerrados.length === 0 ? (
          <p className="vacio">Todavía no tienes licitaciones marcadas como ofertadas o cerradas.</p>
        ) : (
          <VistaTabla proyectos={filtrados} onAbrir={(p, paso) => navegar(rutaExpediente(p, paso))} />
        )
      ) : vista === 'tablero' ? (
        <section className="kanban-limpio" data-tour="tablero">
          {ETAPAS_ACTIVAS.map((etapa) => {
            const items = filtrados.filter((p) => p.etapa === etapa.id)
            const montoCol = items.reduce((s, p) => s + (p.monto ?? 0), 0)
            return (
              <div
                key={etapa.id}
                className={`kcol${sobreColumna === etapa.id ? ' kcol--drop' : ''}`}
                onDragOver={(e) => {
                  e.preventDefault()
                  if (sobreColumna !== etapa.id) setSobreColumna(etapa.id)
                }}
                onDragLeave={() => setSobreColumna((actual) => (actual === etapa.id ? null : actual))}
                onDrop={(e) => alSoltarEn(etapa.id, e)}
              >
                <header className="kcol__cab">
                  <h2>{etapa.titulo}</h2>
                  <span className="kcol__n mono">{items.length}</span>
                  {montoCol > 0 && <span className="kcol__monto mono">{montoCorto(montoCol)}</span>}
                </header>

                <div className="kcol__lista">
                  {items.length === 0 ? (
                    <div className="kcol__vacio">Arrastra aquí</div>
                  ) : (
                    items.map((p) => (
                      <TarjetaLimpia
                        key={p.codigo}
                        proyecto={p}
                        onAbrir={(paso) => navegar(rutaExpediente(p, paso))}
                        onDragStart={(e) => {
                          e.dataTransfer.setData('text/plain', p.codigo)
                          setArrastrando(p.codigo)
                        }}
                        onDragEnd={() => {
                          setArrastrando(null)
                          setSobreColumna(null)
                        }}
                      />
                    ))
                  )}
                </div>
              </div>
            )
          })}
        </section>
      ) : vista === 'cronograma' ? (
        <VistaCronograma proyectos={filtrados} onAbrir={(p, paso) => navegar(rutaExpediente(p, paso))} />
      ) : (
        <VistaTabla proyectos={filtrados} onAbrir={(p, paso) => navegar(rutaExpediente(p, paso))} />
      )}
    </div>
  )
}

/** Tarjeta serena: sin cajas anidadas, mini-roadmap de 6 segmentos, clic abre el Expediente. */
function TarjetaLimpia({
  proyecto: p,
  onAbrir,
  onDragStart,
  onDragEnd,
}: {
  proyecto: ProyectoSeguido
  onAbrir: (paso?: string) => void
  onDragStart: (e: DragEvent) => void
  onDragEnd: () => void
}) {
  const hito = proximoHito(p.fechas)
  const { hechos, total } = contarCobertura(p)
  const prox = siguienteEtapa(p.etapa)
  const proxTitulo = prox ? ETAPAS.find((e) => e.id === prox)?.titulo : null

  return (
    <article
      className="kcard"
      draggable
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onClick={() => onAbrir()}
    >
      <div className="kcard__top">
        <span className="mono kcard__cod">
          {p.codigo}
          {p.ficticia && <span className="kcard__tag"> · ejemplo</span>}
        </span>
        <span className="mono kcard__monto">{p.monto ? montoCorto(p.monto) : '—'}</span>
        <button
          type="button"
          className="kcard__quitar"
          title="Quitar del seguimiento"
          aria-label={`Quitar ${p.codigo}`}
          onClick={(e) => {
            e.stopPropagation()
            dejarDeSeguir(p.codigo)
          }}
        >
          ×
        </button>
      </div>

      <h3 className="kcard__titulo">{capitalizar(p.nombre)}</h3>
      <p className="kcard__sub">
        {nombrePropio(p.organismo)}
        {p.comuna ? ` · ${p.comuna}` : ''}
      </p>

      {p.cliente && (
        <p className="kcard__cliente" title={p.cliente.senales.map((s) => s.texto).join('\n')}>
          Cliente analizado · {p.cliente.licitaciones ?? '—'} licitaciones{p.cliente.preliminar ? ' · preliminar' : ''}
        </p>
      )}

      {/* Mini-roadmap de 6 segmentos: refleja visualmente los 6 pasos del Expediente */}
      <div className="kcard__progreso" title={`Avance del expediente: ${hechos} de ${total} módulos`}>
        <div className="kcard__barras">
          {SEGMENTOS_ROADMAP.map((seg) => {
            const tono = tonoSegmento(p, seg.clave)
            return (
              <button
                key={seg.clave}
                type="button"
                className={`kcard__seg${tono ? ` kcard__seg--${tono}` : ''}`}
                title={`${seg.etiqueta}${tono ? '' : ' · pendiente'}`}
                aria-label={`Abrir ${seg.etiqueta}`}
                onClick={(e) => {
                  e.stopPropagation()
                  onAbrir(seg.paso)
                }}
              />
            )
          })}
        </div>
        <span className="mono kcard__frac">
          {hechos}/{total}
        </span>
      </div>

      <div className="kcard__pie">
        {hito ? (
          <span className={`kcard__hito${hito.urgente ? ' is-urgente' : hito.dias < 0 ? ' is-pasado' : ''}`}>
            <i />
            {hito.etiqueta}{' '}
            <b className="mono">
              {hito.dias < 0 ? `hace ${Math.abs(hito.dias)}d` : hito.dias === 0 ? 'hoy' : `${hito.dias}d`}
            </b>
          </span>
        ) : (
          <span className="kcard__hito is-pasado">Sin fechas</span>
        )}

        {prox && proxTitulo && (
          <button
            type="button"
            className="kcard__avanzar"
            title={`Mover a «${proxTitulo}»`}
            aria-label={`Mover a ${proxTitulo}`}
            onClick={(e) => {
              e.stopPropagation()
              moverEtapa(p.codigo, prox)
            }}
          >
            →
          </button>
        )}
      </div>
    </article>
  )
}

function VistaCronograma({
  proyectos,
  onAbrir,
}: {
  proyectos: ProyectoSeguido[]
  onAbrir: (p: ProyectoSeguido, paso?: string) => void
}) {
  const HORIZONTE = 30

  const filas = proyectos.map((p) => {
    const hitos: { tipo: 'visita' | 'foro' | 'cierre'; etiqueta: string; fecha: string; dias: number; paso: string }[] = []
    if (p.fechas.visita_terreno) {
      hitos.push({ tipo: 'visita', etiqueta: 'Visita a terreno', fecha: p.fechas.visita_terreno, dias: proximoHito({ visita_terreno: p.fechas.visita_terreno })!.dias, paso: 'resumen' })
    }
    if (p.fechas.cierre_foro) {
      hitos.push({ tipo: 'foro', etiqueta: 'Cierre de foro', fecha: p.fechas.cierre_foro, dias: proximoHito({ cierre_foro: p.fechas.cierre_foro })!.dias, paso: 'postulacion' })
    }
    if (p.fechas.cierre_ofertas) {
      hitos.push({ tipo: 'cierre', etiqueta: 'Cierre de ofertas', fecha: p.fechas.cierre_ofertas, dias: proximoHito({ cierre_ofertas: p.fechas.cierre_ofertas })!.dias, paso: 'postulacion' })
    }
    return { p, hitos: hitos.sort((a, b) => a.dias - b.dias) }
  })

  const proximosLista = filas
    .flatMap(({ p, hitos }) => hitos.filter((h) => h.dias >= 0).map((h) => ({ p, ...h })))
    .sort((a, b) => a.dias - b.dias)

  return (
    <div className="cronograma-wrap">
      <section className="tarjeta vidrio">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">Próximos {HORIZONTE} días</h2>
            <p className="nota">Haz clic en cualquier marca para abrir el expediente en ese hito.</p>
          </div>
          <div className="crono-leyenda">
            <span><i className="crono-dot crono-dot--visita" />Visita</span>
            <span><i className="crono-dot crono-dot--foro" />Foro</span>
            <span><i className="crono-dot crono-dot--cierre" />Cierre</span>
          </div>
        </div>

        <div className="crono-eje mono">
          <span style={{ left: '0%' }}>Hoy</span>
          <span style={{ left: '23.3%' }}>+7d</span>
          <span style={{ left: '46.6%' }}>+14d</span>
          <span style={{ left: '70%' }}>+21d</span>
          <span style={{ left: '100%', transform: 'translateX(-100%)' }}>+30d</span>
        </div>

        <div className="crono-filas">
          {filas.map(({ p, hitos }) => {
            const enRango = hitos.filter((h) => h.dias >= 0 && h.dias <= HORIZONTE)
            return (
              <div key={p.codigo} className="crono-fila">
                <button type="button" className="crono-fila__info" onClick={() => onAbrir(p)}>
                  <span className="mono nota">{p.codigo}</span>
                  <strong>{capitalizar(p.nombre)}</strong>
                </button>
                <div className="crono-pista">
                  <span className="crono-hoy" aria-hidden />
                  {enRango.map((h) => {
                    const leftPct = Math.min(98, Math.max(2, (h.dias / HORIZONTE) * 100))
                    return (
                      <button
                        key={`${h.tipo}-${h.fecha}`}
                        type="button"
                        className={`crono-marca crono-marca--${h.tipo}`}
                        style={{ left: `${leftPct}%` }}
                        title={`${h.etiqueta}: ${fechaCorta(h.fecha, true)} (en ${h.dias} días)`}
                        onClick={() => onAbrir(p, h.paso)}
                      >
                        <span className="crono-marca__etq">{h.dias === 0 ? 'Hoy' : `${h.dias}d`}</span>
                      </button>
                    )
                  })}
                  {enRango.length === 0 && <span className="crono-sin">Sin hitos en {HORIZONTE} días</span>}
                </div>
              </div>
            )
          })}
        </div>
      </section>

      {proximosLista.length > 0 && (
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Agenda de vencimientos</h2>
          <ol className="agenda-lista">
            {proximosLista.slice(0, 12).map((item, idx) => (
              <li key={`${item.p.codigo}-${item.tipo}-${idx}`} className="agenda-item" role="button" tabIndex={0}
                onClick={() => onAbrir(item.p, item.paso)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onAbrir(item.p, item.paso) } }}>
                <span className={`crono-dot crono-dot--${item.tipo}`} />
                <span className="mono agenda-item__fecha">{fechaCorta(item.fecha, true)}</span>
                <span className="agenda-item__tipo">{item.etiqueta}</span>
                <span className="agenda-item__obra">{capitalizar(item.p.nombre)}</span>
                <span className={`mono agenda-item__dias${item.dias <= 5 ? ' urgente' : ' tenue'}`}>
                  {item.dias === 0 ? 'Hoy' : `en ${item.dias}d`}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}

function VistaTabla({
  proyectos,
  onAbrir,
}: {
  proyectos: ProyectoSeguido[]
  onAbrir: (p: ProyectoSeguido, paso?: string) => void
}) {
  return (
    <section className="tabla-caja vidrio">
      <table className="tabla">
        <thead>
          <tr>
            <th>Obra</th>
            <th>Etapa</th>
            <th>Próximo hito</th>
            <th className="der">Monto</th>
            <th>Avance</th>
          </tr>
        </thead>
        <tbody>
          {proyectos.map((p) => {
            const hito = proximoHito(p.fechas)
            const { hechos, total } = contarCobertura(p)
            return (
              <tr key={p.codigo} className="fila" onClick={() => onAbrir(p)}>
                <td>
                  <span className="obra">{capitalizar(p.nombre)}</span>
                  <span className="obra__sub">
                    <span className="mono">{p.codigo}</span> · {nombrePropio(p.organismo)}
                    {p.ficticia && ' · ejemplo'}
                  </span>
                </td>
                <td onClick={(e) => e.stopPropagation()}>
                  <select
                    className="seg-etapa-sel"
                    aria-label={`Etapa de ${p.codigo}`}
                    value={valorEtapa(p)}
                    onChange={(e) => {
                      const op = OPCIONES_ETAPA.find((o) => o.valor === e.target.value)
                      if (op) moverEtapa(p.codigo, op.etapa, op.resultado)
                    }}
                  >
                    {OPCIONES_ETAPA.map((op) => (
                      <option key={op.valor} value={op.valor}>
                        {op.titulo}
                      </option>
                    ))}
                  </select>
                </td>
                <td className={hito?.urgente ? 'urgente' : 'tenue'}>
                  {hito ? `${hito.etiqueta} (${hito.dias < 0 ? `hace ${Math.abs(hito.dias)}d` : hito.dias === 0 ? 'hoy' : `en ${hito.dias}d`})` : '—'}
                </td>
                <td className="der mono">{p.monto ? montoCorto(p.monto) : '—'}</td>
                <td onClick={(e) => e.stopPropagation()}>
                  <div className="kcard__progreso" style={{ minWidth: 112 }}>
                    <div className="kcard__barras">
                      {SEGMENTOS_ROADMAP.map((seg) => {
                        const tono = tonoSegmento(p, seg.clave)
                        return (
                          <button
                            key={seg.clave}
                            type="button"
                            className={`kcard__seg${tono ? ` kcard__seg--${tono}` : ''}`}
                            title={`${seg.etiqueta}${tono ? '' : ' · pendiente'}`}
                            onClick={() => onAbrir(p, seg.paso)}
                          />
                        )
                      })}
                    </div>
                    <span className="mono kcard__frac">
                      {hechos}/{total}
                    </span>
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </section>
  )
}

/** Corta un nombre largo en la última palabra completa y marca el corte con «…». */
function recortar(texto: string, max: number): string {
  if (texto.length <= max) return texto
  const corte = texto.slice(0, max).replace(/\s+\S*$/, '')
  return `${corte || texto.slice(0, max)}…`
}
