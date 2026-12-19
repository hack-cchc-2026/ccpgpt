# Conector MCP: el harness en la IA que la persona ya usa

Las empresas no trabajan con claves de API: usan su IA con su cuenta (Claude, ChatGPT, Copilot…). El conector expone el harness como **servidor MCP local**. La IA de la persona razona; nuestro código pone los documentos, las reglas y la verificación.

```
IA de la persona (su cuenta, sin API key)
        │ MCP (stdio, local)
        ▼
python -m conector
  licitaciones_buscar · licitacion_descargar   (red: solo lectura, Mercado Público)
  casos_listar · caso_abrir · hallazgos_ver
  docs_buscar · docs_leer_pagina · itemizado_ver · licitacion_ver
  hallazgo_registrar (F4) · candidato_descartar
        │
  F0 índice + OCR + borrado de datos personales · F2 reglas · registro local
```

## Qué garantiza y qué no

- Los documentos se procesan en el computador. La IA solo ve el texto que piden las herramientas, ya sin datos personales.
- **F4 vale con cualquier IA:** una cita que no está en la página, o con una cifra cambiada, se rechaza.
- Los hallazgos quedan *pendientes* en `estado/conector.sqlite`. Una persona los aprueba.
- **Red, solo de lectura y solo a Mercado Público.** `licitaciones_buscar` y `licitacion_descargar` pasan por `extractor/red.py`: HTTPS, dominios fijos, una llamada por segundo. El modelo elige filtros o un código; nunca una URL. El único POST es al buscador público (`URL_BUSCADOR`), con los filtros en JSON. Esto **cambia la regla anterior del equipo** («las herramientas del agente sin red»): el ciclo con API key (`agente/`) sigue sin red y un test lo vigila.
- Los adjuntos (bases, EETT, planos) **no** se bajan por el conector: Mercado Público pide un CAPTCHA y lo resuelve una persona (`python -m extractor adjuntos CODIGO` con la extensión de Chrome).
- Las vueltas, el costo y la caché los maneja la IA de la persona y su plan, no nosotros. El ciclo con API key (`agente/ciclo.py`) sigue para los evals.

## Flujo

1. En la IA: «Busca obras abiertas en Chiloé». La IA llama `licitaciones_buscar` (`zona: chiloe`, `texto: construcción`) y muestra las candidatas.
2. «Revisa la 3768-26-LP26 como ofertante». La IA llama `licitacion_descargar` (unos 3 s) y `caso_abrir`.
3. Revisa con las herramientas, registra hallazgos y termina con `hallazgos_ver`.
4. Si se quieren las bases y EETT: `python -m extractor adjuntos CODIGO` (CAPTCHA humano) y `caso_abrir` de nuevo.

### Búsqueda

Usa el mismo buscador que www.mercadopublico.cl (sin sesión ni ticket): estado (por defecto `publicada`, abiertas), región, tipo (L1, LE, LP…), texto y orden (`cierre` por defecto). Devuelve 10 por página.

- El buscador **no filtra por comuna**. Con `comunas`, el conector busca cada una como texto y deja solo las licitaciones que la nombran en el nombre, la descripción o el organismo.
- El buscador une las palabras con «o». Con texto y comunas, busca el texto en la región y filtra las comunas en local. Así «construcción en Chiloé» no trae Osorno.
- `zona: chiloe` = Chiloé (Servicio de Salud), Castro, Ancud, Quellón, Dalcahue, Chonchi, Quemchi, Puqueldón, Queilén, Curaco de Vélez y Quinchao, en Los Lagos.
- Medido el 18-12-2026: con texto, unos 4 s; Chiloé sin texto (11 consultas), unos 15 s.
- Por licitación trae código, nombre, organismo, monto, fechas, y compras y reclamos por pago del organismo en 12 meses. No guarda datos de personas.


## Conectarlo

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
- `CCPGPT_FOTOS`: carpetas extra con fotos, separadas por `:`. Siempre mira `fotos/` y `evals/casos/`.
- `CCPGPT_OCR`: motor de OCR (`auto`, `vision`, `tesseract`, `0`).

## Pruebas

`tests/test_conector.py` conecta un cliente MCP real al servidor en el mismo proceso: lista de herramientas, revisión completa de C01 con F4 rechazando una cifra cambiada, licitación sin foto, error interno que no tumba el servidor y caso abierto que sobrevive a un reinicio.
