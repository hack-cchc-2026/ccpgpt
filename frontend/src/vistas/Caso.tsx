import { useEffect, useState } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import { api, useCorrida, usePeticion, type ConversacionGuardada, type DecisionSeguimiento, type Hallazgo, type Licitacion } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { useDecisiones } from '../decisiones.ts'
import { Pestanas } from '../ui/comunes.tsx'
import { SelectorDecision } from '../ui/decision.tsx'
import { abrirChat } from '../ui/chats.ts'
import type { CasoCtx, Ctx } from '../ui/contexto.ts'

/** Marco de un caso: encabezado, pestañas y el estado que comparten (corrida del agente y decisiones). */
export function CasoLayout() {
  const { caso = '' } = useParams()
  const { perfil } = useOutletContext<Ctx>()
  const { datos: reales } = usePeticion(api.casos)
  const ilustrativo = casosIlustrativos.find((c) => c.caso === caso)
  const real = reales?.find((c) => c.caso === caso)
  const licitacion = ilustrativo?.licitacion ?? real?.licitacion
  const modo = ilustrativo?.modo ?? real?.modo
  // un caso de otro modo no se muestra con la identidad equivocada
  if (modo && modo !== perfil && real?.origen !== 'evals') return <Navigate to="/" replace />

  if (!licitacion) {
    return <p className="tenue">{reales ? 'No encontramos esta licitación.' : 'Cargando…'}</p>
  }
  return (
    <Marco
      key={caso}
      caso={caso}
      licitacion={licitacion}
      origen={real?.origen}
      iniciales={real?.hallazgos}
      ilustrativos={ilustrativo?.hallazgos}
    />
  )
}

function Marco({ caso, licitacion, origen, iniciales, ilustrativos }: {
  caso: string
  licitacion: Licitacion
  origen?: 'evals' | 'conector'
  iniciales?: Hallazgo[]
  ilustrativos?: Hallazgo[]
}) {
  const { perfil } = useOutletContext<Ctx>()
  const { pathname } = useLocation()
  const corrida = useCorrida(caso)
  const decisiones = useDecisiones(caso)
  const esReal = !ilustrativos
  const hallazgos = esReal
    ? (corrida.hallazgos.length > 0 || corrida.estado !== 'inactiva' ? corrida.hallazgos : (iniciales ?? []))
    : ilustrativos
  const revisados = hallazgos.filter((h) => decisiones.de(h.hallazgo_id)).length

  const ctx: CasoCtx = { perfil, caso, licitacion, esReal, origen, hallazgos, corrida, decisiones }
  const base = `/caso/${caso}`

  return (
    <>
      <section className="encabezado encabezado--caso">
        <div>
          <Link to="/" className="volver">← {perfil === 'mandante' ? 'Mis licitaciones' : 'Oportunidades'}</Link>
          <h1>{licitacion.nombre}</h1>
          <p>
            <span className="mono">{licitacion.codigo}</span> · {licitacion.mandante}
            {!esReal && <span title="Datos ficticios para la demostración"> · ficticia</span>}
          </p>
        </div>
        {esReal && <DecisionCaso codigo={licitacion.codigo} />}
        {hallazgos.length > 0 && (
          <div className="progreso" aria-label={`${revisados} de ${hallazgos.length} hallazgos revisados`}>
            <span>{revisados} de {hallazgos.length} revisados</span>
            <span className="progreso__barra"><span style={{ transform: `scaleX(${revisados / hallazgos.length})` }} /></span>
          </div>
        )}
      </section>

      {esReal && <CharlasCaso codigo={licitacion.codigo} />}

      <Pestanas items={[
        { to: base, texto: 'Hallazgos', fin: true },
        { to: `${base}/riesgo`, texto: '¿Conviene ofertar?' },
        { to: `${base}/presupuesto`, texto: 'Presupuesto' },
        perfil === 'mandante'
          ? { to: `${base}/informe`, texto: 'Informe' }
          : { to: `${base}/oferta`, texto: 'Oferta y foro' },
      ]} />

      <div className="pagina" key={pathname}>
        <Outlet context={ctx} />
      </div>
    </>
  )
}

/** ¿Postula la empresa a esta licitación? Queda en la memoria del agente y en el panel de control. */
function DecisionCaso({ codigo }: { codigo: string }) {
  const [valor, setValor] = useState<DecisionSeguimiento | null | undefined>(undefined)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.memoriaLicitacion(codigo).then((m) => setValor(m.seguimiento?.decision ?? null)).catch(() => setValor(null))
  }, [codigo])
  if (valor === undefined) return null
  return (
    <div className="decision-caso">
      <span className="nota">Tu decisión</span>
      <SelectorDecision codigo={codigo} valor={valor} onCambio={(d) => { setValor(d); setError(null) }} onError={setError} />
      {error && <span className="nota urgente">{error}</span>}
    </div>
  )
}

/** Las charlas con el copiloto sobre esta licitación, a un clic desde su ficha. */
function CharlasCaso({ codigo }: { codigo: string }) {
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
