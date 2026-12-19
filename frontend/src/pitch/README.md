# Pitch (diapositivas)

Las diapositivas del pitch son una página aparte del panel, hecha con React. El guion y el banco de cifras
están en [`docs/pitch.md`](../../../docs/pitch.md): **los números del pitch salen de ahí**, no se inventan.

## Levantarlo

Solo hace falta Node 20 o más nuevo; no necesita Python ni el agente.

```bash
git pull
cd frontend
npm install        # solo la primera vez, o si cambió package.json
npm run pitch      # abre http://localhost:5173/pitch.html
```

Si el puerto 5173 está ocupado, Vite usa el siguiente libre (5174, 5175…) y lo muestra en la terminal.

## Iterar

Cada cambio que guardes se ve al instante en el navegador, sin recargar.

| Qué cambiar | Dónde |
|---|---|
| Texto y orden de las diapositivas | `Pitch.tsx`, arreglo `DIAPOSITIVAS` (cada diapositiva es un bloque; `pasos` son las apariciones dentro de ella) |
| Estilos del pitch | `pitch.css` |
| Ilustración de la escuela | `escuela.tsx` |
| Colores y fuentes compartidas con el panel | `../estilo.css` (ojo: también cambia el panel) |

Teclas al presentar:

| Tecla | Qué hace |
|---|---|
| → ↓ espacio Enter | Avanza |
| ← ↑ Retroceso | Retrocede |
| Inicio / Fin | Primera / última diapositiva |
| N | Muestra u oculta las notas del orador |
| F | Pantalla completa |

## Compartir los cambios

Trabaja en tu rama y sube con `git push`; no edites `docs/pitch.md` sin acuerdo de quien presenta.
