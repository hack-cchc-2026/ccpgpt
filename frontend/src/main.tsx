import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, EVENTO_IA, usePeticion } from './api.ts'
import './estilo.css'
import type { Ctx } from './ui/contexto.ts'
import { minvuVigente, useEmpresaMOP } from './ui/empresa.ts'
import { Icono, type NombreIcono } from './ui/iconos.tsx'
import { capitalizar } from './formato.ts'
import { deshacerQuitar, olvidarQuitado, useProyectosSeguidos, useSeguimientoSinGuardar, useUltimoQuitado } from './ui/seguimiento.ts'
import { Signo } from './ui/signo.tsx'
import { Contencion } from './ui/contencion.tsx'
import { BandejaGlass } from './vistas/Bandeja.tsx'
import { ConectarIA } from './vistas/ConectarIA.tsx'
import { Consulta } from './vistas/Consulta.tsx'
import { Expediente } from './vistas/Expediente.tsx'
import { CLAVE_INICIO, Inicio } from './vistas/Inicio.tsx'
import { PerfilVista } from './vistas/Perfil.tsx'
import { Postulacion } from './vistas/Postulacion.tsx'
import { Charlas } from './vistas/Charlas.tsx'
import { Costos } from './vistas/Costos.tsx'
import { CLAVE_RECORRIDO, Recorrido, type ModoRecorrido } from './vistas/Recorrido.tsx'
import { Seguimiento } from './vistas/Seguimiento.tsx'
import { abrirChat, useChatActual, useChatsRecientes } from './ui/chats.ts'

document.documentElement.dataset.perfil = 'ofertante'

/**
 * Barra de herramientas del panel. Organizada por el flujo real de la constructora:
 * Copiloto → Proyectos (Seguimiento, Explorar, Cruce MOP) → Tu empresa.
 */
type Herramienta = {
  to: string
  icono: NombreIcono
  texto: string
  activa: (ruta: string) => boolean
  tour?: string
  insignia?: 'activos' | 'mop'
}

const GRUPOS: { titulo: string; items: Herramienta[] }[] = [
  {
    titulo: 'Proyectos',
    items: [
      {
        to: '/',
        icono: 'seguimiento',
        texto: 'Seguimiento',
        activa: (r) => r === '/' || r === '/seguimiento' || r.startsWith('/proyecto') || r.startsWith('/caso') || r.startsWith('/licitacion'),
        tour: 'seguimiento-nav',
        insignia: 'activos',
      },
      {
        to: '/explorar',
        icono: 'explorar',
        texto: 'Explorar obras',
        activa: (r) => r === '/explorar',
        tour: 'explorar-nav',
      },
      {
        to: '/postulacion',
        icono: 'postulacion',
        texto: 'Cruce masivo MOP',
        activa: (r) => r === '/postulacion',
        tour: 'postulacion-nav',
      },
    ],
  },
  {
    titulo: 'Tu empresa',
    items: [
      { to: '/perfil', icono: 'perfil', texto: 'Mi empresa', activa: (r) => r === '/perfil', tour: 'empresa-nav', insignia: 'mop' },
      { to: '/costos', icono: 'presupuesto', texto: 'Costos de mi empresa', activa: (r) => r === '/costos', tour: 'costos-nav' },
      { to: '/conectar', icono: 'ia', texto: 'Conecta tu IA', activa: (r) => r === '/conectar', tour: 'conectar-ia' },
    ],
  },
]
const CLAVE_COMPACTA = 'ccpgpt:lateral-compacta'

/**
 * Las 4 charlas más recientes, solo mientras estás en el copiloto: fuera de él la barra queda limpia.
 * El resto se encuentra en «Todas las charlas» (buscador, por fecha y por licitación).
 */
function ChatsLateral({ enChat }: { enChat: boolean }) {
  const chats = useChatsRecientes(4)
  const actual = useChatActual()
  const { pathname } = useLocation()
  const ir = useNavigate()
  return (
    <ul className="lateral__chats" aria-label="Conversaciones guardadas">
      <li>
        <button type="button" className="lateral__chat lateral__chat--nueva" onClick={() => { abrirChat(null); ir('/consulta') }}>
          <Icono nombre="mas" />Nueva charla
        </button>
      </li>
      {chats.map((c) => (
        <li key={c.sesion_id}>
          <button type="button" className="lateral__chat" aria-current={enChat && c.sesion_id === actual ? 'true' : undefined}
            title={`${c.titulo ?? 'Conversación'}${c.codigos?.length ? ` · ${c.codigos.join(', ')}` : ''}`}
            onClick={() => { abrirChat(c.sesion_id); ir('/consulta') }}>
            {c.titulo ?? 'Conversación'}
          </button>
        </li>
      ))}
      <li>
        <Link to="/charlas" className="lateral__chat lateral__chat--todas" aria-current={pathname === '/charlas' ? 'page' : undefined}>Todas las charlas →</Link>
      </li>
    </ul>
  )
}

const PANTALLA_ANGOSTA = '(max-width: 760px)'

function useAngosta(): boolean {
  const [angosta, setAngosta] = useState(() => window.matchMedia(PANTALLA_ANGOSTA).matches)
  useEffect(() => {
    const mq = window.matchMedia(PANTALLA_ANGOSTA)
    const cambiar = () => setAngosta(mq.matches)
    mq.addEventListener('change', cambiar)
    return () => mq.removeEventListener('change', cambiar)
  }, [])
  return angosta
}

function Shell() {
  const perfil = 'ofertante' as const
  const { error: sinAgente } = usePeticion(api.config)
  const { datos: ias } = usePeticion(api.clisIA, EVENTO_IA)
  const iaConectada = (ias ?? []).filter((c) => c.sesion && c.conectada)
  const proyectos = useProyectosSeguidos()
  const sinGuardar = useSeguimientoSinGuardar()
  const activosCount = proyectos.filter((p) => p.etapa !== 'cerrada').length
  const { perfil: perfilMOP, minvu, rut: rutEmpresa } = useEmpresaMOP()
  const minvuOk = minvuVigente(minvu)

  const { pathname } = useLocation()
  const ir = useNavigate()
  const [compactaGuardada, setCompactaGuardada] = useState(() => localStorage.getItem(CLAVE_COMPACTA) === '1')
  // en un celular el menú parte achicado (si no, tapa la pantalla); abrirlo ahí no cambia la preferencia de escritorio
  const angosta = useAngosta()
  // se guarda en qué sección se abrió: al cambiar de sección vuelve a achicarse solo
  const [abiertaEn, setAbiertaEn] = useState<string | null>(null)
  const compacta = angosta ? abiertaEn !== pathname : compactaGuardada
  const alternarCompacta = () => {
    if (angosta) return setAbiertaEn((a) => (a === pathname ? null : pathname))
    setCompactaGuardada((c) => { localStorage.setItem(CLAVE_COMPACTA, c ? '0' : '1'); return !c })
  }
  const enChat = pathname === '/consulta'
  const [chatMontado, setChatMontado] = useState(enChat)
  if (enChat && !chatMontado) setChatMontado(true)

  const [modoRecorrido, setModoRecorrido] = useState<ModoRecorrido>(() =>
    new URLSearchParams(window.location.search).get('demo') === '1' ? 'demo' : 'guiado',
  )
  const [recorrido, setRecorrido] = useState(
    () =>
      new URLSearchParams(window.location.search).get('demo') === '1' ||
      sessionStorage.getItem(CLAVE_RECORRIDO) === 'pendiente' ||
      !localStorage.getItem(CLAVE_RECORRIDO),
  )
  const abrirRecorrido = (modo: ModoRecorrido) => {
    setModoRecorrido(modo)
    setRecorrido(true)
  }
  const cerrarRecorrido = () => {
    sessionStorage.removeItem(CLAVE_RECORRIDO)
    localStorage.setItem(CLAVE_RECORRIDO, 'visto')
    setRecorrido(false)
  }

  // Atajo rápido de presentador: Alt+D abre el Modo Demo desde cualquier vista
  useEffect(() => {
    const alTecla = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === 'd') {
        e.preventDefault()
        abrirRecorrido('demo')
      }
    }
    window.addEventListener('keydown', alTecla)
    return () => window.removeEventListener('keydown', alTecla)
  }, [])

  // cada sección (y cada expediente) abre desde arriba; los módulos dentro de un expediente mantienen el scroll
  const pagina = pathname.split('/').slice(0, 3).join('/')
  useEffect(() => { window.scrollTo(0, 0) }, [pagina])

  // la primera visita de la sesión parte en la pantalla de inicio (salvo ?demo=1 para presentar directo)
  const esDemoUrl = new URLSearchParams(window.location.search).get('demo') === '1'
  if (esDemoUrl && !sessionStorage.getItem(CLAVE_INICIO)) sessionStorage.setItem(CLAVE_INICIO, '1')
  if (pathname === '/' && !esDemoUrl && !sessionStorage.getItem(CLAVE_INICIO)) return <Navigate to="/inicio" replace />

  const item = (to: string, icono: NombreIcono, texto: string, actual: boolean, tour?: string, insignia?: Herramienta['insignia']) => (
    <Link to={to} className="lateral__item" aria-current={actual ? 'page' : undefined} data-tour={tour} title={compacta ? texto : undefined}>
      <Icono nombre={icono} />
      <span className="lateral__texto">{texto}</span>
      {!compacta && insignia === 'activos' && activosCount > 0 && (
        <span className="lateral__contador mono">{activosCount}</span>
      )}
      {!compacta && insignia === 'mop' && (perfilMOP?.estado === 'inscrito' || minvuOk) && (
        <span className="lateral__mop-ok" title={perfilMOP?.estado === 'inscrito' ? `MOP vigente · ${perfilMOP.rut}` : `MINVU declarado · ${rutEmpresa}`} />
      )}
    </Link>
  )

  return (
    <>
      <div className="fondo" aria-hidden><div className="fondo__grano" /></div>
      <div className={`app${compacta ? ' app--compacta' : ''}`}>
        <aside className="lateral vidrio">
          <div className="lateral__cabeza">
            <Link to="/inicio" className="marca" title="Pantalla de inicio">
              <Signo />
              <span className="marca__nombre lateral__texto">Blueprint<small>Sector privado</small></span>
            </Link>
            <button type="button" className="lateral__alternar" onClick={alternarCompacta}
              aria-label={compacta ? 'Mostrar el panel completo' : 'Achicar el panel'} title={compacta ? 'Mostrar el panel completo' : 'Achicar el panel'}>
              <Icono nombre="lateral" />
            </button>
          </div>
          <nav className="lateral__nav" aria-label="Secciones">
            <p className="lateral__grupo"><span className="lateral__texto">Copiloto</span></p>
            <div className="lateral__fila">
              {item('/consulta', 'consulta', 'Pregúntale al agente', enChat || (compacta && pathname === '/charlas'), 'consulta-nav')}
              {compacta && (
                <button type="button" className="lateral__nueva" title="Nueva charla" aria-label="Nueva charla"
                  onClick={() => { abrirChat(null); ir('/consulta') }}>
                  <Icono nombre="mas" />
                </button>
              )}
            </div>
            {!compacta && (enChat || pathname === '/charlas') && <ChatsLateral enChat={enChat} />}
            {GRUPOS.map((g) => (
              <div key={g.titulo} className="lateral__seccion">
                <p className="lateral__grupo"><span className="lateral__texto">{g.titulo}</span></p>
                {g.items.map((h) => <div key={h.to}>{item(h.to, h.icono, h.texto, h.activa(pathname), h.tour, h.insignia)}</div>)}
              </div>
            ))}
          </nav>
          <div className="lateral__recorridos lateral__texto">
            <button type="button" className="lateral__recorrido lateral__recorrido--demo" onClick={() => abrirRecorrido('demo')} title="Recorrido pitch con zoom suave para presentar en vivo (Alt+D)">
              ▶ Recorrido pitch
            </button>
            <button type="button" className="lateral__recorrido" onClick={() => abrirRecorrido('guiado')}>
              Ver el recorrido guiado
            </button>
          </div>
          <p className="lateral__pie lateral__texto">
            El agente propone. <strong>Tú decides</strong> si postulas.
          </p>
        </aside>

        <div className="principal">
          <header className="barra">
            {perfilMOP?.estado === 'inscrito' && (
              <Link to="/perfil" className="agente-estado" title="Certificado MOP vigente">
                <span className="punto" />
                MOP · {perfilMOP.rut}
              </Link>
            )}
            {minvuOk && (
              <Link to="/perfil" className="agente-estado" title="Inscripción MINVU (DS 127) declarada">
                <span className="punto" />
                MINVU · {rutEmpresa}
              </Link>
            )}
            {sinGuardar && (
              <span className="agente-estado" role="status" title="Tus cambios siguen en este equipo. Blueprint vuelve a intentar guardarlos cada medio minuto.">
                <span className="punto punto--error" />Cambios sin guardar
              </span>
            )}
            {sinAgente ? (
              <span className="agente-estado" data-tour="agente" title="No se pudo conectar con el agente local">
                <span className="punto punto--error" />Agente desconectado
              </span>
            ) : (
              <Link to={ias != null && !iaConectada.length ? '/conectar' : '/consulta'} className="agente-estado" data-tour="agente"
                title={iaConectada.length ? `Conectada: ${iaConectada.map((c) => `${c.nombre} (${c.cuenta})`).join(', ')}` : 'Conecta Claude Code o Codex en «Conecta tu IA», con la cuenta de tu empresa'}>
                <span className={iaConectada.length ? 'punto' : 'punto punto--apagado'} />
                {ias == null ? 'Revisando tu IA…' : iaConectada.length ? `Proveedor de IA conectado · ${iaConectada[0].nombre}` : 'Proveedor de IA desconectado'}
              </Link>
            )}
          </header>
          <div className={`contenido${enChat ? ' contenido--workbench' : ''}`} role="main">
            {!enChat && (
              <div className="pagina" key={pagina}>
                <Contencion><Outlet context={{ perfil } satisfies Ctx} /></Contencion>
              </div>
            )}
            {chatMontado && (
              <div className="pagina-chat" hidden={!enChat}>
                <Contencion><Consulta /></Contencion>
              </div>
            )}
          </div>
        </div>
      </div>
      {recorrido && <Recorrido modo={modoRecorrido} onCerrar={cerrarRecorrido} />}
      <AvisoQuitado />
    </>
  )
}

/** Quitar del seguimiento es de un clic: este aviso deja deshacerlo unos segundos, con etapa y notas intactas. */
function AvisoQuitado() {
  const quitado = useUltimoQuitado()
  useEffect(() => {
    if (!quitado) return
    const reloj = setTimeout(olvidarQuitado, 8000)
    return () => clearTimeout(reloj)
  }, [quitado])
  if (!quitado) return null
  return (
    <div className="aviso-deshacer vidrio" role="status">
      <span>Quitaste <strong>{capitalizar(quitado.proyecto.nombre)}</strong> del seguimiento.</span>
      <button type="button" className="btn btn--secondary btn--sm" onClick={deshacerQuitar}>Deshacer</button>
    </div>
  )
}

/** Una dirección que no existe (o un expediente sin código) muestra el menú y una salida, no una pantalla vacía. */
function NoEncontrada() {
  const { pathname } = useLocation()
  return (
    <section className="tarjeta vidrio">
      <Link to="/" className="volver">← Volver a Seguimiento</Link>
      <h2 className="tarjeta__t" style={{ marginTop: 12 }}>Esta página no existe</h2>
      <p className="aviso aviso--caja">
        No hay nada en «{pathname}». Revisa el enlace o busca la licitación en <Link to="/explorar">Explorar obras</Link>.
      </p>
    </section>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <Routes>
        <Route path="inicio" element={<Inicio />} />
        <Route element={<Shell />}>
          <Route index element={<Seguimiento />} />
          <Route path="seguimiento" element={<Seguimiento />} />
          <Route path="explorar" element={<BandejaGlass />} />
          <Route path="perfil" element={<PerfilVista />} />
          <Route path="costos" element={<Costos />} />
          <Route path="conectar" element={<ConectarIA />} />
          <Route path="consulta" element={null} />
          <Route path="postulacion" element={<Postulacion />} />
          <Route path="panel" element={<Navigate to="/seguimiento" replace />} />
          <Route path="charlas" element={<Charlas />} />
          <Route path="proyecto/:codigo" element={<Expediente />} />
          <Route path="licitacion/:codigo" element={<Expediente />} />
          <Route path="caso/:caso/*" element={<Expediente />} />
          <Route path="*" element={<NoEncontrada />} />
        </Route>
      </Routes>
    </HashRouter>
  </StrictMode>,
)
