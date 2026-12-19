import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  api,
  type ClasificacionDS75,
  type LicitacionEvaluadaMOP,
  type PaquetePostulacion,
  type ResultadoEvaluacionPostulacion,
} from '../api.ts'
import { capitalizar, fechaCorta, formatoEntero, montoCorto, nombrePropio } from '../formato.ts'
import { guardarDesdeRENAC, guardarPerfilMOP, guardarRutEmpresa, useEmpresaMOP } from '../ui/empresa.ts'
import {
  dejarDeSeguir,
  seguirProyecto,
  tonoClasificacionDS75,
  useProyectosSeguidos,
} from '../ui/seguimiento.ts'

const PALABRAS_RAPIDAS = ['obra', 'pavimentación', 'escuela', 'agua potable', 'edificio', 'puente']

const REGIONES = [
  '',
  'Arica y Parinacota',
  'Tarapacá',
  'Antofagasta',
  'Atacama',
  'Coquimbo',
  'Valparaíso',
  'Metropolitana',
  "O'Higgins",
  'Maule',
  'Ñuble',
  'Biobío',
  'Araucanía',
  'Los Ríos',
  'Los Lagos',
  'Aysén',
  'Magallanes',
]

function tonoClasificacion(c: ClasificacionDS75): 'ok' | 'media' | 'alta' {
  if (c === 'elegible') return 'ok'
  if (c === 'revisar_bases') return 'media'
  return 'alta'
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

export function Postulacion() {
  const navigate = useNavigate()
  const { rut, perfil } = useEmpresaMOP()
  const seguidos = useProyectosSeguidos()
  const codigosSeguidos = new Set(seguidos.map((p) => p.codigo))
  const [forzarRecarga, setForzarRecarga] = useState(false)
  const [cargandoPerfil, setCargandoPerfil] = useState(false)
  const [errorPerfil, setErrorPerfil] = useState<string | null>(null)

  const [palabraClave, setPalabraClave] = useState('obra')
  const [region, setRegion] = useState('')
  const [limite, setLimite] = useState(8)
  const [evaluacion, setEvaluacion] = useState<ResultadoEvaluacionPostulacion | null>(null)
  const [cargandoEval, setCargandoEval] = useState(false)
  const [errorEval, setErrorEval] = useState<string | null>(null)
  const [filtroEstado, setFiltroEstado] = useState<'todas' | 'elegible' | 'brecha' | 'revisar'>('todas')

  const [codigoDirecto, setCodigoDirecto] = useState('')
  const [paquete, setPaquete] = useState<PaquetePostulacion | null>(null)
  const [preparandoCodigo, setPreparandoCodigo] = useState<string | null>(null)
  const [errorPaquete, setErrorPaquete] = useState<string | null>(null)

  function guardarRut(valor: string) {
    guardarRutEmpresa(valor)
  }

  async function onVerificarMOP(e: FormEvent) {
    e.preventDefault()
    if (!rut.trim() || cargandoPerfil) return
    setCargandoPerfil(true)
    setErrorPerfil(null)
    try {
      const res = await api.verificarVigenciaMOP(rut.trim(), forzarRecarga)
      guardarPerfilMOP(res)
    } catch (err) {
      setErrorPerfil((err as Error).message)
    } finally {
      setCargandoPerfil(false)
    }
  }

  async function onEvaluarLicitaciones(e: FormEvent) {
    e.preventDefault()
    if (!rut.trim() || cargandoEval) return
    setCargandoEval(true)
    setErrorEval(null)
    try {
      const res = await api.evaluarPostulacionOfertante({
        rut: rut.trim(),
        palabra_clave: palabraClave.trim() || 'obra',
        region: region || undefined,
        limite,
        forzar_recarga_mop: forzarRecarga,
      })
      setEvaluacion(res)
      guardarPerfilMOP(res.perfil_mop)
      if (res.perfil_renac) guardarDesdeRENAC(res.perfil_renac)
      setFiltroEstado('todas')
    } catch (err) {
      setErrorEval((err as Error).message)
    } finally {
      setCargandoEval(false)
    }
  }

  async function preparar(codigo: string) {
    const cod = codigo.trim()
    if (!cod || preparandoCodigo) return
    setPreparandoCodigo(cod)
    setErrorPaquete(null)
    try {
      const res = await api.prepararPostulacion(cod, rut.trim() || undefined)
      setPaquete(res)
      if (res.perfil_mop) guardarPerfilMOP(res.perfil_mop)
    } catch (err) {
      setErrorPaquete((err as Error).message)
    } finally {
      setPreparandoCodigo(null)
    }
  }

  function alternarSeguirEvaluada(lic: LicitacionEvaluadaMOP) {
    if (codigosSeguidos.has(lic.codigo)) {
      dejarDeSeguir(lic.codigo)
      return
    }
    seguirProyecto({
      codigo: lic.codigo,
      nombre: lic.nombre,
      organismo: lic.organismo ?? 'Mercado Público',
      region: lic.region ?? null,
      monto: lic.monto_estimado_clp ?? null,
      moneda: lic.moneda ?? 'CLP',
      fechas: { cierre_ofertas: lic.fecha_cierre ?? null },
      etapa: lic.clasificacion === 'elegible' ? 'estudio' : 'radar',
      origen: 'postulacion',
      cobertura: {
        mop: {
          estado: tonoClasificacionDS75(lic.clasificacion),
          clasificacion: lic.clasificacion,
          etiqueta: lic.etiqueta,
          motivo: lic.motivo,
        },
      },
    })
  }

  function abrirEnCopiloto(prompt: string) {
    navigate('/consulta', { state: { promptInicial: prompt } })
  }

  const licitacionesFiltradas: LicitacionEvaluadaMOP[] = (evaluacion?.licitaciones ?? []).filter((l) => {
    if (filtroEstado === 'todas') return true
    if (filtroEstado === 'elegible') return l.clasificacion === 'elegible'
    if (filtroEstado === 'revisar') return l.clasificacion === 'revisar_bases'
    return l.clasificacion !== 'elegible' && l.clasificacion !== 'revisar_bases'
  })

  return (
    <div className="postulacion">
      <section className="encabezado post-encabezado">
        <div>
          <span className="chat-bienvenida__eyebrow mono">POSTULACIÓN AUTOMATIZADA · MOP + DS 75 + ADMISIBILIDAD</span>
          <h1>Automatizar postulación</h1>
          <p>
            Consulta el certificado vigente del Registro de Contratistas MOP, cruza especialidades y categorías DS 75 contra
            licitaciones activas de Mercado Público y arma el paquete de postulación sin excluir ninguna oportunidad.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--secondary btn--sm"
          onClick={() =>
            abrirEnCopiloto(
              rut.trim()
                ? `Verifica la vigencia MOP de la empresa RUT ${rut.trim()} y evalúa licitaciones activas de obras en Mercado Público indicando brechas DS 75.`
                : 'Quiero automatizar la postulación de mi constructora: explícame qué RUT y datos necesitas para revisar mi vigencia MOP y cruzar licitaciones activas.',
            )
          }
        >
          Hacerlo en el Copiloto →
        </button>
      </section>

      {/* PASO 1: PERFIL Y VIGENCIA MOP */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">1. Vigencia en Registro de Contratistas MOP</h2>
            <p className="nota">
              Consulta en vivo <span className="mono">certificadosproveedores.mop.gob.cl</span>, descarga el PDF del
              certificado y extrae registro, capacidad económica en UTM y especialidades vigentes (caché diaria).
            </p>
          </div>
          {perfil && (
            <span
              className={`veredicto veredicto--${
                perfil.estado === 'inscrito' ? 'ok' : perfil.estado === 'error' ? 'alta' : 'media'
              }`}
            >
              {perfil.estado === 'inscrito'
                ? 'Inscripción vigente'
                : perfil.estado === 'sin_inscripcion'
                  ? 'Sin inscripción MOP'
                  : perfil.estado === 'no_habilitada'
                    ? 'No habilitada'
                    : 'Error de consulta'}
            </span>
          )}
        </div>

        <form className="post-form-rut" onSubmit={onVerificarMOP}>
          <label className="post-campo">
            <span className="nota">RUT de la constructora (con dígito verificador)</span>
            <input
              className="campo mono"
              value={rut}
              onChange={(e) => guardarRut(e.target.value)}
              placeholder="Ej.: 76.123.456-K"
              aria-label="RUT de la empresa"
            />
          </label>
          <label className="post-check">
            <input
              type="checkbox"
              checked={forzarRecarga}
              onChange={(e) => setForzarRecarga(e.target.checked)}
            />
            <span>Consultar sin caché</span>
          </label>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={!rut.trim() || cargandoPerfil}
          >
            {cargandoPerfil ? 'Consultando portal MOP…' : 'Verificar vigencia MOP'}
          </button>
        </form>

        {errorPerfil && <p className="aviso aviso--caja">{errorPerfil}</p>}

        {perfil && (
          <div className="post-perfil">
            <div className="post-perfil__cab">
              <div>
                <strong>{perfil.nombre || `RUT ${perfil.rut}`}</strong>
                <span className="mono nota"> · {perfil.rut}</span>
              </div>
              <span className="nota">
                {perfil.desde_cache ? 'Desde caché consultada hoy' : 'Consultado en vivo en portal MOP'}
              </span>
            </div>
            <p className="texto">{perfil.resumen_texto}</p>

            {perfil.inscripciones.length > 0 && (
              <div className="post-inscripciones">
                {perfil.inscripciones.map((ins, i) => (
                  <article key={i} className="post-ins">
                    <div className="post-ins__top">
                      <div>
                        <h3>{ins.registro_texto || ins.titulo || 'Inscripción MOP'}</h3>
                        <p className="nota">
                          {[
                            ins.registro,
                            ins.certificado_n ? `Cert. N° ${ins.certificado_n}` : null,
                            ins.valido_hasta ? `Válido hasta ${ins.valido_hasta}` : null,
                            ins.capacidad_economica ? `Cap. económica: ${ins.capacidad_economica}` : null,
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                      </div>
                      <span className="estado estado--listo">{ins.estado || ins.estado_web || 'Vigente'}</span>
                    </div>

                    {ins.especialidades.length > 0 ? (
                      <div className="post-esp-grid">
                        {ins.especialidades.map((esp, j) => (
                          <div key={`${esp.codigo}-${j}`} className="post-esp">
                            <span className="mono post-esp__cod">{esp.codigo}</span>
                            <span className="post-esp__desc">{esp.descripcion}</span>
                            <span className="post-esp__cat mono">{esp.categoria}</span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="nota">No se informaron especialidades en este certificado.</p>
                    )}

                    {ins.avisos.length > 0 && (
                      <ul className="post-avisos">
                        {ins.avisos.map((a, k) => (
                          <li key={k} className="nota">
                            ⚠ {a}
                          </li>
                        ))}
                      </ul>
                    )}
                  </article>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* PASO 2: CRUCE AUTOMÁTICO DS 75 CONTRA LICITACIONES ACTIVAS */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">2. Cruce automático con licitaciones activas (DS 75)</h2>
            <p className="nota">
              Busca obras abiertas en Mercado Público en vivo (sin ticket de API) y contrasta registro, especialidad y
              categoría DS 75 contra el perfil MOP del RUT. Nunca excluye licitaciones: marca cada brecha.
            </p>
          </div>
        </div>

        <form className="post-filtros" onSubmit={onEvaluarLicitaciones}>
          <label className="post-campo">
            <span className="nota">Palabra clave</span>
            <input
              className="campo"
              value={palabraClave}
              onChange={(e) => setPalabraClave(e.target.value)}
              placeholder="Ej.: pavimentación, escuela, obra"
            />
          </label>
          <label className="post-campo">
            <span className="nota">Región</span>
            <select className="campo" value={region} onChange={(e) => setRegion(e.target.value)}>
              {REGIONES.map((r) => (
                <option key={r || 'todas'} value={r}>
                  {r || 'Todas las regiones'}
                </option>
              ))}
            </select>
          </label>
          <label className="post-campo post-campo--sm">
            <span className="nota">Límite</span>
            <select className="campo" value={limite} onChange={(e) => setLimite(Number(e.target.value))}>
              <option value={5}>5</option>
              <option value={8}>8</option>
              <option value={12}>12</option>
              <option value={15}>15</option>
            </select>
          </label>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={!rut.trim() || cargandoEval}
          >
            {cargandoEval ? 'Cruzando licitaciones…' : 'Evaluar licitaciones activas'}
          </button>
        </form>

        <div className="post-chips-rapidos">
          {PALABRAS_RAPIDAS.map((p) => (
            <button
              key={p}
              type="button"
              className={`btn-chip${palabraClave === p ? ' btn-chip--seleccionar' : ''}`}
              onClick={() => setPalabraClave(p)}
            >
              {p}
            </button>
          ))}
        </div>

        {!rut.trim() && (
          <p className="nota">Ingresa primero el RUT de la empresa arriba para cruzar su vigencia MOP.</p>
        )}
        {errorEval && <p className="aviso aviso--caja">{errorEval}</p>}
        {evaluacion?.error_mercado_publico && (
          <p className="aviso aviso--caja">Mercado Público: {evaluacion.error_mercado_publico}</p>
        )}

        {evaluacion && (
          <>
            <div className="post-resumen-kpis">
              <button
                type="button"
                className={`post-kpi${filtroEstado === 'todas' ? ' activo' : ''}`}
                onClick={() => setFiltroEstado('todas')}
              >
                <span>Evaluadas</span>
                <strong className="mono">{evaluacion.resumen.total}</strong>
              </button>
              <button
                type="button"
                className={`post-kpi post-kpi--ok${filtroEstado === 'elegible' ? ' activo' : ''}`}
                onClick={() => setFiltroEstado('elegible')}
              >
                <span>Elegibles DS 75</span>
                <strong className="mono">{evaluacion.resumen.elegibles}</strong>
              </button>
              <button
                type="button"
                className={`post-kpi post-kpi--alta${filtroEstado === 'brecha' ? ' activo' : ''}`}
                onClick={() => setFiltroEstado('brecha')}
              >
                <span>Con brecha normativa</span>
                <strong className="mono">{evaluacion.resumen.con_brecha}</strong>
              </button>
              <button
                type="button"
                className={`post-kpi post-kpi--media${filtroEstado === 'revisar' ? ' activo' : ''}`}
                onClick={() => setFiltroEstado('revisar')}
              >
                <span>Confirmar en bases</span>
                <strong className="mono">{evaluacion.resumen.revisar_bases}</strong>
              </button>
            </div>

            <p className="nota">{evaluacion.advertencia_ds75}</p>

            {licitacionesFiltradas.length === 0 ? (
              <p className="vacio">No hay licitaciones en este filtro.</p>
            ) : (
              <div className="post-lista">
                {licitacionesFiltradas.map((lic) => {
                  const tono = tonoClasificacion(lic.clasificacion)
                  return (
                    <article key={lic.codigo} className={`post-lic post-lic--${tono}`}>
                      <div className="post-lic__top">
                        <span className="mono post-lic__cod">{lic.codigo}</span>
                        <span className={`veredicto veredicto--${tono}`}>{lic.etiqueta}</span>
                        {lic.monto_estimado_clp ? (
                          <span className="mono post-lic__monto">{montoCorto(lic.monto_estimado_clp)}</span>
                        ) : (
                          <span className="nota post-lic__monto">Monto no publicado</span>
                        )}
                      </div>
                      <h3 className="post-lic__nom">{capitalizar(lic.nombre)}</h3>
                      <p className="nota">
                        {[
                          lic.organismo ? nombrePropio(lic.organismo) : null,
                          lic.region,
                          lic.fecha_cierre ? `Cierre: ${fechaCorta(lic.fecha_cierre, true)}` : null,
                          lic.reclamos_pago_12m ? `${lic.reclamos_pago_12m} reclamos de pago (12m)` : null,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                      <p className="post-lic__motivo">{lic.motivo}</p>

                      {(lic.regimen ||
                        lic.requisitos_ds75.registro ||
                        lic.requisitos_ds75.especialidades.length > 0 ||
                        lic.requisitos_ds75.categoria) && (
                        <div className="post-ds75-tags">
                          {lic.regimen && (
                            <span className="fuente-pill" title={lic.regimen === 'DS 127' ? 'Obra SERVIU/MINVU: Registro de Contratistas MINVU' : 'Registro de Contratistas MOP'}>
                              {lic.regimen === 'DS 127' ? 'DS 127 · Registro MINVU' : 'DS 75 · Registro MOP'}
                            </span>
                          )}
                          {lic.regimen === 'DS 127' && lic.monto_uf != null && (
                            <span className="fuente-pill mono">
                              Obra {formatoEntero(Math.round(lic.monto_uf))} UF
                              {lic.tope_uf != null ? ` · tu tope ${formatoEntero(lic.tope_uf)} UF` : ''}
                            </span>
                          )}
                          {lic.requisitos_ds75.registro && (
                            <span className="fuente-pill">Registro: {lic.requisitos_ds75.registro}</span>
                          )}
                          {lic.requisitos_ds75.especialidades.map((e) => (
                            <span key={e} className="fuente-pill mono">
                              Esp. {e}
                            </span>
                          ))}
                          {lic.requisitos_ds75.categoria && (
                            <span className="fuente-pill">Cat. {lic.requisitos_ds75.categoria}</span>
                          )}
                        </div>
                      )}

                      <div className="post-lic__acciones">
                        <button
                          type="button"
                          className={`btn-seguir${codigosSeguidos.has(lic.codigo) ? ' btn-seguir--activo' : ''}`}
                          onClick={(e) => { if (e.detail <= 1) alternarSeguirEvaluada(lic) }}
                        >
                          {codigosSeguidos.has(lic.codigo) ? 'En seguimiento ✓' : '+ Seguir proyecto'}
                        </button>
                        <Link to={`/proyecto/${encodeURIComponent(lic.codigo)}`} className="btn btn--secondary btn--sm">
                          Abrir expediente →
                        </Link>
                        <button
                          type="button"
                          className="btn-seleccionar"
                          disabled={preparandoCodigo !== null}
                          onClick={() => preparar(lic.codigo)}
                        >
                          {preparandoCodigo === lic.codigo ? 'Preparando paquete…' : 'Preparar paquete'}
                        </button>
                        <button
                          type="button"
                          className="btn btn--secondary btn--sm"
                          onClick={() =>
                            abrirEnCopiloto(
                              `Prepara la postulación de la licitación ${lic.codigo} (${capitalizar(lic.nombre)})${
                                rut.trim() ? ` para mi empresa RUT ${rut.trim()}` : ''
                              }: revisa requisitos DS 75, admisibilidad, presupuesto actualizado (IPMIC) y riesgo.`,
                            )
                          }
                        >
                          Evaluar en el Copiloto →
                        </button>
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </>
        )}
      </section>

      {/* PASO 3: PAQUETE DE POSTULACIÓN (FICHA + ADMISIBILIDAD + DS 75) */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">3. Paquete de postulación (Admisibilidad + Ficha + DS 75)</h2>
            <p className="nota">
              Selecciona cualquier licitación arriba o escribe un código de Mercado Público para generar automáticamente su
              checklist de garantías, anexos, cierre y cruce MOP.
            </p>
          </div>
        </div>

        <form
          className="post-form-codigo"
          onSubmit={(e) => {
            e.preventDefault()
            preparar(codigoDirecto)
          }}
        >
          <input
            className="campo mono"
            value={codigoDirecto}
            onChange={(e) => setCodigoDirecto(e.target.value)}
            placeholder="Código de licitación (ej. 5048-20-O126)"
            aria-label="Código de Mercado Público"
          />
          <button
            type="submit"
            className="btn btn--secondary"
            disabled={!codigoDirecto.trim() || preparandoCodigo !== null}
          >
            {preparandoCodigo ? `Preparando ${preparandoCodigo}…` : 'Preparar paquete'}
          </button>
        </form>

        {errorPaquete && <p className="aviso aviso--caja">{errorPaquete}</p>}

        {paquete && <VistaPaquete paquete={paquete} rut={rut} onAbrirCopiloto={abrirEnCopiloto} />}
      </section>
    </div>
  )
}

function VistaPaquete({
  paquete,
  rut,
  onAbrirCopiloto,
}: {
  paquete: PaquetePostulacion
  rut: string
  onAbrirCopiloto: (prompt: string) => void
}) {
  const ficha = paquete.ficha ?? {}
  const fechas = (ficha.fechas ?? {}) as Record<string, unknown>
  const adm = paquete.admisibilidad ?? {}
  const checklist = (adm.checklist ?? {}) as Record<string, unknown>
  const garantias = Array.isArray(checklist.garantias) ? (checklist.garantias as Record<string, unknown>[]) : []
  const anexos = Array.isArray(checklist.anexos_exigidos) ? (checklist.anexos_exigidos as unknown[]) : []
  const avisos = Array.isArray(adm.avisos) ? (adm.avisos as string[]) : []
  const ds75 = paquete.elegibilidad_ds75

  return (
    <div className="post-paquete">
      <div className="post-paquete__cab">
        <div>
          <span className="mono cand-card__cod">{paquete.codigo}</span>
          <h3>{capitalizar(str(ficha.nombre) || paquete.codigo)}</h3>
          <p className="nota">
            {[
              str(ficha.mandante) ? nombrePropio(str(ficha.mandante)) : null,
              num(ficha.monto_estimado_clp) ? montoCorto(num(ficha.monto_estimado_clp)) : 'Monto no publicado',
              str(fechas.cierre_ofertas) ? `Cierre: ${fechaCorta(str(fechas.cierre_ofertas), true)}` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
        </div>
        {ds75 && (
          <span className={`veredicto veredicto--${tonoClasificacion(ds75.clasificacion)}`}>
            {ds75.etiqueta}
          </span>
        )}
      </div>

      {ds75 && <p className="texto">Cruce MOP (DS 75): {ds75.motivo}</p>}
      {paquete.elegibilidad_ds127 && (
        <p className="texto">
          <span className={`veredicto veredicto--${tonoClasificacion(paquete.elegibilidad_ds127.clasificacion)}`}>
            {paquete.elegibilidad_ds127.etiqueta}
          </span>{' '}
          Cruce MINVU (DS 127): {paquete.elegibilidad_ds127.motivo}
        </p>
      )}

      <div className="post-paquete__grid">
        <div className="post-paquete__col">
          <h4>Garantías detectadas ({garantias.length})</h4>
          {garantias.length === 0 ? (
            <p className="nota">Sin garantías listadas en la ficha pública; confirmar en bases administrativas.</p>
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

      <div className="post-lic__acciones">
        <Link to={`/proyecto/${encodeURIComponent(paquete.codigo)}?paso=postulacion`} className="btn btn--secondary btn--sm">
          Abrir en Expediente →
        </Link>
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={() =>
            onAbrirCopiloto(
              `Ya tengo abierto el paquete de postulación de ${paquete.codigo}${
                rut.trim() ? ` (RUT ${rut.trim()})` : ''
              }. Actualiza el presupuesto con INE IPMIC, calcula el riesgo híbrido y dame un checklist accionable para preparar la oferta.`,
            )
          }
        >
          Continuar en el Copiloto (presupuesto + riesgo + foro) →
        </button>
      </div>
    </div>
  )
}
