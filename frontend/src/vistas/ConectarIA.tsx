import { useEffect, useState } from 'react'
import { api, type ClienteIA } from '../api.ts'

/** Pedidos de ejemplo: lo que la persona escribe en el chat de su IA una vez conectada. */
const PEDIDOS = [
  'Busca obras abiertas de pavimentación en la Región de Los Lagos',
  'Revisa la licitación 3768-26-LP26 como ofertante',
  '¿Mi empresa cumple los requisitos de admisibilidad?',
  'Muéstrame los hallazgos pendientes de revisar',
]

const GARANTIAS = [
  ['Tus documentos no salen de tu equipo', 'Se leen aquí. La IA de tu empresa solo ve el texto que pide, dentro de su contrato de confidencialidad.'],
  ['Cada cita se comprueba', 'Si la cita no está en esa página, o cambia una cifra, el hallazgo se rechaza. Pasa con cualquier IA.'],
  ['Tú apruebas', 'Lo que registre tu IA queda pendiente en el expediente de cada licitación hasta que lo revises.'],
] as const

/** Conectar la app de IA que la persona ya usa (servidor MCP local, sin clave de API). */
export function ConectarIA() {
  const [clientes, setClientes] = useState<ClienteIA[] | null>(null)
  const [ocupado, setOcupado] = useState<string | null>(null)
  const [aviso, setAviso] = useState<{ tipo: 'ok' | 'error'; texto: string } | null>(null)
  const [copiado, setCopiado] = useState<string | null>(null)

  useEffect(() => {
    api.clientesIA().then(setClientes).catch(() => setClientes([]))
  }, [])

  const accionar = async (id: string, conectar: boolean) => {
    setOcupado(id)
    setAviso(null)
    try {
      const r = conectar ? await api.conectarIA(id) : await api.desconectarIA(id)
      setClientes(r.clientes)
      if (r.resultados.length === 0) return
      const reinicios = r.resultados.filter((x) => x.requiere_reinicio).map((x) => x.nombre)
      setAviso({
        tipo: 'ok',
        texto: !conectar
          ? 'Desconectado. El resto de tu configuración quedó igual y hay un respaldo .bak.'
          : reinicios.length
            ? `Conectado. Cierra y vuelve a abrir ${reinicios.join(' y ')} para que aparezcan las herramientas.`
            : 'Conectado. Ya puedes pedirle revisiones desde su chat.',
      })
    } catch (e) {
      setAviso({ tipo: 'error', texto: String((e as Error).message ?? e) })
    } finally {
      setOcupado(null)
    }
  }

  const copiar = async (texto: string) => {
    await navigator.clipboard?.writeText(texto)
    setCopiado(texto)
    setTimeout(() => setCopiado((c) => (c === texto ? null : c)), 1600)
  }

  const lista = clientes ?? []
  const conectados = lista.filter((c) => c.conectado)
  const pendientes = lista.filter((c) => c.detectado && !c.conectado)
  // primero las que ya están en el equipo
  const orden = [...lista].sort((a, b) => Number(b.conectado) - Number(a.conectado) || Number(b.detectado) - Number(a.detectado))

  return (
    <>
      <section className="encabezado">
        <h1>Conecta la IA de tu empresa</h1>
        <p>Funciona sobre la IA que tu empresa ya usa, como ChatGPT o Claude de empresa. Tus datos quedan bajo el contrato de confidencialidad que ya tienen, y no necesitas una clave de API.</p>
      </section>

      <ol className="ia-pasos">
        <li><span className="ia-pasos__n">1</span><b>Elige tu app</b><span>Claude, ChatGPT, Copilot, Cursor o Gemini, si está instalada en este equipo.</span></li>
        <li><span className="ia-pasos__n">2</span><b>Conéctala en un clic</b><span>Agregamos ccpgpt a su configuración y guardamos un respaldo. Nada más cambia.</span></li>
        <li><span className="ia-pasos__n">3</span><b>Pídele en su chat</b><span>Busca licitaciones y revísalas con tus palabras. Los hallazgos llegan aquí.</span></li>
      </ol>

      <section className="tarjeta vidrio ia-apps" data-tour="clientes-ia">
        <div className="ia-apps__cab">
          <div>
            <h2 className="tarjeta__t">Apps de IA en este equipo</h2>
            <p className="tenue">
              {clientes === null ? 'Buscando…'
                : conectados.length ? `${conectados.length === 1 ? 'Conectada' : 'Conectadas'}: ${conectados.map((c) => c.nombre).join(', ')}.`
                  : pendientes.length ? `Encontramos ${pendientes.length === 1 ? '1 app' : `${pendientes.length} apps`} lista${pendientes.length === 1 ? '' : 's'} para conectar.`
                    : 'No encontramos apps de IA compatibles en este equipo.'}
            </p>
          </div>
          {pendientes.length >= 2 && (
            <button className="btn btn--primary btn--sm" disabled={ocupado !== null} onClick={() => accionar('todos', true)}>
              {ocupado === 'todos' ? 'Conectando…' : `Conectar todas (${pendientes.length})`}
            </button>
          )}
        </div>

        {aviso && <p key={aviso.texto} className={`ia-aviso ia-aviso--${aviso.tipo}`} role="status">{aviso.texto}</p>}

        {clientes === null ? (
          <div className="ia-grilla">{Array.from({ length: 6 }, (_, i) => <div key={i} className="ia-app ia-app--cargando" />)}</div>
        ) : (
          <div className="ia-grilla">
            {orden.map((c) => {
              const estado = c.conectado ? 'conectada' : c.detectado ? 'detectada' : 'ausente'
              return (
                <div key={c.id} className={`ia-app ia-app--${estado}`}>
                  <span className="ia-app__sigla" aria-hidden>{c.nombre.charAt(0)}</span>
                  <div className="ia-app__texto">
                    <b>{c.nombre}</b>
                    <span>{c.cuenta}</span>
                  </div>
                  <span className={`ia-app__estado ia-app__estado--${estado}`}>
                    {c.conectado ? 'Conectada' : c.detectado ? 'En este equipo' : 'No instalada'}
                  </span>
                  {c.detectado && (
                    <button
                      className={c.conectado ? 'btn btn--secondary btn--sm' : 'btn btn--primary btn--sm'}
                      disabled={ocupado !== null}
                      onClick={() => accionar(c.id, !c.conectado)}
                    >
                      {ocupado === c.id ? 'Aplicando…' : c.conectado ? 'Desconectar' : 'Conectar'}
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        )}
        <p className="nota">También por terminal: <code>.venv/bin/python -m conector instalar todos</code></p>
      </section>

      <div className="ficha-grid">
        <section className="tarjeta vidrio" data-tour="pedidos-ia">
          <h2 className="tarjeta__t">Qué pedirle</h2>
          <p className="tenue">Escríbelo en el chat de tu IA, con tus palabras. Estos son ejemplos.</p>
          <ul className="ia-pedidos">
            {PEDIDOS.map((p) => (
              <li key={p}>
                <span>«{p}»</span>
                <button className="enlace" onClick={() => copiar(p)} aria-label={`Copiar: ${p}`}>
                  {copiado === p ? 'Copiado' : 'Copiar'}
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Lo que se queda contigo</h2>
          <ul className="ia-garantias">
            {GARANTIAS.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
          </ul>
        </section>
      </div>
    </>
  )
}
