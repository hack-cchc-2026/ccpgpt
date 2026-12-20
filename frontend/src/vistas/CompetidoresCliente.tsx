import { useEffect, useState, type ReactNode } from 'react'
import { api, type CompetidorPosible } from '../api.ts'
import { Ayuda } from '../ui/ayuda.tsx'

/** Con menos ofertas, un porcentaje engaña. */
const POCAS = 5
const n0 = new Intl.NumberFormat('es-CL', { maximumFractionDigits: 0 })

/** Cómo ofertó frente a los demás en las mismas licitaciones. */
function precio(c: CompetidorPosible): string {
  const v = c.eb_sesgo_vs_rivales_pct
  if (v == null || c.n_con_rivales < POCAS) return 'Pocos datos'
  if (Math.abs(v) < 1) return 'Similar al resto'
  return `${n0.format(Math.abs(v))} % más ${v < 0 ? 'barato' : 'caro'}`
}

const FUENTE = 'Mercado Público: ofertas a obras del MOP (2019 a 2024) y a obras de otros organismos (2020 a 2022).'

const COLUMNAS: { titulo: string; ayuda: ReactNode }[] = [
  {
    titulo: 'Licitaciones en que ofertó',
    ayuda: 'Licitaciones de obras a las que la empresa envió una oferta en todo el registro, no solo en el último año ni solo a este cliente. Abajo, los años que cubre. Si ha ofertado al MOP, se cuentan solo obras del MOP. No son proyectos en ejecución.',
  },
  {
    titulo: 'Licitaciones ganadas',
    ayuda: 'De las licitaciones en que ofertó y que se adjudicaron, el porcentaje en que fue elegida. No cuenta las desiertas ni las revocadas.',
  },
  {
    titulo: 'Precio frente a sus rivales',
    ayuda: 'Compara su oferta con el promedio de las demás ofertas en la misma licitación. «6 % más barato» es su tendencia en todas ellas, no su precio para esta obra. Con pocas ofertas, el cálculo se acerca a cero para no exagerar.',
  },
  {
    titulo: 'Año de su última oferta',
    ayuda: 'Año de la licitación más reciente del registro en que ofertó. Puede haber ofertado después: los datos terminan en 2024 para el MOP y en 2022 para los demás organismos.',
  },
]

/** Empresas que podrían competir en esta licitación, según dónde han ofertado antes (agente/reglas/candidatos_competencia.py). */
export function CompetidoresCliente({ codigo, organismo, region, monto, rut, onCargados, onPreguntar }: {
  codigo: string
  organismo: string
  region: string | null
  monto: number | null
  rut: string
  onCargados: (c: CompetidorPosible[]) => void
  onPreguntar: (empresa: string) => void
}) {
  const [lista, setLista] = useState<CompetidorPosible[] | null>(null)
  const [error, setError] = useState(false)
  const [intento, setIntento] = useState(0)

  useEffect(() => {
    let activo = true
    api.competidoresPosibles(codigo, { organismo, region, monto, rut })
      .then((r) => {
        if (!activo) return
        setLista(r.competidores)
        setError(false)
        onCargados(r.competidores)
      })
      .catch(() => { if (activo) setError(true) })
    return () => { activo = false }
  }, [codigo, organismo, region, monto, rut, intento, onCargados])

  return (
    <section className="tarjeta vidrio cli-rivales" aria-busy={!lista && !error}>
      <h2 className="tarjeta__t">Posibles competidores</h2>
      <p className="nota">Empresas que han ofertado a este organismo o a otros parecidos de la región.</p>
      {error ? (
        <p className="aviso aviso--caja" role="alert">
          No pudimos buscar a los posibles competidores.{' '}
          <button type="button" className="enlace" onClick={() => { setError(false); setIntento((n) => n + 1) }}>Reintentar</button>
        </p>
      ) : !lista ? <div className="riesgo__esqueleto" />
        : lista.length === 0 ? (
          <p className="texto">No hay empresas con historial en este organismo ni en su región. Puedes preguntar por una en particular en el chat.</p>
        ) : (
          <>
            <div className="chat-md__tabla" tabIndex={0} role="region" aria-label="Posibles competidores">
              <table>
                <thead><tr>
                  <th scope="col">Empresa</th>
                  {COLUMNAS.map((x) => (
                    <th key={x.titulo} scope="col" className="al-der">
                      <span className="cli-rivales__col">
                        {x.titulo}
                        <Ayuda de={x.titulo}><p>{x.ayuda}</p><p className="ayuda__fuente">{FUENTE}</p></Ayuda>
                      </span>
                    </th>
                  ))}
                  <th scope="col" aria-label="Preguntar" />
                </tr></thead>
                <tbody>
                  {lista.map((c) => (
                    <tr key={c.rut}>
                      <td>
                        <span className="cli-rivales__n">{c.nombre}</span>
                        <small>{c.organismo ? 'Ha ofertado a este organismo' : 'Oferta a organismos parecidos de la región'}</small>
                      </td>
                      <td className="al-der">
                        {n0.format(c.n_ofertas)}
                        {c.anios.length > 0 && <small>{c.anios[0] === c.anios[1] ? c.anios[0] : `${c.anios[0]} a ${c.anios[1]}`}</small>}
                      </td>
                      <td className="al-der">{c.tasa_gana_adjudicadas_pct == null || c.n_ofertas < POCAS ? 'Pocos datos' : `${n0.format(c.tasa_gana_adjudicadas_pct)} %`}</td>
                      <td className="al-der">{precio(c)}</td>
                      <td className="al-der">{c.ultimo_anio ?? '—'}</td>
                      <td className="al-der">
                        <button type="button" className="enlace" onClick={() => onPreguntar(c.nombre)} aria-label={`Preguntar por ${c.nombre}`}>Preguntar</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="nota">
              Es una señal, no un pronóstico: al probarlo con obras del MOP de 2023 y 2024, cerca de 1 de cada 8 empresas propuestas
              se presentó. No aparecen personas naturales. No tenemos qué proyectos está ejecutando hoy cada empresa.
            </p>
          </>
        )}
    </section>
  )
}
