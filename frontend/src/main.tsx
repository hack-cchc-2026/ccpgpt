import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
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
import { Presupuesto } from './vistas/Presupuesto.tsx'
import { RiesgoCaso } from './vistas/Riesgo.tsx'
import { CLAVE_RECORRIDO, Recorrido } from './vistas/Recorrido.tsx'

document.documentElement.dataset.perfil = 'ofertante'

function Shell() {
  // la plataforma es solo para el sector privado: un único panel, el de la empresa que evalúa licitaciones
  const perfil = 'ofertante' as const
  const { error: sinAgente } = usePeticion(api.config)
  const { pathname } = useLocation()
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
    <Link to={to} className="lateral__item" aria-current={actual ? 'page' : undefined} data-tour={tour}>
      <Icono nombre={icono} />
      {texto}
    </Link>
  )

  return (
    <>
      <div className="fondo" aria-hidden><div className="fondo__grano" /></div>
      <div className="app">
        <aside className="lateral vidrio">
          <Link to="/inicio" className="marca" title="Pantalla de inicio">
            <span className="marca__signo">R/</span>
            <span className="marca__nombre">Revisor de licitaciones</span>
          </Link>
          <div className="identidad">
            <span className="identidad__punto" />
            <div>
              <b>Sector privado</b>
              <span>Evalúas cada licitación antes de postular</span>
            </div>
          </div>
          <nav className="lateral__nav" aria-label="Secciones">
            {item('/', 'bandeja', 'Oportunidades', pathname === '/' || pathname.startsWith('/caso') || pathname.startsWith('/licitacion'))}
            {item('/conectar', 'ia', 'Conecta tu IA', pathname === '/conectar', 'conectar-ia')}
            {item('/perfil', 'perfil', 'Mi empresa', pathname === '/perfil', 'empresa')}
          </nav>
          <button className="lateral__recorrido" onClick={() => setRecorrido(true)}>Ver el recorrido guiado</button>
          <p className="lateral__pie">
            El agente propone. <strong>Tú decides</strong> si postulas.
          </p>
        </aside>

        <div className="principal">
          <header className="barra">
            <span className="agente-estado" data-tour="agente" title={sinAgente ? 'No se pudo conectar con el agente local' : 'Agente local conectado'}>
              <span className={sinAgente ? 'punto punto--error' : 'punto'} />
              {sinAgente ? 'Agente desconectado' : 'Agente conectado'}
            </span>
          </header>
          <div className="contenido" role="main">
            <div className="pagina" key={pathname.split('/').slice(0, 3).join('/')}>
              <Outlet context={{ perfil } satisfies Ctx} />
            </div>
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
