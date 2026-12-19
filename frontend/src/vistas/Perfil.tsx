import { Link } from 'react-router-dom'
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

      <p className="nota">El agente funciona sobre la IA de tu empresa. <Link to="/conectar" className="enlace-texto">Conéctala aquí</Link></p>
    </>
  )
}
