import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, type ComponenteCosto, type EstructuraCostos, type RespuestaCostos } from '../api.ts'

/**
 * Costos de mi empresa: lo que solo la constructora sabe y el presupuesto oficial no trae.
 * Se guarda en el mismo lugar que la herramienta empresa_costos del chat, así el panel
 * (Riesgo) y la IA conectada cruzan el presupuesto con los mismos costos.
 */

const COMPONENTES: { k: ComponenteCosto; t: string }[] = [
  { k: 'materiales', t: 'Materiales' },
  { k: 'mano_obra', t: 'Mano de obra' },
  { k: 'equipos', t: 'Equipos' },
  { k: 'subcontratos', t: 'Subcontratos' },
]

type Fila = { codigo: string; descripcion: string; costo: string }
type Formulario = {
  empresa: string
  fecha_costos: string
  composicion: Record<ComponenteCosto, string>
  gastos_generales: string
  utilidad: string
  filas: Fila[]
}

const VACIO: Formulario = {
  empresa: '',
  fecha_costos: '',
  composicion: { materiales: '', mano_obra: '', equipos: '', subcontratos: '' },
  gastos_generales: '',
  utilidad: '',
  filas: [],
}

/** «12,5» o «12.5» → 12.5; vacío → null; «12.500» (miles) → 12500. */
function numero(texto: string): number | null {
  const s = texto.trim().replace(/\$|\s/g, '')
  if (!s) return null
  let limpio = s
  if (s.includes(',') && s.includes('.')) limpio = s.replace(/\./g, '').replace(',', '.')
  else if (s.includes(',')) limpio = s.replace(',', '.')
  else if (/^\d{1,3}(\.\d{3})+$/.test(s)) limpio = s.replace(/\./g, '')
  const n = Number(limpio)
  return Number.isFinite(n) ? n : NaN
}

const pctTexto = (f: number | null | undefined) => (f == null ? '' : String(Math.round(f * 1000) / 10).replace('.', ','))
const clp = (n: number) => `$ ${Math.round(n).toLocaleString('es-CL')}`

function desdeEstructura(e: EstructuraCostos | undefined): Formulario {
  if (!e) return VACIO
  const comp = e.composicion ?? {}
  return {
    empresa: e.empresa ?? '',
    fecha_costos: e.fecha_costos ?? '',
    composicion: {
      materiales: pctTexto(comp.materiales),
      mano_obra: pctTexto(comp.mano_obra),
      equipos: pctTexto(comp.equipos),
      subcontratos: pctTexto(comp.subcontratos),
    },
    gastos_generales: pctTexto(e.gastos_generales_pct),
    utilidad: pctTexto(e.utilidad_pct),
    filas: (e.costos_unitarios ?? []).map((c) => ({
      codigo: c.codigo,
      descripcion: c.descripcion ?? '',
      costo: String(c.costo_unitario_clp).replace('.', ','),
    })),
  }
}

/** Arma lo que se envía; devuelve el primer error que se puede mostrar. */
function aEstructura(f: Formulario): { estructura?: EstructuraCostos; error?: string } {
  const comp: Partial<Record<ComponenteCosto, number>> = {}
  for (const { k, t } of COMPONENTES) {
    const n = numero(f.composicion[k])
    if (Number.isNaN(n) || (n !== null && n < 0)) return { error: `${t}: escribe un porcentaje válido.` }
    if (n !== null) comp[k] = n
  }
  const gg = numero(f.gastos_generales)
  const ut = numero(f.utilidad)
  if (Number.isNaN(gg) || (gg !== null && (gg < 0 || gg > 90))) return { error: 'Gastos generales: escribe un % entre 0 y 90.' }
  if (Number.isNaN(ut) || (ut !== null && (ut < 0 || ut > 90))) return { error: 'Utilidad: escribe un % entre 0 y 90.' }
  if (f.fecha_costos && !/^\d{4}-\d{2}$/.test(f.fecha_costos)) return { error: 'Mes de los precios: usa el formato AAAA-MM.' }
  const costos = []
  for (const [i, fila] of f.filas.entries()) {
    if (!fila.codigo.trim() && !fila.costo.trim()) continue
    const n = numero(fila.costo)
    if (!fila.codigo.trim()) return { error: `Fila ${i + 1}: falta el código de la partida.` }
    if (n === null || Number.isNaN(n) || n < 0) return { error: `Fila ${i + 1} (${fila.codigo}): el costo unitario no es válido.` }
    costos.push({ codigo: fila.codigo.trim(), costo_unitario_clp: n, descripcion: fila.descripcion.trim() || null })
  }
  const estructura: EstructuraCostos = {
    empresa: f.empresa.trim() || null,
    fecha_costos: f.fecha_costos || null,
    composicion: Object.keys(comp).length ? comp : null,
    // en fracción: así 0,5 % no se confunde con 50 %
    gastos_generales_pct: gg === null ? null : gg / 100,
    utilidad_pct: ut === null ? null : ut / 100,
    costos_unitarios: costos,
  }
  return { estructura }
}

function leerBase64(archivo: File): Promise<string> {
  return new Promise((resolver, rechazar) => {
    const r = new FileReader()
    r.onload = () => resolver(String(r.result).split(',', 2)[1] ?? '')
    r.onerror = () => rechazar(new Error('No se pudo leer el archivo.'))
    r.readAsDataURL(archivo)
  })
}

export function Costos() {
  const [form, setForm] = useState<Formulario>(VACIO)
  const [guardada, setGuardada] = useState<boolean | null>(null)
  const [cambios, setCambios] = useState(false)
  const [ocupado, setOcupado] = useState<'cargando' | 'guardando' | 'importando' | 'borrando' | null>('cargando')
  const [error, setError] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const [importacion, setImportacion] = useState<RespuestaCostos['importacion'] | null>(null)
  const archivo = useRef<HTMLInputElement>(null)

  const aplicar = (r: RespuestaCostos) => {
    setForm(desdeEstructura(r.completa))
    setGuardada(!!r.estructura_costos)
    setCambios(false)
  }

  useEffect(() => {
    api.verCostos()
      .then(aplicar)
      .catch((e: Error) => setError(e.message))
      .finally(() => setOcupado(null))
  }, [])

  const cambiar = (parcial: Partial<Formulario>) => {
    setForm((f) => ({ ...f, ...parcial }))
    setCambios(true)
    setAviso(null)
  }
  const cambiarFila = (i: number, parcial: Partial<Fila>) =>
    cambiar({ filas: form.filas.map((f, j) => (j === i ? { ...f, ...parcial } : f)) })

  async function onGuardar(e: FormEvent) {
    e.preventDefault()
    const { estructura, error: err } = aEstructura(form)
    if (err || !estructura) return setError(err ?? 'Revisa los datos.')
    const vacia = !estructura.composicion && estructura.gastos_generales_pct == null &&
      estructura.utilidad_pct == null && !estructura.costos_unitarios?.length
    if (vacia) return setError('Completa al menos un dato: composición, gastos generales, utilidad o costos unitarios.')
    setOcupado('guardando')
    setError(null)
    try {
      aplicar(await api.guardarCostos(estructura))
      setAviso('Guardado. Riesgo y la IA conectada ya usan estos costos.')
    } catch (er) {
      setError((er as Error).message)
    } finally {
      setOcupado(null)
    }
  }

  async function onImportar(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    if (cambios && !window.confirm('Tienes cambios sin guardar en esta pantalla. Al importar se pierden. ¿Seguir?')) return
    setOcupado('importando')
    setError(null)
    setAviso(null)
    try {
      const r = await api.importarCostos(f.name, await leerBase64(f), form.fecha_costos || null)
      aplicar(r)
      setImportacion(r.importacion ?? null)
      setAviso(`Importadas ${r.importacion?.n_filas_leidas ?? 0} partidas desde ${f.name} y guardadas.`)
    } catch (er) {
      setError((er as Error).message)
    } finally {
      setOcupado(null)
    }
  }

  async function onBorrar() {
    if (!window.confirm('¿Borrar la estructura de costos guardada? Riesgo y la IA volverán a usar los supuestos por defecto.')) return
    setOcupado('borrando')
    setError(null)
    try {
      await api.borrarCostos()
      setForm(VACIO)
      setGuardada(false)
      setCambios(false)
      setImportacion(null)
      setAviso('Estructura borrada.')
    } catch (er) {
      setError((er as Error).message)
    } finally {
      setOcupado(null)
    }
  }

  const sumaComp = COMPONENTES.reduce((a, { k }) => a + (numero(form.composicion[k]) || 0), 0)
  const filasValidas = form.filas.filter((f) => f.codigo.trim() && f.costo.trim()).length

  return (
    <div className="postulacion">
      <section className="encabezado post-encabezado">
        <div>
          <span className="chat-bienvenida__eyebrow mono">ESTRUCTURA DE COSTOS · APU PROPIOS</span>
          <h1>Costos de mi empresa</h1>
          <p>
            El presupuesto oficial dice cuánto paga el mandante; esto dice cuánto te cuesta a ti. Con tu composición de
            costo directo, gastos generales, utilidad y tus costos unitarios por partida, Blueprint cruza cada itemizado
            con tus costos en vez de suponer que tu costo es el 88 % del presupuesto y que los materiales son el 55 %.
          </p>
        </div>
        <div className="seg-acciones">
          <Link to="/" className="btn btn--secondary btn--sm">Ir a Seguimiento</Link>
        </div>
      </section>

      {ocupado === 'cargando' ? (
        <p className="nota">Cargando tus costos…</p>
      ) : (
        <form className="costos" onSubmit={onGuardar}>
          <section className="tarjeta vidrio post-bloque">
            <div className="riesgo__cabeza">
              <div>
                <h2 className="tarjeta__t">Estructura general</h2>
                <p className="nota">Valores típicos de tu empresa. Se aplican a todas las licitaciones.</p>
              </div>
              <span className={`veredicto veredicto--${guardada ? 'ok' : 'media'}`}>
                {guardada ? (cambios ? 'Cambios sin guardar' : 'Guardada') : 'Sin datos: se usan supuestos'}
              </span>
            </div>

            <div className="costos__grid">
              <label className="post-campo">
                <span className="nota">Empresa (opcional)</span>
                <input className="campo" value={form.empresa} onChange={(e) => cambiar({ empresa: e.target.value })} placeholder="Constructora…" />
              </label>
              <label className="post-campo">
                <span className="nota">Mes de tus precios</span>
                <input className="campo mono" type="month" value={form.fecha_costos} onChange={(e) => cambiar({ fecha_costos: e.target.value })} />
              </label>
              <label className="post-campo">
                <span className="nota">Gastos generales (% sobre costo directo)</span>
                <input className="campo mono" inputMode="decimal" value={form.gastos_generales} onChange={(e) => cambiar({ gastos_generales: e.target.value })} placeholder="Ej.: 12" />
              </label>
              <label className="post-campo">
                <span className="nota">Utilidad (% sobre costo total)</span>
                <input className="campo mono" inputMode="decimal" value={form.utilidad} onChange={(e) => cambiar({ utilidad: e.target.value })} placeholder="Ej.: 8" />
              </label>
            </div>

            <h3 className="costos__sub">Composición del costo directo (%)</h3>
            <div className="costos__grid">
              {COMPONENTES.map(({ k, t }) => (
                <label key={k} className="post-campo">
                  <span className="nota">{t}</span>
                  <input
                    className="campo mono" inputMode="decimal" value={form.composicion[k]} placeholder="%"
                    onChange={(e) => cambiar({ composicion: { ...form.composicion, [k]: e.target.value } })}
                  />
                </label>
              ))}
            </div>
            {sumaComp > 0 && Math.abs(sumaComp - 100) > 0.5 && (
              <p className="nota">Suman {String(Math.round(sumaComp * 10) / 10).replace('.', ',')} %: se ajustarán para que sumen 100 %.</p>
            )}
            <p className="nota">
              Si el mes de tus precios es anterior al del presupuesto, tus costos se llevan a la misma fecha con los
              índices INE de cada partida.
            </p>
          </section>

          <section className="tarjeta vidrio post-bloque">
            <div className="riesgo__cabeza">
              <div>
                <h2 className="tarjeta__t">Costos unitarios por partida (APU)</h2>
                <p className="nota">
                  Tu costo directo por unidad, con el código de la partida del itemizado (ej. 4.2.1). Se cruzan con la
                  cantidad oficial y el precio oficial actualizado de cada licitación que tenga itemizado.
                </p>
              </div>
              <div className="seg-acciones">
                <input ref={archivo} type="file" accept=".csv,.tsv,.txt,.xlsx,.xlsm" hidden onChange={onImportar} />
                <button type="button" className="btn btn--secondary btn--sm" disabled={!!ocupado} onClick={() => archivo.current?.click()}>
                  {ocupado === 'importando' ? 'Importando…' : 'Importar planilla (CSV o Excel)'}
                </button>
              </div>
            </div>

            {importacion && (
              <p className="nota">
                Cabecera en la fila {importacion.fila_cabecera}; {importacion.n_filas_leidas} partidas leídas
                {importacion.filas_omitidas.length > 0 && (
                  <> · omitidas: {importacion.filas_omitidas.slice(0, 5).map((o) => `fila ${o.fila} (${o.motivo})`).join(', ')}</>
                )}
                .
              </p>
            )}

            {form.filas.length > 0 ? (
              <div className="costos__tabla-caja">
                <table className="arana__tabla costos__tabla">
                  <thead>
                    <tr>
                      <th>Código</th>
                      <th>Descripción</th>
                      <th className="num">Costo unitario (CLP)</th>
                      <th aria-label="Quitar" />
                    </tr>
                  </thead>
                  <tbody>
                    {form.filas.map((f, i) => (
                      <tr key={i}>
                        <td><input className="campo mono" value={f.codigo} aria-label={`Código fila ${i + 1}`} onChange={(e) => cambiarFila(i, { codigo: e.target.value })} /></td>
                        <td><input className="campo" value={f.descripcion} aria-label={`Descripción fila ${i + 1}`} onChange={(e) => cambiarFila(i, { descripcion: e.target.value })} /></td>
                        <td className="num">
                          <input className="campo mono num" inputMode="decimal" value={f.costo} aria-label={`Costo unitario fila ${i + 1}`} onChange={(e) => cambiarFila(i, { costo: e.target.value })} />
                          {numero(f.costo) ? <span className="nota">{clp(numero(f.costo)!)}</span> : null}
                        </td>
                        <td>
                          <button type="button" className="btn btn--secondary btn--sm" aria-label={`Quitar fila ${i + 1}`} onClick={() => cambiar({ filas: form.filas.filter((_, j) => j !== i) })}>×</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="nota">Sin costos unitarios todavía. Agrega filas o importa tu planilla de APU (columnas de código y costo unitario).</p>
            )}
            <div className="seg-acciones">
              <button type="button" className="btn btn--secondary btn--sm" onClick={() => cambiar({ filas: [...form.filas, { codigo: '', descripcion: '', costo: '' }] })}>
                + Agregar partida
              </button>
              <span className="nota">{filasValidas} partida{filasValidas === 1 ? '' : 's'} con costo</span>
            </div>
          </section>

          {error && <p className="aviso aviso--caja" role="alert">{error}</p>}
          {aviso && <p className="nota costos__ok" role="status">{aviso}</p>}

          <div className="seg-acciones costos__acciones">
            <button type="submit" className="btn btn--primary" disabled={!!ocupado || !cambios}>
              {ocupado === 'guardando' ? 'Guardando…' : 'Guardar costos'}
            </button>
            {guardada && (
              <button type="button" className="btn btn--secondary" disabled={!!ocupado} onClick={onBorrar}>
                {ocupado === 'borrando' ? 'Borrando…' : 'Borrar todo'}
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  )
}
