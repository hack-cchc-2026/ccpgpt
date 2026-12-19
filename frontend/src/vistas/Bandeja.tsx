import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, usePeticion, type Licitacion, type Severidad } from '../api.ts'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado } from '../datos/mercado.ts'
import { capitalizar, cierreRelativo, nombrePropio, fechaCorta, formatoFecha, montoCorto } from '../formato.ts'
import { Sev } from '../ui/comunes.tsx'
import { usePerfilGlass } from '../ui/contexto.ts'

export function BandejaGlass() {
  const { perfil } = usePerfilGlass()
  return perfil === 'mandante' ? <BandejaMandante /> : <Oportunidades />
}

/* ------------------------------------------------------------------ mandante */

type Estado = 'listo' | 'espera' | 'analizando' | 'error' | 'cerrada'

interface Fila {
  caso: string
  licitacion: Pick<Licitacion, 'codigo' | 'nombre' | 'mandante' | 'monto_estimado_clp' | 'fechas'>
  estado: Estado
  severidades?: Partial<Record<Severidad, number>>
  real: boolean
}

/* Filas FICTICIAS que muestran los otros estados posibles (marcadas «ficticia» en pantalla). */
const lic = (codigo: string, nombre: string, mandante: string, monto: number, cierre: string) =>
  ({ codigo, nombre, mandante, monto_estimado_clp: monto, fechas: { cierre_ofertas: cierre } })
const extras: Fila[] = [
  { caso: 'I03', estado: 'analizando', real: false,
    licitacion: lic('9999-44-LE26', 'Ampliación Centro Comunitario El Quillay', 'Municipalidad de ejemplo', 860_000_000, '2027-01-20') },
  { caso: 'I05', estado: 'error', real: false,
    licitacion: lic('9999-51-LP26', 'Reposición Posta Rural Las Lengas', 'Dirección de Arquitectura Regional', 745_000_000, '2027-01-26') },
]

const ESTADO: Record<Estado, { texto: string; clase: string; orden: number }> = {
  espera: { texto: 'Esperando tu aprobación', clase: 'estado estado--espera', orden: 0 },
  listo: { texto: 'Lista para revisar', clase: 'estado estado--listo', orden: 1 },
  error: { texto: 'Error de lectura', clase: 'estado estado--error', orden: 2 },
  analizando: { texto: 'Analizando', clase: 'estado', orden: 3 },
  cerrada: { texto: 'Cerrada', clase: 'estado estado--cerrada', orden: 4 },
}

function contarSeveridades(hs: { severidad: Severidad }[]) {
  const s: Partial<Record<Severidad, number>> = {}
  hs.forEach((h) => { s[h.severidad] = (s[h.severidad] ?? 0) + 1 })
  return s
}

function BandejaMandante() {
  const navegar = useNavigate()
  const { datos: reales } = usePeticion(api.casos)
  const filas: Fila[] = [
    ...(reales ?? []).filter((c) => c.modo !== 'ofertante').map((c) => {
      const hs = c.hallazgos ?? []
      return {
        caso: c.caso,
        licitacion: c.licitacion,
        estado: (hs.length > 0 ? 'espera' : 'listo') as Estado,
        severidades: hs.length > 0 ? contarSeveridades(hs) : undefined,
        real: true,
      }
    }),
    ...casosIlustrativos.filter((c) => c.modo === 'mandante').map((c) => ({
      caso: c.caso, licitacion: c.licitacion, estado: 'espera' as Estado, severidades: contarSeveridades(c.hallazgos), real: false,
    })),
    ...extras,
  ].sort((a, b) => ESTADO[a.estado].orden - ESTADO[b.estado].orden)
  const porRevisar = filas.filter((f) => f.estado === 'espera' || f.estado === 'listo').length

  return (
    <>
      <section className="encabezado">
        <h1>Mis licitaciones</h1>
        <p>{porRevisar === 0 ? 'Nada espera tu revisión.' : `${porRevisar} ${porRevisar === 1 ? 'licitación espera' : 'licitaciones esperan'} tu revisión antes de publicarse.`}</p>
      </section>

      <section className="tabla-caja vidrio">
        <table className="tabla">
          <thead>
            <tr><th>Obra</th><th className="der">Monto</th><th>Cierre</th><th>Hallazgos</th><th>Estado</th></tr>
          </thead>
          <tbody>
            {filas.map((f) => {
              const cierre = cierreRelativo(f.licitacion.fechas.cierre_ofertas)
              const abre = f.real || casosIlustrativos.some((c) => c.caso === f.caso)
              return (
                <tr key={f.caso} className={abre ? 'fila' : 'fila fila--muda'} onClick={abre ? () => navegar(`/caso/${f.caso}`) : undefined}>
                  <td>
                    {abre ? <Link to={`/caso/${f.caso}`} className="obra" onClick={(e) => e.stopPropagation()}>{f.licitacion.nombre}</Link> : <span className="obra">{f.licitacion.nombre}</span>}
                    <span className="obra__sub">
                      <span className="mono">{f.licitacion.codigo}</span> · {f.licitacion.mandante}
                      {!f.real && <span title="Datos ficticios para la demostración"> · ficticia</span>}
                    </span>
                  </td>
                  <td className="der mono">{montoCorto(f.licitacion.monto_estimado_clp)}</td>
                  <td title={formatoFecha(f.licitacion.fechas.cierre_ofertas)} className={cierre.urgente ? 'urgente' : 'tenue'}>{cierre.texto}</td>
                  <td>
                    {f.severidades ? (
                      <span className="sevs">
                        {(['alta', 'media', 'baja'] as Severidad[]).filter((s) => f.severidades?.[s]).map((s) => <Sev key={s} s={s} texto={String(f.severidades?.[s])} />)}
                      </span>
                    ) : <span className="tenue">—</span>}
                  </td>
                  <td>
                    <span className={ESTADO[f.estado].clase}>
                      {f.estado === 'analizando' && <span className="punto punto--trabajando" />}
                      {ESTADO[f.estado].texto}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </section>
    </>
  )
}

/* ------------------------------------------------------------------ ofertante */

interface Oportunidad {
  clave: string
  ruta: string
  nombre: string
  codigo: string
  organismo: string
  lugar: string | null
  region: string | null
  monto: number | null
  cierre: string | null
  revisada?: Partial<Record<Severidad, number>>
  ficticia?: boolean
}

const FILTROS = [
  { id: 'todas', texto: 'Todas' },
  { id: 'semana', texto: 'Cierran esta semana' },
  { id: 'revisadas', texto: 'Revisadas por el agente' },
] as const

function Oportunidades() {
  const navegar = useNavigate()
  const { datos: reales } = usePeticion(api.casos)
  const [filtro, setFiltro] = useState<(typeof FILTROS)[number]['id']>('todas')
  const [region, setRegion] = useState('')

  const realesOfertante: Oportunidad[] = (reales ?? [])
    .filter((c) => c.modo !== 'mandante')
    .map((c) => {
      const hs = c.hallazgos ?? []
      const licObj = c.licitacion as Licitacion & { comuna?: string | null; region?: string | null }
      return {
        clave: c.caso,
        ruta: `/caso/${c.caso}`,
        nombre: c.licitacion.nombre,
        codigo: c.licitacion.codigo,
        organismo: c.licitacion.mandante ?? '—',
        lugar: licObj.comuna ?? null,
        region: licObj.region ?? null,
        monto: c.licitacion.monto_estimado_clp,
        cierre: c.licitacion.fechas?.cierre_ofertas ?? null,
        revisada: hs.length > 0 ? contarSeveridades(hs) : undefined,
      }
    })
  const codigosReales = new Set(realesOfertante.map((o) => o.codigo))

  const todas: Oportunidad[] = [
    ...realesOfertante,
    ...casosIlustrativos.filter((c) => c.modo === 'ofertante').map((c) => ({
      clave: c.caso, ruta: `/caso/${c.caso}`, nombre: c.licitacion.nombre, codigo: c.licitacion.codigo,
      organismo: c.licitacion.mandante, lugar: null, region: null, monto: c.licitacion.monto_estimado_clp,
      cierre: c.licitacion.fechas.cierre_ofertas ?? null, revisada: contarSeveridades(c.hallazgos), ficticia: true,
    })),
    ...mercado.abiertas.filter((f) => !codigosReales.has(f.codigo)).map((f) => ({
      clave: f.codigo, ruta: `/licitacion/${f.codigo}`, nombre: f.nombre, codigo: f.codigo,
      organismo: f.organismo ?? '—', lugar: f.comuna, region: f.region,
      monto: f.moneda === 'CLP' ? f.monto_estimado : null, cierre: f.fechas.cierre,
    })),
  ]
  const regiones = [...new Set(todas.map((o) => o.region).filter((r): r is string => !!r))].sort((a, b) => a.localeCompare(b, 'es'))

  const pasaFiltro = (o: Oportunidad, id: string) => {
    if (id === 'semana') { const c = cierreRelativo(o.cierre); return c.urgente && !c.pasado }
    if (id === 'revisadas') return !!o.revisada
    return true
  }
  const enRegion = todas.filter((o) => !region || o.region === region)
  const visibles = enRegion.filter((o) => pasaFiltro(o, filtro))

  return (
    <>
      <section className="encabezado">
        <h1>Oportunidades</h1>
        <p>
          {mercado.obras_abiertas_total} obras abiertas hoy en Mercado Público. El agente revisa las que te interesan antes de que decidas postular.
        </p>
      </section>

      <section className="tabla-caja vidrio">
        <div className="pestanas" role="tablist" aria-label="Filtrar oportunidades">
          {FILTROS.map((f) => (
            <button key={f.id} role="tab" aria-selected={filtro === f.id} className="pestana" onClick={() => setFiltro(f.id)}>
              {f.texto}<span className="pestana__n">{enRegion.filter((o) => pasaFiltro(o, f.id)).length}</span>
            </button>
          ))}
          <select className="selector selector--suave" value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Región">
            <option value="">Todas las regiones</option>
            {regiones.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </div>

        {visibles.length === 0 ? (
          <p className="vacio">No hay oportunidades con estos filtros.</p>
        ) : (
          <table className="tabla">
            <thead>
              <tr><th>Obra</th><th className="der">Monto estimado</th><th>Cierre</th><th>Revisión</th></tr>
            </thead>
            <tbody>
              {visibles.map((o) => {
                const cierre = cierreRelativo(o.cierre)
                return (
                  <tr key={o.clave} className="fila" onClick={() => navegar(o.ruta)}>
                    <td>
                      <Link to={o.ruta} className="obra" onClick={(e) => e.stopPropagation()}>{capitalizar(o.nombre)}</Link>
                      <span className="obra__sub">
                        {nombrePropio(o.organismo)}{o.lugar && ` · ${o.lugar}`}
                        {o.ficticia && <span title="Datos ficticios para la demostración"> · ficticia</span>}
                      </span>
                    </td>
                    <td className="der mono">{o.monto ? montoCorto(o.monto) : <span className="tenue" title="El mandante no publicó el monto">No publicado</span>}</td>
                    <td title={fechaCorta(o.cierre, true)} className={cierre.urgente ? 'urgente' : 'tenue'}>{cierre.texto}</td>
                    <td>
                      {o.revisada ? (
                        <span className="sevs">
                          {(['alta', 'media', 'baja'] as Severidad[]).filter((s) => o.revisada?.[s]).map((s) => <Sev key={s} s={s} texto={String(o.revisada?.[s])} />)}
                        </span>
                      ) : <span className="tenue">Sin revisar</span>}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
        <p className="tabla-caja__fuente">
          Fuente: {mercado.fuente}, consultada el {fechaCorta(mercado.generado_en)}. Se muestra una muestra de {mercado.abiertas.length} obras.
        </p>
      </section>
    </>
  )
}
