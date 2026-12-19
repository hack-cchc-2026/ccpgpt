// Regresión A10-14: nada que venga del agente o de los documentos entra crudo al informe.
// Correr: TZ=America/Santiago node --experimental-strip-types frontend/scripts/prueba_informe_xss.ts
import { htmlInforme } from '../src/informe/imprimible.ts'

const h = htmlInforme({
  licitacion: { codigo: '1"}</style><script>x</script>', nombre: 'n', mandante: 'm', tipo_mandante: 'MOP',
    monto_estimado_clp: 1, documentos: [] } as never,
  aprobados: [{ hallazgo_id: 'H1', modulo: 'C', tipo: 'x', severidad: '<b>', doc_id: '<img src=x onerror=alert(1)>',
    pagina: 1, cita_textual: 'c', explicacion: 'e', candidato_id: null, estado: 'pendiente' }] as never,
  descartados: [], pendientes: 0, de: () => undefined, verificadas: true, ficticia: false,
} as never)
const fallas = ['<img src=x', '<script>x', 'sev--<b>'].filter((p) => h.includes(p))
if (fallas.length) { console.error('XSS en el informe:', fallas); process.exit(1) }
console.log('ok: informe sin marcado inyectado')
