import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type EntradaRiesgo, type PuntoCurva, type ResultadoRiesgo, type SemaforoIntegrado } from '../api.ts'
import { useMemoria } from '../ui/memoria.ts'
import { montoCorto } from '../formato.ts'
import { useCaso } from '../ui/contexto.ts'

/**
 * ¿Conviene ofertar? Motor híbrido de Matías: presupuesto al presente (INE IPMIC),
 * riesgo de desierta (logit M7) y Monte Carlo del margen, más la curva de valor esperado.
 * Todo corre en el computador del usuario; aquí solo se muestra y se ajustan los supuestos.
 */

type Supuestos = Pick<EntradaRiesgo, 'oferta_pct' | 'costo_pct' | 'plazo_meses' | 'tipo_contrato' | 'reajuste' | 'competidores'>

const VEREDICTO: Record<SemaforoIntegrado, { t: string; clase: string }> = {
  favorable: { t: 'Conviene ofertar', clase: 'ok' },
  cautela: { t: 'Ofertar con cautela', clase: 'media' },
  alto_riesgo: { t: 'Alto riesgo', clase: 'alta' },
}

const pct = (n: number, d = 0) => `${n.toFixed(d).replace('.', ',')} %`
const ptsPres = (r: number) => `${Math.round(r * 100)} %`

/** Pestaña del caso: la misma evaluación sobre la licitación abierta. */
export function RiesgoCaso() {
  const { licitacion } = useCaso()
  const base = useMemo<EntradaRiesgo>(() => ({
    codigo: licitacion.codigo, monto: licitacion.monto_estimado_clp, moneda: 'CLP',
    organismo: licitacion.mandante, nombre: licitacion.nombre, publicacion: licitacion.fechas?.publicacion ?? null,
  }), [licitacion])
  return <AnalisisRiesgo base={base} />
}

export function AnalisisRiesgo({ base, onResultado }: { base: EntradaRiesgo; onResultado?: (r: ResultadoRiesgo | null) => void }) {
  // Los supuestos que movió la persona se conservan por licitación al cambiar de menú.
  const [sup, setSup] = useMemoria<Supuestos>(`riesgo:supuestos:${base.codigo}`, { costo_pct: 0.88, plazo_meses: 12, tipo_contrato: 'suma_alzada', reajuste: false })
  const [res, setRes] = useState<ResultadoRiesgo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [calculando, setCalculando] = useState(true)
  const turno = useRef(0)

  useEffect(() => {
    const yo = ++turno.current
    const t = setTimeout(() => {
      setCalculando(true)
      api.evaluarRiesgo({ ...base, ...sup })
        .then((r) => { if (yo === turno.current) { setRes(r); setError(null); onResultado?.(r) } })
        .catch((e: Error) => { if (yo === turno.current) { setError(e.message); onResultado?.(null) } })
        .finally(() => { if (yo === turno.current) setCalculando(false) })
    }, 300)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, sup])

  if (error && !res) {
    return (
      <section className="tarjeta vidrio riesgo" data-tour="riesgo">
        <h2 className="tarjeta__t">¿Conviene ofertar?</h2>
        <p className="aviso aviso--caja">{error}</p>
      </section>
    )
  }
  if (!res) {
    return (
      <section className="tarjeta vidrio riesgo riesgo--cargando" data-tour="riesgo" aria-busy="true">
        <h2 className="tarjeta__t">¿Conviene ofertar?</h2>
        <p className="tenue">Simulando 2.000 escenarios de costos…</p>
        <div className="riesgo__esqueleto" />
      </section>
    )
  }

  const p = res.parametros_simulacion
  const mc = res.monte_carlo_oferta
  const v = VEREDICTO[res.semaforo_integrado]
  const optimo = res.recomendaciones_precio.optimo_valor_esperado
  const ganar = res.probabilidad_ganar.prob_ganar * 100
  const pres = res.presupuesto_al_presente
  const m7 = res.desierta_m7
  const fijar = (s: Partial<Supuestos>) => setSup((a) => ({ ...a, ...s }))

  return (
    <div className={`riesgo-bloque${calculando ? ' riesgo-bloque--calculando' : ''}`}>
      <section className="tarjeta vidrio riesgo" data-tour="riesgo">
        <div className="riesgo__cabeza">
          <h2 className="tarjeta__t">¿Conviene ofertar?</h2>
          <span className={`veredicto veredicto--${v.clase}`}>{v.t}</span>
        </div>
        <p className="texto">
          Si ofertas <b>{montoCorto(p.oferta_evaluada_clp)}</b> ({ptsPres(p.razon_oferta_sobre_actualizado)} del presupuesto al presente),
          ganarías cerca de <b>{Math.round(ganar)} de cada 100</b> veces frente a {p.n_competidores_esperados} competidores.
          Si ganas, tu margen esperado es <b>{pct(mc.margen_esperado_pct, 1)}</b>, y en <b>{pct(mc.prob_perdida_pct)}</b> de los escenarios pierdes plata.
        </p>

        <div className="riesgo__cifras">
          <Cifra
            t="Presupuesto al presente"
            n={montoCorto(p.presupuesto_actualizado_clp)}
            nota={pres ? `${pres.delta_pct >= 0 ? '+' : '−'}${pct(Math.abs(pres.delta_pct), 1)} desde ${mes(pres.fecha_base_usada)} (INE)` : 'sin actualizar'}
          />
          <Cifra
            t="Precio con más valor esperado"
            n={montoCorto(optimo.oferta_clp)}
            nota={`${ptsPres(optimo.razon_sobre_presupuesto_actualizado)} del presupuesto · margen ${pct(optimo.margen_esperado_pct, 1)}`}
            destacada
          />
          <Cifra
            t="Margen si ganas"
            n={pct(mc.margen_esperado_pct, 1)}
            nota={`entre ${pct(mc.margen_p10_pct, 1)} y ${pct(mc.margen_p90_pct, 1)} (P10–P90)`}
          />
          <Cifra
            t="Riesgo de quedar desierta"
            n={pct(m7.probabilidad * 100, 1)}
            nota={`${m7.veces_tasa_base.toFixed(1).replace('.', ',')}× la tasa base · ${m7.nivel}`}
          />
        </div>

        <CurvaValor
          curva={res.curva_valor_esperado}
          actual={p.razon_oferta_sobre_actualizado}
          optimo={optimo.razon_sobre_presupuesto_actualizado}
          onElegir={(r) => fijar({ oferta_pct: r })}
        />
        <p className="nota">
          Valor esperado de ofertar cada precio: probabilidad de ganar × que no quede desierta × margen esperado, menos lo que cuesta preparar la oferta.
          Toca una barra para evaluar ese precio.
        </p>
      </section>

      <div className="ficha-grid">
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">Tus supuestos</h2>
          <div className="supuestos">
            <Deslizador
              t="Tu oferta" valor={sup.oferta_pct ?? p.razon_oferta_sobre_actualizado} min={0.85} max={1.2} paso={0.01}
              texto={(x) => `${ptsPres(x)} · ${montoCorto(p.presupuesto_actualizado_clp * x)}`}
              onCambio={(x) => fijar({ oferta_pct: x })}
            />
            <Deslizador
              t="Tu costo directo" valor={sup.costo_pct ?? 0.88} min={0.7} max={1} paso={0.01}
              texto={(x) => `${ptsPres(x)} del presupuesto`}
              onCambio={(x) => fijar({ costo_pct: x })}
            />
            <Deslizador
              t="Plazo de ejecución" valor={sup.plazo_meses ?? 12} min={3} max={36} paso={1}
              texto={(x) => `${x} meses`}
              onCambio={(x) => fijar({ plazo_meses: x })}
            />
            <Deslizador
              t="Competidores" valor={sup.competidores ?? p.n_competidores_esperados} min={1} max={15} paso={1}
              texto={(x) => `${x}${sup.competidores ? '' : ' (estimado)'}`}
              onCambio={(x) => fijar({ competidores: x })}
            />
            <div className="supuesto supuesto--fila">
              <span>Contrato</span>
              <div className="segmentos" role="group" aria-label="Tipo de contrato">
                {(['suma_alzada', 'precios_unitarios'] as const).map((c) => (
                  <button key={c} type="button" aria-pressed={sup.tipo_contrato === c} onClick={() => fijar({ tipo_contrato: c })}>
                    {c === 'suma_alzada' ? 'Suma alzada' : 'Precios unitarios'}
                  </button>
                ))}
              </div>
            </div>
            <label className="supuesto supuesto--fila supuesto--check">
              <span>Reajuste polinómico en las bases</span>
              <input type="checkbox" checked={!!sup.reajuste} onChange={(e) => fijar({ reajuste: e.target.checked })} />
            </label>
          </div>
        </section>

        <div className="columna">
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">Qué mueve tu margen</h2>
            <Tornado items={mc.tornado_spearman} />
            <p className="nota">Qué tanto explica cada factor la variación del margen en los {p.n_iteraciones.toLocaleString('es-CL')} escenarios. Las alzas usan series reales del INE desde 2019.</p>
          </section>

          <details className="tarjeta vidrio limites">
            <summary>Límites del modelo</summary>
            <ul>
              <li>El riesgo de desierta es un <b>semáforo, no una predicción</b>: el modelo distingue débilmente (ROC-AUC 0,64) y la tasa base es cercana a 1 %.</li>
              {!m7.unidad_conocida && <li>Esta unidad de compra no está en el historial: se usó la tasa base.</li>}
              {res.advertencias.map((a) => <li key={a}>{a}</li>)}
            </ul>
          </details>
        </div>
      </div>
    </div>
  )
}

function mes(iso: string) {
  const [a, m] = iso.split('-')
  return `${['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'][Number(m) - 1]} ${a}`
}

function Cifra({ t, n, nota, destacada }: { t: string; n: string; nota: string; destacada?: boolean }) {
  return (
    <div className={`riesgo__cifra${destacada ? ' riesgo__cifra--destacada' : ''}`}>
      <span className="riesgo__cifra-t">{t}</span>
      <span className="riesgo__cifra-n">{n}</span>
      <span className="nota">{nota}</span>
    </div>
  )
}

function Deslizador({ t, valor, min, max, paso, texto, onCambio }: {
  t: string; valor: number; min: number; max: number; paso: number; texto: (x: number) => string; onCambio: (x: number) => void
}) {
  return (
    <label className="supuesto">
      <span className="supuesto__cab"><span>{t}</span><b>{texto(valor)}</b></span>
      <input type="range" min={min} max={max} step={paso} value={valor} onChange={(e) => onCambio(Number(e.target.value))} />
    </label>
  )
}

/** Barras de valor esperado por precio ofertado. Un solo eje: pesos. */
function CurvaValor({ curva, actual, optimo, onElegir }: { curva: PuntoCurva[]; actual: number; optimo: number; onElegir: (r: number) => void }) {
  // Un solo eje lineal: el cero se ubica según cuánto sube y cuánto baja la curva.
  const sube = Math.max(0, ...curva.map((c) => c.valor_esperado_clp))
  const baja = Math.max(0, ...curva.map((c) => -c.valor_esperado_clp))
  const alto = 170
  const escala = alto / Math.max(sube + baja, 1)
  const cero = sube * escala
  return (
    <div className="curva-ve" role="list" aria-label="Valor esperado por precio ofertado">
      <div className="curva-ve__area" style={{ height: alto }}>
        <span className="curva-ve__cero" style={{ top: cero }} />
        {curva.map((c) => {
          const h = Math.abs(c.valor_esperado_clp) * escala
          const neg = c.valor_esperado_clp < 0
          const r = c.razon_sobre_presupuesto_actualizado
          const esActual = Math.abs(r - actual) < 0.0005
          const esOptimo = Math.abs(r - optimo) < 0.0005
          return (
            <button
              key={r}
              type="button"
              role="listitem"
              className={`curva-ve__col${esActual ? ' es-actual' : ''}${esOptimo ? ' es-optimo' : ''}`}
              onClick={() => onElegir(r)}
              aria-label={`Ofertar ${ptsPres(r)}: valor esperado ${montoCorto(c.valor_esperado_clp)}, ganas ${Math.round(c.prob_ganar_pct)} %, margen ${pct(c.margen_esperado_pct, 1)}`}
            >
              <span
                className={`curva-ve__barra${neg ? ' neg' : ''}`}
                style={neg ? { top: cero, height: Math.max(h, 2) } : { top: cero - Math.max(h, 2), height: Math.max(h, 2) }}
              />
              {esOptimo && !neg && <span className="curva-ve__valor" style={{ top: cero - Math.max(h, 2) - 20 }}>{montoCorto(c.valor_esperado_clp)}</span>}
              <span className="curva-ve__tip">
                <b>{montoCorto(c.valor_esperado_clp)}</b>
                <span>ganas {Math.round(c.prob_ganar_pct)} % · margen {pct(c.margen_esperado_pct, 1)}</span>
                <span>pierdes plata en {pct(c.prob_perdida_si_gana_pct)}</span>
              </span>
            </button>
          )
        })}
      </div>
      <div className="curva-ve__eje">
        {curva.map((c) => {
          const r = c.razon_sobre_presupuesto_actualizado
          return <span key={r} className={Math.abs(r - optimo) < 0.0005 ? 'es-optimo' : ''}>{ptsPres(r)}</span>
        })}
      </div>
    </div>
  )
}

function Tornado({ items }: { items: ResultadoRiesgo['monte_carlo_oferta']['tornado_spearman'] }) {
  const top = items.slice(0, 5)
  return (
    <ul className="tornado">
      {top.map((i) => (
        <li key={i.factor}>
          <span className="tornado__t">{i.descripcion}</span>
          <span className="tornado__barra"><span style={{ width: `${Math.min(1, i.impacto_absoluto) * 100}%` }} /></span>
          <span className="tornado__n mono">{i.impacto_absoluto.toFixed(2).replace('.', ',')}</span>
        </li>
      ))}
    </ul>
  )
}
