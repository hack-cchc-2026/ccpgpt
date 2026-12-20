# Conector MCP: el harness en la IA que la persona ya usa

Las empresas no trabajan con claves de API: usan su IA con su cuenta (Claude, ChatGPT, Copilot…). El conector expone el harness como **servidor MCP local**. La IA de la persona razona; nuestro código pone los documentos, las reglas y la verificación.

```
IA de la constructora (su cuenta, sin API key)
        │ MCP (stdio, local · modo ofertante por defecto)
        ▼
python -m conector
  pedido_enrutar                               (Condición 1 vs Condición 2)
  licitaciones_buscar · licitacion_descargar   (red: solo lectura, Mercado Público + UF)
  proyecto_historial · seia_expediente         (historia BIP + MP + SEIA)
  mercado_consultar                            (mindicador + INE IPMIC + comparables)
  casos_listar · caso_abrir · hallazgos_ver
  presupuesto_actualizar · riesgo_hibrido_evaluar · oferta_revisar_admisibilidad
  diagnostico_armar                            (Output 1 consolidado + supuestos_activos)
  docs_buscar · docs_leer_pagina · itemizado_ver · licitacion_ver · dato_validar
  hallazgo_registrar (F4) · candidato_descartar
        │
  F0 índice + OCR + borrado de datos personales · F2 reglas · registro local (calculo_id inmutable)
```

## Qué garantiza y qué no

- Los documentos se procesan en el computador. La IA solo ve el texto que piden las herramientas, ya sin datos personales.
- **F4 vale con cualquier IA:** una cita que no está en la página, o con una cifra cambiada, se rechaza.
- Los hallazgos quedan *pendientes* en `estado/conector.sqlite`. Una persona los aprueba.
- **Red, solo de lectura.** A Mercado Público, `licitaciones_buscar` y `licitacion_descargar` pasan por `extractor/red.py`: HTTPS, dominios fijos, una llamada por segundo. El modelo elige filtros o un código; nunca una URL. El único POST es al buscador público (`URL_BUSCADOR`), con los filtros en JSON. Esto **cambia la regla anterior del equipo** («las herramientas del agente sin red»): el ciclo con API key (`agente/`) sigue sin red y un test lo vigila.
- Otras herramientas consultan fuentes públicas con su propio módulo: BIP (`proyecto_historial`), SEIA (`seia_expediente`) y los registros MOP y MINVU (`mop_vigencia_verificar`, `renac_verificar`), solo con el RUT de la empresa.
- Los adjuntos (bases, EETT, planos) **no** se bajan por el conector: Mercado Público pide un CAPTCHA y lo resuelve una persona (`python -m extractor adjuntos CODIGO` con la extensión de Chrome).
- Las vueltas, el costo y la caché los maneja la IA de la persona y su plan, no nosotros. El ciclo con API key (`agente/ciclo.py`) sigue para los evals.

## Flujo

1. En la IA: «Busca obras abiertas en Chiloé». La IA llama `licitaciones_buscar` (`zona: chiloe`, `texto: construcción`) y muestra las candidatas.
2. «Revisa la 3768-26-LP26 como ofertante». La IA llama `licitacion_descargar` (unos 3 s) y `caso_abrir`.
3. Revisa con las herramientas, registra hallazgos y termina con `hallazgos_ver`.
4. Si se quieren las bases y EETT: `python -m extractor adjuntos CODIGO` (CAPTCHA humano) y `caso_abrir` de nuevo.

### Búsqueda

Usa el mismo buscador que www.mercadopublico.cl (sin sesión ni ticket). La persona pide en lenguaje natural y la IA lo traduce a filtros: la descripción de `licitaciones_buscar` trae las reglas de traducción (sinónimos, obras → `categoria`, comuna → `comunas`, «abiertas» → `publicada`, etc.).

| Pedido | Filtros |
|---|---|
| obras abiertas en Chiloé | `zona: chiloe`, `categoria: obras` |
| agua potable rural en Chiloé | `zona: chiloe`, `palabras: [APR, SSR, agua potable, pozo profundo]` |
| obras sobre 500 millones en Los Lagos | `categoria: obras`, `region: X`, `monto_min_clp: 500000000` |
| obras de la Municipalidad de Castro | `comprador: castro`, `categoria: obras` |
| obras adjudicadas en noviembre | `estado: adjudicada`, `desde: 2026-11-01`, `hasta: 2026-11-30` |
| colegios que cierran este mes | `palabras: [escuela, colegio, liceo, …]`, `cierre: [este_mes]` |

**Cómo se comporta el buscador (medido el 18-12-2026) y qué hace el conector:**

| Comportamiento | Qué pasaba | Qué hace ahora |
|---|---|---|
| Las páginas cuentan desde 1; la 0 repite la 1 | Se leía dos veces la primera y nunca la segunda: faltaban resultados (los pozos profundos de Chonchi y Puqueldón) | Pide desde la página 1 |
| Varias palabras se unen con «o» | «Quellón construcción» traía Puerto Montt | Con comunas, filtra en local las que nombran la comuna |
| «de», «la» calzan con todo | «Curaco de Vélez» traía la región entera (262) | Frases entre comillas; saca palabras vacías y avisa |
| Sin plurales ni sinónimos («vereda» 1, «veredas» 3; «asfalto» 0) | Se perdían licitaciones | Agrega singular/plural; la IA pone sinónimos en `palabras` |
| El texto «construcción» trae calderas y fumigación (88) | Ruido | `categoria: obras` filtra por 12 rubros de construcción (72 en Los Lagos) |
| Rubro por código exacto, no por familia | `72000000` da 0 | Lista de códigos exactos |
| No filtra por comuna; «Castro» nacional calza con calles | Salía una obra de Curicó | Región desde `extractor/comunas.json` (343 comunas, datos abiertos de ChileCompra) |
| «Próximas a cerrar» no sirve en adjudicadas | Orden sin sentido | Ordena por las más recientes del estado |
| Orden por monto confiable | Filtro de monto leía 8 páginas (10 s) | Ordena por monto y corta al bajar del mínimo (0,2 s) |

Cada resultado dice en `coincidencias` en qué campo calzó cada término; si ninguno está en el nombre, la respuesta lo avisa para que la IA revise antes de mostrarlo. `avisos` explica lo descartado (sin comuna, sin monto publicado, palabras ignoradas) y `consulta` muestra lo que se envió de verdad.

- `zona: chiloe` = Chiloé (Servicio de Salud), Castro, Ancud, Quellón, Dalcahue, Chonchi, Quemchi, Puqueldón, Queilén, Curaco de Vélez y Quinchao, en Los Lagos.
- Límites: obras de organismos regionales (MOP, SERVIU, GORE) que solo nombran el sector, no la comuna, quedan fuera del filtro por comuna (se avisa). Sin monto publicado no se puede filtrar por monto: se nombran con su tipo (rango en UTM).
- Tiempos medidos: 1 a 2,5 s por pedido; hasta ~10 s si hay que recorrer toda una región.
- Por licitación trae código, nombre, organismo, monto, fechas, y compras y reclamos por pago del organismo en 12 meses. No guarda datos de personas.


## Herramientas (34)

| Tema | Herramientas |
|---|---|
| Buscar y abrir | `pedido_enrutar`, `licitaciones_buscar`, `licitacion_descargar`, `carpeta_licitaciones`, `casos_listar`, `caso_abrir`, `licitacion_ver`, `oportunidad_guardar` |
| Historia | `proyecto_historial`, `seia_expediente` |
| Cliente y competidores | `cliente_analizar`, `cliente_datos`, `cliente_patrones_ver`, `cliente_patrones_registrar`, `competidores_posibles`, `competidores_analizar` |
| Precio y riesgo | `presupuesto_actualizar`, `empresa_costos`, `mercado_consultar`, `riesgo_hibrido_evaluar`, `riesgo_informe_generar`, `diagnostico_armar` |
| Admisibilidad y postulación | `oferta_revisar_admisibilidad`, `mop_vigencia_verificar`, `renac_verificar`, `postulacion_evaluar_ofertante`, `postulacion_preparar` |
| Revisión de bases | `docs_buscar`, `docs_leer_pagina`, `itemizado_ver`, `dato_validar`, `hallazgo_registrar`, `candidato_descartar`, `hallazgos_ver`, `foro_respuestas` |

### Costos de la empresa

`empresa_costos` guarda la estructura de costos de la constructora: composición del costo directo
(materiales, mano de obra, equipos, subcontratos), gastos generales, utilidad, costo directo total
y sus APU por partida (código del itemizado + costo unitario). Los APU se pueden escribir o importar
desde una planilla CSV o Excel (`accion=importar`, con columnas de código y costo unitario).

Con una estructura guardada (o pasada en `estructura_costos`), `presupuesto_actualizar`,
`riesgo_hibrido_evaluar` y `diagnostico_armar` devuelven `cruce_estructura_costos`: costo de la
empresa partida por partida contra el precio oficial actualizado, partidas que no cubren costo
más gastos generales, costo total y precio mínimo con utilidad frente al presupuesto. El costo, el
peso de materiales y la utilidad de la empresa reemplazan los supuestos fijos (costo = 88 % del
presupuesto, 55 % materiales, margen meta 8 %). Lo que no viene de la empresa se marca como supuesto.

## Conectarlo

### Automático (en 1 clic o 1 comando)

- **Desde el panel web:** abre **Conecta tu IA**, elige la cuenta y pulsa **Conectar** en tu app de IA.
- **Desde terminal:**

```bash
.venv/bin/python -m conector detectar           # ve qué apps de IA hay en tu equipo
.venv/bin/python -m conector instalar todos     # conecta ccpgpt (guarda respaldo .bak)
.venv/bin/python -m conector desinstalar todos  # revierte sin tocar otros servidores
```

### Manual

Cambia `RUTA` por la carpeta del repositorio. Todas usan el mismo comando:

```
RUTA/.venv/bin/python -m conector      con PYTHONPATH=RUTA
```

| App (cuenta) | Dónde | Formato |
|---|---|---|
| Claude Desktop (Claude) | `~/Library/Application Support/Claude/claude_desktop_config.json` | `"mcpServers": {"ccpgpt": {"command": "RUTA/.venv/bin/python", "args": ["-m","conector"], "env": {"PYTHONPATH": "RUTA"}}}`. Reiniciar la app. |
| Claude Code (Claude) | `claude mcp add-json --scope user ccpgpt '{"type":"stdio","command":"RUTA/.venv/bin/python","args":["-m","conector"],"env":{"PYTHONPATH":"RUTA"}}'` | — |
| Codex (ChatGPT) | `~/.codex/config.toml` | `[mcp_servers.ccpgpt]` con `command`, `args = ["-m","conector"]`, `env = { PYTHONPATH = "RUTA" }` |
| VS Code + Copilot (GitHub) | `~/Library/Application Support/Code/User/mcp.json` | `"servers": {"ccpgpt": {"type":"stdio", "command": …, "args": …, "env": …}}`. Usar el chat en modo agente. |
| Cursor, Gemini CLI, Windsurf | `~/.cursor/mcp.json`, `~/.gemini/settings.json`, … | El mismo bloque `mcpServers`. |

**ChatGPT (web o app):** sus conectores MCP piden un servidor remoto por HTTPS, no uno local. Con cuenta de ChatGPT, lo local se usa desde **Codex**. Publicar el conector en internet exige autenticación y sacar los documentos del computador: no está hecho.

## Variables

- `CCPGPT_DB`: base local (por defecto `estado/conector.sqlite`, ignorada por git).
- `CCPGPT_FOTOS`: carpetas con fotos, separadas por `:`. La primera es donde bajan `licitacion_descargar` y `python -m extractor` (si no está, `fotos/` del repo), así los adjuntos que la persona registra en la terminal caen donde abre el conector. Si un código está en varias carpetas, gana la de `CCPGPT_FOTOS`. Siempre mira además `fotos/` y `evals/casos/`.
- `CCPGPT_OCR`: motor de OCR (`auto`, `vision`, `tesseract`, `0`).

## Pruebas

`tests/test_conector.py` conecta un cliente MCP real al servidor en el mismo proceso: lista de herramientas, revisión completa de C01 con F4 rechazando una cifra cambiada, licitación sin foto, error interno que no tumba el servidor y caso abierto que sobrevive a un reinicio.
