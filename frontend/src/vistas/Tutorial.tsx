/**
 * Tutorial animado al iniciar la plataforma, al estilo de los videos de producto:
 * cinco escenas que se reproducen solas, con un cursor que se mueve y hace clic.
 *
 * Todo el tiempo vive en CSS (retrasos y duraciones de animación): la barra de cada capítulo
 * dura lo mismo que su escena y, al terminar (animationend), pasa a la siguiente. Pausar es
 * solo `animation-play-state: paused` sobre el escenario, así escena y barra se detienen juntas.
 * Las escenas son ilustrativas: no hay datos reales ni claves en ellas.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'

export const CLAVE_TUTORIAL = 'tutorial-visto-v1'

interface Capitulo { id: string; corto: string; titulo: string; texto: string; escena: () => ReactNode }

const CAPITULOS: Capitulo[] = [
  {
    id: 'conectar', corto: 'Conecta tu IA', titulo: 'Conecta tu proveedor de IA',
    texto: 'Elige el modelo que prefieras y pega tu clave. Se guarda solo en tu equipo.',
    escena: EscenaConectar,
  },
  {
    id: 'subir', corto: 'Sube las bases', titulo: 'Sube los documentos de la licitación',
    texto: 'Arrastra bases, especificaciones, itemizado y láminas. El agente los lee completos, página por página.',
    escena: EscenaSubir,
  },
  {
    id: 'revisar', corto: 'El agente revisa', titulo: 'El agente cruza todo por ti',
    texto: 'Compara los documentos entre sí y comprueba cada cita en su página antes de mostrártela.',
    escena: EscenaRevisar,
  },
  {
    id: 'entrega', corto: 'Qué te entrega', titulo: 'Hallazgos con su cita exacta',
    texto: 'Cada hallazgo trae severidad, explicación y la cita con documento y página. Tú apruebas o descartas.',
    escena: EscenaEntrega,
  },
  {
    id: 'informe', corto: 'Tu informe', titulo: 'Un informe listo para compartir',
    texto: 'Lo que apruebas arma el informe, ordenado por severidad y listo para descargar en PDF.',
    escena: EscenaInforme,
  },
]

export function Tutorial({ onCerrar, onEmpezar }: { onCerrar: () => void; onEmpezar: () => void }) {
  const [actual, setActual] = useState(0)
  const [pausa, setPausa] = useState(false)
  const [fin, setFin] = useState(false)
  const [vuelta, setVuelta] = useState(0) // fuerza a reiniciar la escena al volver a verla
  const caja = useRef<HTMLDivElement>(null)
  const cap = CAPITULOS[actual]

  const ir = (i: number) => {
    setFin(false)
    setPausa(false)
    setActual(Math.max(0, Math.min(CAPITULOS.length - 1, i)))
    setVuelta((v) => v + 1)
  }
  const siguiente = () => (actual === CAPITULOS.length - 1 ? setFin(true) : ir(actual + 1))

  useEffect(() => { caja.current?.focus() }, [])
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCerrar()
      else if (e.key === 'ArrowRight') siguiente()
      else if (e.key === 'ArrowLeft') ir(actual - 1)
      else if (e.key === ' ' && !(e.target instanceof HTMLButtonElement)) { e.preventDefault(); setPausa((p) => !p) }
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  })

  return (
    <div className="tut-velo" onClick={(e) => e.target === e.currentTarget && onCerrar()}>
      <div ref={caja} className={`tut${pausa ? ' tut--pausa' : ''}`} role="dialog" aria-modal="true" aria-labelledby="tut-titulo" tabIndex={-1}>
        <header className="tut__cab">
          <span className="tut__luces" aria-hidden><i /><i /><i /></span>
          <span className="tut__nombre">Cómo funciona</span>
          <span className="tut__cuenta mono">{fin ? 'Listo' : `${actual + 1} de ${CAPITULOS.length}`}</span>
          <button className="tut__cerrar" onClick={onCerrar} aria-label="Cerrar tutorial">×</button>
        </header>

        <div className="tut__escenario">
          {fin ? (
            <div className="tut-fin">
              <svg viewBox="0 0 52 52" className="tut-fin__check" aria-hidden>
                <circle cx="26" cy="26" r="24" /><path d="M15 27l7 7 15-16" />
              </svg>
              <h2>Ya sabes lo esencial</h2>
              <p>Conecta tu IA, sube una licitación y revisa lo que encuentre el agente.</p>
              <div className="tut-fin__botones">
                <button className="btn btn--primary" onClick={onEmpezar}>Empezar</button>
                <button className="btn btn--secondary" onClick={() => ir(0)}>Ver de nuevo</button>
              </div>
            </div>
          ) : (
            <div key={`${cap.id}-${vuelta}`} className={`tut-escena tut-escena--${cap.id}`}>
              <cap.escena />
            </div>
          )}
        </div>

        {!fin && (
          <div key={`t-${cap.id}-${vuelta}`} className="tut__texto" aria-live="polite">
            <h2 id="tut-titulo">{cap.titulo}</h2>
            <p>{cap.texto}</p>
          </div>
        )}

        <footer className="tut__pie">
          <button className="tut__boton" onClick={() => setPausa((p) => !p)} disabled={fin} aria-label={pausa ? 'Reproducir' : 'Pausar'}>
            {pausa ? <svg viewBox="0 0 16 16" aria-hidden><path d="M4 2.5v11l9-5.5z" /></svg>
              : <svg viewBox="0 0 16 16" aria-hidden><path d="M4 2.5h3v11H4zM9 2.5h3v11H9z" /></svg>}
          </button>
          <ol className="tut__linea">
            {CAPITULOS.map((c, i) => (
              <li key={c.id}>
                <button onClick={() => ir(i)} aria-current={i === actual && !fin ? 'step' : undefined}>
                  <span className="tut__barra">
                    <span
                      key={i === actual ? `b-${vuelta}` : 'b'}
                      className={fin || i < actual ? 'lleno' : i === actual ? 'corre' : ''}
                      onAnimationEnd={i === actual ? siguiente : undefined}
                    />
                  </span>
                  <span className="tut__corto">{c.corto}</span>
                </button>
              </li>
            ))}
          </ol>
          <button className="tut__saltar" onClick={fin ? onEmpezar : onCerrar}>{fin ? 'Empezar' : 'Saltar'}</button>
        </footer>
      </div>
    </div>
  )
}

/* ── Piezas comunes de las escenas ── */

function Cursor() {
  return (
    <span className="tut-cursor" aria-hidden>
      <svg viewBox="0 0 20 24"><path d="M2 2l15 9.5-6.6 1.3L7 20z" /></svg>
    </span>
  )
}
const Clic = ({ x, y, t }: { x: number; y: number; t: number }) => (
  <span className="tut-clic" style={{ left: `${x}%`, top: `${y}%`, animationDelay: `${t}s` }} aria-hidden />
)
const t = (s: number) => ({ animationDelay: `${s}s` })

/* ── 1 · Conectar el proveedor ── */
function EscenaConectar() {
  const proveedores = [['C', 'Claude', 'Anthropic'], ['G', 'GPT', 'OpenAI'], ['G', 'Gemini', 'Google'], ['L', 'Local', 'Ollama']]
  return (
    <>
      <p className="tut-rotulo">Ajustes · Proveedor de IA</p>
      <div className="tut-proveedores">
        {proveedores.map(([letra, nombre, casa], i) => (
          <div key={nombre} className={`tut-prov${i === 0 ? ' tut-prov--elegido' : ''}`}>
            <span className="tut-prov__letra">{letra}</span>
            <b>{nombre}</b>
            <span>{casa}</span>
            {i === 0 && <span className="tut-prov__marca" style={t(1.35)}>✓</span>}
          </div>
        ))}
      </div>
      <label className="tut-campo__rotulo">Clave de API</label>
      <div className="tut-campo" style={t(2)}>
        <span className="tut-tipeo" style={t(2.2)}>sk-ant-api03-••••••••••••••••••</span>
        <span className="tut-caret" style={t(2.1)} />
      </div>
      <span className="tut-btn tut-btn--conectar">Probar conexión</span>
      <p className="tut-estado" style={t(4.7)}><span className="punto" /> Conectado. El agente usará Claude.</p>
      <Clic x={16} y={34} t={1.25} /><Clic x={30} y={60} t={1.95} /><Clic x={82} y={60} t={4.3} />
      <Cursor />
    </>
  )
}

/* ── 2 · Subir los documentos ── */
function EscenaSubir() {
  const docs = [['BA', 'Bases administrativas', '42 págs.'], ['ET', 'Especificaciones técnicas', '96 págs.'], ['IT', 'Itemizado', '8 págs.'], ['LA', 'Láminas', '40 págs.']]
  return (
    <>
      <p className="tut-rotulo">Nueva revisión · Edificio de oficinas, etapa 2</p>
      <div className="tut-zona">
        <span className="tut-zona__vacio">Suelta aquí los documentos</span>
        <ul className="tut-docs">
          {docs.map(([sigla, nombre, pags], i) => (
            <li key={sigla} style={t(2.3 + i * 0.35)}>
              <span className="tut-doc__sigla mono">{sigla}</span>
              <span className="tut-doc__nombre">{nombre}<small>{pags}</small></span>
              <span className="tut-doc__barra"><span style={t(2.5 + i * 0.35)} /></span>
            </li>
          ))}
        </ul>
      </div>
      <div className="tut-archivo">
        <span className="tut-archivo__icono">PDF</span>
        <span>licitacion_completa.zip<small>4 archivos</small></span>
      </div>
      <p className="tut-pastilla" style={t(4.6)}>4 documentos · 186 páginas listas</p>
      <Cursor />
    </>
  )
}

/* ── 3 · El agente revisa ── */
function EscenaRevisar() {
  const pasos = ['Lee las bases administrativas', 'Cruza especificaciones con el itemizado', 'Compara las láminas', 'Busca requisitos excesivos o ambiguos', 'Verifica cada cita en su página']
  const sev = [['alta', '▲', 2, 'alta'], ['media', '■', 3, 'media'], ['baja', '●', 1, 'baja']] as const
  return (
    <>
      <p className="tut-rotulo"><span className="punto punto--trabajando" /> Agente revisando…</p>
      <ol className="tut-pasos">
        {pasos.map((p, i) => (
          <li key={p} style={t(0.3 + i * 0.85)}>
            <span className="tut-paso__icono" style={t(0.75 + i * 0.85)} />
            {p}
          </li>
        ))}
      </ol>
      <div className="tut-cuentas">
        <p className="tut-cuentas__rotulo">Hallazgos</p>
        {sev.map(([clase, icono, n, nombre], i) => (
          <div key={clase} className={`tut-cuenta tut-cuenta--${clase}`} style={t(1.6 + i * 1.1)}>
            <b>{n}</b><span>{icono} {nombre}</span>
          </div>
        ))}
      </div>
    </>
  )
}

/* ── 4 · Qué entrega ── */
function EscenaEntrega() {
  return (
    <>
      <div className="tut-pagina" aria-hidden>
        <span className="tut-pagina__cab mono">BA-01 · pág. 9</span>
        {Array.from({ length: 11 }, (_, i) => <span key={i} className="tut-linea" style={{ width: `${62 + ((i * 37) % 34)}%` }} />)}
        <span className="tut-marcador" style={t(0.9)} />
      </div>
      <div className="tut-hallazgo" style={t(0.4)}>
        <p className="tut-hallazgo__sev">▲ Alta · Requisito excesivo</p>
        <p className="tut-hallazgo__texto">La experiencia exigida deja fuera a la mayoría de las constructoras medianas.</p>
        <blockquote style={t(1.5)}>
          «experiencia mínima de 5 obras similares en los últimos 3 años»
          <small>Bases administrativas · pág. 9 · <span className="tut-ok">✓ cita verificada</span></small>
        </blockquote>
        <div className="tut-hallazgo__acciones">
          <span className="tut-btn tut-btn--aprobar">Aprobar</span>
          <span className="tut-btn tut-btn--quieto">Descartar</span>
        </div>
        <span className="tut-sello" style={t(4.5)}>✓ Aprobado</span>
      </div>
      <Clic x={68} y={78} t={4.3} />
      <Cursor />
    </>
  )
}

/* ── 5 · El informe ── */
function EscenaInforme() {
  const filas = [['alta', '▲', 'Requisito excesivo'], ['alta', '▲', 'Riesgo de presupuesto'], ['media', '■', 'Láminas vs. especificaciones']] as const
  return (
    <>
      <p className="tut-rotulo">Informe · 3 hallazgos aprobados</p>
      <ul className="tut-filas">
        {filas.map(([clase, icono, nombre], i) => (
          <li key={nombre} className={`tut-fila tut-fila--${clase}`} style={t(0.3 + i * 0.25)}>
            <span>{icono}</span>{nombre}
          </li>
        ))}
      </ul>
      <div className="tut-hoja" style={t(1.4)} aria-hidden>
        <span className="tut-hoja__etq mono">INFORME DE REVISIÓN</span>
        <span className="tut-hoja__titulo" />
        <span className="tut-hoja__barra"><i /><i /></span>
        {Array.from({ length: 7 }, (_, i) => <span key={i} className="tut-linea" style={{ width: `${55 + ((i * 29) % 40)}%` }} />)}
      </div>
      <span className="tut-btn tut-btn--descargar">Descargar PDF</span>
      <p className="tut-aviso" style={t(4.7)}><span className="tut-aviso__icono">PDF</span> Informe de revisión.pdf · 2 páginas</p>
      <Clic x={78} y={84} t={4.2} />
      <Cursor />
    </>
  )
}
