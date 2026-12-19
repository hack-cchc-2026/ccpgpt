import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, type ConversacionGuardada } from '../api.ts'
import { fechaCorta } from '../formato.ts'
import { abrirChat, avisarChats } from '../ui/chats.ts'

/**
 * Todas las charlas con el copiloto: buscador (título, lo conversado o el código de una licitación),
 * agrupadas por fecha, con renombrar y archivar. Archivar solo las saca de la lista: el agente las recuerda.
 */
const GRUPOS = ['Hoy', 'Ayer', 'Últimos 7 días', 'Este mes', 'Antes'] as const

function grupoDe(iso: string, hoy: Date): (typeof GRUPOS)[number] {
  const d = new Date(iso)
  const inicio = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate()).getTime()
  const dias = Math.floor((inicio - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86_400_000)
  if (dias <= 0) return 'Hoy'
  if (dias === 1) return 'Ayer'
  if (dias < 7) return 'Últimos 7 días'
  if (d.getFullYear() === hoy.getFullYear() && d.getMonth() === hoy.getMonth()) return 'Este mes'
  return 'Antes'
}

export function Charlas() {
  const [params, setParams] = useSearchParams()
  const codigo = params.get('codigo') ?? ''
  const archivadas = params.get('ver') === 'archivadas'
  const [buscar, setBuscar] = useState('')
  const [lista, setLista] = useState<ConversacionGuardada[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)
  const [hoy] = useState(() => new Date())
  const ir = useNavigate()

  // espera a que termines de escribir antes de buscar
  useEffect(() => {
    let vivo = true
    const t = setTimeout(() => {
      api.conversaciones(200, { buscar, codigo: codigo || undefined, archivadas })
        .then((l) => { if (vivo) { setLista(l); setError(null) } })
        .catch((e: Error) => { if (vivo) setError(e.message) })
    }, buscar ? 250 : 0)
    return () => { vivo = false; clearTimeout(t) }
  }, [buscar, codigo, archivadas, version])

  const grupos = useMemo(() => {
    const g = new Map<string, ConversacionGuardada[]>()
    for (const c of lista ?? []) {
      const k = grupoDe(c.actualizada_en, hoy)
      g.set(k, [...(g.get(k) ?? []), c])
    }
    return GRUPOS.filter((k) => g.has(k)).map((k) => ({ titulo: k, charlas: g.get(k)! }))
  }, [lista, hoy])

  const cambiar = (id: string, cambio: { titulo?: string; archivada?: boolean }) =>
    api.cambiarConversacion(id, cambio)
      .then(() => { setVersion((v) => v + 1); avisarChats() })
      .catch((e: Error) => setError(e.message))

  const fijar = (clave: string, valor: string | null) => {
    const p = new URLSearchParams(params)
    if (valor) p.set(clave, valor)
    else p.delete(clave)
    setParams(p, { replace: true })
  }

  return (
    <>
      <section className="encabezado">
        <h1>Charlas con el copiloto</h1>
        <p>Busca por tema, por lo que se conversó o por el código de una licitación. Archivar solo saca la charla de la lista: el agente la sigue recordando.</p>
      </section>

      <section className="tabla-caja vidrio charlas">
        <div className="charlas__barra">
          <input type="search" className="charlas__buscar" placeholder="Buscar, por ejemplo «comisaría» o 1048-93" value={buscar}
            onChange={(e) => setBuscar(e.target.value)} aria-label="Buscar charlas" autoFocus />
          <div className="pestanas charlas__pestanas" role="tablist" aria-label="Charlas activas o archivadas">
            <button role="tab" aria-selected={!archivadas} className="pestana" onClick={() => fijar('ver', null)}>Activas</button>
            <button role="tab" aria-selected={archivadas} className="pestana" onClick={() => fijar('ver', 'archivadas')}>Archivadas</button>
          </div>
          <button type="button" className="btn btn--primary btn--sm" onClick={() => { abrirChat(null); ir('/consulta') }}>Nueva charla</button>
        </div>
        {codigo && (
          <p className="charlas__filtro">
            Solo las charlas sobre <span className="mono">{codigo}</span>
            <button type="button" className="charlas__quitar" onClick={() => fijar('codigo', null)}>Ver todas</button>
          </p>
        )}
        {error && <p className="nota urgente charlas__filtro">{error}</p>}

        {lista == null ? <p className="vacio">Buscando en la memoria del agente…</p>
          : lista.length === 0 ? (
            <p className="vacio">
              {buscar ? `Ninguna charla menciona «${buscar}».`
                : archivadas ? 'No tienes charlas archivadas.'
                : codigo ? 'Todavía no conversas con el copiloto sobre esta licitación.'
                : 'Todavía no hay charlas guardadas. Empieza una con el copiloto.'}
            </p>
          ) : grupos.map((g) => (
            <div key={g.titulo} className="charlas__grupo">
              <h2 className="charlas__fecha">{g.titulo}</h2>
              <ul className="charlas__lista">
                {g.charlas.map((c) => <FilaCharla key={c.sesion_id} c={c} archivada={archivadas} onCambio={cambiar} />)}
              </ul>
            </div>
          ))}
      </section>
    </>
  )
}

function FilaCharla({ c, archivada, onCambio }: {
  c: ConversacionGuardada; archivada: boolean; onCambio: (id: string, cambio: { titulo?: string; archivada?: boolean }) => void
}) {
  const ir = useNavigate()
  const [editando, setEditando] = useState(false)
  const [titulo, setTitulo] = useState(c.titulo ?? '')
  const abrir = () => { abrirChat(c.sesion_id); ir('/consulta') }
  const guardar = () => {
    setEditando(false)
    if (titulo.trim() && titulo.trim() !== c.titulo) onCambio(c.sesion_id, { titulo })
    else setTitulo(c.titulo ?? '')
  }

  return (
    <li className="charla">
      <div className="charla__cuerpo">
        {editando ? (
          <input className="charla__titulo-campo" value={titulo} autoFocus maxLength={120} aria-label="Nombre de la charla"
            onChange={(e) => setTitulo(e.target.value)} onBlur={guardar}
            onKeyDown={(e) => {
              if (e.key === 'Enter') guardar()
              if (e.key === 'Escape') { setTitulo(c.titulo ?? ''); setEditando(false) }
            }} />
        ) : (
          <button type="button" className="charla__titulo" onClick={abrir}>{c.titulo ?? 'Conversación'}</button>
        )}
        {c.fragmento && <p className="charla__fragmento">{sinMarkdown(c.fragmento)}</p>}
        <p className="charla__meta">
          {fechaCorta(c.actualizada_en, true)}
          {c.n_mensajes ? ` · ${c.n_mensajes} mensajes` : ''}
          {(c.codigos ?? []).map((k) => <Link key={k} to={`/caso/${k}`} className="charla__codigo mono">{k}</Link>)}
        </p>
      </div>
      <div className="charla__acciones">
        <button type="button" className="btn btn--secondary btn--sm" onClick={() => setEditando(true)}>Renombrar</button>
        <button type="button" className="btn btn--secondary btn--sm" onClick={() => onCambio(c.sesion_id, { archivada: !archivada })}>
          {archivada ? 'Restaurar' : 'Archivar'}
        </button>
      </div>
    </li>
  )
}

/** El extracto de la búsqueda viene del texto de la charla en markdown: se muestra sin asteriscos ni almohadillas. */
function sinMarkdown(texto: string): string {
  return texto
    .replace(/\*\*|__|`/g, '')
    .replace(/(^|\s)[*_](\S)/g, '$1$2')
    .replace(/(^|\n)\s*#{1,6}\s+/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
}
