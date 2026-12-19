/** Cliente del puente local (frontend/servidor/agente.ts). Tipos según docs/contrato-puente.md. */
import { useCallback, useEffect, useRef, useState } from 'react'

export type Perfil = 'mandante' | 'ofertante'
export type ModoCliente = 'vivo' | 'repetir' | 'simulado'
export type Severidad = 'alta' | 'media' | 'baja'

export interface Documento {
  doc_id: string
  archivo: string
  tipo: string
}

export interface Licitacion {
  codigo: string
  nombre: string
  mandante: string
  tipo_mandante: string
  tipo_licitacion?: string
  monto_estimado_clp: number | null
  fechas: { publicacion?: string; cierre_foro?: string; cierre_ofertas?: string }
  documentos: Documento[]
}

export interface CasoReal {
  caso: string
  modo: Perfil | null
  origen?: 'evals' | 'conector'
  licitacion: Licitacion
  hallazgos?: Hallazgo[]
  candidatos?: Candidato[]
}

export interface Paso {
  id: number
  tipo: 'api' | 'herramienta'
  fase: string
  modulo: string | null
  iteracion: number
  ts_inicio: number
  latencia_ms: number | null
  modelo_respondio: string | null
  stop_reason: string | null
  input_tokens: number | null
  output_tokens: number | null
  cache_read_input_tokens: number | null
  costo_usd: number | null
  herramienta: string | null
  is_error: number | null
  error_msg: string | null
}

export interface Hallazgo {
  hallazgo_id: string
  modulo: 'A' | 'B' | 'C'
  tipo: string
  severidad: Severidad
  doc_id: string
  pagina: number
  cita_textual: string
  explicacion: string
  candidato_id: string | null
  estado: string
}

export interface Candidato {
  candidato_id: string
  modulo: string
  tipo: string
  estado: string
  motivo: string | null
}

export interface ResultadoFinal {
  estado_ciclo: string
  motivo: string | null
  iteraciones: number
  costo_usd: number
  tasa_acierto_cache: number
  latencia_s: number
  tokens: Record<string, number>
}

export interface Fin {
  estado: 'terminada' | 'error'
  codigo: number | null
  resultado: ResultadoFinal | null
  error: string | null
}

export interface ClienteIA {
  id: string
  nombre: string
  cuenta: string
  ruta_config: string
  detectado: boolean
  conectado: boolean
  requiere_reinicio: boolean
}

export interface RespuestaConector {
  resultados: { id: string; nombre: string; accion: string; ruta_config: string; respaldo: string | null; requiere_reinicio: boolean }[]
  clientes: ClienteIA[]
}

async function pedir<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init)
  const datos = await r.json()
  if (!r.ok) throw new Error(datos.error ?? `Error ${r.status}`)
  return datos as T
}

export const api = {
  config: () => pedir<{ modos: ModoCliente[]; modulos: string[]; tiene_grabaciones?: boolean }>('/api/config'),
  casos: () => pedir<CasoReal[]>('/api/casos'),
  urlDocumento: (caso: string, archivo: string) => `/api/casos/${caso}/docs/${encodeURIComponent(archivo)}`,
  lanzar: (caso: string, modulo: string, cliente: ModoCliente) =>
    pedir<{ id: string }>('/api/corridas', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ caso, modulo, cliente }),
    }),
  detener: (id: string) => pedir(`/api/corridas/${id}/detener`, { method: 'POST' }),
  clientesIA: () => pedir<ClienteIA[]>('/api/conector/clientes'),
  conectarIA: (cliente: string) =>
    pedir<RespuestaConector>('/api/conector/instalar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente }),
    }),
  desconectarIA: (cliente: string) =>
    pedir<RespuestaConector>('/api/conector/desinstalar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente }),
    }),
}

export function usePeticion<T>(f: () => Promise<T>) {
  const [datos, setDatos] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    f().then(setDatos).catch((e) => setError(String(e.message ?? e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return { datos, error }
}

export type EstadoCorrida = 'inactiva' | 'iniciando' | 'corriendo' | 'terminada' | 'error'

/** Lanza una corrida y sigue su progreso por SSE. */
export function useCorrida(caso: string) {
  const [estado, setEstado] = useState<EstadoCorrida>('inactiva')
  const [id, setId] = useState<string | null>(null)
  const [cliente, setCliente] = useState<ModoCliente | null>(null)
  const [pasos, setPasos] = useState<Paso[]>([])
  const [hallazgos, setHallazgos] = useState<Hallazgo[]>([])
  const [candidatos, setCandidatos] = useState<Candidato[]>([])
  const [fin, setFin] = useState<Fin | null>(null)
  const [error, setError] = useState<string | null>(null)
  const fuente = useRef<EventSource | null>(null)

  useEffect(() => () => fuente.current?.close(), [])

  const lanzar = useCallback(
    async (modulo: string, modo: ModoCliente) => {
      fuente.current?.close()
      setEstado('iniciando')
      setPasos([]); setHallazgos([]); setCandidatos([]); setFin(null); setError(null)
      setCliente(modo)
      try {
        const { id } = await api.lanzar(caso, modulo, modo)
        setId(id)
        setEstado('corriendo')
        const es = new EventSource(`/api/corridas/${id}/eventos`)
        fuente.current = es
        es.addEventListener('paso', (e) => setPasos((p) => [...p, JSON.parse((e as MessageEvent).data)]))
        es.addEventListener('hallazgos', (e) => setHallazgos(JSON.parse((e as MessageEvent).data)))
        es.addEventListener('candidatos', (e) => setCandidatos(JSON.parse((e as MessageEvent).data)))
        es.addEventListener('fin', (e) => {
          const f: Fin = JSON.parse((e as MessageEvent).data)
          setFin(f)
          setEstado(f.estado)
          if (f.error) setError(f.error)
          es.close()
        })
        es.onerror = () => {
          if (es.readyState === EventSource.CLOSED) return
          es.close()
          setEstado('error')
          setError('Se perdió la conexión con el servidor local.')
        }
      } catch (e) {
        setEstado('error')
        setError(String((e as Error).message ?? e))
      }
    },
    [caso],
  )

  const detener = useCallback(async () => {
    if (id) await api.detener(id).catch(() => undefined)
  }, [id])

  return { estado, id, cliente, pasos, hallazgos, candidatos, fin, error, lanzar, detener }
}
