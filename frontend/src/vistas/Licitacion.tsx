import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { buscarFicha, distribucionOferentes, estadisticas, mercado, type FichaMP } from '../datos/mercado.ts'
import { capitalizar, diasHasta, nombrePropio, fechaCorta, montoCorto, signoPct, TIPO_LICITACION } from '../formato.ts'
import { Histograma } from '../ui/comunes.tsx'
import { Columnas, Tira } from '../ui/graficos.tsx'
import { AnalisisRiesgo } from './Riesgo.tsx'

const urlMercado = (codigo: string) =>
  `https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idlicitacion=${encodeURIComponent(codigo)}`

/** Ficha de una licitación REAL de Mercado Público: lo que un ofertante necesita para decidir si mira las bases. */
export function FichaLicitacion() {
  const { codigo = '' } = useParams()
  const f = buscarFicha(codigo)
  const base = useMemo(() => f && ({
    codigo: f.codigo, monto: f.monto_estimado, moneda: f.moneda, organismo: f.organismo,
    nombre: f.nombre, publicacion: f.fechas.publicacion,
  }), [f])
  if (!f || !base) return <p className="tenue">Esta licitación no está en la muestra descargada.</p>

  return (
    <>
      <section className="encabezado encabezado--caso">
        <div>
          <Link to="/" className="volver">← Oportunidades</Link>
          <h1>{capitalizar(f.nombre)}</h1>
          <p>
            <span className="mono">{f.codigo}</span> · {nombrePropio(f.organismo)}
            {f.comuna && ` · ${f.comuna}`}{f.region && `, ${f.region}`}
          </p>
        </div>
        <a className="btn btn--secondary btn--sm" href={urlMercado(f.codigo)} target="_blank" rel="noreferrer">Ver en Mercado Público ↗</a>
      </section>

      <div className="ficha-grid">
        <div className="columna">
          <Calendario f={f} />
          <Competencia f={f} />
          {f.descripcion && (
            <section className="tarjeta vidrio">
              <h2 className="tarjeta__t">Qué se contrata</h2>
              <p className="texto">{f.descripcion}</p>
            </section>
          )}
        </div>
        <div className="columna">
          <Precio f={f} />
          <Datos f={f} />
          <section className="aviso aviso--caja">
            <b>El agente aún no revisó esta licitación.</b> Para hacerlo necesita las bases, las especificaciones y el
            itemizado, que están en los anexos de la ficha de Mercado Público.
          </section>
        </div>
      </div>

      <AnalisisRiesgo base={base} />
    </>
  )
}

function Calendario({ f }: { f: FichaMP }) {
  const hitos = [
    { t: 'Publicación', d: f.fechas.publicacion },
    { t: 'Visita a terreno', d: f.fechas.visita_terreno },
    { t: 'Cierre de preguntas', d: f.fechas.preguntas_fin },
    { t: 'Respuestas del foro', d: f.fechas.respuestas },
    { t: 'Cierre de ofertas', d: f.fechas.cierre, clave: true },
    { t: 'Adjudicación estimada', d: f.fechas.adjudicacion_estimada },
  ].filter((h): h is { t: string; d: string; clave?: boolean } => !!h.d)
    .sort((a, b) => a.d.localeCompare(b.d))
  const proximo = hitos.find((h) => diasHasta(h.d) >= 0)

  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Calendario</h2>
      {proximo && (
        <p className="calendario__proximo">
          {proximo.t} <b>{diasHasta(proximo.d) === 0 ? 'hoy' : `en ${diasHasta(proximo.d)} ${diasHasta(proximo.d) === 1 ? 'día' : 'días'}`}</b>
        </p>
      )}
      <ol className="calendario">
        {hitos.map((h) => {
          const pasado = diasHasta(h.d) < 0
          return (
            <li key={h.t} className={`hito ${pasado ? 'hito--pasado' : ''} ${h === proximo ? 'hito--proximo' : ''} ${h.clave ? 'hito--clave' : ''}`}>
              <span className="hito__punto" />
              <span className="hito__t">{h.t}</span>
              <span className="hito__d mono">{fechaCorta(h.d, h.clave)}</span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

/** Qué tan grande es esta obra entre las abiertas y cuánta competencia suele haber. */
function Competencia({ f }: { f: FichaMP }) {
  const monto = f.moneda === 'CLP' ? f.monto_estimado : null
  const otras = mercado.abiertas.filter((o) => o.codigo !== f.codigo && o.moneda === 'CLP' && o.monto_estimado)
  const bajo = monto ? otras.filter((o) => o.monto_estimado! < monto).length : 0
  const pct = otras.length ? Math.round((bajo / otras.length) * 100) : 0
  const { oferentesMediana, unOferente } = estadisticas
  const iMediana = distribucionOferentes.findIndex((d) => d.etiqueta === String(oferentesMediana))
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Tamaño y competencia</h2>
      {monto && otras.length >= 5 && (
        <>
          <p className="texto">
            {pct >= 50 ? <>Es más grande que <b>{pct} %</b> de las obras abiertas de la muestra.</> : <>Es más chica que <b>{100 - pct} %</b> de las obras abiertas de la muestra.</>}
          </p>
          <Tira contexto={otras.map((o) => ({ valor: o.monto_estimado!, nombre: capitalizar(o.nombre) }))}
            destacados={[{ valor: monto, nombre: capitalizar(f.nombre), etiqueta: `esta obra · ${montoCorto(monto)}` }]} formato={montoCorto} />
        </>
      )}
      <p className="texto">
        En las obras adjudicadas hace poco, la mitad recibió <b>{oferentesMediana} ofertas o menos</b>
        {unOferente > 0 && <> y {Math.round(unOferente * 100)} % recibió una sola</>}. Espera competir con unas {Math.max(1, oferentesMediana - 1)} o {oferentesMediana} empresas.
      </p>
      <Columnas datos={distribucionOferentes} destacada={iMediana >= 0 ? iMediana : undefined}
        unidad={(d) => `${d.n} obras recibieron ${d.etiqueta === '10+' ? '10 o más' : d.etiqueta} ${d.etiqueta === '1' ? 'oferta' : 'ofertas'}`} />
      <p className="nota">Ofertas recibidas por obra · {distribucionOferentes.reduce((s, d) => s + d.n, 0)} obras adjudicadas</p>
    </section>
  )
}

function Precio({ f }: { f: FichaMP }) {
  const { mediana, p25, p75, n, brechas } = estadisticas
  const monto = f.moneda === 'CLP' ? f.monto_estimado : null
  return (
    <section className="tarjeta vidrio">
      <h2 className="tarjeta__t">Precio</h2>
      <div className="cifra-grande">
        <span className="cifra-grande__n">{monto ? montoCorto(monto) : 'No publicado'}</span>
        <span className="tenue">monto estimado por el mandante{f.moneda && f.moneda !== 'CLP' ? ` (${f.moneda})` : ''}</span>
      </div>
      {n >= 8 && (
        <>
          <p className="texto">
            Las obras adjudicadas en las últimas semanas cerraron en <b>{signoPct(mediana)}</b> respecto de su estimado
            (la mitad entre {signoPct(p25)} y {signoPct(p75)}).
            {monto && <> Una oferta típica para esta obra rondaría <b>{montoCorto(monto * (1 + mediana / 100))}</b>.</>}
          </p>
          <Histograma valores={brechas} marca={mediana} etiquetaMarca={`mediana ${signoPct(mediana)}`} />
          <p className="nota">{n} obras adjudicadas en Mercado Público · {fechaCorta(mercado.historia.desde)} a {fechaCorta(mercado.historia.hasta)}. Lo adjudicado suele publicarse sin IVA, así que la diferencia real puede ser menor.</p>
        </>
      )}
    </section>
  )
}

function Datos({ f }: { f: FichaMP }) {
  const reclamos = mercado.abiertas.map((x) => x.reclamos_organismo).filter((r): r is number => r != null).sort((a, b) => a - b)
  const medianaReclamos = reclamos[Math.floor(reclamos.length / 2)] ?? null
  const filas: [string, string | null][] = [
    ['Plazo de ejecución', f.plazo ? `${f.plazo.valor} ${f.plazo.unidad ?? ''}`.trim() : null],
    ['Tipo', f.tipo ? (TIPO_LICITACION[f.tipo] ?? f.tipo) : null],
    ['Financiamiento', f.financiamiento ? nombrePropio(f.financiamiento) : null],
    ['Subcontratación', f.subcontratacion ? 'Permitida' : 'No permitida'],
    ['Reclamos contra el organismo', f.reclamos_organismo != null
      ? `${f.reclamos_organismo}${medianaReclamos != null ? (f.reclamos_organismo > medianaReclamos * 2 ? ' · bastante sobre lo habitual' : f.reclamos_organismo < medianaReclamos / 2 ? ' · bajo lo habitual' : ' · dentro de lo habitual') : ''}`
      : null],
    ['Código BIP', f.codigo_bip],
  ]
  return (
    <section className="tarjeta vidrio">
      <dl className="datos">
        {filas.filter(([, v]) => v).map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
        ))}
      </dl>
    </section>
  )
}
