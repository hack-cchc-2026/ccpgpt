import { useLayoutEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import type { Perfil, Severidad } from '../api.ts'
import type { Decision } from '../decisiones.ts'
import { ICONO_SEV, signoPct } from '../formato.ts'
import { ACCIONES } from './acciones.ts'


export function Sev({ s, texto }: { s: Severidad; texto?: string }) {
  return <span className={`sev sev--${s}`} title={`Severidad ${s}`}><i>{ICONO_SEV[s]}</i>{texto}</span>
}

export function EtiquetaDecision({ d, largo, perfil = 'mandante' }: { d: Decision | undefined; largo?: boolean; perfil?: Perfil }) {
  if (!d) return null
  const a = ACCIONES[perfil]
  const texto = d.tipo === 'aprobado' ? a.aprobado : d.tipo === 'editado' ? a.editado : a.descartado
  return (
    <span className={`decision ${d.tipo === 'descartado' ? 'decision--no' : 'decision--ok'}`}>
      {d.tipo === 'descartado' ? '✕' : '✓'} {texto}
      {largo && d.motivo && <span className="tenue"> · «{d.motivo}»</span>}
    </span>
  )
}

/** Pestañas de una página: navegación dentro del caso, sin duplicarla en la barra lateral. */
export function Pestanas({ items }: { items: { to: string; texto: string; fin?: boolean }[] }) {
  const nav = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  const [ind, setInd] = useState<{ x: number; w: number; listo: boolean } | null>(null)
  // el subrayado viaja de una pestaña a otra: mide la activa y se mueve con transform
  useLayoutEffect(() => {
    const medir = () => {
      const a = nav.current?.querySelector<HTMLElement>('.pestana.active')
      if (a) setInd((prev) => ({ x: a.offsetLeft, w: a.offsetWidth, listo: prev !== null }))
    }
    medir()
    const o = new ResizeObserver(medir)
    if (nav.current) o.observe(nav.current)
    return () => o.disconnect()
  }, [pathname])
  return (
    <nav className="pestanas-pagina" aria-label="Secciones del caso" ref={nav}>
      {items.map((i) => (
        <NavLink key={i.to} to={i.to} end={i.fin} className="pestana">{i.texto}</NavLink>
      ))}
      {ind && <span className={`pestanas-pagina__ind ${ind.listo ? 'listo' : ''}`} aria-hidden style={{ transform: `translateX(${ind.x}px) scaleX(${ind.w})` }} />}
    </nav>
  )
}

/**
 * Distribución de la diferencia entre lo adjudicado y lo estimado (%), en barras de 5 puntos.
 * `marca` dibuja una línea vertical (por ejemplo, la mediana o el caso).
 */
export function Histograma({ valores, marca, etiquetaMarca }: { valores: number[]; marca?: number; etiquetaMarca?: string }) {
  const min = -50, max = 30, paso = 5
  const cubetas = Array.from({ length: (max - min) / paso }, (_, i) => min + i * paso)
  const cuentas = cubetas.map((c) => valores.filter((v) => v >= c && v < c + paso).length)
  const tope = Math.max(1, ...cuentas)
  const x = (v: number) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100
  return (
    <figure className="histo" aria-label={`Distribución de ${valores.length} obras`}>
      <div className="histo__barras">
        {cuentas.map((n, i) => (
          <span key={cubetas[i]} className={cubetas[i] + paso <= 0 ? 'bajo' : ''} style={{ height: `${(n / tope) * 100}%`, '--i': i } as React.CSSProperties}
            title={`${cubetas[i]} a ${cubetas[i] + paso} %: ${n} obras`} />
        ))}
        {marca != null && (
          <span className="histo__marca" style={{ left: `${x(marca)}%` }}>
            <b>{etiquetaMarca ?? signoPct(marca)}</b>
          </span>
        )}
      </div>
      <figcaption className="histo__eje">
        <span style={{ left: 0 }}>−{Math.abs(min)} %</span>
        <span style={{ left: `${x(0)}%`, transform: 'translateX(-50%)' }}>0</span>
        <span style={{ right: 0 }}>+{max} %</span>
      </figcaption>
    </figure>
  )
}
