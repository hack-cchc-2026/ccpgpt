import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  api,
  type EntradaRiesgo,
  type FlujoCajaVan,
  type MatrizRiesgo,
  type PuntoCurva,
  type ResultadoRiesgo,
  type CruceApu,
  type SemaforoIntegrado,
  type SensibilidadArana,
  type SeveridadMatriz,
} from '../api.ts'
import { useMemoria } from '../ui/memoria.ts'
import { montoCorto } from '../formato.ts'
import { useCaso } from '../ui/contexto.ts'

/**
 * ¿Conviene ofertar? Motor híbrido: presupuesto al presente (INE IPMIC),
 * riesgo de desierta (logit M7 / O1), Monte Carlo del margen, gráfico de araña con
 * punto de quiebre, matriz de riesgo 3×3 y botón de informe determinista rápido.
 */

type Supuestos = Pick<
  EntradaRiesgo,
  'oferta_pct' | 'costo_pct' | 'plazo_meses' | 'tipo_contrato' | 'reajuste' | 'competidores' | 'exigencia_pct' | 'desfase_pago_meses' | 'usar_apu'
>

const VEREDICTO: Record<SemaforoIntegrado, { t: string; clase: string }> = {
  favorable: { t: 'Conviene ofertar', clase: 'ok' },
  cautela: { t: 'Ofertar con cautela', clase: 'media' },
  alto_riesgo: { t: 'Alto riesgo', clase: 'alta' },
}

const SEV_TEXTO: Record<SeveridadMatriz, string> = {
  critico: 'Crítico',
  alto: 'Alto',
  medio: 'Medio',
  bajo: 'Bajo',
}

const COLORES_ARANA = ['#2563eb', '#dc2626', '#d97706', '#0d9488', '#7c3aed', '#db2777', '#64748b']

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
  const [sup, setSup] = useMemoria<Supuestos>(`riesgo:supuestos:${base.codigo}`, {
    costo_pct: 0.88,
    plazo_meses: 12,
    tipo_contrato: 'suma_alzada',
    reajuste: false,
    exigencia_pct: 15,
    desfase_pago_meses: 1,
  })
  const [res, setRes] = useState<ResultadoRiesgo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [calculando, setCalculando] = useState(true)
  const [generandoInforme, setGenerandoInforme] = useState(false)
  const [avisoInforme, setAvisoInforme] = useState<string | null>(null)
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

  const abrirInforme = async (descargar = false) => {
    if (!res || generandoInforme) return
    setGenerandoInforme(true)
    setAvisoInforme(null)
    try {
      const inf = await api.generarInformeRiesgo({ ...base, ...sup, resultado: res })
      const blob = new Blob([inf.html], { type: 'text/html;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      if (descargar) {
        const a = document.createElement('a')
        a.href = url
        a.download = inf.archivo_sugerido
        document.body.appendChild(a)
        a.click()
        a.remove()
      } else {
        // sin «noopener» en las opciones: con él, window.open siempre devuelve null y además se descargaba el archivo
        const w = window.open(url, '_blank')
        if (w) w.opener = null
        else {
          const a = document.createElement('a')
          a.href = url
          a.download = inf.archivo_sugerido
          document.body.appendChild(a)
          a.click()
          a.remove()
        }
      }
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
      setAvisoInforme(`Informe listo (${inf.generado_ms.toFixed(0)} ms)`)
    } catch (e) {
      setAvisoInforme(e instanceof Error ? e.message : 'No se pudo generar el informe.')
    } finally {
      setGenerandoInforme(false)
    }
  }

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
        <p className="tenue">Simulando 3.000 escenarios de costos…</p>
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
  const o1 = res.desierta_brecha_o1
  const desiertaProb = o1?.disponible && o1.probabilidad !== null ? o1.probabilidad : m7.probabilidad
  const desiertaNota = o1?.disponible && o1.probabilidad !== null
    ? `O1 por brecha (${o1.nivel ?? '—'}) · M7: ${pct(m7.probabilidad * 100, 1)}`
    : `${m7.veces_tasa_base.toFixed(1).replace('.', ',')}× la tasa base · ${m7.nivel}`
  const fijar = (s: Partial<Supuestos>) => setSup((a) => ({ ...a, ...s }))

  return (
    <div className={`riesgo-bloque${calculando ? ' riesgo-bloque--calculando' : ''}`}>
      <section className="tarjeta vidrio riesgo" data-tour="riesgo">
        <div className="riesgo__cabeza">
          <h2 className="tarjeta__t">¿Conviene ofertar?</h2>
          <div className="riesgo__acciones" data-tour="riesgo-informe">
            <button
              type="button"
              className="btn btn--secondary riesgo__btn-informe"
              disabled={generandoInforme || calculando}
              onClick={() => abrirInforme(false)}
              title="Genera un informe HTML determinista listo para imprimir o guardar como PDF"
            >
              {generandoInforme ? 'Generando…' : 'Generar informe'}
            </button>
            <button
              type="button"
              className="btn btn--secondary riesgo__btn-informe"
              disabled={generandoInforme || calculando}
              onClick={() => abrirInforme(true)}
              title="Descargar archivo HTML del informe"
            >
              Descargar HTML
            </button>
            <span className={`veredicto veredicto--${v.clase}`}>{v.t}</span>
          </div>
        </div>
        {error && <p className="aviso aviso--caja" role="alert">No se pudo recalcular: {error} Las cifras de abajo son del cálculo anterior.</p>}
        {avisoInforme && <p className="nota riesgo__aviso-informe">{avisoInforme}</p>}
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
            n={pct(desiertaProb * 100, 1)}
            nota={desiertaNota}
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

      {res.flujo_caja_van && (
        <FlujoCajaVanBloque
          van={res.flujo_caja_van}
          onElegirExigencia={(tasa) => fijar({ exigencia_pct: tasa })}
        />
      )}

      {res.sensibilidad_arana && <GraficoArana arana={res.sensibilidad_arana} />}

      {res.matriz_riesgo && <MatrizRiesgoBloque matriz={res.matriz_riesgo} />}

      <div className="ficha-grid" data-tour="riesgo-supuestos">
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
            <Deslizador
              t="Exigencia del propietario (VAN)" valor={sup.exigencia_pct ?? 15} min={6} max={35} paso={1}
              texto={(x) => `${x} % anual`}
              onCambio={(x) => fijar({ exigencia_pct: x })}
            />
            <Deslizador
              t="Desfase cobro Estados de Pago" valor={sup.desfase_pago_meses ?? 1} min={0} max={4} paso={1}
              texto={(x) => (x === 0 ? 'Sin desfase' : `${x} ${x === 1 ? 'mes' : 'meses'}`)}
              onCambio={(x) => fijar({ desfase_pago_meses: x })}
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
          {res.cruce_apu && <CruceApuNota cruce={res.cruce_apu} usando={!!res.estructura_costos_aplicada?.usa_apu} alCambiar={(v) => fijar({ usar_apu: v })} />}
          {!res.cruce_apu && res.estructura_costos_aplicada?.motivo_sin_apu && (
            <p className="nota riesgo__costos-empresa">{res.estructura_costos_aplicada.motivo_sin_apu}</p>
          )}
          {res.estructura_costos_aplicada ? (
            <p className="nota riesgo__costos-empresa">
              <b>Con los costos de tu empresa:</b>{' '}
              {res.estructura_costos_aplicada.usa_apu ? <>costo según tus APU (el deslizador de costo no se usa)</> : <>costo directo {ptsPres(res.estructura_costos_aplicada.costo_directo_pct)}
              {res.estructura_costos_aplicada.gastos_generales_pct > 0 && <> + {pct(res.estructura_costos_aplicada.gastos_generales_pct, 1)} de gastos generales = costo total {ptsPres(res.estructura_costos_aplicada.costo_total_pct)} del presupuesto</>}</>}
              {res.estructura_costos_aplicada.peso_materiales != null && <> · materiales {ptsPres(res.estructura_costos_aplicada.peso_materiales)} del costo</>}
              {res.estructura_costos_aplicada.utilidad_pct != null && <> · margen meta {pct(res.estructura_costos_aplicada.utilidad_pct, 1)}</>}
              . <Link to="/costos">Editar costos</Link>
            </p>
          ) : (
            <p className="nota riesgo__costos-empresa">
              Costos supuestos (55 % materiales, sin gastos generales, margen meta 8 %). <Link to="/costos">Ingresa los de tu empresa</Link>.
            </p>
          )}
        </section>

        <div className="columna">
          <section className="tarjeta vidrio">
            <h2 className="tarjeta__t">Qué mueve tu margen</h2>
            <Tornado items={mc.tornado_spearman} />
            <p className="nota">Qué tanto explica cada factor la variación del margen en los {p.n_iteraciones.toLocaleString('es-CL')} escenarios. Las alzas usan series reales del INE desde 2019.</p>
            {res.reduccion_incertidumbre?.accion_mayor_reduccion && (
              <p className="nota riesgo__palanca-top">
                <b>Mayor reducción de riesgo:</b> {res.reduccion_incertidumbre.accion_mayor_reduccion.nombre} (achica P90–P10 en{' '}
                {pct(res.reduccion_incertidumbre.accion_mayor_reduccion.reduccion_amplitud_pct, 1)}).
              </p>
            )}
          </section>

          <details className="tarjeta vidrio limites">
            <summary>Límites del modelo</summary>
            <ul>
              <li>El riesgo de desierta M7 es un <b>semáforo, no una predicción</b>: distingue débilmente (ROC-AUC 0,64) y su tasa base es ~1 %. El modelo O1 por brecha aplica con alta confianza solo a obras MOP O1.</li>
              {!m7.unidad_conocida && <li>Esta unidad de compra no está en el historial: se usó la tasa base.</li>}
              {res.advertencias.map((a) => <li key={a}>{a}</li>)}
            </ul>
          </details>
        </div>
      </div>
    </div>
  )
}

/** Flujo de caja mensual proyectado (Curva S) y VAN según exigencia del propietario. */
function FlujoCajaVanBloque({
  van,
  onElegirExigencia,
}: {
  van: FlujoCajaVan
  onElegirExigencia: (tasa: number) => void
}) {
  const r = van.resumen
  const par = van.parametros
  const flujos = van.flujo_mensual
  if (!flujos.length) return null

  const w = 680
  const h = 235
  const ml = 62
  const mr = 18
  const mt = 18
  const mb = 34
  const pw = w - ml - mr
  const ph = h - mt - mb

  const vals = [
    ...flujos.map((f) => f.flujo_neto_clp),
    ...flujos.map((f) => f.caja_acumulada_clp),
    0,
  ]
  const yMin = Math.min(...vals)
  const yMax = Math.max(...vals)
  const rango = Math.max(1, yMax - yMin)
  const yPadMin = yMin - rango * 0.08
  const yPadMax = yMax + rango * 0.08

  const sy = (v: number) => mt + (1 - (v - yPadMin) / Math.max(1, yPadMax - yPadMin)) * ph
  const y0 = sy(0)
  const pasoX = pw / Math.max(1, flujos.length)
  const barW = Math.max(6, Math.min(24, pasoX * 0.56))
  const sxCenter = (idx: number) => ml + idx * pasoX + pasoX / 2

  const ptsAcum = flujos
    .map((f, idx) => `${sxCenter(idx).toFixed(1)},${sy(f.caja_acumulada_clp).toFixed(1)}`)
    .join(' ')

  return (
    <section className="tarjeta vidrio van-bloque" data-tour="riesgo-van">
      <div className="riesgo__cabeza">
        <div>
          <h2 className="tarjeta__t">Caja de flujos futuros y VAN</h2>
          <p className="nota arana__sub">
            Proyección mensual en Curva S ({par.plazo_obra_meses} meses de obra, cobro EDP a {par.desfase_pago_meses}{' '}
            {par.desfase_pago_meses === 1 ? 'mes' : 'meses'}, retención {pct(par.retencion_pct, 0)} devuelta al cierre) descontada a{' '}
            <b>{pct(par.tasa_exigencia_anual_pct, 1)} anual</b> ({pct(par.tasa_mensual_equivalente_pct, 2)} mensual).
          </p>
        </div>
        <span className={`veredicto veredicto--${r.crea_valor_esperado ? 'ok' : 'alta'}`}>
          {r.crea_valor_esperado ? 'VAN esperado positivo' : 'VAN esperado negativo'}
        </span>
      </div>

      <div className="riesgo__cifras">
        <Cifra
          t="VAN esperado (Monte Carlo)"
          n={montoCorto(r.van_esperado_clp)}
          nota={`P10–P90: ${montoCorto(r.van_p10_clp)} a ${montoCorto(r.van_p90_clp)}`}
          destacada
        />
        <Cifra
          t="Prob. de VAN negativo"
          n={pct(r.prob_van_negativo_pct, 1)}
          nota={`VAN base sin shocks: ${montoCorto(r.van_base_clp)}`}
        />
        <Cifra
          t="Capital de trabajo máx."
          n={montoCorto(r.capital_trabajo_max_clp)}
          nota={`Pico en mes ${r.mes_mayor_exposicion}${r.mes_recuperacion_caja !== null ? ` · recupera en mes ${r.mes_recuperacion_caja}` : ' · no recupera caja'}`}
        />
        <Cifra
          t="Exigencia máx. (TIR base)"
          n={r.tir_anual_base_pct !== null ? pct(r.tir_anual_base_pct, 1) : 'N/A'}
          nota="Tasa anual donde VAN base = 0"
        />
      </div>

      <div className="arana__svg-wrap">
        <svg viewBox={`0 0 ${w} ${h}`} className="arana__svg" role="img" aria-label="Flujo de caja mensual y caja acumulada">
          <line x1={ml} y1={y0} x2={ml + pw} y2={y0} className="arana__linea-cero" />
          <text x={ml - 8} y={y0 + 4} textAnchor="end" className="arana__tick arana__tick--cero">$0</text>
          <text x={ml - 8} y={mt + 8} textAnchor="end" className="arana__tick">{montoCorto(yPadMax)}</text>
          <text x={ml - 8} y={mt + ph} textAnchor="end" className="arana__tick">{montoCorto(yPadMin)}</text>

          {flujos.map((f, idx) => {
            const cx = sxCenter(idx)
            const yVal = sy(f.flujo_neto_clp)
            const top = Math.min(y0, yVal)
            const height = Math.max(2, Math.abs(yVal - y0))
            const pos = f.flujo_neto_clp >= 0
            const mostrarEtq = flujos.length <= 16 || idx === 0 || idx === flujos.length - 1 || idx % 2 === 0
            return (
              <g key={f.mes}>
                <rect
                  x={cx - barW / 2}
                  y={top}
                  width={barW}
                  height={height}
                  rx={3}
                  className={pos ? 'van__bar-pos' : 'van__bar-neg'}
                >
                  <title>{`Mes ${f.mes}: flujo neto ${montoCorto(f.flujo_neto_clp)} · caja acumulada ${montoCorto(f.caja_acumulada_clp)} · VP ${montoCorto(f.flujo_descontado_clp)}`}</title>
                </rect>
                {mostrarEtq && (
                  <text x={cx} y={mt + ph + 16} textAnchor="middle" className="arana__tick">M{f.mes}</text>
                )}
              </g>
            )
          })}

          <polyline fill="none" points={ptsAcum} className="van__linea-acum" />
          {flujos.map((f, idx) => (
            <circle key={f.mes} cx={sxCenter(idx)} cy={sy(f.caja_acumulada_clp)} r={2.8} className="van__punto-acum">
              <title>{`Mes ${f.mes} — Caja acumulada: ${montoCorto(f.caja_acumulada_clp)}`}</title>
            </circle>
          ))}
        </svg>
      </div>
      <div className="van__leyenda">
        <span><i className="van__sw van__sw--pos" /> Flujo mensual positivo</span>
        <span><i className="van__sw van__sw--neg" /> Flujo mensual negativo</span>
        <span><i className="van__sw van__sw--acum" /> Caja acumulada</span>
      </div>

      <h3 className="van__subt">Sensibilidad del VAN según exigencia del propietario</h3>
      <div className="van__exig-grid">
        {van.sensibilidad_exigencia.map((s) => (
          <button
            key={s.tasa_exigencia_anual_pct}
            type="button"
            className={`van__exig-card${s.es_actual ? ' es-actual' : ''}${s.crea_valor ? '' : ' es-neg'}`}
            onClick={() => onElegirExigencia(Math.round(s.tasa_exigencia_anual_pct))}
            title={`Aplicar exigencia de ${pct(s.tasa_exigencia_anual_pct, 1)} anual`}
          >
            <span className="mono van__exig-tasa">{pct(s.tasa_exigencia_anual_pct, 0)} anual</span>
            <strong className="mono">{montoCorto(s.van_esperado_clp)}</strong>
            <span className="nota">Base: {montoCorto(s.van_base_clp)}</span>
          </button>
        ))}
      </div>

      <details className="limites van__detalle">
        <summary>Ver tabla de flujo de caja mes a mes ({flujos.length} períodos)</summary>
        <div className="arana__tabla-wrap">
          <table className="arana__tabla">
            <thead>
              <tr>
                <th className="num">Mes</th>
                <th className="num">Avance S</th>
                <th className="num">Ingresos EDP + Ret.</th>
                <th className="num">Egresos</th>
                <th className="num">Flujo neto</th>
                <th className="num">Caja acumulada</th>
                <th className="num">Flujo descontado</th>
              </tr>
            </thead>
            <tbody>
              {flujos.map((f) => (
                <tr key={f.mes}>
                  <td className="num mono">M{f.mes}</td>
                  <td className="num mono">{pct(f.avance_curva_s_pct, 1)}</td>
                  <td className="num mono">{montoCorto(f.ingresos_edp_clp + f.retencion_devuelta_clp)}</td>
                  <td className="num mono">{montoCorto(f.egresos_clp)}</td>
                  <td className="num mono"><b>{montoCorto(f.flujo_neto_clp)}</b></td>
                  <td className="num mono">{montoCorto(f.caja_acumulada_clp)}</td>
                  <td className="num mono">{montoCorto(f.flujo_descontado_clp)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}

/** Gráfico de araña (sensibilidad univariada) + tabla de puntos de quiebre (margen = 0 %). */
function GraficoArana({ arana }: { arana: SensibilidadArana }) {
  const [activa, setActiva] = useState<string | null>(null)
  const vars = arana.variables
  const xs = arana.variaciones_pct
  if (!vars.length || !xs.length) return null

  const w = 680
  const h = 290
  const ml = 54
  const mr = 20
  const mt = 18
  const mb = 38
  const pw = w - ml - mr
  const ph = h - mt - mb

  const xMin = Math.min(...xs)
  const xMax = Math.max(...xs)
  const todosY = [...vars.flatMap((v) => v.puntos.map((pt) => pt.margen_pct)), 0]
  let yMin = Math.min(...todosY) - 2
  let yMax = Math.max(...todosY) + 2
  if (yMax - yMin < 8) {
    const mid = (yMin + yMax) / 2
    yMin = mid - 4
    yMax = mid + 4
  }

  const sx = (x: number) => ml + ((x - xMin) / Math.max(1e-6, xMax - xMin)) * pw
  const sy = (y: number) => mt + (1 - (y - yMin) / Math.max(1e-6, yMax - yMin)) * ph
  const y0 = sy(0)

  const pasoY = yMax - yMin <= 35 ? 5 : 10
  const ticksY: number[] = []
  for (let y = Math.floor(yMin / pasoY) * pasoY; y <= yMax + 0.01; y += pasoY) {
    if (y >= yMin && y <= yMax) ticksY.push(y)
  }

  return (
    <section className="tarjeta vidrio arana" data-tour="riesgo-arana">
      <div className="riesgo__cabeza">
        <div>
          <h2 className="tarjeta__t">Gráfico de araña y punto de quiebre</h2>
          <p className="nota arana__sub">
            Muestra cómo cae tu margen si cada variable sube por separado (−20 % a +40 %) y el alza exacta donde tu margen llega a <b>0 % (pérdida)</b>.
          </p>
        </div>
        {arana.alertas_alza_30pct.length > 0 && (
          <span className="veredicto veredicto--alta">
            {arana.alertas_alza_30pct.length} {arana.alertas_alza_30pct.length === 1 ? 'variable entra' : 'variables entran'} en pérdida con +30 %
          </span>
        )}
      </div>

      <div className="arana__svg-wrap">
        <svg viewBox={`0 0 ${w} ${h}`} className="arana__svg" role="img" aria-label="Gráfico de araña de sensibilidad de margen">
          {y0 >= mt && y0 <= mt + ph && (
            <rect x={ml} y={y0} width={pw} height={Math.max(0, mt + ph - y0)} className="arana__zona-perdida" />
          )}

          {ticksY.map((yt) => {
            const yy = sy(yt)
            const esCero = Math.abs(yt) < 1e-6
            return (
              <g key={yt}>
                <line
                  x1={ml} y1={yy} x2={ml + pw} y2={yy}
                  className={esCero ? 'arana__linea-cero' : 'arana__grilla'}
                />
                <text x={ml - 8} y={yy + 4} textAnchor="end" className={esCero ? 'arana__tick arana__tick--cero' : 'arana__tick'}>
                  {yt}%
                </text>
              </g>
            )
          })}

          {xs.map((dv) => {
            const xx = sx(dv)
            const esBase = Math.abs(dv) < 1e-6
            const es30 = Math.abs(dv - 30) < 1e-6
            return (
              <g key={dv}>
                <line
                  x1={xx} y1={mt} x2={xx} y2={mt + ph}
                  className={esBase ? 'arana__ref-base' : es30 ? 'arana__ref-30' : 'arana__grilla-v'}
                />
                <text x={xx} y={mt + ph + 16} textAnchor="middle" className={es30 ? 'arana__tick arana__tick--30' : 'arana__tick'}>
                  {dv > 0 ? `+${dv}%` : `${dv}%`}
                </text>
              </g>
            )
          })}

          <text x={ml + pw / 2} y={h - 4} textAnchor="middle" className="arana__eje-lbl">
            Variación respecto al costo base (%)
          </text>
          {y0 >= mt && y0 <= mt + ph && (
            <text x={ml + pw - 4} y={y0 - 5} textAnchor="end" className="arana__quiebre-lbl">
              Quiebre (margen 0 %)
            </text>
          )}

          {vars.map((v, idx) => {
            const color = COLORES_ARANA[idx % COLORES_ARANA.length]
            const atenuada = activa !== null && activa !== v.id
            const pts = v.puntos.map((pt) => `${sx(pt.variacion_pct).toFixed(1)},${sy(pt.margen_pct).toFixed(1)}`).join(' ')
            const q = v.quiebre_margen_cero_pct
            const mostrarQuiebre = q >= xMin && q <= xMax && y0 >= mt && y0 <= mt + ph
            return (
              <g
                key={v.id}
                style={{ opacity: atenuada ? 0.18 : 1, transition: 'opacity 150ms ease' }}
                onMouseEnter={() => setActiva(v.id)}
                onMouseLeave={() => setActiva(null)}
              >
                <polyline fill="none" stroke={color} strokeWidth={activa === v.id ? 3 : 2.1} points={pts} />
                {v.puntos.map((pt) => (
                  <circle key={pt.variacion_pct} cx={sx(pt.variacion_pct)} cy={sy(pt.margen_pct)} r={activa === v.id ? 3.8 : 2.8} fill={color}>
                    <title>{`${v.nombre} (${pt.variacion_pct > 0 ? '+' : ''}${pt.variacion_pct}%): margen ${pct(pt.margen_pct, 1)} (${montoCorto(pt.margen_clp)})`}</title>
                  </circle>
                ))}
                {mostrarQuiebre && (
                  <circle cx={sx(q)} cy={y0} r={4.6} fill="var(--bg)" stroke={color} strokeWidth={2.2}>
                    <title>{`Punto de quiebre ${v.nombre}: +${q.toFixed(1).replace('.', ',')}% deja el margen en 0%`}</title>
                  </circle>
                )}
              </g>
            )
          })}
        </svg>
      </div>

      <div className="arana__leyenda">
        {vars.map((v, idx) => {
          const color = COLORES_ARANA[idx % COLORES_ARANA.length]
          return (
            <button
              key={v.id}
              type="button"
              className={`arana__chip${activa === v.id ? ' es-activa' : ''}`}
              onMouseEnter={() => setActiva(v.id)}
              onMouseLeave={() => setActiva(null)}
              onClick={() => setActiva((a) => (a === v.id ? null : v.id))}
            >
              <i style={{ background: color }} />
              <span>{v.nombre}</span>
            </button>
          )
        })}
      </div>

      <div className="arana__tabla-wrap">
        <table className="arana__tabla">
          <thead>
            <tr>
              <th>Variable y acción preventiva</th>
              <th className="num">Peso costo</th>
              <th className="num">Quiebre (margen 0 %)</th>
              <th className="num">Margen en +30 %</th>
              <th>En +30 %</th>
            </tr>
          </thead>
          <tbody>
            {vars.map((v, idx) => {
              const color = COLORES_ARANA[idx % COLORES_ARANA.length]
              return (
                <tr
                  key={v.id}
                  className={activa === v.id ? 'es-activa' : ''}
                  onMouseEnter={() => setActiva(v.id)}
                  onMouseLeave={() => setActiva(null)}
                >
                  <td>
                    <span className="arana__dot" style={{ background: color }} />
                    <b>{v.nombre}</b>
                    <span className="arana__accion">{v.accion_sugerida}</span>
                  </td>
                  <td className="num mono">{pct(v.peso_efectivo_costo_pct, 1)}</td>
                  <td className="num mono">
                    <b>{v.quiebre_texto}</b>
                    {v.quiebre_van_cero_pct !== undefined && v.quiebre_van_cero_pct !== null && (
                      <span className="arana__accion">
                        VAN = 0: {v.quiebre_van_cero_pct > 0 ? '+' : ''}{pct(v.quiebre_van_cero_pct, 1)}
                      </span>
                    )}
                  </td>
                  <td className="num mono">
                    {pct(v.margen_en_mas_30_pct, 1)}
                    <span className="arana__accion">{montoCorto(v.margen_en_mas_30_clp)}</span>
                  </td>
                  <td>
                    <span className={`m-pill m-pill--${v.pierde_si_sube_30pct ? 'critico' : 'bajo'}`}>
                      {v.pierde_si_sube_30pct ? 'Pérdida' : 'Resiste'}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** Matriz de riesgo 3×3 (Probabilidad × Impacto P90) + ranking con mitigaciones. */
function MatrizRiesgoBloque({ matriz }: { matriz: MatrizRiesgo }) {
  const [seleccionado, setSeleccionado] = useState<string | null>(null)
  const porId = useMemo(() => new Map(matriz.riesgos.map((r) => [r.id, r])), [matriz.riesgos])

  const filasProb: { k: 'alta' | 'media' | 'baja'; t: string; sub: string }[] = [
    { k: 'alta', t: 'Alta', sub: '≥ 40 %' },
    { k: 'media', t: 'Media', sub: '15–40 %' },
    { k: 'baja', t: 'Baja', sub: '< 15 %' },
  ]
  const colsImp: { k: 'bajo' | 'medio' | 'alto'; t: string; sub: string }[] = [
    { k: 'bajo', t: 'Impacto bajo', sub: '< 2 pp' },
    { k: 'medio', t: 'Impacto medio', sub: '2–6 pp' },
    { k: 'alto', t: 'Impacto alto', sub: '≥ 6 pp' },
  ]
  const sevCelda = (p: 'alta' | 'media' | 'baja', i: 'bajo' | 'medio' | 'alto'): SeveridadMatriz => {
    const ps = p === 'alta' ? 3 : p === 'media' ? 2 : 1
    const is = i === 'alto' ? 3 : i === 'medio' ? 2 : 1
    const prod = ps * is
    if (prod >= 9) return 'critico'
    if (prod >= 6) return 'alto'
    if (prod >= 3) return 'medio'
    return 'bajo'
  }
  const etiquetaCorta = (nombre: string) => nombre.split(':')[0].replace(/\s*\([^)]*\)/g, '').slice(0, 34)

  const puntaje = matriz.resumen.puntaje_riesgo_total_0_100
  const clasePuntaje = puntaje >= 60 ? 'alta' : puntaje >= 35 ? 'media' : 'ok'

  return (
    <section className="tarjeta vidrio matriz-riesgo" data-tour="riesgo-matriz">
      <div className="riesgo__cabeza">
        <div>
          <h2 className="tarjeta__t">Matriz de riesgo (Probabilidad × Impacto P90)</h2>
          <p className="nota arana__sub">
            Cruza probabilidad e impacto del percentil 90 sobre tu margen y en pesos. Riesgo principal: <b>{matriz.resumen.riesgo_principal.nombre}</b>.
          </p>
        </div>
        <span className={`veredicto veredicto--${clasePuntaje}`}>Puntaje {puntaje} / 100</span>
      </div>

      <div className="m3-grid-wrap">
        <div className="m3-grid" role="grid" aria-label="Matriz de riesgo 3 por 3">
          <div className="m3-corner">Prob. \ Imp.</div>
          {colsImp.map((c) => (
            <div key={c.k} className="m3-col-h">
              <b>{c.t}</b>
              <span>{c.sub}</span>
            </div>
          ))}
          {filasProb.map((f) => (
            <div key={f.k} className="m3-row-group" role="row">
              <div className="m3-row-h">
                <b>{f.t}</b>
                <span>{f.sub}</span>
              </div>
              {colsImp.map((c) => {
                const ids = matriz.celdas_3x3[f.k]?.[c.k] ?? []
                const sev = sevCelda(f.k, c.k)
                return (
                  <div key={c.k} className={`m3-cell m3-cell--${sev}`} role="gridcell">
                    {ids.length === 0 ? (
                      <span className="m3-vacio">—</span>
                    ) : (
                      ids.map((rid) => {
                        const item = porId.get(rid)
                        if (!item) return null
                        return (
                          <button
                            key={rid}
                            type="button"
                            className={`m3-chip${seleccionado === rid ? ' es-activo' : ''}`}
                            onClick={() => setSeleccionado((s) => (s === rid ? null : rid))}
                            title={`${item.nombre} · Prob ${pct(item.probabilidad_pct, 1)} · Impacto P90 ${pct(item.impacto_p90_margen_pp, 1)}`}
                          >
                            {etiquetaCorta(item.nombre)}
                          </button>
                        )
                      })
                    )}
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      </div>

      <div className="arana__tabla-wrap">
        <table className="arana__tabla">
          <thead>
            <tr>
              <th>Severidad</th>
              <th>Riesgo y factor dominante</th>
              <th className="num">Prob.</th>
              <th className="num">Impacto P90</th>
              <th>Mitigación</th>
            </tr>
          </thead>
          <tbody>
            {matriz.riesgos.map((r) => (
              <tr
                key={r.id}
                className={seleccionado === r.id ? 'es-activa' : ''}
                onClick={() => setSeleccionado((s) => (s === r.id ? null : r.id))}
              >
                <td>
                  <span className={`m-pill m-pill--${r.severidad}`}>{SEV_TEXTO[r.severidad]}</span>
                </td>
                <td>
                  <b>{r.nombre}</b>
                  <span className="arana__accion">{r.factor_dominante}</span>
                </td>
                <td className="num mono">{pct(r.probabilidad_pct, 1)}</td>
                <td className="num mono">
                  {pct(r.impacto_p90_margen_pp, 1)}
                  <span className="arana__accion">{montoCorto(r.impacto_p90_clp)}</span>
                </td>
                <td className="m3-mit">{r.mitigacion}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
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

/** Cruce de los APU de la empresa con el itemizado oficial actualizado. */
function CruceApuNota({ cruce, usando, alCambiar }: { cruce: CruceApu; usando: boolean; alCambiar: (v: boolean) => void }) {
  const r = cruce.resumen
  const pctPres = (n?: number) => (n == null || !r.presupuesto_oficial_actualizado_clp ? '—' : ptsPres(n / r.presupuesto_oficial_actualizado_clp))
  const faltan = cruce.partidas_que_no_cubren_costo ?? []
  return (
    <div className="riesgo__costos-empresa riesgo__apu">
      <label className="supuesto supuesto--fila supuesto--check">
        <span>Usar mis APU como costo (en vez del deslizador)</span>
        <input type="checkbox" checked={usando} onChange={(e) => alCambiar(e.target.checked)} />
      </label>
      <p className="nota">
        <b>Tus APU vs el itemizado:</b> {cruce.partidas_cruzadas} partida{cruce.partidas_cruzadas === 1 ? '' : 's'} cruzada{cruce.partidas_cruzadas === 1 ? '' : 's'},
        cubren el {ptsPres(r.cobertura_itemizado_con_apu ?? 0)} del presupuesto.
        {r.costo_total_empresa_clp != null && <> Costo total {montoCorto(r.costo_total_empresa_clp)} ({pctPres(r.costo_total_empresa_clp)} del presupuesto).</>}
        {r.precio_minimo_con_utilidad_clp != null && <> Precio mínimo con tu utilidad {montoCorto(r.precio_minimo_con_utilidad_clp)}.</>}
      </p>
      {faltan.length > 0 && (
        <p className="nota">
          <b>No cubren tu costo + GG:</b>{' '}
          {faltan.slice(0, 5).map((f) => `${f.codigo} ${f.descripcion ?? ''} (faltan ${montoCorto(f.deficit_clp)})`).join(' · ')}
        </p>
      )}
      {(cruce.avisos ?? []).slice(0, 2).map((a, i) => <p key={i} className="nota">{a}</p>)}
    </div>
  )
}
