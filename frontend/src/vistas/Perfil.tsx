import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, usePeticion } from '../api.ts'
import { perfilEmpresa } from '../datos/ilustrativos.ts'
import { fechaCorta, formatoEntero } from '../formato.ts'
import { guardarPerfilMOP, guardarRutEmpresa, limpiarEmpresaMOP, useEmpresaMOP } from '../ui/empresa.ts'
import { TarjetaMINVU } from './PerfilMINVU.tsx'

export function PerfilVista() {
  const { rut, perfil, actualizadoEn, minvu } = useEmpresaMOP()
  const [registro, setRegistro] = useState<'mop' | 'minvu'>(() => (minvu && !perfil ? 'minvu' : 'mop'))
  const [forzarRecarga, setForzarRecarga] = useState(false)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const { datos: clientes } = usePeticion(api.clientesIA)
  const conectados = (clientes ?? []).filter((c) => c.conectado)

  async function onVerificarMOP(e: FormEvent) {
    e.preventDefault()
    if (!rut.trim() || cargando) return
    setCargando(true)
    setError(null)
    try {
      const res = await api.verificarVigenciaMOP(rut.trim(), forzarRecarga)
      guardarPerfilMOP(res)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setCargando(false)
    }
  }

  const totalEspecialidades = (perfil?.inscripciones ?? []).reduce((acc, ins) => acc + ins.especialidades.length, 0)

  return (
    <div className="postulacion">
      <section className="encabezado post-encabezado">
        <div>
          <span className="chat-bienvenida__eyebrow mono">IDENTIDAD DE LA CONSTRUCTORA · DS 75 · DS 127</span>
          <h1>Mi empresa</h1>
          <p>
            Registra tu constructora una sola vez: verifica tu RUT en el Registro de Contratistas MOP (DS 75) o declara tu
            inscripción en el Registro Nacional de Contratistas MINVU (DS 127). Toda la plataforma usa ese registro en
            Explorar, Seguimiento y cada Expediente.
          </p>
        </div>
        <div className="seg-acciones">
          <Link to="/postulacion" className="btn btn--secondary btn--sm">
            Cruce masivo DS 75 →
          </Link>
          <Link to="/" className="btn btn--primary btn--sm">
            Ir a Seguimiento
          </Link>
        </div>
      </section>

      <div className="segmentos" role="tablist" aria-label="Registro de contratistas" style={{ alignSelf: 'flex-start' }}>
        <button type="button" role="tab" aria-selected={registro === 'mop'} aria-pressed={registro === 'mop'} onClick={() => setRegistro('mop')}>
          Registro MOP · DS 75{perfil?.estado === 'inscrito' ? ' ✓' : ''}
        </button>
        <button type="button" role="tab" aria-selected={registro === 'minvu'} aria-pressed={registro === 'minvu'} onClick={() => setRegistro('minvu')}>
          Registro MINVU · DS 127{minvu ? ' ✓' : ''}
        </button>
      </div>

      {registro === 'minvu' && <TarjetaMINVU rut={rut} minvu={minvu} />}

      {/* BLOQUE PRINCIPAL: VIGENCIA MOP EN VIVO */}
      {registro === 'mop' && (
      <section className="tarjeta vidrio post-bloque" data-tour="empresa">
        <div className="riesgo__cabeza">
          <div>
            <h2 className="tarjeta__t">Certificado vigente en Registro de Contratistas MOP</h2>
            <p className="nota">
              Consulta en vivo <span className="mono">certificadosproveedores.mop.gob.cl</span> y extrae registro,
              capacidad económica en UTM y especialidades vigentes.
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
              onChange={(e) => guardarRutEmpresa(e.target.value)}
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
          <button type="submit" className="btn btn--primary" disabled={!rut.trim() || cargando}>
            {cargando ? 'Consultando portal MOP…' : perfil ? 'Actualizar certificado' : 'Verificar vigencia MOP'}
          </button>
          {perfil && (
            <button type="button" className="btn btn--secondary btn--sm" onClick={limpiarEmpresaMOP}>
              Cambiar RUT
            </button>
          )}
        </form>

        {error && <p className="aviso aviso--caja">{error}</p>}

        {perfil ? (
          <div className="post-perfil">
            <div className="post-perfil__cab">
              <div>
                <strong>{perfil.nombre || `RUT ${perfil.rut}`}</strong>
                <span className="mono nota"> · {perfil.rut}</span>
              </div>
              <span className="nota">
                {perfil.desde_cache ? 'Desde caché consultada hoy' : 'Consultado en vivo en portal MOP'}
                {actualizadoEn && ` · ${fechaCorta(actualizadoEn, true)}`}
              </span>
            </div>

            <div className="seg-kpis seg-kpis--3">
              <div className="seg-kpi">
                <span>Registros activos</span>
                <strong className="mono">{perfil.inscripciones.length}</strong>
                <small>{perfil.inscripciones.map((i) => i.registro || i.registro_texto).filter(Boolean).join(', ') || '—'}</small>
              </div>
              <div className="seg-kpi">
                <span>Especialidades vigentes</span>
                <strong className="mono">{totalEspecialidades}</strong>
                <small>Usadas para cruce automático DS 75</small>
              </div>
              <div className="seg-kpi">
                <span>Estado habilitación</span>
                <strong>{perfil.estado === 'inscrito' ? 'Habilitada' : perfil.estado.replace('_', ' ')}</strong>
                <small>{perfil.inscripciones[0]?.valido_hasta ? `Válido hasta ${perfil.inscripciones[0].valido_hasta}` : 'Ver detalle abajo'}</small>
              </div>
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
        ) : (
          <p className="aviso">
            Aún no verificas un RUT. Ingresa el RUT de tu constructora arriba para activar el semáforo de elegibilidad
            DS 75 en cada licitación del Seguimiento y el Expediente. ¿Tu constructora está inscrita en el MINVU y no
            en el MOP?{' '}
            <button type="button" className="enlace" onClick={() => setRegistro('minvu')}>
              Declara tu registro MINVU
            </button>
            .
          </p>
        )}
      </section>
      )}

      {/* BLOQUE SECUNDARIO: CONEXIÓN IA + PERFIL DE REFERENCIA */}
      <div className="ficha-grid">
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">IA de tu empresa (MCP)</h2>
          <p className="texto">
            {conectados.length > 0
              ? `Conectada en ${conectados.map((c) => c.nombre).join(', ')}. El agente usa la cuenta de tu empresa bajo su propio contrato, sin claves de API externas.`
              : 'Conecta Claude Code, Codex (ChatGPT) o Gemini CLI con tu cuenta para analizar bases y cruzar herramientas desde tu propia IA.'}
          </p>
          <div className="post-lic__acciones">
            <Link to="/conectar" className="btn btn--secondary btn--sm">
              {conectados.length > 0 ? 'Gestionar conexiones IA' : 'Conectar la IA de tu empresa →'}
            </Link>
          </div>
        </section>

        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Perfil de demostración <span className="tenue">ejemplo</span></h2>
          <p className="nota">Usado solo en el caso ilustrativo (I02) cuando no hay certificado MOP real cargado.</p>
          <dl className="datos" style={{ marginTop: 10 }}>
            <div><dt>Razón social</dt><dd>{perfilEmpresa.razon_social}</dd></div>
            <div><dt>Capital</dt><dd>{formatoEntero(perfilEmpresa.capital_uf)} UF</dd></div>
            <div><dt>Registros</dt><dd>{perfilEmpresa.registros.join(' · ')}</dd></div>
          </dl>
        </section>
      </div>
    </div>
  )
}
