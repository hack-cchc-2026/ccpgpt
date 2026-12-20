import {
  completarDesdeCasos, dejarDeSeguir, moverEtapa, OPCIONES_ETAPA, recargarSeguimiento, useProyectosSeguidos, valorEtapa,
  type EtapaProyecto, type ProyectoSeguido,
} from './seguimiento.ts'
import { api, type DecisionSeguimiento } from '../api.ts'

// La decisión de la empresa sobre una licitación (¿postula?), compartida por Explorar obras y el caso.

export const DECISIONES: { id: DecisionSeguimiento; texto: string }[] = [
  // los mismos nombres que la etapa en Seguimiento y en el expediente
  { id: 'en_estudio', texto: 'En estudio' },
  { id: 'postular', texto: 'Preparando oferta' },
  { id: 'no_postular', texto: 'Descartada' },
  { id: 'postulada', texto: 'Oferta presentada' },
]

/**
 * ¿Postula la empresa? Es la etapa del proyecto en Seguimiento, con las mismas opciones que el expediente
 * y leída del mismo seguimiento en vivo: así nunca muestra otra etapa que Seguimiento.
 */
export function SelectorDecision({ codigo, onCambio, onError }: {
  codigo: string; valor?: DecisionSeguimiento | null; onCambio: (d: DecisionSeguimiento | null) => void; onError: (m: string) => void
}) {
  const seguidos = useProyectosSeguidos()
  const seguido = seguidos.find((p) => p.codigo === codigo || p.casoId === codigo)
  return (
    <select className="selector selector--suave" value={seguido ? valorEtapa(seguido) : ''} aria-label={`Tu decisión sobre ${codigo}`}
      onChange={(e) => {
        const op = OPCIONES_ETAPA.find((o) => o.valor === e.target.value)
        if (!op) {
          dejarDeSeguir(codigo)
          onCambio(null)
          return
        }
        if (seguido) {
          moverEtapa(seguido.codigo, op.etapa, op.resultado)
          onCambio(decisionDeEtapa(op.etapa, op.resultado))
          return
        }
        // aún no se sigue: el servidor lo crea con los datos de la ficha y luego se deja en la etapa elegida
        api.seguir(codigo, 'en_estudio')
          .then(() => recargarSeguimiento())
          .then(() => { moverEtapa(codigo, op.etapa, op.resultado); onCambio(decisionDeEtapa(op.etapa, op.resultado)) })
          .then(() => completarDesdeCasos())
          .catch((err: Error) => onError(err.message))
      }}>
      <option value="">Sin seguimiento</option>
      {OPCIONES_ETAPA.map((op) => <option key={op.valor} value={op.valor}>{op.titulo}</option>)}
    </select>
  )
}

function decisionDeEtapa(etapa: EtapaProyecto, resultado?: ProyectoSeguido['resultado']): DecisionSeguimiento {
  if (etapa === 'oferta') return 'postular'
  if (etapa === 'cerrada') return resultado === 'descartada' ? 'no_postular' : 'postulada'
  return 'en_estudio'
}
