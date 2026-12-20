import { useState, type FormEvent } from 'react'
import { api } from '../api.ts'
import { formatoEntero } from '../formato.ts'
import { guardarDeclaracionMINVU, guardarDesdeRENAC, guardarRutEmpresa, limpiarDeclaracionMINVU, minvuVigente } from '../ui/empresa.ts'
import {
  CATEGORIAS_MINVU,
  ESPECIALIDADES_C3,
  REGISTROS_MINVU,
  URL_REGISTRO_MINVU,
  VIGENCIA_CERTIFICADO_DIAS,
  diasVigenciaCertificado,
  etiquetaInscripcionMINVU,
  registroMINVU,
  topesCategoria,
  type CategoriaMINVU,
  type CodigoRegistroMINVU,
  type DeclaracionMINVU,
  type InscripcionMINVU,
  type PerfilRENAC,
} from '../ui/minvu.ts'


/**
 * Inscripción en el Registro Nacional de Contratistas MINVU (DS 127).
 * Se lee en vivo del RENAC por RUT o la empresa la declara desde su certificado;
 * la plataforma calcula el tope por obra del art. 15.
 */
export function TarjetaMINVU({ rut, minvu }: { rut: string; minvu: DeclaracionMINVU | null }) {
  const [editando, setEditando] = useState(minvu === null)
  const [razonSocial, setRazonSocial] = useState(minvu?.razon_social ?? '')
  const [certificado, setCertificado] = useState(minvu?.certificado_n ?? '')
  const [emitido, setEmitido] = useState(minvu?.emitido ?? '')
  const [inscripciones, setInscripciones] = useState<InscripcionMINVU[]>(
    minvu?.inscripciones.length ? minvu.inscripciones : [{ registro: 'A1', categoria: '3ª', especialidades: [] }],
  )

  const [renac, setRenac] = useState<PerfilRENAC | null>(null)
  // al cambiar el RUT desaparece la inscripción de la otra empresa: el formulario no debe ofrecerla para esta
  const [previa, setPrevia] = useState(minvu)
  if (previa !== minvu) {
    setPrevia(minvu)
    if (!minvu || !previa) {
      setRazonSocial(minvu?.razon_social ?? '')
      setCertificado(minvu?.certificado_n ?? '')
      setEmitido(minvu?.emitido ?? '')
      setInscripciones(minvu?.inscripciones.length ? minvu.inscripciones : [{ registro: 'A1', categoria: '3ª', especialidades: [] }])
      setEditando(!minvu)
    }
  }

  const [consultando, setConsultando] = useState(false)
  const [errorRenac, setErrorRenac] = useState<string | null>(null)

  async function consultarRENAC(forzar = false) {
    if (!rut.trim() || consultando) return
    setConsultando(true)
    setErrorRenac(null)
    try {
      const res = await api.verificarRENAC(rut.trim(), forzar)
      setRenac(res)
      if (guardarDesdeRENAC(res) && res.declaracion) {
        setRazonSocial(res.declaracion.razon_social)
        setCertificado('')
        setEmitido(res.declaracion.emitido)
        setInscripciones(res.declaracion.inscripciones)
        setEditando(false)
      } else if (res.estado !== 'error' && minvu?.fuente === 'renac') {
        // El RENAC no trae registros vigentes para este RUT: no se arrastra la inscripción de otra consulta.
        limpiarDeclaracionMINVU()
        setRazonSocial(res.nombre ?? '')
        setEditando(true)
      }
    } catch (err) {
      setErrorRenac((err as Error).message)
    } finally {
      setConsultando(false)
    }
  }

  const actualizar = (i: number, cambio: Partial<InscripcionMINVU>) =>
    setInscripciones((xs) => xs.map((x, j) => (j === i ? { ...x, ...cambio } : x)))

  function onGuardar(e: FormEvent) {
    e.preventDefault()
    if (!rut.trim() || inscripciones.length === 0) return
    guardarDeclaracionMINVU({
      razon_social: razonSocial.trim(),
      certificado_n: certificado.trim(),
      emitido,
      inscripciones: inscripciones.map((x) => (x.registro === 'C3' ? x : { ...x, especialidades: [] })),
      declaradoEn: new Date().toISOString(),
      fuente: 'declarada',
    })
    setEditando(false)
  }

  const dias = minvu ? diasVigenciaCertificado(minvu.emitido) : null
  const vigente = minvuVigente(minvu)
  const mostrarFormulario = editando || !minvu
  const deRenac = minvu?.fuente === 'renac'

  return (
    <section className="tarjeta vidrio post-bloque" data-tour="empresa-minvu">
      <div className="riesgo__cabeza">
        <div>
          <h2 className="tarjeta__t">Inscripción en Registro Nacional de Contratistas MINVU</h2>
          <p className="nota">
            DS 127 de 1977: lo exigen SERVIU y MINVU para obras de vivienda, urbanización y especialidades. Se lee
            en vivo por RUT desde el RENAC,{' '}
            <a href={URL_REGISTRO_MINVU} target="_blank" rel="noreferrer" className="mono">
              appregistrostecnicos.minvu.cl
            </a>
            , o la declaras desde tu certificado (vale {VIGENCIA_CERTIFICADO_DIAS} días).
          </p>
        </div>
        {minvu && !mostrarFormulario && (
          <span className={`veredicto veredicto--${vigente ? 'ok' : 'alta'}`}>
            {deRenac
              ? vigente
                ? 'Vigente en RENAC'
                : 'Consulta RENAC antigua'
              : vigente
                ? 'Declarada · vigente'
                : 'Certificado vencido'}
          </span>
        )}
      </div>

      <div className="post-form-rut" style={{ marginBottom: 14 }}>
        <label className="post-campo">
          <span className="nota">RUT de la constructora (con dígito verificador)</span>
          <input
            className="campo mono"
            value={rut}
            onChange={(e) => guardarRutEmpresa(e.target.value)}
            placeholder="Ej.: 76.123.456-K"
            aria-label="RUT de la empresa para el RENAC"
          />
        </label>
        <button type="button" className="btn btn--primary" disabled={!rut.trim() || consultando} onClick={() => consultarRENAC(deRenac)}>
          {consultando ? 'Consultando RENAC…' : deRenac ? 'Actualizar desde RENAC' : 'Consultar RENAC en vivo'}
        </button>
      </div>
      {errorRenac && <p className="aviso aviso--caja">{errorRenac}</p>}
      {renac && !renac.declaracion && (
        <p className={`aviso${renac.estado === 'error' ? ' aviso--caja' : ''}`}>
          {renac.nombre ? <b>{renac.nombre}: </b> : null}
          {renac.mensaje}
          {renac.estado !== 'error' && ' Si tienes un certificado más reciente, declara tu inscripción abajo.'}
        </p>
      )}

      {mostrarFormulario ? (
        <form onSubmit={onGuardar} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <p className="nota" style={{ margin: 0 }}>O decláralo a mano desde tu certificado:</p>
          <div className="post-form-rut">
            <label className="post-campo">
              <span className="nota">Razón social</span>
              <input className="campo" value={razonSocial} onChange={(e) => setRazonSocial(e.target.value)} placeholder="Constructora…" />
            </label>
          </div>
          <div className="post-form-rut">
            <label className="post-campo">
              <span className="nota">N° de certificado (opcional)</span>
              <input className="campo mono" value={certificado} onChange={(e) => setCertificado(e.target.value)} />
            </label>
            <label className="post-campo">
              <span className="nota">Fecha de emisión del certificado</span>
              <input className="campo mono" type="date" value={emitido} onChange={(e) => setEmitido(e.target.value)} />
            </label>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <span className="nota">Registros y categorías inscritas</span>
            {inscripciones.map((ins, i) => {
              const topes = topesCategoria(ins)
              return (
                <div key={i} className="post-ins">
                  <div className="post-form-rut">
                    <label className="post-campo">
                      <span className="nota">Registro</span>
                      <select
                        className="campo"
                        value={ins.registro}
                        onChange={(e) => actualizar(i, { registro: e.target.value as CodigoRegistroMINVU })}
                      >
                        {REGISTROS_MINVU.map((r) => (
                          <option key={r.codigo} value={r.codigo}>
                            {r.codigo} · {r.rubro}: {r.nombre}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="post-campo post-campo--sm">
                      <span className="nota">Categoría</span>
                      <select
                        className="campo"
                        value={ins.categoria}
                        onChange={(e) => actualizar(i, { categoria: e.target.value as CategoriaMINVU })}
                      >
                        {CATEGORIAS_MINVU.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </label>
                    {inscripciones.length > 1 && (
                      <button
                        type="button"
                        className="btn btn--secondary btn--sm"
                        onClick={() => setInscripciones((xs) => xs.filter((_, j) => j !== i))}
                      >
                        Quitar
                      </button>
                    )}
                  </div>
                  <p className="nota" style={{ margin: '8px 0 0' }}>
                    Tope por obra:{' '}
                    <b>{topes.monto_max_uf === null ? 'sin límite' : `${formatoEntero(topes.monto_max_uf)} UF`}</b> ·
                    capital mínimo {formatoEntero(topes.capital_uf)} UF (art. 15)
                  </p>
                  {ins.registro === 'C3' && (
                    <div className="post-ds75-tags" style={{ marginTop: 8 }}>
                      {ESPECIALIDADES_C3.map((esp) => {
                        const activa = ins.especialidades.includes(esp.letra)
                        return (
                          <button
                            type="button"
                            key={esp.letra}
                            className={`fuente-pill${activa ? ' fuente-pill--encontro' : ''}`}
                            aria-pressed={activa}
                            onClick={() =>
                              actualizar(i, {
                                especialidades: activa
                                  ? ins.especialidades.filter((l) => l !== esp.letra)
                                  : [...ins.especialidades, esp.letra],
                              })
                            }
                          >
                            {esp.letra}) {esp.nombre}
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>
              )
            })}
            <div>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                onClick={() => setInscripciones((xs) => [...xs, { registro: 'B1', categoria: '3ª', especialidades: [] }])}
              >
                + Agregar otro registro
              </button>
            </div>
          </div>

          <div className="post-form-rut">
            <button type="submit" className="btn btn--primary" disabled={!rut.trim()}>
              Guardar inscripción MINVU
            </button>
            {minvu && (
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setEditando(false)}>
                Cancelar
              </button>
            )}
          </div>
        </form>
      ) : (
        minvu && (
          <div className="post-perfil">
            <div className="post-perfil__cab">
              <div>
                <strong>{minvu.razon_social || `RUT ${rut}`}</strong>
                <span className="mono nota"> · {rut}</span>
              </div>
              <span className="nota">
                {deRenac
                  ? `Leída en vivo del RENAC${minvu.rol ? ` · rol ${minvu.rol}` : ''}${minvu.region ? ` · región ${minvu.region}` : ''}`
                  : 'Declarada por la empresa, no verificada en vivo'}
                {minvu.certificado_n && ` · Cert. N° ${minvu.certificado_n}`}
              </span>
            </div>

            <div className="seg-kpis seg-kpis--3">
              <div className="seg-kpi">
                <span>Registros MINVU</span>
                <strong className="mono">{minvu.inscripciones.length}</strong>
                <small>{minvu.inscripciones.map((x) => `${x.registro} ${x.categoria}`).join(', ')}</small>
              </div>
              <div className="seg-kpi">
                <span>Mayor tope por obra</span>
                <strong className="mono">{textoMayorTope(minvu.inscripciones)}</strong>
                <small>Según categoría (DS 127, art. 15)</small>
              </div>
              <div className="seg-kpi">
                <span>{deRenac ? 'Consulta RENAC' : 'Certificado'}</span>
                <strong>
                  {dias === null
                    ? 'Sin fecha'
                    : deRenac
                      ? VIGENCIA_CERTIFICADO_DIAS - dias === 0
                        ? 'Hoy'
                        : `Hace ${VIGENCIA_CERTIFICADO_DIAS - dias} días`
                      : dias >= 0
                        ? `${dias} días`
                        : 'Vencido'}
                </strong>
                <small>
                  {dias === null
                    ? 'Indica la fecha de emisión'
                    : deRenac
                      ? dias >= 0
                        ? `Se usa hasta ${VIGENCIA_CERTIFICADO_DIAS} días; actualízala antes de postular`
                        : 'Tiene más de 60 días: vuelve a consultar'
                      : dias >= 0
                        ? `Vigencia restante de ${VIGENCIA_CERTIFICADO_DIAS} días`
                        : `Venció hace ${-dias} días: pide uno nuevo`}
                </small>
              </div>
            </div>

            <div className="post-inscripciones">
              {minvu.inscripciones.map((ins, i) => {
                const topes = topesCategoria(ins)
                return (
                  <article key={i} className="post-ins">
                    <div className="post-ins__top">
                      <div>
                        <h3>{etiquetaInscripcionMINVU(ins)}</h3>
                        <p className="nota">
                          Rubro {registroMINVU(ins.registro).rubro} · tope por obra{' '}
                          {topes.monto_max_uf === null ? 'sin límite' : `${formatoEntero(topes.monto_max_uf)} UF`} ·
                          capital mínimo {formatoEntero(topes.capital_uf)} UF
                        </p>
                      </div>
                      <span className="estado estado--listo">{deRenac ? 'Vigente (RENAC)' : 'Declarada'}</span>
                    </div>
                  </article>
                )
              })}
            </div>

            <div className="post-form-rut">
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => setEditando(true)}>
                Editar inscripción
              </button>
              <button type="button" className="btn btn--secondary btn--sm" onClick={limpiarDeclaracionMINVU}>
                Quitar registro MINVU
              </button>
            </div>
          </div>
        )
      )}
    </section>
  )
}

function textoMayorTope(inscripciones: InscripcionMINVU[]): string {
  const topes = inscripciones.map((x) => topesCategoria(x).monto_max_uf)
  if (topes.some((t) => t === null)) return 'Sin límite'
  const max = Math.max(...(topes as number[]))
  return Number.isFinite(max) ? `${formatoEntero(max)} UF` : '—'
}
