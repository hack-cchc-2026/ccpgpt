# Frontend — Revisor de licitaciones (demo en vivo)

Panel web que lanza el agente del repo y muestra su trabajo en vivo. No hay backend aparte: el
servidor de desarrollo de Vite incluye un puente (`servidor/agente.ts`) que ejecuta el harness
como comando y transmite sus trazas al navegador. El contrato con el harness está en
[`docs/contrato-puente.md`](../docs/contrato-puente.md).

## Levantar

```bash
cd frontend
npm install
cp .env.example .env.local   # opcional
npm run dev                  # http://localhost:5173
```

Requisitos: Node 22.13 o superior (usa `node:sqlite`) y el entorno del harness en `../.venv`.

## Vistas

Blueprint trabaja para la constructora que oferta (sector privado). El modo mandante se quitó.

| Ruta | Vista | Qué muestra |
|---|---|---|
| `#/inicio` | Inicio | Qué hace la plataforma y la entrada al recorrido guiado |
| `#/consulta`, `#/charlas` | Pregúntale al agente, Charlas | Chat con la IA conectada y el historial de charlas |
| `#/seguimiento` | Seguimiento | Licitaciones en estudio por etapa (tablero, cronograma, lista) |
| `#/explorar` | Explorar obras | Obras abiertas de Mercado Público, filtrables |
| `#/postulacion` | Cruce masivo MOP | Vigencia MOP del RUT cruzada contra licitaciones activas |
| `#/perfil` | Mi empresa | Registro MOP (DS 75) y MINVU (DS 127) de la constructora |
| `#/conectar` | Conecta tu IA | Conectar Claude, Codex o Gemini por MCP, con la cuenta de la empresa |
| `#/proyecto/<código>` | Expediente | Los 6 pasos de una licitación, de la ficha al paquete de oferta |

## Modos de ejecución del agente

| Modo | Qué hace | Requiere |
|---|---|---|
| En vivo | Usa la IA conectada en «Conecta tu IA» (CLI con la sesión de la cuenta de la empresa; sin claves de API) | Claude Code, Codex o Gemini CLI con sesión iniciada |
| Grabado | Repite una corrida grabada; plan B de la demo | Grabaciones en `../evals/grabaciones/` |
| Simulado | Agente falso que escribe las mismas tablas; para desarrollar la interfaz | `AGENTE_SIMULADO=1` en `.env.local` |

## Datos reales de Mercado Público

`src/datos/mercado.json` es una muestra de obras abiertas, adjudicadas y desiertas, bajada de la
API de Mercado Público para que la demo funcione sin red. Para actualizarla:

```bash
MP_TICKET=<tu ticket> node scripts/mercado.mjs
```

- El ticket se lee solo del entorno; no se guarda en ningún archivo.
- El script descarta los datos de personas (funcionarios, responsables, proveedores y sus RUT).
- La API no entrega los documentos de la licitación (bases, EETT, itemizado): están en los anexos
  de la ficha pública. Por eso las obras reales aún no pasan por el agente.

## Qué es real y qué es de ejemplo

- **Real (del agente):** módulo C del caso C01: pasos, citas verificadas, costo.
- **Real (Mercado Público):** oportunidades, fichas, calendario y las estadísticas de presupuesto.
- **De ejemplo (marcado «ficticia»):** casos I01, I02, I03, I05, el perfil de empresa, la
  admisibilidad y los documentos de la oferta (`src/datos/ilustrativos.ts`).
- Las decisiones humanas (aprobar, editar, descartar) se guardan en el navegador.

## Estructura

```
servidor/agente.ts           puente: endpoints /api/* dentro del servidor de Vite
servidor/agente_simulado.mjs agente falso para desarrollo
scripts/mercado.mjs          baja la muestra de Mercado Público
src/main.tsx                 marco y rutas
src/vistas/                  Bandeja, Caso (Hallazgos, Presupuesto, Informe, Oferta), Licitación, Perfil
src/ui/                      componentes comunes, íconos y contexto
src/datos/                   mercado (real) e ilustrativos (de ejemplo)
src/estilo.css               estilo liquid glass sobre el kit de public/assets
```

El estilo usa el kit de la skill Taste (`public/assets`: sistema y capa de movimiento) con
tokens gris/negro.
