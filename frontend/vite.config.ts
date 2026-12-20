import react from '@vitejs/plugin-react'
import path from 'node:path'
import { defineConfig, loadEnv } from 'vite'
import { puenteAgente } from './servidor/agente.ts'

// El puente al agente vive dentro del servidor de Vite (ver docs/contrato-puente.md).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'AGENTE_') // nunca con prefijo VITE_: no llega al navegador
  const raiz = path.resolve(import.meta.dirname, env.AGENTE_RAIZ ?? '..')
  return {
    // dos páginas: el panel (index.html) y el pitch en una pestaña aparte (pitch.html)
    build: { rollupOptions: { input: { panel: path.resolve(import.meta.dirname, 'index.html'), pitch: path.resolve(import.meta.dirname, 'pitch.html') } } },
    plugins: [
      react(),
      puenteAgente({
        raiz,
        python: env.AGENTE_PYTHON ?? path.join(raiz, '.venv', ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python'])),
        simulado: env.AGENTE_SIMULADO === '1',
      }),
    ],
  }
})
