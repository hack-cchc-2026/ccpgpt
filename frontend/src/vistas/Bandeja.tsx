import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, usePeticion, type DecisionSeguimiento, type Licitacion, type SemaforoM7, type Severidad } from '../api.ts'
import { DECISIONES } from './PanelControl.tsx'
import { casosIlustrativos } from '../datos/ilustrativos.ts'
import { mercado, ofertasSegunMonto } from '../datos/mercado.ts'
import { capitalizar, cierreRelativo, diasHasta, nombrePropio, fechaCorta, formatoFecha, montoCorto, regionCorta } from '../formato.ts'
import { LineaCierres, Ranking, Tira, type Cierre } from '../ui/graficos.tsx'
import { Sev } from '../ui/comunes.tsx'
import { usePerfilGlass } from '../ui/contexto.ts'
import { useEmpresaMOP } from '../ui/empresa.ts'
import {
  coberturaDesdeHallazgos,
  dejarDeSeguir,
  seguirProyecto,
  useProyectosSeguidos,
} from '../ui/seguimiento.ts'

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

      <FrenteAlMercado montos={filas.map((f) => ({ valor: f.licitacion.monto_estimado_clp ?? 0, nombre: f.licitacion.nombre })).filter((m) => m.valor > 0)} />
    </>
  )
}

/** Dónde caen las licitaciones propias entre las obras adjudicadas de verdad, y qué implica para la competencia. */
function FrenteAlMercado({ montos }: { montos: { valor: number; nombre: string }[] }) {
  const contexto = mercado.adjudicadas.filter((a) => a.moneda === 'CLP' && a.monto_estimado)
    .map((a) => ({ valor: a.monto_estimado!, nombre: capitalizar(a.nombre) }))
  if (!montos.length || contexto.length < 8) return null
  const orden = contexto.map((c) => c.valor).sort((a, b) => a - b)
  const medianaMonto = orden[Math.floor(orden.length / 2)]
  const corte = 300_000_000
  const of = ofertasSegunMonto(corte)
  const sobre = montos.filter((m) => m.valor >= corte).length
  return (
    <section className="lectura vidrio">
      <div className="lectura__texto">
        <h2 className="tarjeta__t">Tus licitaciones frente al mercado</h2>
        <p className="texto">
          La mitad de las obras adjudicadas en las últimas semanas costó menos de <b>{montoCorto(medianaMonto)}</b>.
          {sobre > 0 && <> {sobre === montos.length ? 'Todas las tuyas' : `${sobre} de las tuyas`} están sobre {montoCorto(corte)}, donde se recibieron <b>{of.sobre} ofertas</b> en mediana{of.sobre === of.bajo ? ', igual que en las obras más chicas' : `, frente a ${of.bajo} en las más chicas`}. Con tan pocas empresas compitiendo, cada requisito que deja fuera a una se nota en el precio.</>}
        </p>
        <p className="nota">Cada punto gris es una obra adjudicada en Mercado Público. Pasa el cursor para ver cuál.</p>
      </div>
      <Tira contexto={contexto} destacados={montos.map((m) => ({ ...m, etiqueta: montoCorto(m.valor) }))} formato={montoCorto} />
    </section>
  )
}

/* ------------------------------------------------------------------ ofertante */

interface Oportunidad {
  clave: string
  casoId?: string | null
  ruta: string
  nombre: string
  codigo: string
  organismo: string
  lugar: string | null
  region: string | null
  monto: number | null
  cierre: string | null
  fechas?: {
    publicacion?: string | null
    visita_terreno?: string | null
    cierre_foro?: string | null
    respuestas?: string | null
    cierre_ofertas?: string | null
    adjudicacion?: string | null
  }
  codigoBip?: string | null
  revisada?: Partial<Record<Severidad, number>>
  hallazgosRaw?: { severidad: Severidad }[]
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
  const seguidos = useProyectosSeguidos()
  const codigosSeguidos = new Set(seguidos.map((p) => p.codigo))
  const { perfil: perfilMOP } = useEmpresaMOP()
  const [filtro, setFiltro] = useState<(typeof FILTROS)[number]['id']>('todas')
  const [region, setRegion] = useState('')
  // decisión de seguimiento de cada licitación (la guarda el Panel de control o el copiloto con oportunidad_guardar)
  // y las que el agente revisó aunque no haya encontrado hallazgos (revisión terminada en la memoria)
  const [cartera, setCartera] = useState<Record<string, DecisionSeguimiento>>({})
  const [revisadasSinHallazgos, setRevisadasSinHallazgos] = useState<Set<string>>(new Set())
  useEffect(() => {
    api.panel().then((p) => {
      setCartera(Object.fromEntries(p.cartera.filter((f) => f.seguimiento).map((f) => [f.codigo, f.seguimiento!.decision])))
      setRevisadasSinHallazgos(new Set(p.cartera.filter((f) => !f.hallazgos.total && f.revision?.estado === 'listo').map((f) => f.codigo)))
    }).catch(() => {})
  }, [])

  const realesOfertante: Oportunidad[] = (reales ?? [])
    // los casos de evals (C01) se revisan igual en la app de ofertante (A10-17)
    .filter((c) => c.modo !== 'mandante' || c.origen === 'evals')
    .map((c) => {
      const hs = c.hallazgos ?? []
      const licObj = c.licitacion as Licitacion & { comuna?: string | null; region?: string | null }
      return {
        clave: c.caso,
        casoId: c.caso,
        ruta: `/proyecto/${encodeURIComponent(c.licitacion.codigo)}`,
        nombre: c.licitacion.nombre,
        codigo: c.licitacion.codigo,
        organismo: c.licitacion.mandante ?? '—',
        lugar: licObj.comuna ?? null,
        region: regionCanonica(licObj.region),
        monto: c.licitacion.monto_estimado_clp,
        cierre: c.licitacion.fechas?.cierre_ofertas ?? null,
        fechas: {
          publicacion: c.licitacion.fechas?.publicacion ?? null,
          cierre_foro: c.licitacion.fechas?.cierre_foro ?? null,
          cierre_ofertas: c.licitacion.fechas?.cierre_ofertas ?? null,
        },
        revisada: hs.length > 0 ? contarSeveridades(hs) : undefined,
        hallazgosRaw: hs,
        // los casos de evals son licitaciones sintéticas: se muestran como ejemplo, no como obra real
        ficticia: c.origen === 'evals' || undefined,
      }
    })
  const codigosReales = new Set(realesOfertante.map((o) => o.codigo))

  const todas: Oportunidad[] = [
    ...realesOfertante,
    ...casosIlustrativos.filter((c) => c.modo === 'ofertante').map((c) => ({
      clave: c.caso,
      casoId: c.caso,
      ruta: `/proyecto/${encodeURIComponent(c.licitacion.codigo)}`,
      nombre: c.licitacion.nombre,
      codigo: c.licitacion.codigo,
      organismo: c.licitacion.mandante,
      lugar: null,
      region: null,
      monto: c.licitacion.monto_estimado_clp,
      cierre: c.licitacion.fechas.cierre_ofertas ?? null,
      fechas: {
        publicacion: c.licitacion.fechas.publicacion ?? null,
        cierre_foro: c.licitacion.fechas.cierre_foro ?? null,
        cierre_ofertas: c.licitacion.fechas.cierre_ofertas ?? null,
      },
      revisada: contarSeveridades(c.hallazgos),
      hallazgosRaw: c.hallazgos,
      ficticia: true,
    })),
    ...mercado.abiertas.filter((f) => !codigosReales.has(f.codigo)).map((f) => ({
      clave: f.codigo,
      ruta: `/proyecto/${encodeURIComponent(f.codigo)}`,
      nombre: f.nombre,
      codigo: f.codigo,
      organismo: f.organismo ?? '—',
      lugar: f.comuna,
      region: regionCanonica(f.region),
      monto: f.moneda === 'CLP' ? f.monto_estimado : null,
      cierre: f.fechas.cierre,
      codigoBip: f.codigo_bip,
      fechas: {
        publicacion: f.fechas.publicacion,
        visita_terreno: f.fechas.visita_terreno,
        cierre_foro: f.fechas.preguntas_fin,
        respuestas: f.fechas.respuestas,
        cierre_ofertas: f.fechas.cierre,
        adjudicacion: f.fechas.adjudicacion_estimada,
      },
    })),
  ]

  const alternarSeguir = (o: Oportunidad) => {
    if (codigosSeguidos.has(o.codigo)) {
      dejarDeSeguir(o.codigo)
      return
    }
    seguirProyecto({
      codigo: o.codigo,
      casoId: o.casoId ?? null,
      nombre: o.nombre,
      organismo: o.organismo,
      comuna: o.lugar,
      region: o.region,
      monto: o.monto,
      codigoBip: o.codigoBip ?? null,
      fechas: o.fechas ?? { cierre_ofertas: o.cierre },
      etapa: o.revisada ? 'estudio' : 'radar',
      origen: o.ficticia ? 'ejemplo' : o.casoId ? 'caso' : 'mercado',
      ficticia: o.ficticia,
      cobertura: o.hallazgosRaw?.length ? { bases: coberturaDesdeHallazgos(o.hallazgosRaw) } : undefined,
    })
  }
  // «obras abiertas»: lo que ya cerró solo se muestra si lo sigues (para no perderlo de vista)
  const abiertas = todas.filter((o) => !o.cierre || diasHasta(o.cierre) >= 0 || codigosSeguidos.has(o.codigo))
  const regiones = [...new Set(abiertas.map((o) => o.region).filter((r): r is string => !!r))].sort((a, b) => a.localeCompare(b, 'es'))

  const pasaFiltro = (o: Oportunidad, id: string) => {
    if (id === 'semana') { const c = cierreRelativo(o.cierre); return c.urgente && !c.pasado }
    // Solo cuentan las revisiones reales del agente: los hallazgos de un ejemplo son de muestra.
    if (id === 'revisadas') return (!!o.revisada && !o.ficticia) || revisadasSinHallazgos.has(o.codigo)
    return true
  }
  const enRegion = abiertas.filter((o) => !region || o.region === region)
  const visibles = enRegion.filter((o) => pasaFiltro(o, filtro))

  // Semáforo M7 para toda la lista: una sola llamada, se recalcula solo si cambian las obras.
  const [semaforos, setSemaforos] = useState<Record<string, SemaforoM7>>({})
  const firma = todas.map((o) => o.codigo).join('|')
  useEffect(() => {
    if (!firma) return
    let vigente = true
    api.semaforoRiesgo(todas.map((o) => ({ codigo: o.codigo, monto: o.monto, organismo: o.organismo })))
      .then((lista) => { if (vigente) setSemaforos(Object.fromEntries(lista.map((s) => [s.codigo, s]))) })
      .catch(() => {})
    return () => { vigente = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [firma])

  // lectura: cuándo cierran (respeta la región) y dónde están (todas)
  const proximas = enRegion.map((o) => ({ o, dias: o.cierre ? diasHasta(o.cierre) : -1 })).filter((p) => p.dias >= 0)
  const enMes = proximas.filter((p) => p.dias <= 30)
  const semana = proximas.filter((p) => p.dias <= 7)
  const montoSemana = semana.reduce((s, p) => s + (p.o.monto ?? 0), 0)
  const cierres: Cierre[] = enMes.map(({ o, dias }) => ({
    clave: o.ruta, nombre: capitalizar(o.nombre), monto: o.monto, dias, destacado: dias <= 7,
    detalle: `${o.monto ? montoCorto(o.monto) : 'Monto no publicado'} · cierra ${dias === 0 ? 'hoy' : `en ${dias} ${dias === 1 ? 'día' : 'días'}`}`,
  }))
  const conteo = new Map<string, number>()
  abiertas.forEach((o) => { if (o.region) conteo.set(o.region, (conteo.get(o.region) ?? 0) + 1) })
  const ordenRegiones = [...conteo.entries()].sort((a, b) => b[1] - a[1])
  const resto = ordenRegiones.slice(5).reduce((s, [, n]) => s + n, 0)
  const items = [
    ...ordenRegiones.slice(0, 5).map(([r, n]) => ({ clave: r, etiqueta: regionCorta(r), valor: n, texto: String(n) })),
    ...(resto ? [{ etiqueta: `Otras ${ordenRegiones.length - 5}`, valor: resto, texto: String(resto) }] : []),
  ]

  return (
    <>
      <section className="encabezado post-encabezado">
        <div>
          <span className="chat-bienvenida__eyebrow mono">RADAR DE MERCADO PÚBLICO</span>
          <h1>Explorar obras abiertas</h1>
          <p>
            {mercado.obras_abiertas_total} obras abiertas hoy en Mercado Público. Agrega las que te interesen a tu
            Seguimiento o abre su expediente completo.
          </p>
        </div>
        <div className="seg-acciones">
          {perfilMOP?.estado === 'inscrito' ? (
            <Link to="/postulacion" className="btn btn--secondary btn--sm">
              Cruzar en vivo con MOP ({perfilMOP.rut}) →
            </Link>
          ) : (
            <Link to="/perfil" className="btn btn--secondary btn--sm">
              Configurar registro MOP o MINVU →
            </Link>
          )}
          <Link to="/" className="btn btn--primary btn--sm">
            Seguimiento ({seguidos.filter((p) => p.etapa !== 'cerrada').length})
          </Link>
        </div>
      </section>

      <section className="lectura lectura--doble vidrio">
        <div data-tour="cierres">
          <h2 className="tarjeta__t">Cuándo cierran</h2>
          <p className="texto">
            {semana.length
              ? <>Esta semana cierran <b>{semana.length} {semana.length === 1 ? 'obra' : 'obras'}</b>{montoSemana > 0 && <> por <b>{montoCorto(montoSemana)}</b></>}{region && ` en ${regionCorta(region)}`}. </>
              : <>No cierra ninguna obra esta semana{region && ` en ${regionCorta(region)}`}. </>}
            {enMes.length - semana.length > 0 && <>En las tres semanas siguientes cierran {enMes.length - semana.length} más.</>}
          </p>
          <LineaCierres puntos={cierres} onElegir={(ruta) => navegar(ruta)} />
          <p className="nota">Cada punto es una obra; el tamaño es su monto estimado. Los huecos son obras sin monto publicado.</p>
        </div>
        <div data-tour="regiones">
          <h2 className="tarjeta__t">Dónde están</h2>
          <Ranking items={items} activo={region || undefined} onElegir={(r) => setRegion(region === r ? '' : r)} />
          <p className="nota">{region ? 'Vuelve a tocar la región para ver todas.' : 'Toca una región para filtrar la lista.'}</p>
        </div>
      </section>

      <section className="tabla-caja vidrio" data-tour="lista">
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
          <p className="vacio">
            {filtro === 'revisadas'
              ? 'El agente todavía no revisa las bases de ninguna licitación. Pídeselo a la IA de tu empresa desde su chat, por ejemplo «revisa las bases de la licitación 1048-93-LR26», y los hallazgos aparecerán aquí.'
              : 'No hay oportunidades con estos filtros.'}
          </p>
        ) : (
          <table className="tabla">
            <thead>
              <tr><th>Obra</th><th className="der">Monto estimado</th><th>Cierre</th><th title="Modelo M7: probabilidad de quedar desierta frente a la tasa histórica">Riesgo de desierta</th><th>Revisión</th><th className="der">Cartera</th></tr>
            </thead>
            <tbody>
              {visibles.map((o) => {
                const cierre = cierreRelativo(o.cierre)
                const seguida = codigosSeguidos.has(o.codigo)
                return (
                  <tr key={o.clave} className="fila" onClick={() => navegar(o.ruta)}>
                    <td>
                      <Link to={o.ruta} className="obra" onClick={(e) => e.stopPropagation()}>{capitalizar(o.nombre)}</Link>
                      {cartera[o.codigo] && (
                        <span className={`cartera-chip cartera-chip--${cartera[o.codigo]}`} title="Está en tu cartera (Panel de control)">
                          {DECISIONES.find((d) => d.id === cartera[o.codigo])?.texto}
                        </span>
                      )}
                      <span className="obra__sub">
                        {nombrePropio(o.organismo)}{o.lugar && ` · ${o.lugar}`}
                        {o.ficticia && <span title="Datos ficticios para la demostración"> · ficticia</span>}
                      </span>
                    </td>
                    <td className="der mono">{o.monto ? montoCorto(o.monto) : <span className="tenue" title="El mandante no publicó el monto">No publicado</span>}</td>
                    <td title={fechaCorta(o.cierre, true)} className={cierre.urgente ? 'urgente' : 'tenue'}>{cierre.texto}</td>
                    <td><CeldaM7 s={semaforos[o.codigo]} /></td>
                    <td>
                      {o.ficticia ? (
                        <span className="sevs sevs--ejemplo" title="Hallazgos de muestra: el agente no revisó esta licitación">
                          <span className="tenue">Ejemplo</span>
                          {(['alta', 'media', 'baja'] as Severidad[]).filter((s) => o.revisada?.[s]).map((s) => <Sev key={s} s={s} texto={String(o.revisada?.[s])} />)}
                        </span>
                      ) : o.revisada ? (
                        <span className="sevs">
                          {(['alta', 'media', 'baja'] as Severidad[]).filter((s) => o.revisada?.[s]).map((s) => <Sev key={s} s={s} texto={String(o.revisada?.[s])} />)}
                        </span>
                      ) : revisadasSinHallazgos.has(o.codigo) ? <span className="tenue">Sin hallazgos</span>
                        : <span className="tenue">Sin revisar</span>}
                    </td>
                    <td className="der" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className={`btn-seguir${seguida ? ' btn-seguir--activo' : ''}`}
                        onClick={(e) => { if (e.detail <= 1) alternarSeguir(o) }}
                      >
                        {seguida ? 'Siguiendo ✓' : '+ Seguir'}
                      </button>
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

const NIVEL_M7 = { bajo: 'Bajo', medio: 'Medio', alto: 'Alto' } as const

function CeldaM7({ s }: { s?: SemaforoM7 }) {
  if (!s) return <span className="tenue">…</span>
  if (!s.nivel || s.probabilidad == null) return <span className="tenue">—</span>
  const pct = (s.probabilidad * 100).toFixed(1).replace('.', ',')
  return (
    <span className={`semaforo-m7 semaforo-m7--${s.nivel}`} title={`${pct} % de probabilidad · ${s.veces?.toFixed(1).replace('.', ',')}× la tasa histórica`}>
      {NIVEL_M7[s.nivel]} · {pct} %
    </span>
  )
}

/**
 * Mercado Público escribe la misma región de varias formas («Biobío», «Región del Biobío»,
 * «Libertador General Bernardo O´Higgins»…): se lleva a un solo nombre para filtrar y contar.
 */
function regionCanonica(region: string | null | undefined): string | null {
  if (!region) return null
  const limpia = region.trim()
    .replace(/^regi[oó]n\s+(metropolitana\s+de\s+santiago|de\s+la\s+|del\s+|de\s+)?/i, (_m, g) => (/metropolitana/i.test(g ?? '') ? 'Metropolitana' : ''))
    .trim()
  const clave = limpia.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  if (clave.includes('higgins')) return "O'Higgins"
  if (clave.startsWith('metropolitana')) return 'Metropolitana'
  if (clave.startsWith('aysen')) return 'Aysén'
  if (clave.endsWith('araucania')) return 'Araucanía'
  if (clave.startsWith('magallanes')) return 'Magallanes'
  if (clave.startsWith('arica')) return 'Arica y Parinacota'
  return limpia.charAt(0).toUpperCase() + limpia.slice(1)
}
