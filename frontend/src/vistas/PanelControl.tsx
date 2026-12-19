import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  completarDesdeCasos, dejarDeSeguir, moverEtapa, OPCIONES_ETAPA, recargarSeguimiento, useProyectosSeguidos, valorEtapa,
  type EtapaProyecto, type ProyectoSeguido,
} from '../ui/seguimiento.ts'
import { api, EVENTO_IA, usePeticion, type AccionPanel, type DecisionSeguimiento, type EtapaCartera, type FilaCartera, type PanelControl as Panel } from '../api.ts'
import { capitalizar, cierreRelativo, fechaCorta, montoCorto, nombrePropio } from '../formato.ts'
import { abrirChat } from '../ui/chats.ts'

/**
 * Panel de control: la cartera de la empresa (licitaciones que el agente o el equipo ya trabajaron), lo que
 * hay que hacer hoy y el estado del sistema. Explorar obras es el mercado; esto es lo propio.
 */
const ETAPAS: { id: EtapaCartera; texto: string }[] = [
  { id: 'descargada', texto: 'Descargada' },
  { id: 'bases', texto: 'Bases traídas' },
  { id: 'revisada', texto: 'Revisada' },
  { id: 'riesgo', texto: 'Riesgo calculado' },
  { id: 'decidida', texto: 'Decidida' },
  { id: 'postulada', texto: 'Postulada' },
]

export const DECISIONES: { id: DecisionSeguimiento; texto: string }[] = [
  // los mismos nombres que la etapa en Seguimiento y en el expediente
  { id: 'en_estudio', texto: 'En estudio' },
  { id: 'postular', texto: 'Preparando oferta' },
  { id: 'no_postular', texto: 'Descartada' },
  { id: 'postulada', texto: 'Oferta presentada' },
]

export function PanelControl() {
  const [panel, setPanel] = useState<Panel | null>(null)
  const [error, setError] = useState<string | null>(null)
  const cargar = useCallback(() => {
    api.panel().then((p) => { setPanel(p); setError(null) }).catch((e: Error) => setError(e.message))
  }, [])
  useEffect(() => { cargar() }, [cargar])

  if (error && !panel) {
    return <section className="tarjeta vidrio"><p className="tenue">No pude armar el panel: {error}</p></section>
  }
  if (!panel) {
    return (
      <section className="encabezado">
        <h1>Panel de control</h1>
        <p>Juntando tu cartera, los hallazgos y lo que trabajó el agente…</p>
      </section>
    )
  }

  const r = panel.resumen
  return (
    <>
      <section className="encabezado">
        <h1>Panel de control</h1>
        <p>
          {r.abiertas
            ? <>Tienes <b>{r.abiertas} {r.abiertas === 1 ? 'licitación abierta' : 'licitaciones abiertas'}</b> en tu cartera{r.cierran_7_dias ? <>, <b>{r.cierran_7_dias}</b> {r.cierran_7_dias === 1 ? 'cierra' : 'cierran'} esta semana</> : ''}.</>
            : 'No tienes licitaciones abiertas en tu cartera.'}
          {r.hallazgos_sin_decidir > 0 && <> {r.hallazgos_sin_decidir} {r.hallazgos_sin_decidir === 1 ? 'hallazgo espera' : 'hallazgos esperan'} tu decisión.</>}
        </p>
      </section>

      <section className="panel-cifras vidrio" aria-label="Resumen de la cartera">
        <Cifra valor={r.en_cartera} texto="En tu cartera" />
        <Cifra valor={r.cierran_7_dias} texto="Cierran en 7 días" alerta={r.cierran_7_dias > 0} />
        <Cifra valor={r.hallazgos_sin_decidir} texto="Hallazgos sin decidir" alerta={r.hallazgos_sin_decidir > 0} />
        <Cifra valor={r.por_postular} texto="Decididas a postular" />
      </section>

      <section className="panel-doble">
        <PorHacer panel={panel} />
        <div className="panel-lado">
          <Actividad panel={panel} />
          <Sistema panel={panel} />
        </div>
      </section>

      <Cartera filas={panel.cartera} onCambio={cargar} />
    </>
  )
}

function Cifra({ valor, texto, alerta }: { valor: number; texto: string; alerta?: boolean }) {
  return (
    <div className="panel-cifra">
      <span className={`panel-cifra__n mono${alerta ? ' urgente' : ''}`}>{valor}</span>
      <span className="panel-cifra__t">{texto}</span>
    </div>
  )
}

/** Lleva a la pantalla de la tarea; si trae una pregunta, abre el copiloto en una charla nueva con ella. */
function useIrA() {
  const ir = useNavigate()
  return (a: AccionPanel) => (a.prompt ? ir(a.ruta, { state: { promptInicial: a.prompt } }) : ir(a.ruta))
}

function PorHacer({ panel }: { panel: Panel }) {
  const irA = useIrA()
  return (
    <section className="tarjeta vidrio panel-tareas">
      <h2 className="tarjeta__t">Por hacer <span className="tenue">{panel.por_hacer.length || 'nada pendiente'}</span></h2>
      {panel.por_hacer.length === 0 ? (
        <p className="tenue">Todo al día. Cuando una licitación de tu cartera necesite algo, aparecerá aquí.</p>
      ) : (
        <ul className="panel-tareas__lista">
          {panel.por_hacer.map((t, i) => (
            <li key={`${t.tipo}-${t.codigo ?? i}`} className={`panel-tarea panel-tarea--p${t.prioridad}`}>
              <span className="panel-tarea__punto" aria-hidden />
              <span className="panel-tarea__texto">{t.texto}</span>
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => irA(t.accion)}>{t.accion.etiqueta}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Actividad({ panel }: { panel: Panel }) {
  const ir = useNavigate()
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Actividad reciente</h2>
      {panel.actividad.length === 0 ? <p className="tenue">Todavía no hay revisiones ni charlas guardadas.</p> : (
        <ul className="panel-actividad">
          {panel.actividad.map((e, i) => (
            <li key={`${e.tipo}-${e.fecha}-${i}`}>
              <button type="button" className="panel-actividad__item" onClick={() => {
                if (e.tipo === 'charla' && e.sesion_id) { abrirChat(e.sesion_id); ir('/consulta') }
                else if (e.codigo) ir(`/caso/${e.codigo}`)
              }}>
                <span>{e.texto}</span>
                <span className="nota">{fechaCorta(e.fecha, true)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Sistema({ panel }: { panel: Panel }) {
  const { datos: ias } = usePeticion(api.clisIA, EVENTO_IA)
  const ia = (ias ?? []).find((c) => c.sesion && c.conectada)
  const { carpeta, mop } = panel.sistema
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Estado del sistema</h2>
      <dl className="panel-sistema">
        <div>
          <dt><span className={ia ? 'punto' : 'punto punto--apagado'} />IA de la empresa</dt>
          <dd>{ias == null ? 'Revisando…' : ia ? `${ia.nombre} conectada` : <Link to="/conectar">Desconectada: conéctala</Link>}</dd>
        </div>
        <div>
          <dt><span className={carpeta.elegida ? 'punto' : 'punto punto--apagado'} />Carpeta de licitaciones</dt>
          <dd className="mono" title={carpeta.ruta}>{carpeta.elegida ? carpeta.ruta : 'Sin elegir (se usa la del proyecto)'}</dd>
        </div>
        <div>
          <dt><span className={mop ? 'punto' : 'punto punto--apagado'} />Registro de Contratistas MOP</dt>
          <dd>{mop ? `Consultado el ${fechaCorta(mop.consultada)}${mop.estado ? ` · ${mop.estado}` : ''}` : <Link to="/postulacion">Sin consultar</Link>}</dd>
        </div>
      </dl>
    </section>
  )
}

/**
 * ¿Postula la empresa? Es la etapa del proyecto en Seguimiento, con las mismas opciones que el expediente
 * y leída del mismo seguimiento en vivo: así el Panel nunca muestra otra etapa que Seguimiento.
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

function Cartera({ filas, onCambio }: { filas: FilaCartera[]; onCambio: () => void }) {
  const ir = useNavigate()
  const [error, setError] = useState<string | null>(null)

  return (
    <section className="tabla-caja vidrio">
      <h2 className="tarjeta__t panel-cartera__t">Tu cartera <span className="tenue">licitaciones que el agente o tu equipo ya trabajaron</span></h2>
      {error && <p className="nota urgente panel-cartera__error">No se guardó la decisión: {error}</p>}
      {filas.length === 0 ? (
        <p className="vacio">
          Aún no hay licitaciones en tu cartera. Pídele al copiloto que descargue una, por ejemplo «descarga la licitación 1048-93-LR26», o
          elígela en <Link to="/explorar">Explorar obras</Link>.
        </p>
      ) : (
        <table className="tabla">
          <thead>
            <tr><th>Obra</th><th>Cierre</th><th>Etapa</th><th>Hallazgos</th><th>Riesgo</th><th>Tu decisión</th></tr>
          </thead>
          <tbody>
            {filas.map((f) => {
              const cierre = cierreRelativo(f.cierre)
              const ruta = `/caso/${f.codigo}`
              return (
                <tr key={f.codigo} className="fila" onClick={() => f.descargada && ir(ruta)}>
                  <td>
                    {f.descargada
                      ? <Link to={ruta} className="obra" onClick={(e) => e.stopPropagation()}>{capitalizar(f.nombre ?? f.codigo)}</Link>
                      : <span className="obra">{f.codigo}</span>}
                    <span className="obra__sub"><span className="mono">{f.codigo}</span>{f.mandante && ` · ${nombrePropio(f.mandante)}`}{f.monto_clp ? ` · ${montoCorto(f.monto_clp)}` : ''}</span>
                  </td>
                  <td title={fechaCorta(f.cierre, true)} className={cierre.urgente ? 'urgente' : 'tenue'}>{cierre.texto}</td>
                  <td><Etapa etapa={f.etapa} /></td>
                  <td>
                    {f.hallazgos.total ? (
                      <span>{f.hallazgos.total}{f.hallazgos.alta ? <span className="tenue"> · {f.hallazgos.alta} alta{f.hallazgos.alta === 1 ? '' : 's'}</span> : null}
                        {f.hallazgos.sin_decidir ? <span className="urgente"> · {f.hallazgos.sin_decidir} sin decidir</span> : null}</span>
                    ) : <span className="tenue">{f.documentos ? 'Sin revisar' : 'Sin bases'}</span>}
                  </td>
                  <td>
                    {f.riesgo ? (
                      <span title={`Calculado el ${fechaCorta(f.riesgo.fecha)}`}>
                        {(f.riesgo.semaforo ?? '—').replaceAll('_', ' ')}
                        {f.riesgo.precio_recomendado_clp ? <span className="tenue mono"> · {montoCorto(f.riesgo.precio_recomendado_clp)}</span> : null}
                      </span>
                    ) : <span className="tenue">—</span>}
                  </td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <SelectorDecision codigo={f.codigo} valor={f.seguimiento?.decision} onError={setError}
                      onCambio={() => { setError(null); onCambio() }} />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </section>
  )
}

function Etapa({ etapa }: { etapa: EtapaCartera }) {
  const i = ETAPAS.findIndex((e) => e.id === etapa)
  return (
    <span className="etapa" title={ETAPAS.map((e, j) => `${j <= i ? '●' : '○'} ${e.texto}`).join('\n')}>
      <span className="etapa__pasos" aria-hidden>
        {ETAPAS.map((e, j) => <span key={e.id} className={j <= i ? 'etapa__paso etapa__paso--hecho' : 'etapa__paso'} />)}
      </span>
      <span className="etapa__texto">{ETAPAS[i]?.texto}</span>
    </span>
  )
}
