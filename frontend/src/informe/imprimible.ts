/**
 * Informe de revisión listo para imprimir o guardar como PDF (A4).
 * Se arma como un documento HTML aparte, con su propia hoja de estilo clara (papel), y se imprime
 * desde un iframe oculto: el texto queda nítido y seleccionable en el PDF.
 * Todo texto que viene del agente o de los documentos se escapa: es dato, no marcado.
 */
import type { Hallazgo, Licitacion } from '../api.ts'
import type { Decision } from '../decisiones.ts'
import { ETIQUETA_DOC, ETIQUETA_TIPO, ICONO_SEV, formatoCLP } from '../formato.ts'

export interface DatosInforme {
  licitacion: Licitacion
  aprobados: Hallazgo[]
  descartados: Hallazgo[]
  pendientes: number
  de: (id: string) => Decision | undefined
  verificadas: boolean // corrida real: las citas pasaron el verificador del agente
  ficticia: boolean
}

// Texto dentro de una cadena CSS (@page content): sin comillas, barras ni saltos de línea.
const escCss = (s: string | null | undefined) => (s ?? '').replace(/[\\"\n\r<>]/g, ' ')
const SEVERIDADES = new Set(['alta', 'media', 'baja'])
const sev = (s: string) => (SEVERIDADES.has(s) ? s : 'baja') as 'alta' | 'media' | 'baja'

const esc = (s: string | null | undefined) =>
  (s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
    .replace(/(\d) (%|UF|mm|m3|m2)/g, '$1\u00a0$2') // el número no se separa de su unidad

const ORDEN = { alta: 0, media: 1, baja: 2 } as const
const NOMBRE_SEV = { alta: 'Alta', media: 'Media', baja: 'Baja' } as const
const PREFIJO_DOC: Record<string, string> = { BA: 'Bases administrativas', ET: 'Especificaciones técnicas', IT: 'Itemizado', LA: 'Láminas', PL: 'Planos' }

const fechaLarga = (iso?: string) =>
  iso ? new Date(iso.length <= 10 ? `${iso}T12:00` : iso).toLocaleDateString('es-CL', { day: 'numeric', month: 'long', year: 'numeric' }) : '—'

function nombreDoc(l: Licitacion, docId: string) {
  const d = (l.documentos ?? []).find((x) => x.doc_id === docId)
  return (d && ETIQUETA_DOC[d.tipo]) ?? PREFIJO_DOC[docId.slice(0, 2)] ?? 'Documento'
}

export function htmlInforme({ licitacion: l, aprobados, descartados, pendientes, de, verificadas, ficticia }: DatosInforme) {
  const obs = [...aprobados].sort((a, b) => ORDEN[a.severidad] - ORDEN[b.severidad] || a.doc_id.localeCompare(b.doc_id) || a.pagina - b.pagina)
  const n = { alta: 0, media: 0, baja: 0 }
  obs.forEach((h) => { n[sev(h.severidad)]++ })
  const total = obs.length
  const hoy = new Date().toISOString()
  const revisor = obs.map((h) => de(h.hallazgo_id)?.rol).find(Boolean) ?? 'Revisor técnico'

  const veredicto = n.alta
    ? `Antes de ofertar, aclara en el foro ${n.alta === 1 ? 'la observación' : `las ${n.alta} observaciones`} de severidad alta.`
    : n.media
      ? 'No hay observaciones de severidad alta. Conviene aclarar las de severidad media en el foro antes de ofertar.'
      : 'Solo hay observaciones menores. Revísalas antes de preparar la oferta.'

  const barra = (['alta', 'media', 'baja'] as const).filter((s) => n[s])
    .map((s) => `<span class="seg seg--${s}" style="flex:${n[s]}"></span>`).join('')

  const indice = obs.map((h, i) => `
    <tr>
      <td class="mono">${String(i + 1).padStart(2, '0')}</td>
      <td>${esc(ETIQUETA_TIPO[h.tipo] ?? h.tipo)}</td>
      <td><span class="sev sev--${sev(h.severidad)}">${ICONO_SEV[sev(h.severidad)]} ${NOMBRE_SEV[sev(h.severidad)]}</span></td>
      <td>${esc(nombreDoc(l, h.doc_id))}</td>
      <td class="mono der">${esc(h.doc_id)} · p. ${esc(String(h.pagina))}</td>
    </tr>`).join('')

  const fichas = obs.map((h, i) => {
    const d = de(h.hallazgo_id)
    const texto = d?.texto_editado ?? h.explicacion
    return `
    <article class="obs">
      <div class="obs__num mono">${String(i + 1).padStart(2, '0')}</div>
      <div class="obs__cuerpo">
        <div class="obs__cab">
          <span class="sev sev--${sev(h.severidad)}">${ICONO_SEV[sev(h.severidad)]} Severidad ${sev(h.severidad)}</span>
          <span class="obs__lugar mono">${esc(h.doc_id)} · página ${h.pagina}</span>
        </div>
        <h3>${esc(ETIQUETA_TIPO[h.tipo] ?? h.tipo)}</h3>
        <p class="obs__texto">${esc(texto)}</p>
        <blockquote>
          <p>«${esc(h.cita_textual)}»</p>
          <footer>${esc(nombreDoc(l, h.doc_id))}, ${esc(h.doc_id)}, página ${h.pagina}${verificadas ? ' <span class="ok">· ✓ cita verificada en el documento</span>' : ''}</footer>
        </blockquote>
        <p class="obs__pie">Aprobado por ${esc(d?.rol ?? revisor)}${d?.fecha ? ` el ${fechaLarga(d.fecha)}` : ''}${d?.tipo === 'editado' ? ' · el revisor ajustó la redacción' : ''}</p>
      </div>
    </article>`
  }).join('')

  const anexo = descartados.length ? `
    <section class="bloque salto-evitar">
      <h2>Anexo · Hallazgos descartados</h2>
      <p class="tenue">El agente los propuso y el revisor decidió no incluirlos. Se dejan registrados para trazabilidad.</p>
      <table class="tabla">
        <thead><tr><th>Hallazgo</th><th>Ubicación</th><th>Motivo del revisor</th></tr></thead>
        <tbody>${descartados.map((h) => `
          <tr><td>${esc(ETIQUETA_TIPO[h.tipo] ?? h.tipo)}</td><td class="mono">${esc(h.doc_id)} · p. ${h.pagina}</td><td>${esc(de(h.hallazgo_id)?.motivo ?? '—')}</td></tr>`).join('')}
        </tbody>
      </table>
    </section>` : ''

  const titulo = `Informe de revisión ${l.codigo}`

  return `<!DOCTYPE html>
<html lang="es-CL">
<head>
<meta charset="utf-8">
<title>${esc(titulo)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Onest:wght@400..700&family=JetBrains+Mono:wght@400..500&display=swap" rel="stylesheet">
<style>
  @page { size: A4; margin: 18mm 17mm 20mm; @bottom-left { content: "${escCss(l.codigo)} · Informe de revisión"; font: 8pt Onest, sans-serif; color: #8a8d94; } @bottom-right { content: "Página " counter(page) " de " counter(pages); font: 8pt Onest, sans-serif; color: #8a8d94; } }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  :root { --tinta: #16171a; --suave: #5f626a; --tenue: #8a8d94; --linea: #e2e3e6; --fondo: #f6f6f7; --acento: #34507a;
    --alta: #b8402c; --media: #9a6c0b; --baja: #6b6e76; }
  html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  body { font: 400 9.6pt/1.55 Onest, system-ui, sans-serif; color: var(--tinta); }
  .mono { font-family: "JetBrains Mono", ui-monospace, monospace; font-size: .92em; }
  .tenue { color: var(--suave); }
  .der { text-align: right; }

  .marca { display: flex; justify-content: space-between; align-items: center; padding-bottom: 10pt; border-bottom: 1px solid var(--linea); font-size: 8.5pt; color: var(--suave); }
  .marca b { color: var(--tinta); font-weight: 600; letter-spacing: -.01em; }
  .marca__logo { display: inline-grid; place-items: center; width: 18pt; height: 18pt; margin-right: 7pt; border-radius: 5pt; background: var(--tinta); color: #fff; font: 600 7.5pt "JetBrains Mono", monospace; vertical-align: middle; }

  .portada { padding: 26pt 0 18pt; }
  .etiqueta { font: 500 7.8pt "JetBrains Mono", monospace; letter-spacing: .12em; text-transform: uppercase; color: var(--acento); }
  h1 { font-size: 23pt; line-height: 1.12; font-weight: 500; letter-spacing: -.025em; margin-top: 8pt; max-width: 15cm; }
  .meta { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; margin-top: 18pt; border-top: 1px solid var(--linea); border-bottom: 1px solid var(--linea); }
  .meta div { padding: 8pt 10pt 8pt 0; }
  .meta div + div { padding-left: 10pt; border-left: 1px solid var(--linea); }
  .meta dt { font-size: 7.5pt; color: var(--tenue); text-transform: uppercase; letter-spacing: .06em; }
  .meta dd { margin-top: 2pt; font-size: 9.4pt; }
  .ficticia { margin-top: 12pt; padding: 6pt 10pt; border-radius: 6pt; background: #fbf3e2; color: #7a5608; font-size: 8.5pt; }

  .resumen { display: grid; grid-template-columns: 1.35fr 1fr; gap: 18pt; padding: 16pt 18pt; border-radius: 10pt; background: var(--fondo); break-inside: avoid; }
  .resumen h2 { font-size: 8pt; font-weight: 500; color: var(--tenue); text-transform: uppercase; letter-spacing: .08em; }
  .veredicto { font-size: 13.5pt; line-height: 1.3; font-weight: 500; letter-spacing: -.01em; margin-top: 6pt; }
  .cuentas { display: flex; gap: 16pt; margin-top: 4pt; }
  .cuenta b { display: block; font-size: 22pt; font-weight: 500; letter-spacing: -.03em; line-height: 1.1; }
  .cuenta span { font-size: 8.5pt; color: var(--suave); }
  .barra { display: flex; gap: 2pt; height: 6pt; margin-top: 10pt; }
  .seg { border-radius: 3pt; } .seg--alta { background: var(--alta); } .seg--media { background: var(--media); } .seg--baja { background: var(--baja); }
  .nota-resumen { font-size: 8.5pt; color: var(--suave); margin-top: 8pt; }
  .aviso { margin-top: 8pt; font-size: 8.5pt; color: var(--media); }

  .bloque { margin-top: 24pt; }
  .bloque > h2 { font-size: 12pt; font-weight: 600; letter-spacing: -.01em; padding-bottom: 6pt; margin-bottom: 4pt; border-bottom: 1.5px solid var(--tinta); }
  .tabla { width: 100%; border-collapse: collapse; font-size: 9pt; margin-top: 6pt; }
  .tabla th { text-align: left; font-weight: 500; font-size: 7.5pt; color: var(--tenue); text-transform: uppercase; letter-spacing: .06em; padding: 6pt 8pt 6pt 0; border-bottom: 1px solid var(--linea); }
  .tabla td { padding: 7pt 8pt 7pt 0; border-bottom: 1px solid var(--linea); vertical-align: top; }
  .tabla--indice td:first-child { color: var(--tenue); width: 26pt; }

  .sev { font-size: 8.2pt; font-weight: 500; white-space: nowrap; }
  .sev--alta { color: var(--alta); } .sev--media { color: var(--media); } .sev--baja { color: var(--baja); }

  .obs { display: grid; grid-template-columns: 34pt 1fr; gap: 6pt; padding: 16pt 0; border-bottom: 1px solid var(--linea); break-inside: avoid; }
  .obs__num { font-size: 15pt; color: var(--tenue); line-height: 1.2; }
  .obs__cab { display: flex; justify-content: space-between; align-items: baseline; }
  .obs__lugar { color: var(--tenue); font-size: 8pt; }
  .obs h3 { font-size: 13pt; font-weight: 600; letter-spacing: -.015em; margin-top: 3pt; }
  .obs__texto { margin-top: 5pt; max-width: 15cm; }
  blockquote { margin-top: 9pt; padding: 8pt 12pt; border-left: 2.5pt solid var(--acento); background: var(--fondo); border-radius: 0 6pt 6pt 0; }
  blockquote p { font-size: 9.4pt; font-style: italic; color: #2b2c30; }
  blockquote footer { margin-top: 4pt; font-size: 7.8pt; color: var(--suave); }
  .ok { color: #2f7a4f; }
  .obs__pie { margin-top: 8pt; font-size: 8pt; color: var(--tenue); }

  .metodo { margin-top: 24pt; padding-top: 10pt; border-top: 1px solid var(--linea); font-size: 8.2pt; color: var(--suave); break-inside: avoid; }
  .metodo b { color: var(--tinta); font-weight: 500; }
  .firma { display: flex; gap: 30pt; margin-top: 34pt; break-inside: avoid; }
  .firma div { flex: 1; border-top: 1px solid var(--tinta); padding-top: 4pt; font-size: 8pt; color: var(--suave); }
  .salto-evitar { break-inside: avoid; }
  .bloque--detalle { break-before: page; margin-top: 0; }
  .bloque > h2 { break-after: avoid; }
  @media screen { body { max-width: 210mm; margin: 0 auto; padding: 18mm 17mm; background: #fff; } }
</style>
</head>
<body>
  <div class="marca"><span><span class="marca__logo">R/</span><b>Revisor de licitaciones</b></span><span>Generado el ${fechaLarga(hoy)}</span></div>

  <header class="portada">
    <p class="etiqueta">Informe de revisión de bases</p>
    <h1>${esc(l.nombre)}</h1>
    <dl class="meta">
      <div><dt>Código</dt><dd class="mono">${esc(l.codigo)}</dd></div>
      <div><dt>Mandante</dt><dd>${esc(l.mandante)}</dd></div>
      <div><dt>Presupuesto oficial</dt><dd>${l.monto_estimado_clp ? formatoCLP(l.monto_estimado_clp) : '—'}</dd></div>
      <div><dt>Cierre de ofertas</dt><dd>${fechaLarga(l.fechas?.cierre_ofertas)}</dd></div>
    </dl>
    ${ficticia ? '<p class="ficticia">Documento de demostración: la licitación y sus hallazgos son ficticios.</p>' : ''}
  </header>

  <section class="resumen">
    <div>
      <h2>Conclusión</h2>
      <p class="veredicto">${veredicto}</p>
      <p class="nota-resumen">${total} ${total === 1 ? 'observación aprobada' : 'observaciones aprobadas'} por el revisor${descartados.length ? ` · ${descartados.length} ${descartados.length === 1 ? 'descartada' : 'descartadas'} (anexo)` : ''}.</p>
      ${pendientes ? `<p class="aviso">${pendientes === 1 ? '1 hallazgo quedó sin decidir y no se incluye.' : `${pendientes} hallazgos quedaron sin decidir y no se incluyen.`}</p>` : ''}
    </div>
    <div>
      <h2>Por severidad</h2>
      <div class="cuentas">
        ${(['alta', 'media', 'baja'] as const).map((s) => `<div class="cuenta"><b class="sev--${s}">${n[s]}</b><span>${ICONO_SEV[s]} ${NOMBRE_SEV[s]}</span></div>`).join('')}
      </div>
      <div class="barra">${barra}</div>
    </div>
  </section>

  <section class="bloque">
    <h2>Resumen de observaciones</h2>
    <table class="tabla tabla--indice">
      <thead><tr><th>N°</th><th>Observación</th><th>Severidad</th><th>Documento</th><th class="der">Ubicación</th></tr></thead>
      <tbody>${indice}</tbody>
    </table>
  </section>

  <section class="metodo">
    <p><b>Cómo se elaboró.</b> Un agente de IA cruzó bases, especificaciones técnicas e itemizado y propuso cada hallazgo con la cita textual del documento${verificadas ? '; un verificador comprobó que cada cita existe en la página indicada' : ''}. El agente propone y el revisor decide: este informe incluye solo lo que el revisor aprobó.</p>
    <div class="firma"><div>${esc(revisor)}</div><div>Fecha</div></div>
  </section>

  <section class="bloque bloque--detalle">
    <h2>Detalle de las observaciones</h2>
    ${fichas}
  </section>

  ${anexo}

</body>
</html>`
}

/** Abre el diálogo de impresión del navegador con el informe (destino «Guardar como PDF»). */
export async function imprimirInforme(datos: DatosInforme) {
  const marco = document.createElement('iframe')
  marco.setAttribute('aria-hidden', 'true')
  Object.assign(marco.style, { position: 'fixed', right: '0', bottom: '0', width: '0', height: '0', border: '0' })
  document.body.appendChild(marco)
  const doc = marco.contentDocument!
  doc.open()
  doc.write(htmlInforme(datos))
  doc.close()
  await new Promise((r) => (marco.contentWindow!.document.readyState === 'complete' ? r(null) : marco.addEventListener('load', r, { once: true })))
  await Promise.race([doc.fonts.ready, new Promise((r) => setTimeout(r, 1500))])
  // el nombre sugerido del PDF sale del título del documento principal
  const tituloPrevio = document.title
  document.title = `Informe de revisión ${datos.licitacion.codigo}`
  marco.contentWindow!.focus()
  marco.contentWindow!.print()
  document.title = tituloPrevio
  setTimeout(() => marco.remove(), 1000)
}
