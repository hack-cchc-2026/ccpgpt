import { useNavigate } from 'react-router-dom'
import { api, usePeticion } from '../api.ts'
import { estadisticas, mercado } from '../datos/mercado.ts'
import { formatoEntero } from '../formato.ts'
import { Grabado } from '../ui/grabado.tsx'
import { Signo } from '../ui/signo.tsx'
import { CLAVE_RECORRIDO } from './Recorrido.tsx'

export const CLAVE_INICIO = 'inicio-visto'

const MODULOS = [
  { n: 'I', titulo: 'Admisibilidad', texto: 'Si tu empresa cumple la experiencia, los registros, el capital y las garantías que piden.' },
  { n: 'II', titulo: 'Presupuesto', texto: 'El presupuesto oficial frente a obras adjudicadas parecidas: cuánto margen real hay.' },
  { n: 'III', titulo: 'Diseño', texto: 'Partidas que no calzan entre láminas, especificaciones e itemizado, listas como preguntas para el foro.' },
]

/** Pantalla de inicio: qué hace la plataforma y la entrada al panel. */
export function Inicio() {
  const navegar = useNavigate()
  const { error: sinAgente } = usePeticion(api.config)
  const { datos: clientes } = usePeticion(api.clientesIA)
  const conectados = (clientes ?? []).filter((c) => c.conectado)
  const detectados = (clientes ?? []).filter((c) => c.detectado)
  // entrar lanza el recorrido guiado sobre la plataforma real, solo si aún no se ha visto o saltado
  // (se puede volver a ver con «Ver el recorrido guiado» en el menú)
  const entrar = () => {
    sessionStorage.setItem(CLAVE_INICIO, '1')
    if (!localStorage.getItem(CLAVE_RECORRIDO)) sessionStorage.setItem(CLAVE_RECORRIDO, 'pendiente')
    navegar('/')
  }
  const irAConectar = () => {
    sessionStorage.setItem(CLAVE_INICIO, '1')
    navegar('/conectar')
  }

  return (
    <div className="inicio">
      <section className="inicio__portada">
        <Grabado />
        <header className="inicio__barra">
          <span className="marca">
            <Signo />
            <span className="marca__nombre">Blueprint</span>
          </span>
          <span className="agente-estado">
            <span className={sinAgente ? 'punto punto--error' : 'punto'} />
            {sinAgente ? 'Agente desconectado' : 'Agente conectado'}
          </span>
        </header>

        <div className="inicio__centro">
          <p className="inicio__antetitulo">Para constructoras · Sector privado</p>
          <h1 className="inicio__titulo">Cada licitación,<br />leída a fondo</h1>
          <p className="inicio__bajada">
            Un agente lee las bases, especificaciones e itemizado de cada licitación y te muestra cada problema con la cita exacta del documento,
            antes de que decidas postular.
          </p>
          <button className="inicio__entrar" onClick={entrar}>
            Entrar a la plataforma <span aria-hidden>→</span>
          </button>
          {!sinAgente && (
            <p className="tenue" style={{ marginTop: '0.85rem', fontSize: '0.9rem' }}>
              {conectados.length > 0 ? (
                <>IA de tu empresa conectada vía MCP ({conectados.map((c) => c.nombre).join(', ')}) · <button className="enlace" onClick={irAConectar}>Gestionar</button></>
              ) : detectados.length > 0 ? (
                <>Detectamos {detectados.map((c) => c.nombre).join(', ')} en este equipo · <button className="enlace" onClick={irAConectar}>Conectar la IA de tu empresa en 1 clic →</button></>
              ) : (
                <><button className="enlace" onClick={irAConectar}>Conectar la IA de tu empresa (sin API key) →</button></>
              )}
            </p>
          )}
        </div>

        <p className="inicio__dato">
          <b>{formatoEntero(mercado.obras_abiertas_total)}</b> obras abiertas hoy en Mercado Público
          <span aria-hidden> · </span>
          las adjudicadas cierran <b>{Math.abs(Math.round(estadisticas.mediana))} %</b> bajo lo estimado
          <span aria-hidden> · </span>
          mediana de <b>{estadisticas.oferentesMediana}</b> ofertas por obra
        </p>
      </section>

      <section className="inicio__modulos">
        <h2>Tres revisiones, una cita por hallazgo</h2>
        <ol>
          {MODULOS.map((m) => (
            <li key={m.n}>
              <span className="inicio__numeral">{m.n}</span>
              <h3>{m.titulo}</h3>
              <p>{m.texto}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  )
}
