import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, usePeticion } from './api.ts'
import './estilo.css'
import type { Ctx } from './ui/contexto.ts'
import { Icono, type NombreIcono } from './ui/iconos.tsx'
import { BandejaGlass } from './vistas/Bandeja.tsx'
import { CasoLayout } from './vistas/Caso.tsx'
import { ConectarIA } from './vistas/ConectarIA.tsx'
import { HallazgosGlass } from './vistas/Hallazgos.tsx'
import { CLAVE_INICIO, Inicio } from './vistas/Inicio.tsx'
import { Informe } from './vistas/Informe.tsx'
import { FichaLicitacion } from './vistas/Licitacion.tsx'
import { Oferta } from './vistas/Oferta.tsx'
import { PerfilVista } from './vistas/Perfil.tsx'
import { Postulacion } from './vistas/Postulacion.tsx'
import { PanelControl } from './vistas/PanelControl.tsx'
import { Charlas } from './vistas/Charlas.tsx'
import { Presupuesto } from './vistas/Presupuesto.tsx'
import { RiesgoCaso } from './vistas/Riesgo.tsx'
import { Consulta } from './vistas/Consulta.tsx'
import { CLAVE_RECORRIDO, Recorrido } from './vistas/Recorrido.tsx'
import { abrirChat, useChatActual, useChatsRecientes } from './ui/chats.ts'

document.documentElement.dataset.perfil = 'ofertante'

/**
 * Barra de herramientas del panel. Agregar una herramienta nueva es sumar una línea aquí: aparece con su
 * ícono, en su grupo, y también en la barra compacta.
 */
type Herramienta = { to: string; icono: NombreIcono; texto: string; activa: (ruta: string) => boolean; tour?: string }
const GRUPOS: { titulo: string; items: Herramienta[] }[] = [
  {
    titulo: 'Herramientas',
    items: [
      { to: '/panel', icono: 'panel', texto: 'Panel de control', activa: (r) => r === '/panel' },
      { to: '/', icono: 'bandeja', texto: 'Oportunidades', activa: (r) => r === '/' || r.startsWith('/caso') || r.startsWith('/licitacion') },
      { to: '/postulacion', icono: 'postulacion', texto: 'Postulación', activa: (r) => r === '/postulacion', tour: 'postulacion-nav' },
    ],
  },
  {
    titulo: 'Tu empresa',
    items: [
      { to: '/perfil', icono: 'perfil', texto: 'Mi empresa', activa: (r) => r === '/perfil', tour: 'empresa' },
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

function Shell() {
  // la plataforma es solo para el sector privado: un único panel, el de la empresa que evalúa licitaciones
  const perfil = 'ofertante' as const
  const { error: sinAgente } = usePeticion(api.config)
  // App de IA con sesión iniciada (Codex, Claude Code): con ella piensa el agente, sin clave de API.
  const { datos: ias } = usePeticion(api.clisIA)
  const iaConectada = (ias ?? []).filter((c) => c.sesion)
  const { pathname } = useLocation()
  const ir = useNavigate()
  const [compacta, setCompacta] = useState(() => localStorage.getItem(CLAVE_COMPACTA) === '1')
  const alternarCompacta = () => setCompacta((c) => { localStorage.setItem(CLAVE_COMPACTA, c ? '0' : '1'); return !c })
  // El copiloto queda montado una vez abierto: cambiar de menú no corta la respuesta ni borra la charla.
  const enChat = pathname === '/consulta'
  const [chatMontado, setChatMontado] = useState(enChat)
  if (enChat && !chatMontado) setChatMontado(true)
  // el recorrido en vivo parte al entrar desde la portada (o la primera vez en este navegador)
  const [recorrido, setRecorrido] = useState(() => sessionStorage.getItem(CLAVE_RECORRIDO) === 'pendiente' || !localStorage.getItem(CLAVE_RECORRIDO))
  const cerrarRecorrido = () => {
    sessionStorage.removeItem(CLAVE_RECORRIDO)
    localStorage.setItem(CLAVE_RECORRIDO, 'visto')
    setRecorrido(false)
  }

  // la primera visita de la sesión parte en la pantalla de inicio
  if (pathname === '/' && !sessionStorage.getItem(CLAVE_INICIO)) return <Navigate to="/inicio" replace />

  const item = (to: string, icono: NombreIcono, texto: string, actual: boolean, tour?: string) => (
    <Link to={to} className="lateral__item" aria-current={actual ? 'page' : undefined} data-tour={tour} title={compacta ? texto : undefined}>
      <Icono nombre={icono} />
      <span className="lateral__texto">{texto}</span>
    </Link>
  )

  return (
    <>
      <div className="fondo" aria-hidden><div className="fondo__grano" /></div>
      <div className={`app${compacta ? ' app--compacta' : ''}`}>
        <aside className="lateral vidrio">
          <div className="lateral__cabeza">
            <Link to="/inicio" className="marca" title="Pantalla de inicio">
              <span className="marca__signo">R/</span>
              <span className="marca__nombre lateral__texto">Revisor de licitaciones<small>Sector privado</small></span>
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
                {g.items.map((h) => <div key={h.to}>{item(h.to, h.icono, h.texto, h.activa(pathname), h.tour)}</div>)}
              </div>
            ))}
          </nav>
          <button className="lateral__recorrido lateral__texto" onClick={() => setRecorrido(true)}>Ver el recorrido guiado</button>
          <p className="lateral__pie lateral__texto">
            El agente propone. <strong>Tú decides</strong> si postulas.
          </p>
        </aside>

        <div className="principal">
          <header className="barra">
            {sinAgente ? (
              <span className="agente-estado" data-tour="agente" title="No se pudo conectar con el agente local">
                <span className="punto punto--error" />Agente desconectado
              </span>
            ) : (
              <Link to="/consulta" className="agente-estado" data-tour="agente"
                title={iaConectada.length ? `Con sesión: ${iaConectada.map((c) => `${c.nombre} (${c.cuenta})`).join(', ')}` : 'Inicia sesión con la cuenta de tu empresa en Codex o Claude Code'}>
                <span className={iaConectada.length ? 'punto' : 'punto punto--apagado'} />
                {ias == null ? 'Revisando tu IA…' : iaConectada.length ? `IA de la empresa · ${iaConectada[0].nombre}` : 'IA de la empresa sin sesión'}
              </Link>
            )}
          </header>
          <div className={`contenido${enChat ? ' contenido--workbench' : ''}`} role="main">
            {!enChat && (
              <div className="pagina" key={pathname.split('/').slice(0, 3).join('/')}>
                <Outlet context={{ perfil } satisfies Ctx} />
              </div>
            )}
            {chatMontado && (
              <div className="pagina-chat" hidden={!enChat}>
                <Consulta />
              </div>
            )}
          </div>
        </div>
      </div>
      {recorrido && <Recorrido onCerrar={cerrarRecorrido} />}
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <Routes>
        <Route path="inicio" element={<Inicio />} />
        <Route element={<Shell />}>
          <Route index element={<BandejaGlass />} />
          <Route path="perfil" element={<PerfilVista />} />
          <Route path="conectar" element={<ConectarIA />} />
          <Route path="consulta" element={null} />
          <Route path="postulacion" element={<Postulacion />} />
          <Route path="panel" element={<PanelControl />} />
          <Route path="charlas" element={<Charlas />} />
          <Route path="licitacion/:codigo" element={<FichaLicitacion />} />
          <Route path="caso/:caso" element={<CasoLayout />}>
            <Route index element={<HallazgosGlass />} />
            <Route path="riesgo" element={<RiesgoCaso />} />
            <Route path="presupuesto" element={<Presupuesto />} />
            <Route path="informe" element={<Informe />} />
            <Route path="oferta" element={<Oferta />} />
          </Route>
        </Route>
      </Routes>
    </HashRouter>
  </StrictMode>,
)
