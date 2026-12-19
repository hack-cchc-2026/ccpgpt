import { useEffect, useState } from 'react'
import { api, type ClienteIA } from '../api.ts'
import { perfilEmpresa } from '../datos/ilustrativos.ts'
import { formatoEntero } from '../formato.ts'
import { usePerfilGlass } from '../ui/contexto.ts'

const MODULOS = [
  { id: 'A', nombre: 'Admisibilidad', texto: 'Requisitos de las bases: experiencia, registro, capital, garantías.', activo: false },
  { id: 'B', nombre: 'Presupuesto', texto: 'Presupuesto oficial frente a obras adjudicadas parecidas.', activo: false },
  { id: 'C', nombre: 'Diseño y consistencia', texto: 'Cantidades y especificaciones que no calzan entre documentos.', activo: true },
]

export function PerfilVista() {
  const { perfil } = usePerfilGlass()
  return (
    <>
      <section className="encabezado">
        <h1>{perfil === 'mandante' ? 'Unidad mandante' : 'Mi empresa'}</h1>
        <p>{perfil === 'mandante' ? 'Qué revisa el agente antes de publicar.' : 'El agente compara cada licitación con estos datos.'}</p>
      </section>

      {perfil === 'mandante' ? (
        <section className="tarjeta vidrio tarjeta--angosta">
          <ul className="requisitos">
            {MODULOS.map((m) => (
              <li key={m.id}>
                <div>
                  <b>{m.id} · {m.nombre}</b>
                  <span className="tenue">{m.texto}</span>
                </div>
                <span className={m.activo ? 'decision decision--ok' : 'tenue'}>{m.activo ? 'Con agente' : 'En preparación'}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <div className="ficha-grid">
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">{perfilEmpresa.razon_social}</h2>
            <dl className="datos">
              <div><dt>Capital</dt><dd>{formatoEntero(perfilEmpresa.capital_uf)} UF</dd></div>
              {perfilEmpresa.registros.map((r, i) => <div key={r}><dt>{i === 0 ? 'Registros' : ''}</dt><dd>{r}</dd></div>)}
            </dl>
            <p className="nota">Empresa de ejemplo para la demostración</p>
          </section>
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">Experiencia</h2>
            <ul className="requisitos">
              {perfilEmpresa.experiencia.map((e) => (
                <li key={e.tipo_obra}>
                  <div><b>{e.tipo_obra}</b><span className="tenue">{e.anio}</span></div>
                  <span className="mono">{formatoEntero(e.monto_uf)} UF</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <ConectarCuentaIA />
    </>
  )
}

function ConectarCuentaIA() {
  const [clientes, setClientes] = useState<ClienteIA[] | null>(null)
  const [ocupado, setOcupado] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.clientesIA().then(setClientes).catch(() => setClientes([]))
  }, [])

  const accionar = async (id: string, conectar: boolean) => {
    setOcupado(id)
    setAviso(null)
    setError(null)
    try {
      const r = conectar ? await api.conectarIA(id) : await api.desconectarIA(id)
      setClientes(r.clientes)
      const reinicios = r.resultados.filter((x) => x.requiere_reinicio).map((x) => x.nombre)
      if (conectar && r.resultados.length > 0) {
        setAviso(
          reinicios.length > 0
            ? `Conectado. Reinicia ${reinicios.join(', ')} para activar las herramientas de ccpgpt.`
            : 'Conectado. Ya puedes revisar licitaciones desde tu cuenta de IA.',
        )
      } else if (!conectar && r.resultados.length > 0) {
        setAviso('Desconectado sin tocar el resto de tu configuración (se guardó respaldo .bak).')
      }
    } catch (e) {
      setError(String((e as Error).message ?? e))
    } finally {
      setOcupado(null)
    }
  }

  const detectados = (clientes ?? []).filter((c) => c.detectado)
  const pendientes = detectados.filter((c) => !c.conectado)

  return (
    <section className="tarjeta vidrio" style={{ marginTop: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
        <div>
          <h2 className="tarjeta__t" style={{ marginBottom: '0.2rem' }}>Tu cuenta de IA (MCP local, sin API key)</h2>
          <p className="tenue" style={{ margin: 0 }}>
            Conecta ccpgpt a la app de IA que ya pagas (plan Pro, Team o Enterprise). Hace respaldo <code>.bak</code> y solo agrega el servidor <code>ccpgpt</code>.
          </p>
        </div>
        {pendientes.length >= 2 && (
          <button
            className="btn btn--primary btn--sm"
            disabled={ocupado !== null}
            onClick={() => accionar('todos', true)}
          >
            {ocupado === 'todos' ? 'Conectando…' : `Conectar todas (${pendientes.length})`}
          </button>
        )}
      </div>

      {aviso && <p className="aviso" style={{ marginTop: '0.75rem' }}>{aviso}</p>}
      {error && <p className="aviso" style={{ marginTop: '0.75rem', color: 'var(--alta)' }}>{error}</p>}

      {clientes === null ? (
        <p className="tenue" style={{ marginTop: '0.75rem' }}>Buscando apps de IA en este equipo…</p>
      ) : (
        <ul className="requisitos" style={{ marginTop: '0.75rem' }}>
          {clientes.map((c) => (
            <li key={c.id}>
              <div>
                <b>{c.nombre}</b>
                <span className="tenue">
                  {c.cuenta} · {c.conectado ? 'Conectado' : c.detectado ? 'Detectado en este equipo' : 'No detectado'}
                </span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                {c.conectado && <span className="decision decision--ok">Conectado</span>}
                <button
                  className={c.conectado ? 'btn btn--secondary btn--sm' : 'btn btn--primary btn--sm'}
                  disabled={ocupado !== null}
                  onClick={() => accionar(c.id, !c.conectado)}
                >
                  {ocupado === c.id ? 'Aplicando…' : c.conectado ? 'Desconectar' : 'Conectar'}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="nota">
        También disponible por terminal: <code>.venv/bin/python -m conector instalar todos</code>. Los hallazgos que registre tu IA aparecen en la bandeja para aprobación humana.
      </p>
    </section>
  )
}
