import { useEffect, useId, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

const ANCHO = 300

/** Ícono «i» que explica un dato al pasar el cursor, al enfocarlo con el teclado o al tocarlo. */
export function Ayuda({ de, children }: { de: string; children: ReactNode }) {
  const id = useId()
  const [pos, setPos] = useState<{ x: number; y: number; arriba: boolean } | null>(null)
  const abrir = (el: HTMLElement) => {
    const r = el.getBoundingClientRect()
    const mitad = Math.min(ANCHO, window.innerWidth - 24) / 2
    const arriba = r.bottom + 220 > window.innerHeight && r.top > 220
    setPos({ x: Math.max(mitad + 12, Math.min(window.innerWidth - mitad - 12, r.left + r.width / 2)), y: arriba ? r.top - 8 : r.bottom + 8, arriba })
  }
  const cerrar = () => setPos(null)
  useEffect(() => {
    if (!pos) return
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape') setPos(null) }
    const mover = () => setPos(null)
    window.addEventListener('keydown', tecla)
    window.addEventListener('scroll', mover, true)
    return () => { window.removeEventListener('keydown', tecla); window.removeEventListener('scroll', mover, true) }
  }, [pos])
  return (
    <>
      <button
        type="button" className="ayuda" aria-label={`Qué significa «${de}»`} aria-describedby={pos ? id : undefined}
        onPointerEnter={(e) => abrir(e.currentTarget)} onPointerLeave={cerrar}
        onFocus={(e) => abrir(e.currentTarget)} onBlur={cerrar} onClick={(e) => abrir(e.currentTarget)}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" aria-hidden="true">
          <circle cx="8" cy="8" r="6.4" /><path d="M8 7.3v3.6M8 5h.01" />
        </svg>
      </button>
      {/* al body: el vidrio crea un contexto para position: fixed */}
      {pos && createPortal(
        <div id={id} role="tooltip" className={`ayuda__globo${pos.arriba ? ' ayuda__globo--arriba' : ''}`} style={{ left: pos.x, top: pos.y }}>{children}</div>,
        document.body,
      )}
    </>
  )
}
