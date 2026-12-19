import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Link, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, usePeticion, type Perfil } from './api.ts'
import './estilo.css'
import type { Ctx } from './ui/contexto.ts'
import { Icono, type NombreIcono } from './ui/iconos.tsx'
import { BandejaGlass } from './vistas/Bandeja.tsx'
import { CasoLayout } from './vistas/Caso.tsx'
import { HallazgosGlass } from './vistas/Hallazgos.tsx'
import { Informe } from './vistas/Informe.tsx'
import { FichaLicitacion } from './vistas/Licitacion.tsx'
import { Oferta } from './vistas/Oferta.tsx'
import { PerfilVista } from './vistas/Perfil.tsx'
import { Presupuesto } from './vistas/Presupuesto.tsx'

function Shell() {
  const [perfil, setPerfil] = useState<Perfil>(() => (localStorage.getItem('perfil') as Perfil) ?? 'mandante')
  useEffect(() => {
    localStorage.setItem('perfil', perfil)
    document.documentElement.dataset.perfil = perfil
  }, [perfil])
  const { error: sinAgente } = usePeticion(api.config)
  const { pathname } = useLocation()
  const navegar = useNavigate()
  // cada caso pertenece a un modo: al cambiar de modo se vuelve al inicio de ese modo
  const cambiarModo = (p: Perfil) => {
    if (p === perfil) return
    setPerfil(p)
    if (pathname !== '/perfil') navegar('/')
  }

  const item = (to: string, icono: NombreIcono, texto: string, actual: boolean) => (
    <Link to={to} className="lateral__item" aria-current={actual ? 'page' : undefined}>
      <Icono nombre={icono} />
      {texto}
    </Link>
  )

  return (
    <>
      <div className="fondo" aria-hidden><div className="fondo__grano" /></div>
      <div className="app">
        <aside className="lateral vidrio">
          <div className="marca">
            <span className="marca__signo">R/</span>
            <span className="marca__nombre">Revisor de licitaciones</span>
          </div>
          <div className="identidad">
            <span className="identidad__punto" />
            <div>
              <b>{perfil === 'mandante' ? 'Modo mandante' : 'Modo ofertante'}</b>
              <span>{perfil === 'mandante' ? 'Revisas tus bases antes de publicar' : 'Evalúas si te conviene postular'}</span>
            </div>
          </div>
          <nav className="lateral__nav" aria-label="Secciones">
            {item('/', 'bandeja', perfil === 'mandante' ? 'Mis licitaciones' : 'Oportunidades', pathname === '/' || pathname.startsWith('/caso') || pathname.startsWith('/licitacion'))}
            {item('/perfil', 'perfil', perfil === 'mandante' ? 'Unidad mandante' : 'Mi empresa', pathname === '/perfil')}
          </nav>
          <p className="lateral__pie">
            El agente propone. <strong>Tú decides</strong> qué se publica.
          </p>
        </aside>

        <div className="principal">
          <header className="barra">
            <span className="agente-estado" title={sinAgente ? 'No se pudo conectar con el agente local' : 'Agente local conectado'}>
              <span className={sinAgente ? 'punto punto--error' : 'punto'} />
              {sinAgente ? 'Agente desconectado' : 'Agente conectado'}
            </span>
            <div className="modo" role="radiogroup" aria-label="Modo de trabajo">
              <span className="modo__pista" data-lado={perfil} aria-hidden />
              {(['mandante', 'ofertante'] as const).map((p) => (
                <button key={p} role="radio" aria-checked={perfil === p} onClick={() => cambiarModo(p)}>
                  {p === 'mandante' ? 'Mandante' : 'Ofertante'}
                </button>
              ))}
            </div>
          </header>
          <div className="contenido" role="main">
            <div className="pagina" key={pathname.split('/').slice(0, 3).join('/')}>
              <Outlet context={{ perfil } satisfies Ctx} />
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<BandejaGlass />} />
          <Route path="perfil" element={<PerfilVista />} />
          <Route path="licitacion/:codigo" element={<FichaLicitacion />} />
          <Route path="caso/:caso" element={<CasoLayout />}>
            <Route index element={<HallazgosGlass />} />
            <Route path="presupuesto" element={<Presupuesto />} />
            <Route path="informe" element={<Informe />} />
            <Route path="oferta" element={<Oferta />} />
          </Route>
        </Route>
      </Routes>
    </HashRouter>
  </StrictMode>,
)
