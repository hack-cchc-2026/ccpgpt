import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import { api, usePeticion, type Documento, type Hallazgo, type ModoCliente, type Perfil, type useCorrida } from '../api.ts'
import type { Decision } from '../decisiones.ts'
import { ACCIONES } from '../ui/acciones.ts'
import { EtiquetaDecision } from '../ui/comunes.tsx'
import { useCaso } from '../ui/contexto.ts'
import { MapaRevision } from '../ui/graficos.tsx'
import { ICONO_SEV, ETIQUETA_DOC, ETIQUETA_HERRAMIENTA, ETIQUETA_TIPO, esRechazoF4, formatoUSD, textoErrorPaso } from '../formato.ts'

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

const MODOS: Record<ModoCliente, string> = { vivo: 'En vivo', repetir: 'Grabado', simulado: 'Simulado' }
const ROL = 'Revisor técnico'

export function HallazgosGlass() {
  const { perfil, caso, licitacion, esReal, origen, hallazgos, corrida, decisiones: { de, decidir, error: errorDecisiones } } = useCaso()

  // la selección por defecto es el primer hallazgo; el visor sigue a la selección salvo que el usuario navegue
  const [sel, setSel] = useState<string | null>(null)
  const actual = hallazgos.find((h) => h.hallazgo_id === sel) ?? hallazgos[0] ?? null
  const [visorManual, setVisorManual] = useState<{ doc: string; pagina: number } | null>(null)
  const visor = visorManual ?? (actual ? { doc: actual.doc_id, pagina: actual.pagina } : null)
  const seleccionar = (h: Hallazgo) => {
    setSel(h.hallazgo_id)
    setVisorManual(null)
  }

  return (
    <>
      <div className="hallazgos-grid">
        <div className="columna" data-tour="hallazgos">
          {errorDecisiones && <p className="aviso aviso--caja">{errorDecisiones}</p>}
          {esReal && origen === 'conector' ? (
            <p className="aviso">
              {hallazgos.length > 0
                ? 'Hallazgos registrados por el agente, con cada cita comprobada. Aprueba, edita o descarta cada uno: tu decisión queda guardada en la memoria del agente.'
                : 'Licitación descargada desde Mercado Público. Pide la revisión de bases en «Pregúntale al agente» (o en el chat de la IA de tu empresa) y recarga esta vista para aprobar sus hallazgos.'}
            </p>
          ) : esReal ? (
            <BarraAgente corrida={corrida} onLanzar={() => { setSel(null); setVisorManual(null) }} />
          ) : (
            <p className="aviso">Hallazgos de ejemplo: esta licitación no pasa por el agente.</p>
          )}

          {hallazgos.map((h) =>
            h.hallazgo_id === actual?.hallazgo_id ? (
              <HallazgoAbierto key={h.hallazgo_id} h={h} perfil={perfil} verificado={esReal} decision={de(h.hallazgo_id)}
                onDecidir={(d) => decidir(h.hallazgo_id, d)} />
            ) : (
              <button key={h.hallazgo_id} className={`fila-hallazgo ${de(h.hallazgo_id)?.tipo === 'descartado' ? 'descartado' : ''}`} onClick={() => seleccionar(h)}>
                <span className={`sev sev--${h.severidad}`} title={`Severidad ${h.severidad}`}><i>{ICONO_SEV[h.severidad]}</i></span>
                <span className="fila-hallazgo__t">{ETIQUETA_TIPO[h.tipo] ?? h.tipo}</span>
                <span className="fila-hallazgo__s">{h.doc_id} · pág. {h.pagina}</span>
                <EtiquetaDecision d={de(h.hallazgo_id)} perfil={perfil} />
              </button>
            ),
          )}

          {esReal && origen !== 'conector' && corrida.estado === 'inactiva' && (
            <p className="aviso">Al revisar, el agente cruza bases, especificaciones e itemizado. Cada inconsistencia aparece aquí con su cita, y la abres en el documento a la derecha.</p>
          )}
          {esReal && corrida.estado === 'terminada' && hallazgos.length === 0 && (
            <p className="aviso">El agente no encontró inconsistencias.</p>
          )}
        </div>

        {licitacion.documentos.length === 0 && hallazgos.length > 0 ? (
          <aside className="visor vidrio panel-mapa">
            <h2 className="tarjeta__t">Mapa de la revisión</h2>
            <p className="texto">
              {hallazgos.length} hallazgos en {new Set(hallazgos.map((h) => h.doc_id)).size} documentos.
              {' '}{(() => { const a = hallazgos.filter((h) => h.severidad === 'alta').length; return a ? <><b>{a} de severidad alta</b>; empieza por {a === 1 ? 'ese' : 'esos'}.</> : 'Ninguno es de severidad alta.' })()}
            </p>
            <MapaRevision hallazgos={hallazgos} actual={actual?.hallazgo_id} titulo={(h) => ETIQUETA_TIPO[h.tipo] ?? h.tipo} onElegir={seleccionar} />
            <ul className="leyenda-sev">
              {(['alta', 'media', 'baja'] as const).map((s) => <li key={s}><span className={`sev sev--${s}`}><i>{ICONO_SEV[s]}</i></span>{s}</li>)}
            </ul>
            <p className="nota">Cada marca es la página que cita el hallazgo. Esta licitación es ficticia y no tiene los documentos cargados; en una real, la marca abre el PDF en esa página.</p>
          </aside>
        ) : <Visor caso={caso} documentos={licitacion.documentos} doc={visor?.doc ?? null} pagina={visor?.pagina ?? 1}
          cita={actual && visor?.doc === actual.doc_id ? actual.cita_textual : null}
          onCambiar={(doc, pagina) => setVisorManual({ doc, pagina })} />}
      </div>
    </>
  )
}

/* Una sola línea de estado. La actividad paso a paso está a un clic, abierta mientras el agente trabaja. */
function BarraAgente({ corrida, onLanzar }: { corrida: ReturnType<typeof useCorrida>; onLanzar: () => void }) {
  const { datos: config } = usePeticion(api.config)
  const modosDisponibles = config?.modos ?? ['vivo']
  const [modo, setModo] = useState<ModoCliente>(corrida.cliente ?? 'vivo')
  useEffect(() => {
    if (config?.modos?.length && !config.modos.includes(modo)) {
      setModo(config.modos[0])
    }
  }, [config, modo])
  const [verActividad, setVerActividad] = useState<boolean | null>(null)
  const ocupado = corrida.estado === 'corriendo' || corrida.estado === 'iniciando'
  const abierta = verActividad ?? ocupado

  const resumen = useMemo(() => {
    const llamadas = corrida.pasos.filter((p) => p.tipo === 'api')
    return {
      vueltas: llamadas.length,
      costo: llamadas.reduce((s, p) => s + (p.costo_usd ?? 0), 0),
      rechazos: corrida.pasos.filter(esRechazoF4).length,
      errores: corrida.pasos.filter((p) => p.is_error && !esRechazoF4(p)).length,
    }
  }, [corrida.pasos])
  const ultimo = corrida.pasos.at(-1)

  const titulo = ocupado
    ? `Revisando · ${ultimo ? (ultimo.tipo === 'api' ? 'Claude analiza' : ETIQUETA_HERRAMIENTA[ultimo.herramienta ?? ''] ?? ultimo.herramienta) : 'preparando'}`
    : corrida.estado === 'terminada' ? 'Revisión terminada'
    : corrida.estado === 'error' ? 'La revisión falló'
    : 'Sin revisar'

  return (
    <section className="agente vidrio" aria-live="polite">
      <div className="agente__fila">
        <span className={ocupado ? 'punto punto--trabajando' : 'punto'}
          style={corrida.estado === 'error' ? { background: 'var(--alta)', boxShadow: 'none' } : corrida.estado === 'inactiva' ? { background: 'var(--muted)', boxShadow: 'none' } : undefined} />
        <div className="agente__texto">
          <b>{titulo}</b>
          {corrida.estado !== 'inactiva' && (
            <span className="tenue">
              {formatoUSD(resumen.costo)}
              {resumen.rechazos > 0 && <> · <span style={{ color: 'var(--alta)' }}>{resumen.rechazos} cita rechazada{resumen.rechazos > 1 ? 's' : ''}</span></>}
              {resumen.errores > 0 && <> · {resumen.errores} error{resumen.errores > 1 ? 'es' : ''} de herramienta</>}
            </span>
          )}
        </div>
        <div className="agente__acciones">
          {corrida.estado !== 'inactiva' && (
            <button className="enlace" aria-expanded={abierta} onClick={() => setVerActividad(!abierta)}>
              {abierta ? 'Ocultar pasos' : 'Ver pasos'}
            </button>
          )}
          {!ocupado && (
            <select className="selector" value={modo} onChange={(e) => setModo(e.target.value as ModoCliente)} aria-label="Modo de ejecución">
              {modosDisponibles.map((m) => <option key={m} value={m}>{MODOS[m]}</option>)}
            </select>
          )}
          {ocupado ? (
            <button className="btn btn--secondary btn--sm" onClick={corrida.detener}>Detener</button>
          ) : (
            <button className="btn btn--primary btn--sm" onClick={() => { onLanzar(); setVerActividad(null); corrida.lanzar('C', modo) }}>
              {corrida.estado === 'inactiva' ? 'Revisar' : 'Repetir'}
            </button>
          )}
        </div>
      </div>
      {abierta && <Pasos corrida={corrida} />}
      {corrida.error && <pre className="agente__error">{corrida.error}</pre>}
    </section>
  )
}

function Pasos({ corrida }: { corrida: ReturnType<typeof useCorrida> }) {
  const lista = useRef<HTMLOListElement>(null)
  useEffect(() => {
    lista.current?.scrollTo({ top: lista.current.scrollHeight })
  }, [corrida.pasos.length])
  return (
    <ol className="pasos" ref={lista}>
      {corrida.pasos.map((p) =>
        p.tipo === 'api' ? (
          <li key={p.id} className="paso paso--api"><span className="paso__ic">◆</span>Claude analiza<span className="paso__meta">vuelta {p.iteracion}</span></li>
        ) : p.is_error ? (
          <li key={p.id} className="paso paso--error">
            <span className="paso__ic">✕</span>
            <span>{textoErrorPaso(p)}{p.error_msg && <small>{p.error_msg}</small>}</span>
          </li>
        ) : (
          <li key={p.id} className="paso"><span className="paso__ic">·</span>{ETIQUETA_HERRAMIENTA[p.herramienta ?? ''] ?? p.herramienta}</li>
        ),
      )}
    </ol>
  )
}

function HallazgoAbierto({ h, perfil, verificado, decision, onDecidir }: {
  h: Hallazgo; perfil: Perfil; verificado: boolean; decision: Decision | undefined; onDecidir: (d: Omit<Decision, 'fecha'> | null) => void
}) {
  const [modo, setModo] = useState<'ver' | 'editar' | 'descartar'>('ver')
  const [texto, setTexto] = useState(h.explicacion)
  const [motivo, setMotivo] = useState('')
  const a = ACCIONES[perfil]
  return (
    <article className={`hallazgo vidrio ${decision?.tipo === 'descartado' ? 'descartado' : ''}`} data-tour="hallazgo">
      <span className={`sev sev--${h.severidad}`}><i>{ICONO_SEV[h.severidad]}</i>Severidad {h.severidad}</span>
      <h2>{ETIQUETA_TIPO[h.tipo] ?? h.tipo}</h2>
      <p>{decision?.texto_editado ?? h.explicacion}</p>
      <blockquote className="cita">
        «{h.cita_textual}»
        <footer>{h.doc_id} · pág. {h.pagina}{verificado && <span className="cita__ok"> · ✓ verificada en el documento</span>}</footer>
      </blockquote>

      {decision ? (
        <div className="acciones">
          <EtiquetaDecision d={decision} largo perfil={perfil} />
          <button className="enlace" style={{ marginLeft: 'auto' }} onClick={() => onDecidir(null)}>Deshacer</button>
        </div>
      ) : modo === 'ver' ? (
        <div className="acciones" data-tour="decidir">
          <button className="btn btn--primary btn--sm" onClick={() => onDecidir({ tipo: 'aprobado', rol: ROL })}>{a.aprobar}</button>
          <button className="btn btn--secondary btn--sm" onClick={() => setModo('editar')}>{a.editar}</button>
          <button className="enlace enlace--peligro" style={{ marginLeft: 'auto' }} onClick={() => setModo('descartar')}>{a.descartar}</button>
        </div>
      ) : (
        <form className="acciones acciones--form" onSubmit={(e) => {
          e.preventDefault()
          onDecidir(modo === 'editar' ? { tipo: 'editado', texto_editado: texto, rol: ROL } : { tipo: 'descartado', motivo, rol: ROL })
          setModo('ver')
        }}>
          {modo === 'editar' ? (
            <textarea className="campo" rows={3} value={texto} onChange={(e) => setTexto(e.target.value)} autoFocus aria-label="Texto del hallazgo" />
          ) : (
            <input className="campo" required value={motivo} onChange={(e) => setMotivo(e.target.value)} autoFocus placeholder={a.motivo} aria-label="Motivo del descarte" />
          )}
          <div className="acciones">
            <button type="submit" className="btn btn--primary btn--sm">{modo === 'editar' ? a.guardar : a.descartar}</button>
            <button type="button" className="enlace" onClick={() => setModo('ver')}>Cancelar</button>
          </div>
        </form>
      )}
    </article>
  )
}

const normalizar = (s: string) => s.toLowerCase().replace(/\s+/g, ' ').trim()

function Visor({ caso, documentos, doc, pagina, cita, onCambiar }: {
  caso: string; documentos: Documento[]; doc: string | null; pagina: number; cita: string | null
  onCambiar: (doc: string, pagina: number) => void
}) {
  const actual = documentos.find((d) => d.doc_id === doc) ?? documentos[0]
  const [paginas, setPaginas] = useState(0)
  const [ancho, setAncho] = useState(600)
  const caja = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!caja.current) return
    const o = new ResizeObserver(([e]) => setAncho(Math.max(300, Math.floor(e.contentRect.width) - 36)))
    o.observe(caja.current)
    return () => o.disconnect()
  }, [])
  const citaN = useMemo(() => (cita ? normalizar(cita) : ''), [cita])
  const marcar = useCallback(({ str }: { str: string }) => {
    const n = normalizar(str)
    // react-pdf inyecta esto como HTML: el texto del PDF es dato y se escapa (A10-16)
    const seguro = str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
    return citaN && n.length > 3 && (citaN.includes(n) || n.includes(citaN)) ? `<mark class="cita-marca">${seguro}</mark>` : seguro
  }, [citaN])

  if (!actual) {
    return (
      <aside className="visor vidrio">
        <div className="visor__vacio" ref={caja}>Todavía no hay documentos cargados. Trae las bases desde la revisión en «Pregúntale al agente».</div>
      </aside>
    )
  }

  const esPdf = actual.archivo.endsWith('.pdf')
  return (
    <aside className="visor vidrio">
      <div className="docs" role="tablist" aria-label="Documentos">
        {documentos.map((d) => (
          <button key={d.doc_id} role="tab" aria-selected={d.doc_id === actual.doc_id} className="doc-tab"
            title={`${ETIQUETA_DOC[d.tipo] ?? d.tipo} · ${d.archivo}`} onClick={() => onCambiar(d.doc_id, 1)}>
            {d.doc_id}
          </button>
        ))}
        {esPdf && paginas > 0 && (
          <span className="paginador">
            <button disabled={pagina <= 1} onClick={() => onCambiar(actual.doc_id, pagina - 1)} aria-label="Página anterior">‹</button>
            {Math.min(pagina, paginas)} / {paginas}
            <button disabled={pagina >= paginas} onClick={() => onCambiar(actual.doc_id, pagina + 1)} aria-label="Página siguiente">›</button>
          </span>
        )}
      </div>
      <div className="visor__lienzo" ref={caja}>
        {esPdf ? (
          <Document key={actual.archivo} file={api.urlDocumento(caso, actual.archivo)} onLoadSuccess={({ numPages }) => setPaginas(numPages)}
            loading={<p className="tenue">Cargando documento…</p>} error={<p style={{ color: 'var(--alta)' }}>No se pudo abrir el documento.</p>}>
            <Page pageNumber={Math.min(Math.max(pagina, 1), paginas || 1)} width={ancho} customTextRenderer={marcar} renderAnnotationLayer={false} />
          </Document>
        ) : (
          <p className="tenue">La planilla se ve en el panel actual.</p>
        )}
      </div>
    </aside>
  )
}
