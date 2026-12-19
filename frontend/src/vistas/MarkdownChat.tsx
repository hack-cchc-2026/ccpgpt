import { Fragment, type ReactNode } from 'react'
import type { OpcionRecomendada } from '../api.ts'
import { empiezaTabla, leerTabla } from '../ui/tablaMarkdown.ts'

const MARCA_INICIO = '<<<OPCIONES>>>'
const MARCA_FIN = '<<<FIN_OPCIONES>>>'

/**
 * Separa el texto visible del bloque estructurado <<<OPCIONES>>>...<<<FIN_OPCIONES>>>.
 * Durante el streaming oculta cualquier prefijo parcial de <<<OPCIONES para que nunca parpadee crudo.
 */
export function extraerTextoYOpciones(textoCrudo: string): {
  textoVisible: string
  opciones: OpcionRecomendada[]
} {
  if (!textoCrudo) return { textoVisible: '', opciones: [] }

  const idxInicio = textoCrudo.indexOf(MARCA_INICIO)
  if (idxInicio === -1) {
    // Oculta prefijo parcial al final del stream (ej. "<<<OPC")
    const cola = textoCrudo.lastIndexOf('<<<')
    if (cola !== -1 && textoCrudo.length - cola < MARCA_INICIO.length + 4) {
      return { textoVisible: textoCrudo.slice(0, cola).trimEnd(), opciones: [] }
    }
    return { textoVisible: textoCrudo, opciones: [] }
  }

  const textoVisible = textoCrudo.slice(0, idxInicio).trimEnd()
  const resto = textoCrudo.slice(idxInicio + MARCA_INICIO.length)
  const idxFin = resto.indexOf(MARCA_FIN)
  const bloqueJson = (idxFin === -1 ? resto : resto.slice(0, idxFin)).trim()

  const opciones: OpcionRecomendada[] = []
  if (bloqueJson) {
    try {
      const limpio = bloqueJson.replace(/^```json\s*/i, '').replace(/```$/i, '').trim()
      const arr = JSON.parse(limpio)
      if (Array.isArray(arr)) {
        for (const item of arr) {
          if (item && typeof item === 'object' && typeof item.label === 'string' && typeof item.prompt === 'string') {
            opciones.push({
              label: item.label.trim().slice(0, 68),
              prompt: item.prompt.trim(),
              tipo:
                item.tipo === 'seleccionar' || item.tipo === 'analizar' || item.tipo === 'explorar'
                  ? item.tipo
                  : 'explorar',
            })
          }
        }
      }
    } catch {
      // Aún recibiendo JSON durante streaming; se parseará al cerrarse el bloque
    }
  }

  return { textoVisible, opciones: opciones.slice(0, 5) }
}

/** Renderiza inline: **negrita** y `código`. */
function renderInline(linea: string): ReactNode[] {
  const tokens = linea.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return <strong key={i}>{tok.slice(2, -2)}</strong>
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      return (
        <code key={i} className="chat-md__code">
          {tok.slice(1, -1)}
        </code>
      )
    }
    return <Fragment key={i}>{tok}</Fragment>
  })
}

/** Una celda puede traer saltos de línea como <br>. */
function renderCelda(texto: string): ReactNode[] {
  return texto.split(/<br\s*\/?>/i).map((parte, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      {renderInline(parte)}
    </Fragment>
  ))
}

/** Renderizador Markdown liviano y seguro para respuestas del copiloto. */
export function MarkdownChat({ texto, escribiendo }: { texto: string; escribiendo?: boolean }) {
  const lineas = texto.replace(/\r\n/g, '\n').split('\n')
  const bloques: ReactNode[] = []
  let i = 0

  while (i < lineas.length) {
    const linea = lineas[i]
    const trim = linea.trim()

    if (!trim) {
      i++
      continue
    }

    // Tabla
    if (empiezaTabla(lineas, i, escribiendo)) {
      const t = leerTabla(lineas, i)
      bloques.push(
        <div key={`t-${i}`} className="chat-md__tabla" tabIndex={0} role="region" aria-label="Tabla">
          <table>
            <thead>
              <tr>
                {t.encabezado.map((c, k) => (
                  <th key={k} scope="col" className={`al-${t.alineacion[k]}`}>{renderCelda(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.filas.map((f, n) => (
                <tr key={n}>
                  {f.map((c, k) => (
                    <td key={k} className={`al-${t.alineacion[k]}`}>{renderCelda(c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      i = t.siguiente
      continue
    }

    // Línea divisoria
    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trim)) {
      bloques.push(<hr key={`hr-${i}`} className="chat-md__hr" />)
      i++
      continue
    }

    // Encabezado
    const mHead = /^(#{1,6})\s+(.+)$/.exec(trim)
    if (mHead) {
      bloques.push(
        <h4 key={`h-${i}`} className="chat-md__h">
          {renderInline(mHead[2])}
        </h4>,
      )
      i++
      continue
    }

    // Lista con viñetas
    if (/^[-•*]\s+/.test(trim)) {
      const items: ReactNode[] = []
      while (i < lineas.length && /^[-•*]\s+/.test(lineas[i].trim())) {
        items.push(<li key={`ul-${i}`}>{renderInline(lineas[i].trim().replace(/^[-•*]\s+/, ''))}</li>)
        i++
      }
      bloques.push(
        <ul key={`list-${i}`} className="chat-md__ul">
          {items}
        </ul>,
      )
      continue
    }

    // Lista numerada
    if (/^\d+[.)]\s+/.test(trim)) {
      const inicio = parseInt(trim, 10) // una lista cortada por un párrafo sigue su numeración
      const items: ReactNode[] = []
      while (i < lineas.length && /^\d+[.)]\s+/.test(lineas[i].trim())) {
        items.push(<li key={`ol-${i}`}>{renderInline(lineas[i].trim().replace(/^\d+[.)]\s+/, ''))}</li>)
        i++
      }
      bloques.push(
        <ol key={`olist-${i}`} className="chat-md__ol" start={inicio}>
          {items}
        </ol>,
      )
      continue
    }

    // Párrafo normal (agrupa líneas seguidas que no sean lista ni título)
    const parrafo: string[] = []
    while (
      i < lineas.length &&
      lineas[i].trim() !== '' &&
      !empiezaTabla(lineas, i, escribiendo) &&
      !/^#{1,6}\s+/.test(lineas[i].trim()) &&
      !/^[-•*]\s+/.test(lineas[i].trim()) &&
      !/^\d+[.)]\s+/.test(lineas[i].trim())
    ) {
      parrafo.push(lineas[i].trim())
      i++
    }
    bloques.push(
      <p key={`p-${i}`} className="chat-md__p">
        {renderInline(parrafo.join(' '))}
      </p>,
    )
  }

  return (
    <div className="chat-md">
      {bloques}
      {escribiendo && <span className="chat-cursor" aria-hidden />}
    </div>
  )
}
