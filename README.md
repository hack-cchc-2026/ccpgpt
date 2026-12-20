# Blueprint (ccpgpt)

Proyecto del equipo **ccpgpt** en el Hack 2026 CChC (18 al 20 de diciembre de 2026).
**Track:** Agentes para la cadena de valor.

**Un copiloto para que la constructora decida y prepare su oferta a obra pública, con cada dato citado
a su fuente.** Tiene dos puertas de entrada sobre el mismo motor:

- **Panel web**, que corre en el computador de la empresa.
- **Conector MCP** local, para usarlo dentro de Claude, Codex (ChatGPT), Copilot, Cursor o Gemini.

La IA es la que la empresa ya paga, con su propia sesión: no se necesita clave de API.

| Pregunta | Qué entrega |
| --- | --- |
| **¿Vale la pena ofertar?** | Presupuesto oficial traído a hoy con INE IPMIC, historia de la obra (BIP, relicitaciones, SEIA), comportamiento del organismo comprador y riesgo de desierta |
| **¿A qué precio?** | Curva de valor esperado por precio con el **costo propio** de la empresa y Monte Carlo del margen (P10, probabilidad de pérdida) |
| **¿Mi oferta queda admisible?** | Garantías, anexos, causales de rechazo e itemizado contrastados con la oferta, y requisitos del registro MOP (DS 75) o MINVU (DS 127) |

Las cifras salen de código determinista, no de la IA. Las afirmaciones sobre las bases llevan una cita
textual que el verificador (F4) compara contra la página. Los hallazgos quedan pendientes hasta que una
persona los aprueba.

## Empezar

Requisitos: Python 3.12 o superior, Node 22.13 o superior y, para el chat, Claude Code, Codex o Gemini
CLI con la sesión iniciada.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,bip]"     # en Windows: .venv\Scripts\pip

cd frontend
npm install
npm run dev                               # http://localhost:5173
```

En Windows, crea `frontend/.env.local` con `AGENTE_PYTHON` apuntando a `.venv\Scripts\python.exe` (ruta completa).

Luego abre **Conecta tu IA** en el panel, elige la cuenta y pulsa **Conectar**. También se puede desde la
terminal, en la raíz del repositorio:

```bash
.venv/bin/python -m conector detectar           # qué apps de IA hay en el equipo
.venv/bin/python -m conector instalar todos     # conecta las detectadas (deja respaldo .bak)
.venv/bin/python -m conector desinstalar todos  # lo revierte
```

El panel necesita el puente con Python, que viene en tres formas:

| Forma | Comando (en `frontend/`) | Dirección |
| --- | --- | --- |
| Desarrollo | `npm run dev` | http://localhost:5173 |
| Panel compilado con su servidor propio | `npm run build && npm run servir` | http://127.0.0.1:5180 |
| App de escritorio (Electron) | `npm run app`; instalador con `npm run app:instalador` | Ventana propia, puerto 5180 |

`npm run build` por sí solo genera la parte visual, sin el puente.

### Opcionales

| Para qué | Comando | Sin esto |
| --- | --- | --- |
| Consultar en vivo los registros MOP y MINVU | `.venv/bin/pip install playwright pypdf` y `.venv/bin/playwright install chromium` | No se leen los registros por RUT |
| Base masiva de licitaciones (~3 GB, ~1 hora la primera vez) | `.venv/bin/python -m extractor.masivo actualizar` | El análisis del cliente consulta Mercado Público en vivo y tarda más |
| Adelantar la base del BIP (~400 MB) | `.venv/bin/python -m bip --actualizar` | Se descarga sola en la primera consulta de historia, que tarda más |

Los adjuntos de Mercado Público piden un CAPTCHA que **siempre resuelve una persona**: se bajan con
`.venv/bin/python -m extractor adjuntos CODIGO` y la [extensión de Chrome](extension-chrome/). La ficha, con
garantías, anexos exigidos y fechas, no lo necesita.

## El panel

| Sección | Para qué |
| --- | --- |
| **Inicio** | Qué hace la plataforma y entrada al recorrido guiado (`?demo=1` entra directo, para presentar) |
| **Pregúntale al agente** y **Charlas** | Chat con la IA conectada y el historial de conversaciones |
| **Seguimiento** | Los proyectos que la empresa sigue: en radar, en estudio, foro abierto, preparando oferta y cerrados |
| **Explorar obras** | Licitaciones de obras abiertas |
| **Cruce masivo MOP** | Cruza el registro de la empresa con las licitaciones y marca cada brecha, sin ocultar ninguna |
| **Mi empresa** | Perfil y registros con los que se compara cada obra |
| **Conecta tu IA** | Conexión con la cuenta de IA de la empresa |

El copiloto conversa con esa IA desde cualquier sección. Cada proyecto tiene un expediente de 6 pasos:

1. **Resumen y MOP:** ¿puedo postular?
2. **Historia BIP/SEIA:** ¿tiene bandera roja?
3. **Bases y hallazgos:** ¿qué trampas hay?
4. **Análisis del cliente:** ¿cómo se comporta el organismo y quién podría competir? Gráficos, informe, posibles
   competidores y chat sobre esos datos.
5. **Precio y riesgo:** ¿a cuánto oferto?
6. **Postulación y foro:** ¿qué entrego?

## El conector

`python -m conector` expone 34 herramientas; la IA de la persona razona y estas ponen los datos, las reglas y
la verificación. Las principales:

| Tema | Herramientas |
| --- | --- |
| Buscar y abrir | `pedido_enrutar`, `licitaciones_buscar`, `licitacion_descargar`, `caso_abrir`, `oportunidad_guardar` |
| Historia y cliente | `proyecto_historial`, `seia_expediente`, `cliente_analizar`, `cliente_datos`, `cliente_patrones_ver` |
| Precio y riesgo | `presupuesto_actualizar`, `mercado_consultar`, `riesgo_hibrido_evaluar`, `riesgo_informe_generar` |
| Admisibilidad y postulación | `oferta_revisar_admisibilidad`, `mop_vigencia_verificar`, `renac_verificar`, `postulacion_evaluar_ofertante`, `postulacion_preparar`, `competidores_posibles`, `competidores_analizar` |
| Revisión de bases | `docs_buscar`, `docs_leer_pagina`, `itemizado_ver`, `hallazgo_registrar`, `hallazgos_ver`, `foro_respuestas` |

Flujo típico: `pedido_enrutar` → `licitacion_descargar` → `caso_abrir` → `presupuesto_actualizar` →
`riesgo_hibrido_evaluar` → `oferta_revisar_admisibilidad` → `diagnostico_armar` → `hallazgos_ver`.

## Cómo está armado

```
Panel web (React) ── puente en Vite ──┐
                                      ├── motor en Python ── extractor ── Mercado Público, INE, BIP…
IA de la empresa ──── conector MCP ───┘         │
                                          estado/ (SQLite local)
```

| Carpeta | Qué contiene |
| --- | --- |
| [`frontend/`](frontend/) | Panel (`src/`), puente con Python (`servidor/`), app de escritorio (`electron/`) y pitch animado (`npm run pitch`) |
| [`pitch-plomada.html`](pitch-plomada.html) | Presentación final del pitch (5 min, con notas para quien presenta): se abre directo en el navegador |
| [`conector/`](conector/) | Servidor MCP, sesión local e instalador en las apps de IA |
| [`agente/`](agente/) | Motor: reglas de precio, riesgo, admisibilidad y cliente (`reglas/`), lectura de documentos y OCR (`ingesta/`), verificación de citas (`verificacion/`) |
| [`extractor/`](extractor/) | Descarga de Mercado Público, historial de organismos, base masiva y datos de mercado |
| [`bip/`](bip/) · [`sea/`](sea/) | Historia de proyectos de inversión y expedientes ambientales |
| [`modelos/`](modelos/) | Modelos de riesgo de desierta (M7 y M8) y de probabilidad de ganar |
| [`mop-vigencia/`](mop-vigencia/) · [`renac-minvu/`](renac-minvu/) | Servidores MCP independientes para los registros MOP y MINVU, cada uno con su entorno. El motor ya integra ambas consultas |
| [`extension-chrome/`](extension-chrome/) | Asistente para bajar adjuntos tras el CAPTCHA humano |
| [`evals/`](evals/) · [`tests/`](tests/) | Casos de evaluación del agente y pruebas automáticas |
| [`mop-sobreprecio/`](mop-sobreprecio/) · [`analisis/`](analisis/) | Investigación de precios en obras públicas, con los RUT seudonimizados |
| [`docs/`](docs/) | Documentación |

## Datos y privacidad

- Bases, documentos e historial quedan en el computador (`estado/`, `fotos/`, `datos/`), fuera del
  repositorio. La IA conectada recibe solo lo que piden las herramientas o el chat.
- Nunca se suben RUT ni nombres de personas naturales, ni claves.
- Las licitaciones se descargan por `extractor/red.py`, limitado a dominios fijos. Las consultas al BIP, al SEIA y
  a los registros MOP y MINVU usan sus propios módulos.
- `MP_TICKET` solo lo usan algunos scripts y `mop-vigencia/`; el panel y el conector no lo necesitan.

## Pruebas

```bash
.venv/bin/python -m pytest -q          # sin red
cd frontend && npm run build && npm run lint
```

Hoy fallan 2 pruebas conocidas, ambas porque `agente/reglas/postulacion_mop.py` importa el extractor y la
arquitectura pide que `agente/` no dependa de él:
`test_agente_no_sube_de_capa_ni_usa_red[agente/reglas/postulacion_mop.py]` y
`test_la_red_vive_solo_en_extractor_red`. En Windows fallan además unas 56, porque el bloqueo de red de las
pruebas impide crear el event loop de asyncio y porque el candado del BIP usa `fcntl`. El PR
[#14](https://github.com/hack-cchc-2026/ccpgpt/pull/14) corrige ambas cosas y deja la suite completa en verde.

## Por qué la constructora

Las constructoras pierden ofertas por dos causas que se pueden prevenir:

1. **Quedan fuera por forma.** En 224 actas de deserción de obras (Mercado Público 2020-2025), la
   primera causa fue **ofertas inadmisibles (68)** y la segunda, **el adjudicatario no firmó o no
   entregó la garantía (41)**. El precio sobre el presupuesto explica 24. En JUNJI, 10 de 19 ofertas
   caídas lo fueron por un error formal, 5 de ellas en la garantía de seriedad.
2. **Ofertan a ciegas sobre un presupuesto desfasado.** En obras MOP 2019-2024, si la oferta más baja
   supera el presupuesto en más de 20%, la licitación queda desierta en 27,8% de los casos, contra
   6,1% cuando el presupuesto alcanza. Desde 2022 el mercado pide 15% a 20% más frente al presupuesto
   que en 2019. Entre dic-2020 y dic-2023, el hormigón premezclado subió 73,5% (INE).

La cadena completa (presupuesto desactualizado → desierta → relicitación → abandono) y todas sus
cifras están en la [investigación completa](docs/investigacion-completa.md).

## Cuatro tasas de desierta, cuatro universos

Las cuatro cifras son correctas, pero miden cosas distintas y no se deben comparar entre sí:

| Cifra | Universo | Numerador / denominador | Dónde se usa |
| --- | --- | --- | --- |
| **~1%** (0,99% en prueba) | Licitaciones de obras de todos los mandantes, 2020-2025, **con al menos una oferta** | desiertas / (adjudicadas + desiertas) | Modelo M7 (`modelos/riesgo_desierta/`), semáforo general |
| **24,1%** en prueba (2025-2026) | Licitaciones de 12 rubros de obras, **con y sin ofertas**, de la base masiva | desiertas / resueltas | Modelo M8, aún fuera del semáforo |
| **6,1% y 27,8%**; 8,4% a 10% de tasa base | Obras **MOP tipo O1**, 2019-2025, con oferta valorada y presupuesto oficial | desiertas / (adjudicadas + desiertas), por tramo de oferta más baja / presupuesto | Investigación y logit P(desierta \| brecha) del motor |
| **18,3% contra 14,1%** | Licitaciones para **terminar obras abandonadas** 2024-2025 contra el resto | desiertas / licitaciones del grupo | Propuesta de obras paralizadas (visión) |

La primera es baja porque no cuenta las licitaciones sin ninguna oferta y porque mezcla compras
pequeñas de muchos mandantes. La de M8 sí las cuenta. La de obras MOP O1 respalda la tesis de precio.

## Qué tan bien predicen los modelos

| Modelo | Qué estima | Prueba | ROC-AUC | Lectura honesta |
| --- | --- | --- | --- | --- |
| P(ganar \| no desierta) | Probabilidad de ganar según oferta / presupuesto, competencia **esperada** y tamaño (MOP O1) | 2023-2025 | **0,66** | Señal útil y mejor calibrada que una tasa fija (Brier 0,182 contra 0,192). Con el número **real** de oferentes daba 0,77, pero ese dato solo se conoce después de la apertura: no se usa. |
| P(desierta \| brecha) | Probabilidad de desierta según la oferta más baja / presupuesto (MOP O1) | 2023-2025 | 0,75 | Medido con la oferta más baja **real**. Antes de ofertar se usa la brecha esperada del mercado, con error típico de ±21%, así que en la práctica rinde menos. |
| M7 | Semáforo general de desierta, todos los mandantes | 2024-2025 | 0,64 | Débil; entrenado con montos del CSV contaminados con el monto adjudicado. Es el que usa el semáforo. |
| M8 | Desierta con y sin ofertas, 12 rubros de obras | 2025-2026 | 0,62 | También débil y sobrestima (28,3% contra 24,1% observado). Entrenado con la base masiva; reemplazar a M7 está por decidir. |

**Supuestos que se muestran siempre:** si la empresa no entrega su costo, el motor usa un 88% del
presupuesto y el margen resultante es un supuesto, no una medición. Los desvíos de ejecución y
atraso son distribuciones editables hasta tener datos reales de ejecución. El motor no recomienda
un precio único: muestra la curva con el costo de cada empresa, para que cada una decida por su
cuenta (libre competencia).

## Visión (después de la hackathon)

- **Mandante antes de publicar:** el mismo motor, con el presupuesto y la fecha de cálculo, muestra
  el desfase y el riesgo de desierta antes de que la licitación salga.
- **Obras paralizadas:** el tiempo entre el término de un contrato y la nueva licitación (17 meses en
  promedio según cifras de la CGR, por verificar) está del lado del mandante. La historia de la obra
  (BIP + relicitaciones) ya es la base para una ficha de obra paralizada.

## Límites conocidos

- ChileCompra no publica la fecha de cálculo del presupuesto, los estados de pago ni las
  modificaciones de contrato. La fecha base suele ser un supuesto, y por eso se muestra la
  sensibilidad por rezago.
- La quiebra tiene una asociación medida en el Boletín Concursal (7/19 frente a 3/40), no un modelo.
  El término anticipado se detecta solo por licitaciones de «terminación».
- La revisión de admisibilidad es de forma, no jurídica: lo que no aparece en la ficha ni en las
  bases queda como no verificable y nunca se da por cumplido.
- Datos por pedir: estado, reajustes y montos finales por contrato (Transparencia MOP), base de
  término de contratos (Contraloría, CIC N°17) y actas de licitaciones sin ofertas.

## Documentación

- **Producto:** [flujo actual](docs/flujo-propuesto.md) · [análisis del cliente](docs/analisis-cliente.md) ·
  [marca](docs/branding.md)
- **Pitch:** [presentación final](pitch-plomada.html) · [preguntas del jurado](docs/preguntas-jurado.md) ·
  [guion y banco de cifras](docs/pitch.md) (borrador anterior, con el nombre provisional «Plomada»)
- **Técnica:** [conector MCP](docs/conector.md) · [extractor](docs/extractor.md) ·
  [base masiva](docs/datos-masivos.md) · [BIP](docs/bip.md) · [SEIA](docs/sea.md) · [OCR](docs/ocr.md) ·
  [puente del panel](docs/contrato-puente.md) · [modelos de desierta](modelos/riesgo_desierta/README.md)
- **Investigación:** [investigación completa](docs/investigacion-completa.md) ·
  [datos de precios](mop-sobreprecio/DATOS.md)
