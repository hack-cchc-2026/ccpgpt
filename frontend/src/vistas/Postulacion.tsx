import { useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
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
import { CruceMinvu } from './CruceMinvu.tsx'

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

/** Etiqueta visible: lo que se sabe sale de la ficha pública, nunca de las bases (protegidas con CAPTCHA). */
function etiquetaFicha(c: ClasificacionDS75, etiqueta: string): string {
  if (c === 'elegible') return 'Coincide con la ficha'
  if (c === 'revisar_bases') return 'Requisitos solo en las bases'
  // Las brechas salen de comparar la ficha con tu perfil; «sin inscripción» habla de la empresa, no de la ficha.
  return c.startsWith('brecha') ? `${etiqueta} (según la ficha)` : etiqueta
}

/** Respaldo si el backend no envía `url_bases`: misma URL que mop-vigencia (url_ficha_mercadopublico). */
function urlBasesMP(codigo: string): string {
  return `https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idLicitacion=${encodeURIComponent(codigo.trim().toUpperCase())}`
}

const NOMBRE_REQUISITO: Record<string, string> = {
  garantia_seriedad: 'Garantía de seriedad de la oferta',
  garantia_fiel_cumplimiento: 'Garantía de fiel cumplimiento',
  anexos: 'Anexos que hay que entregar',
  causales_inadmisibilidad: 'Causales de rechazo de la oferta',
  registro_inscripcion: 'Registro o inscripción exigida',
  experiencia: 'Experiencia exigida',
  formato_oferta_economica: 'Formato de la oferta económica',
}

const AYUDA_REQUISITO: Record<string, string> = {
  garantia_seriedad: 'Monto, vigencia mínima, glosa y a nombre de quién se emite.',
  garantia_fiel_cumplimiento: 'Se pide si te adjudicas, para firmar el contrato: monto y vigencia.',
  anexos: 'Qué formularios y documentos van en cada sobre.',
  causales_inadmisibilidad: 'Lo que deja tu oferta fuera: plazos, firmas, documentos faltantes.',
  registro_inscripcion: 'Registro MOP (DS 75), RENAC u otro, con especialidad y categoría.',
  experiencia: 'Obras similares, montos o metros que debes acreditar.',
  formato_oferta_economica: 'Formulario, moneda, desglose y si se ingresa en el portal o en un anexo.',
}

const CATEGORIA_ANEXO: Record<string, string> = {
  administrativos: 'Administrativos',
  tecnicos: 'Técnicos',
  economicos: 'Económicos',
}

function obj(v: unknown): Record<string, unknown> {
  return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
}

function lista(v: unknown): unknown[] {
  return Array.isArray(v) ? v : []
}

/** Un requisito de garantía de la admisibilidad → título, monto/vigencia, glosa y de dónde sale. */
function describirGarantia(r: Record<string, unknown>) {
  const exigido = obj(obj(r.ficha).exigido)
  const minimo = num(exigido.monto_minimo_clp) ?? num(exigido.monto_minimo_clp_referencial) ?? num(r.monto_minimo_clp_segun_bases)
  const porcentaje = num(exigido.porcentaje) ?? num(r.porcentaje_bases)
  const montoTexto = [str(exigido.monto_texto), str(exigido.unidad)].filter(Boolean).join(' ')
  const vigencia = num(r.vigencia_minima_dias_bases)
  const citas = lista(r.citas_bases).map(obj)
  const paginas = [...new Set(citas.map((c) => num(c.pagina)).filter((n): n is number => n !== null))]
  return {
    titulo: str(r.requisito) || 'Garantía',
    detalle: [
      porcentaje !== null ? `${porcentaje} %` : montoTexto || null,
      minimo ? `mínimo ${montoCorto(minimo)}` : null,
      str(exigido.vencimiento) ? `Vence: ${fechaCorta(str(exigido.vencimiento))}` : null,
      vigencia ? `Vigencia mínima: ${vigencia} días` : null,
    ]
      .filter(Boolean)
      .join(' · '),
    glosa: str(exigido.glosa_exigida),
    fuente: citas.length
      ? `En las bases${paginas.length ? ` (pág. ${paginas.join(', ')})` : ''}`
      : Object.keys(exigido).length
        ? 'Según la ficha de Mercado Público'
        : '',
  }
}

type Fuente = 'mop' | 'minvu'
const FUENTES: { id: Fuente; nombre: string; norma: string }[] = [
  { id: 'mop', nombre: 'MOP', norma: 'DS 75' },
  { id: 'minvu', nombre: 'MINVU', norma: 'DS 127' },
]
const CLAVE_FUENTE = 'ccpgpt:cruce-fuente'

function leerFuente(): Fuente {
  try {
    return localStorage.getItem(CLAVE_FUENTE) === 'minvu' ? 'minvu' : 'mop'
  } catch {
    return 'mop'
  }
}

/** «Cruce masivo»: el mismo cruce de la empresa contra licitaciones, con el registro del MOP o del MINVU. */
export function Postulacion() {
  const [fuente, setFuente] = useState<Fuente>(leerFuente)
  const botones = useRef<(HTMLButtonElement | null)[]>([])

  function elegir(f: Fuente) {
    setFuente(f)
    try {
      localStorage.setItem(CLAVE_FUENTE, f)
    } catch {
      /* sin almacenamiento: la elección dura la visita */
    }
  }

  // Flechas, Inicio y Fin mueven la elección, como en cualquier grupo de pestañas.
  function onTecla(e: KeyboardEvent<HTMLDivElement>) {
    const i = FUENTES.findIndex((f) => f.id === fuente)
    const siguiente =
      e.key === 'ArrowRight' ? (i + 1) % FUENTES.length
        : e.key === 'ArrowLeft' ? (i - 1 + FUENTES.length) % FUENTES.length
          : e.key === 'Home' ? 0
            : e.key === 'End' ? FUENTES.length - 1
              : -1
    if (siguiente < 0) return
    e.preventDefault()
    elegir(FUENTES[siguiente].id)
    botones.current[siguiente]?.focus()
  }

  return (
    <div className="postulacion">
      <div className="cruce-fuente" role="tablist" aria-label="Registro con el que se cruza" onKeyDown={onTecla}>
        {FUENTES.map((f, i) => (
          <button
            key={f.id}
            ref={(b) => { botones.current[i] = b }}
            type="button"
            role="tab"
            id={`cruce-tab-${f.id}`}
            aria-selected={fuente === f.id}
            aria-controls={`cruce-panel-${f.id}`}
            tabIndex={fuente === f.id ? 0 : -1}
            className="pestana"
            onClick={() => elegir(f.id)}
          >
            {f.nombre}
            <span className="pestana__n">{f.norma}</span>
          </button>
        ))}
      </div>
      {/* Las dos quedan montadas: cambiar de registro no borra lo ya consultado en el otro. */}
      {FUENTES.map((f) => (
        <div
          key={f.id}
          id={`cruce-panel-${f.id}`}
          role="tabpanel"
          aria-labelledby={`cruce-tab-${f.id}`}
          hidden={fuente !== f.id}
          className="postulacion"
        >
          {f.id === 'mop' ? <CruceMOP /> : <CruceMinvu />}
        </div>
      ))}
    </div>
  )
}

function CruceMOP() {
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

  const licitacionesFiltradas: LicitacionEvaluadaMOP[] = evaluacion?.licitaciones ?? []

  return (
    <>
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
            <h2 className="tarjeta__t">2. Licitaciones activas y lo que dice su ficha (DS 75)</h2>
            <p className="nota">
              Busca obras abiertas en Mercado Público y compara lo que la ficha pública dice de registro, especialidad y
              categoría con tu certificado MOP. Es un primer filtro: no reemplaza leer las bases. No excluye ninguna licitación.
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
            {cargandoEval ? 'Leyendo fichas…' : 'Buscar licitaciones activas'}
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
            <p className="nota">
              {evaluacion.resumen.total === 1 ? '1 licitación encontrada' : `${evaluacion.resumen.total} licitaciones encontradas`}
            </p>

            {(evaluacion.cerradas_omitidas ?? 0) > 0 && (
              <p className="nota">
                {evaluacion.cerradas_omitidas === 1
                  ? 'Se omitió 1 licitación que Mercado Público aún lista como publicada, pero cuyo cierre ya pasó.'
                  : `Se omitieron ${evaluacion.cerradas_omitidas} licitaciones que Mercado Público aún lista como publicadas, pero cuyo cierre ya pasó.`}
              </p>
            )}
            <p className="aviso aviso--caja">
              <b>Las bases las revisas tú.</b> Los archivos de las bases están en Mercado Público detrás de un CAPTCHA, así que
              la app no puede leerlos y solo compara lo que dice la ficha pública. Ninguna licitación queda marcada como «puedes postular»: antes de decidir, abre «Ver
              bases ↗».
            </p>

            {licitacionesFiltradas.length === 0 ? (
              <p className="vacio">No se encontraron licitaciones activas con estos filtros.</p>
            ) : (
              <div className="post-lista">
                {licitacionesFiltradas.map((lic) => {
                  const tono = tonoClasificacion(lic.clasificacion)
                  return (
                    <article key={lic.codigo} className={`post-lic post-lic--${tono}`}>
                      <div className="post-lic__top">
                        <span className="mono post-lic__cod">{lic.codigo}</span>
                        {lic.clasificacion !== 'revisar_bases' && (
                          <span className={`veredicto veredicto--${tono}`}>{etiquetaFicha(lic.clasificacion, lic.etiqueta)}</span>
                        )}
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
                      {lic.clasificacion !== 'revisar_bases' && <p className="post-lic__motivo">{lic.motivo}</p>}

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
                        <a
                          href={lic.url_bases || urlBasesMP(lic.codigo)}
                          target="_blank"
                          rel="noreferrer"
                          className="btn btn--primary btn--sm"
                        >
                          Ver bases ↗
                        </a>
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
    </>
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
  // Forma real del backend (conector/sesion.py preparar_postulacion): la ficha trae `resumen`
  // y la admisibilidad trae presupuesto, cierre, `requisitos[]` y `advertencias[]`.
  const ficha = paquete.ficha ?? {}
  const resumen = obj(ficha.resumen)
  const adm = paquete.admisibilidad ?? {}
  const requisitos = lista(adm.requisitos).map(obj)
  const requisito = (id: string) => requisitos.find((r) => r.id === id)

  const nombre = str(resumen.nombre) || str(ficha.nombre)
  const mandante = str(resumen.mandante) || str(ficha.mandante)
  const lugar = [str(resumen.comuna), str(resumen.region)].filter(Boolean).join(', ')
  const monto = num(adm.presupuesto_oficial_clp) ?? num(ficha.monto_estimado_clp)
  const cierre = str(adm.cierre_ofertas) || str(obj(ficha.fechas).cierre_ofertas)

  const garantias = ['garantia_seriedad', 'garantia_fiel_cumplimiento']
    .map(requisito)
    .filter((r): r is Record<string, unknown> => Boolean(r?.encontrado))
    .map(describirGarantia)

  const reqAnexos = requisito('anexos')
  const anexos = [
    ...new Set([
      ...lista(reqAnexos?.anexos_exigidos_n).map((n) => `Anexo ${String(n)}`),
      ...lista(reqAnexos?.ficha)
        .map(obj)
        .map((a) => [CATEGORIA_ANEXO[str(a.categoria)] ?? capitalizar(str(a.categoria)), str(a.texto)].filter(Boolean).join(': ')),
    ]),
  ].filter(Boolean)

  // Lo que no se pudo comprobar, como checklist legible. Las advertencias técnicas
  // («sin bases en la foto», «requisitos sin fuente: ids») se reemplazan por esta lista.
  const sinBases = lista(obj(adm.fuentes).bases_administrativas).length === 0
  const porRevisar = requisitos
    .filter((r) => !r.encontrado)
    .map((r) => ({
      id: str(r.id),
      nombre: NOMBRE_REQUISITO[str(r.id)] ?? (str(r.requisito) || str(r.id)),
      detalle: AYUDA_REQUISITO[str(r.id)] ?? '',
    }))
  const avisos = lista(adm.advertencias)
    .map(str)
    .filter((a) => a && !/^Sin bases administrativas en la foto|^Requisitos sin fuente en ficha ni bases/.test(a))
  const ds75 = paquete.elegibilidad_ds75

  return (
    <div className="post-paquete">
      <div className="post-paquete__cab">
        <div>
          <span className="mono cand-card__cod">{paquete.codigo}</span>
          <h3>{capitalizar(nombre || paquete.codigo)}</h3>
          <p className="nota">
            {[
              mandante ? nombrePropio(mandante) : null,
              lugar || null,
              monto ? montoCorto(monto) : 'Monto no publicado',
              cierre ? `Cierre: ${fechaCorta(cierre, true)}` : null,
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
                  <b>{g.titulo}</b>
                  {g.detalle && <p>{g.detalle}</p>}
                  {g.glosa && <p>Glosa: {g.glosa}</p>}
                  {g.fuente && <p className="nota">{g.fuente}</p>}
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
                  <p>{a}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {(porRevisar.length > 0 || avisos.length > 0) && (
        <div className="post-paquete__avisos">
          <h4>Revisa en las bases antes de enviar</h4>
          {porRevisar.length > 0 && (
            <>
              <p className="nota">
                {sinBases
                  ? 'Las bases están en Mercado Público detrás de un CAPTCHA, así que estos puntos no se pudieron comprobar. Búscalos en las bases:'
                  : 'Estos puntos no aparecen ni en la ficha ni en las bases descargadas. Confírmalos a mano:'}
              </p>
              <ul className="post-checklist">
                {porRevisar.map((r) => (
                  <li key={r.id}>
                    <span className="post-checklist__caja" aria-hidden="true" />
                    <span>
                      <b>{r.nombre}</b>
                      {r.detalle && <span className="post-checklist__detalle">{r.detalle}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {avisos.length > 0 && (
            <ul className="panel-lista">
              {avisos.map((a, i) => (
                <li key={i} className="panel-item panel-item--falta">
                  <p>{a}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="post-lic__acciones">
        <Link to={`/proyecto/${encodeURIComponent(paquete.codigo)}?paso=postulacion`} className="btn btn--secondary btn--sm">
          Abrir en Expediente →
        </Link>
        <a
          href={paquete.url_bases || urlBasesMP(paquete.codigo)}
          target="_blank"
          rel="noreferrer"
          className="btn btn--secondary btn--sm"
        >
          Ver bases en Mercado Público ↗
        </a>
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
