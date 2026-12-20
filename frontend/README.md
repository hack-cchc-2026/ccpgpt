# Frontend: panel de Blueprint

Panel web para la constructora. Lo acompaña un puente (`servidor/agente.ts`) que llama al motor en Python, a la
memoria local y a la IA de la empresa. En desarrollo el puente corre dentro de Vite; en la app de escritorio lo sirve
`servidor/servidor.ts`. El contrato con el harness de evaluación está en
[`docs/contrato-puente.md`](../docs/contrato-puente.md).

## Levantar

```bash
cd frontend
npm install
cp .env.example .env.local   # opcional
npm run dev                  # http://localhost:5173
```

Requisitos: Node 24 o superior y el entorno de Python en `../.venv`.

## Vistas

| Ruta | Vista | Qué muestra |
|---|---|---|
| `/inicio` | Inicio | Entrada y recorrido guiado |
| `/` | Seguimiento | Los proyectos que la empresa sigue: tablero, cronograma y lista |
| `/explorar` | Explorar obras | Obras abiertas, por región y cierre |
| `/consulta`, `/charlas` | Pregúntale al agente, Charlas | El copiloto y las conversaciones guardadas |
| `/postulacion` | Cruce masivo MOP | La empresa contra muchas licitaciones a la vez (DS 75 y DS 127) |
| `/perfil` | Mi empresa | RUT y registros MOP y MINVU |
| `/conectar` | Conecta tu IA | Conexión con la cuenta de IA de la empresa |
| `/proyecto/CÓDIGO` | Expediente | Los 6 pasos de una licitación |

## La IA

El copiloto y las revisiones usan Claude Code, Codex o Gemini CLI con la sesión que la empresa ya tiene. No se pide ni
se guarda una clave de API. Para desarrollar la interfaz sin IA, `AGENTE_SIMULADO=1` en `.env.local` habilita un agente
falso en los casos de evaluación.

## App de escritorio

```bash
npm run app              # compila y abre la app con Electron, sobre el repo y su .venv
npm run app:empaquetar   # arma la app en release/ (necesita uv y el .venv)
npm run app:instalador   # arma el instalador: .dmg en Mac, .exe en Windows, AppImage en Linux
```

- El instalador se arma en el mismo sistema para el que es: el `.dmg`, en un Mac.
- La app guarda sus datos en la carpeta de usuario (en Mac, `~/Library/Application Support/Blueprint/blueprint`).
  Al actualizarla se renueva el código y los datos no se tocan.
- Preparar un Mac: instala Node 24 y [uv](https://docs.astral.sh/uv/), crea el `.venv` del repo con
  `pip install -e ".[dev,bip]"` (el empaquetado copia de ahí los paquetes) y corre `npm install` en `frontend/`.
- El `.dmg` lleva solo una **firma local** (`"identity": "-"`), sin certificado: en otro Mac hay que autorizarlo en
  Ajustes → Privacidad y seguridad. Para repartirlo sin ese aviso hace falta una cuenta de desarrollador de Apple.
- Instala la app en Aplicaciones antes de conectar tu IA: la conexión guarda la ruta de la app.
- Leer los registros MOP y MINVU necesita Chrome o Edge en el equipo, o el Chromium de Playwright.

## Pruebas

```bash
npm run build && npm run lint
node --experimental-strip-types scripts/prueba_panel.ts   # igual para las demás scripts/prueba_*.ts
```

`pytest` también corre los `scripts/prueba_*`.

## Datos reales de Mercado Público

`src/datos/mercado.json` es una muestra de obras abiertas, adjudicadas y desiertas, bajada de la
API de Mercado Público para que la demo funcione sin red. Para actualizarla:

```bash
MP_TICKET=<tu ticket> node scripts/mercado.mjs
```

- El ticket se lee solo del entorno; no se guarda en ningún archivo.
- El script descarta los datos de personas (funcionarios, responsables, proveedores y sus RUT).
- La API no entrega los documentos de la licitación (bases, EETT, itemizado): se bajan de la ficha pública, con el
  CAPTCHA resuelto por una persona.

## Qué es real y qué es de ejemplo

- **Real:** lo que se descarga de Mercado Público, las fichas, los cálculos del motor y los hallazgos del agente.
- **De ejemplo (marcado «ejemplo»):** los casos de `src/datos/ilustrativos.ts`, con su perfil de empresa y su oferta.
- El seguimiento y las charlas se guardan en `../estado/memoria.sqlite`. Lo que se aprueba o descarta en un hallazgo
  queda en el navegador.

## Estructura

```
servidor/agente.ts           puente: endpoints /api/*
servidor/chat_agente.ts      conversación con la IA de la empresa
servidor/servidor.ts         servidor propio (app de escritorio)
servidor/*.py                memoria, motor y cliente, en Python
electron/                    app de escritorio
scripts/                     pruebas, muestra de Mercado Público y empaquetado de Python
src/main.tsx                 marco y rutas
src/vistas/                  una por pantalla y por paso del expediente
src/ui/                      componentes comunes, seguimiento y empresa
src/datos/                   mercado (real) e ilustrativos (de ejemplo)
src/estilo.css               liquid glass sobre la gama azul del pitch
```
