import { estadisticas, mercado } from '../datos/mercado.ts'
import { fechaCorta, montoCorto, signoPct } from '../formato.ts'
import { Histograma } from '../ui/comunes.tsx'
import { useCaso } from '../ui/contexto.ts'

/** Presupuesto del caso frente a obras REALES adjudicadas en Mercado Público. */
export function Presupuesto() {
  const { perfil, licitacion } = useCaso()
  const { mediana, p25, p75, n, brechas, oferentesMediana, unOferente, tasaDesierta, obrasCerradas } = estadisticas
  const monto = licitacion.monto_estimado_clp
  const tipico = monto ? monto * (1 + mediana / 100) : null
  const unaDeCada = tasaDesierta > 0 ? Math.round(1 / tasaDesierta) : null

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
    </div>
  )
}
