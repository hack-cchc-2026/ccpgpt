import { comparables, estadisticas, mercado, porCompetencia } from '../datos/mercado.ts'
import { capitalizar, fechaCorta, montoCorto, signoPct } from '../formato.ts'
import { Histograma } from '../ui/comunes.tsx'
import { Dispersion, Paletas } from '../ui/graficos.tsx'
import { useCaso } from '../ui/contexto.ts'

/** Presupuesto del caso frente a obras REALES adjudicadas en Mercado Público. */
export function Presupuesto() {
  const { perfil, licitacion } = useCaso()
  const { mediana, p25, p75, n, brechas, oferentesMediana, unOferente, tasaDesierta, obrasCerradas } = estadisticas
  const monto = licitacion.monto_estimado_clp
  const tipico = monto ? monto * (1 + mediana / 100) : null
  const unaDeCada = tasaDesierta > 0 ? Math.round(1 / tasaDesierta) : null

  const banda: [number, number] | undefined = monto ? [monto / 2, monto * 2] : undefined
  const parecidas = banda ? comparables.filter((c) => c.monto_estimado! >= banda[0] && c.monto_estimado! <= banda[1]) : []
  const medParecidas = parecidas.length ? [...parecidas.map((c) => c.brecha)].sort((a, b) => a - b)[Math.floor(parecidas.length / 2)] : null
  const [pocas, , muchas] = porCompetencia
  const salto = Math.abs(Math.round(muchas.valor) - Math.round(pocas.valor))

  if (n < 8) {
    return <p className="aviso">Todavía no hay suficientes obras adjudicadas en la muestra para comparar este presupuesto.</p>
  }

  return (
    <div className="ficha-grid">
      <div className="columna">
        <section className="tarjeta vidrio">
          <h2 className="tarjeta__t">{perfil === 'mandante' ? 'Qué esperar al licitar' : 'Cuánto ofertar'}</h2>
          <div className="cifra-grande">
            <span className="cifra-grande__n">{montoCorto(monto)}</span>
            <span className="tenue">presupuesto oficial</span>
          </div>
          {tipico && (
            <p className="texto">
              {perfil === 'mandante'
                ? <>Si las ofertas se comportan como el mercado, la adjudicación rondaría <b>{montoCorto(tipico)}</b>.</>
                : <>Las obras parecidas se adjudicaron cerca de <b>{montoCorto(tipico)}</b>. Una oferta sobre el presupuesto oficial casi nunca gana.</>}
              {' '}La mitad de las obras cerró entre {montoCorto(monto! * (1 + p25 / 100))} y {montoCorto(monto! * (1 + p75 / 100))}.
            </p>
          )}
          <Histograma valores={brechas} marca={mediana} etiquetaMarca={`mediana ${signoPct(mediana)}`} />
          <p className="nota">Diferencia entre lo adjudicado y lo estimado en {n} obras reales</p>
        </section>
      </div>

      <div className="columna">
        <section className="tarjeta vidrio">
          <dl className="indicadores-lista">
            <div>
              <dt>Diferencia típica al adjudicar</dt>
              <dd>{signoPct(mediana)}</dd>
              <span className="nota">mediana de {n} obras</span>
            </div>
            <div>
              <dt>Ofertas por obra</dt>
              <dd>{oferentesMediana}</dd>
              <span className="nota">{Math.round(unOferente * 100)} % recibe una sola oferta</span>
            </div>
            <div>
              <dt>Obras que quedan desiertas</dt>
              <dd>{Math.round(tasaDesierta * 100)} %</dd>
              <span className="nota">{unaDeCada ? `una de cada ${unaDeCada}` : 'ninguna'} de {obrasCerradas} cerradas</span>
            </div>
          </dl>
        </section>
        <p className="nota nota--fuente">
          {mercado.fuente}. Obras adjudicadas y desiertas entre el {fechaCorta(mercado.historia.desde)} y el {fechaCorta(mercado.historia.hasta)}.
          Se excluyen diferencias mayores a 70 %, que casi siempre son errores de carga. Muchos montos adjudicados se publican sin IVA y los estimados con IVA, así que la diferencia real puede ser menor.
        </p>
      </div>

      <section className="tarjeta vidrio">
        <h2 className="tarjeta__t">Obras de tamaño parecido</h2>
        <p className="texto">
          {parecidas.length >= 3 && banda
            ? <>Entre {montoCorto(banda[0])} y {montoCorto(banda[1])} se adjudicaron <b>{parecidas.length} obras</b>; su diferencia mediana fue <b>{signoPct(medParecidas!)}</b>{Math.abs(medParecidas! - mediana) >= 4 ? <>, {medParecidas! < mediana ? 'más' : 'menos'} que el {signoPct(mediana)} general</> : ', parecida a la general'}.</>
            : <>Hay pocas obras de este tamaño en la muestra; usa la referencia general de {signoPct(mediana)}.</>}
        </p>
        <Dispersion banda={banda} formatoX={montoCorto} puntos={comparables.map((c) => ({
          x: c.monto_estimado!, y: c.brecha, nombre: capitalizar(c.nombre),
          detalle: `${montoCorto(c.monto_estimado)} estimado → ${montoCorto(c.monto_adjudicado)} adjudicado`,
          destacado: !!banda && c.monto_estimado! >= banda[0] && c.monto_estimado! <= banda[1],
        }))} />
        <p className="nota">Cada punto es una obra: a la derecha las más caras, abajo las que se adjudicaron más bajo su estimado. La franja es la mitad y el doble de este presupuesto.</p>
      </section>

      <section className="tarjeta vidrio">
        <h2 className="tarjeta__t">Más competencia, precio más bajo</h2>
        <p className="texto">
          Las obras con 5 o más ofertas cerraron <b>{salto} puntos más abajo</b> que las que recibieron 1 o 2.{' '}
          {perfil === 'mandante'
            ? 'Cada requisito que deja empresas fuera, como una experiencia exigida de más, se paga en el precio.'
            : 'Si esperas muchos competidores, el margen para ganar se estrecha.'}
        </p>
        <Paletas filas={porCompetencia.map((g) => ({ etiqueta: g.etiqueta, valor: g.valor, nota: `${g.n} obras` }))} />
        <p className="nota">Diferencia mediana entre lo adjudicado y lo estimado. Muestra chica: tómalo como tendencia, no como regla.</p>
      </section>
    </div>
  )
}
