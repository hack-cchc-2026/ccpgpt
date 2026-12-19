import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type ClaseEtiquetaMinvu, type EstadoRenac, type EvaluacionMinvu, type LicitacionMinvu, type PerfilRenac } from '../api.ts'
import { capitalizar, nombrePropio } from '../formato.ts'
import { guardarRutEmpresa, useEmpresaMOP } from '../ui/empresa.ts'
import { dejarDeSeguir, seguirProyecto, useProyectosSeguidos } from '../ui/seguimiento.ts'

const PALABRAS_RAPIDAS = ['pavimentación', 'conservación', 'vivienda', 'PPP', 'sanitaria']


/** El RENAC se consulta sin puntos ni dígito verificador: 77.544.827-K → 77544827. */
function rutSinDV(rut: string): string {
  const s = rut.replace(/[.\s]/g, '').toUpperCase()
  if (!s) return ''
  if (s.includes('-')) return s.split('-')[0]
  if (s.endsWith('K') || /^\d{9}$/.test(s)) return s.slice(0, -1)
  return s
}

const rutValido = (r: string) => /^\d{6,8}$/.test(r)

function tonoEstado(e: EstadoRenac): 'ok' | 'media' | 'alta' {
  if (e === 'vigente') return 'ok'
  if (e === 'no_vigente') return 'media'
  return 'alta'
}

const TEXTO_ESTADO: Record<EstadoRenac, string> = {
  vigente: 'RENAC vigente',
  no_vigente: 'RENAC no vigente',
  no_inscrito: 'Sin inscripción RENAC',
  error: 'Error de consulta',
}

function tonoClase(c: ClaseEtiquetaMinvu): 'ok' | 'media' | 'alta' {
  if (c === 'coincide') return 'ok'
  if (c === 'revisar' || c === 'sin_estado') return 'media'
  return 'alta'
}

/** Etiqueta visible: sale de la ficha del portal, nunca de las bases (en Mercado Público, tras un CAPTCHA). */
function etiquetaFicha(lic: LicitacionMinvu): string {
  const limpia = lic.etiqueta.replace(/^\[|\]/g, '').trim()
  if (lic.clase === 'coincide') return 'La ficha menciona tu rubro'
  if (lic.clase === 'brecha') return `${limpia} (según la ficha)`
  if (lic.clase === 'revisar' && !/pide/.test(limpia)) return 'Rubro solo en las bases'
  return limpia
}

/** «dd-mm-aaaa hh:mm:ss» del portal → ISO, para el calendario de Seguimiento. */
function cierreISO(cierre: string): string | null {
  const m = cierre.match(/^(\d{1,2})-(\d{1,2})-(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$/)
  if (!m) return null
  const [, d, mes, a, h = '23', mi = '59', s = '00'] = m
  const dos = (v: string) => v.padStart(2, '0')
  return `${a}-${dos(mes)}-${dos(d)}T${dos(h)}:${mi}:${s}`
}

function textoRubro(rubro: string, cat: number | null): string {
  return cat ? `${rubro} · cat. ${cat}` : rubro
}

export function CruceMinvu() {
  const navigate = useNavigate()
  const { rut } = useEmpresaMOP()
  const rutMinvu = rutSinDV(rut)
  const seguidos = useProyectosSeguidos()
  const codigosSeguidos = new Set(seguidos.map((p) => p.codigo))

  const [perfil, setPerfil] = useState<PerfilRenac | null>(null)
  const [cargandoPerfil, setCargandoPerfil] = useState(false)
  const [errorPerfil, setErrorPerfil] = useState<string | null>(null)

  const [palabraClave, setPalabraClave] = useState('')
  const [limite, setLimite] = useState(8)
  const [evaluacion, setEvaluacion] = useState<EvaluacionMinvu | null>(null)
  const [cargandoEval, setCargandoEval] = useState(false)
  const [errorEval, setErrorEval] = useState<string | null>(null)

  async function onVerificar(e: FormEvent) {
    e.preventDefault()
    if (!rutValido(rutMinvu) || cargandoPerfil) return
    setCargandoPerfil(true)
    setErrorPerfil(null)
    try {
      setPerfil(await api.verificarRenacMinvu(rutMinvu))
    } catch (err) {
      setErrorPerfil((err as Error).message)
    } finally {
      setCargandoPerfil(false)
    }
  }

  async function onEvaluar(e: FormEvent) {
    e.preventDefault()
    if (!rutValido(rutMinvu) || cargandoEval) return
    setCargandoEval(true)
    setErrorEval(null)
    try {
      const res = await api.evaluarLicitacionesMinvu({ rut: rutMinvu, palabra_clave: palabraClave.trim(), limite })
      setEvaluacion(res)
      setPerfil({ rut: res.rut, estado: res.estado, estado_texto: res.estado_texto, rubros: res.rubros })
    } catch (err) {
      setErrorEval((err as Error).message)
    } finally {
      setCargandoEval(false)
    }
  }

  function alternarSeguir(lic: LicitacionMinvu) {
    if (codigosSeguidos.has(lic.id)) {
      dejarDeSeguir(lic.id)
      return
    }
    seguirProyecto({
      codigo: lic.id,
      nombre: capitalizar(lic.nombre),
      organismo: lic.organismo || 'MINVU',
      monto: null,
      fechas: { cierre_ofertas: cierreISO(lic.cierre) },
      etapa: lic.clase === 'coincide' ? 'estudio' : 'radar',
      origen: 'postulacion',
    })
  }

  function abrirEnCopiloto(prompt: string) {
    navigate('/consulta', { state: { promptInicial: prompt } })
  }

  const licitaciones = evaluacion?.licitaciones ?? []
  const filtradas = licitaciones
  const rubros = Object.entries(perfil?.rubros ?? {})

  return (
    <>
      <section className="encabezado post-encabezado">
        <div>
          <span className="chat-bienvenida__eyebrow mono">POSTULACIÓN AUTOMATIZADA · MINVU + DS 127</span>
          <h1>Licitaciones del MINVU</h1>
          <p>
            Revisa tu inscripción en el Registro Nacional de Contratistas del MINVU y compárala con las últimas licitaciones
            de los SERVIU. Se muestran todas: cada una lleva una etiqueta con lo que falta confirmar.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--secondary btn--sm"
          onClick={() =>
            abrirEnCopiloto(
              rutValido(rutMinvu)
                ? `Evalúa las licitaciones del MINVU para el RUT ${rutMinvu} y explícame qué me falta para postular a cada una.`
                : 'Quiero revisar mi inscripción en el RENAC del MINVU: ¿qué RUT necesitas?',
            )
          }
        >
          Hacerlo en el Copiloto →
        </button>
      </section>

      {/* PASO 1: RENAC */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">1. Inscripción en el RENAC (DS 127)</h2>
            <p className="nota">
              Consulta en vivo <span className="mono">appregistrostecnicos.minvu.cl</span>: estado, rol, región y rubros con su
              categoría. La respuesta se guarda por el día.
            </p>
          </div>
          {perfil && <span className={`veredicto veredicto--${tonoEstado(perfil.estado)}`}>{TEXTO_ESTADO[perfil.estado]}</span>}
        </div>

        <form className="post-form-rut" onSubmit={onVerificar}>
          <label className="post-campo">
            <span className="nota">RUT de la constructora</span>
            <input
              className="campo mono"
              value={rut}
              onChange={(e) => guardarRutEmpresa(e.target.value)}
              placeholder="Ej.: 77.544.827-K"
              aria-label="RUT de la empresa"
              aria-describedby="rut-minvu-nota"
            />
          </label>
          <button type="submit" className="btn btn--primary" disabled={!rutValido(rutMinvu) || cargandoPerfil}>
            {cargandoPerfil ? 'Consultando el RENAC…' : 'Verificar RENAC'}
          </button>
        </form>
        <p id="rut-minvu-nota" className="nota">
          {rut.trim() && !rutValido(rutMinvu)
            ? 'Revisa el RUT: el RENAC lo pide con 6 a 8 dígitos.'
            : rutValido(rutMinvu)
              ? <>Se consulta como <span className="mono">{rutMinvu}</span> (sin puntos ni dígito verificador).</>
              : 'Puedes escribirlo con puntos y guion; se quita el dígito verificador.'}
        </p>

        {errorPerfil && <p className="aviso aviso--caja">{errorPerfil}</p>}

        {perfil && (
          <div className="post-perfil">
            <p className="texto">{perfil.estado_texto}</p>
            {rubros.length > 0 && (
              <div className="post-ds75-tags">
                {rubros.map(([r, cat]) => (
                  <span key={r} className="fuente-pill mono">{textoRubro(r, cat)}</span>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* PASO 2: CRUCE CON LICITACIONES MINVU */}
      <section className="tarjeta vidrio post-bloque">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">2. Licitaciones del MINVU y lo que dice su ficha</h2>
            <p className="nota">
              Lee las últimas licitaciones de <span className="mono">proveedores-tecnicos.minvu.gob.cl</span> y compara el rubro y
              la categoría que menciona la ficha del portal con los tuyos. Esa ficha casi nunca trae el rubro: es un primer
              filtro, no reemplaza leer las bases. Solo filtra por la palabra clave.
            </p>
          </div>
        </div>

        <form className="post-filtros" onSubmit={onEvaluar}>
          <label className="post-campo">
            <span className="nota">Palabra clave (opcional)</span>
            <input
              className="campo"
              value={palabraClave}
              onChange={(e) => setPalabraClave(e.target.value)}
              placeholder="Ej.: pavimentación, Biobío"
            />
          </label>
          <label className="post-campo post-campo--sm">
            <span className="nota">Límite</span>
            <select className="campo" value={limite} onChange={(e) => setLimite(Number(e.target.value))}>
              <option value={5}>5</option>
              <option value={8}>8</option>
              <option value={12}>12</option>
              <option value={20}>20</option>
            </select>
          </label>
          <button type="submit" className="btn btn--primary" disabled={!rutValido(rutMinvu) || cargandoEval}>
            {cargandoEval ? 'Leyendo fichas…' : 'Buscar licitaciones MINVU'}
          </button>
        </form>

        <div className="post-chips-rapidos">
          {PALABRAS_RAPIDAS.map((p) => (
            <button
              key={p}
              type="button"
              aria-pressed={palabraClave === p}
              className={`btn-chip${palabraClave === p ? ' btn-chip--seleccionar' : ''}`}
              onClick={() => setPalabraClave(palabraClave === p ? '' : p)}
            >
              {p}
            </button>
          ))}
        </div>

        {!rutValido(rutMinvu) && <p className="nota">Escribe primero el RUT de la empresa en el paso 1.</p>}
        {errorEval && <p className="aviso aviso--caja">{errorEval}</p>}
        {evaluacion?.error_licitaciones && <p className="aviso aviso--caja">{evaluacion.error_licitaciones}</p>}
        {evaluacion?.nota_limite && <p className="nota">{evaluacion.nota_limite.replace(/^\(Nota: |\)$/g, '')}</p>}

        {evaluacion && !evaluacion.error_licitaciones && (
          <>
            <p className="nota">
              {licitaciones.length === 1 ? '1 licitación encontrada' : `${licitaciones.length} licitaciones encontradas`}
            </p>

            <p className="aviso aviso--caja">
              <b>Las bases las revisas tú.</b> Los archivos de las bases están en Mercado Público detrás de un CAPTCHA, así que
              la app no puede leerlos, y la ficha del MINVU no las publica. Ninguna licitación queda marcada como «puedes postular»: antes de decidir, abre «Ver
              bases ↗».
            </p>

            {filtradas.length === 0 ? (
              <p className="vacio">
                {`No hay licitaciones recientes del MINVU${palabraClave.trim() ? ` con «${palabraClave.trim()}»` : ''}.`}
              </p>
            ) : (
              <div className="post-lista">
                {filtradas.map((lic) => {
                  const tono = tonoClase(lic.clase)
                  const clave = lic.id || lic.url
                  return (
                    <article key={clave} className={`post-lic post-lic--${tono}`}>
                      <div className="post-lic__top">
                        <span className="mono post-lic__cod">{lic.id || 's/ID'}</span>
                        {etiquetaFicha(lic) !== 'Rubro solo en las bases' && (
                          <span className={`veredicto veredicto--${tono}`}>{etiquetaFicha(lic)}</span>
                        )}
                        {lic.cerrada && <span className="fuente-pill post-lic__monto">Cerrada</span>}
                      </div>
                      <h3 className="post-lic__nom">{capitalizar(lic.nombre)}</h3>
                      <p className="nota">
                        {[lic.organismo ? nombrePropio(lic.organismo) : null, `Cierre: ${lic.cierre || 'no informado'}`]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                      {lic.descripcion && (
                        <p className="post-lic__motivo">
                          {lic.descripcion.length > 240 ? `${lic.descripcion.slice(0, 240).trimEnd()}…` : lic.descripcion}
                        </p>
                      )}

                      <div className="post-lic__acciones">
                        {lic.mercado_publico && (
                          <a className="btn btn--primary btn--sm" href={lic.mercado_publico} target="_blank" rel="noopener noreferrer">
                            Ver bases ↗
                          </a>
                        )}
                        {lic.id && (
                          <button
                            type="button"
                            className={`btn-seguir${codigosSeguidos.has(lic.id) ? ' btn-seguir--activo' : ''}`}
                            onClick={() => alternarSeguir(lic)}
                          >
                            {codigosSeguidos.has(lic.id) ? 'En seguimiento ✓' : '+ Seguir proyecto'}
                          </button>
                        )}
                        <a className="btn btn--secondary btn--sm" href={lic.url} target="_blank" rel="noopener noreferrer">
                          Ficha MINVU ↗
                        </a>
                        <button
                          type="button"
                          className="btn btn--secondary btn--sm"
                          onClick={() =>
                            abrirEnCopiloto(
                              `Revisa la licitación MINVU ${lic.id || ''} (${capitalizar(lic.nombre)}) para mi empresa RUT ${rutMinvu}: qué rubro y categoría RENAC piden las bases y si me conviene postular.`,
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
    </>
  )
}
