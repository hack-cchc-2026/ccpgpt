import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Pitch } from './Pitch.tsx'

createRoot(document.getElementById('pitch')!).render(<StrictMode><Pitch /></StrictMode>)
