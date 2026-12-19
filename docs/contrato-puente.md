# Contrato entre el frontend y el harness

El frontend (`frontend/`) no importa código del harness. Su servidor de desarrollo (Vite) lanza el
agente como un comando y lee lo que el agente escribe. **Si el harness cambia algo de esta lista,
hay que avisar** para ajustar `frontend/servidor/agente.ts`.

## 1. Comando

Se ejecuta desde la raíz del repo:

```
.venv/bin/python -m evals.correr_caso --caso <CASO> --modulo <MODULO> --cliente <vivo|repetir> --etiqueta <ETIQUETA>
```

- `<ETIQUETA>` la genera el frontend (`web-<timestamp>`), así cada corrida tiene su propia base.
- `vivo` llama a Claude (requiere `.env` con la clave). `repetir` usa `evals/grabaciones/` y es el plan B sin red; si `evals/grabaciones/` no tiene archivos `.json`, `GET /api/config` oculta `repetir` para no fallar con `GrabacionFaltante`.
- Un código de salida distinto de 0 se muestra como error, junto con las últimas líneas de stderr.

## 2. Archivos que lee el frontend

| Archivo | Cuándo | Para qué |
|---|---|---|
| `evals/casos/<CASO>/foto/licitacion.json` | Siempre | Bandeja y ficha de casos de evaluación: `codigo`, `nombre`, `mandante`, `tipo_mandante`, `monto_estimado_clp`, `fechas`, `documentos[]` (`doc_id`, `archivo`, `tipo`) |
| `evals/casos/<CASO>/foto/<archivo>` | Siempre | Visor de documentos de evaluación (solo los archivos listados en `documentos[]`) |
| `fotos/<CODIGO>/licitacion.json` | Si existe | Licitaciones reales descargadas por el extractor / conector MCP (misma forma) |
| `fotos/<CODIGO>/<archivo>` | Si existe | Visor de documentos adjuntos descargados para licitaciones reales (`.pdf`, `.csv`, `.xlsx`, `.docx`) |
| `estado/conector.sqlite` (o `CCPGPT_DB`) | Si existe | Hallazgos, candidatos y modo (`conector.modo:<CODIGO>`) registrados desde el conector MCP, filtrados por `caso_id` |
| `evals/verdad/<CASO>.json` | Siempre | Solo el campo `modo` (mandante u ofertante). Nunca se muestran los defectos |
| `evals/grabaciones/*.json` | Al pedir `/api/config` | Determina si se ofrece el modo `repetir` («Grabado») |
| `evals/corridas/<CASO>-<MODULO>-<CLIENTE>-<ETIQUETA>.sqlite` | Durante la corrida | Progreso en vivo (se consulta cada 400 ms, en solo lectura) |
| `evals/resultados/<CASO>-<MODULO>-<CLIENTE>-<ETIQUETA>.json` | Al terminar | Métricas finales: `estado_ciclo`, `motivo`, `iteraciones`, `costo_usd`, `tasa_acierto_cache`, `latencia_s`, `tokens` |

## 3. Tablas y columnas que lee el frontend

- `pasos`: `id`, `tipo` (`api` o `herramienta`), `fase`, `modulo`, `iteracion`, `ts_inicio`,
  `latencia_ms`, `modelo_respondio`, `stop_reason`, `input_tokens`, `output_tokens`,
  `cache_read_input_tokens`, `costo_usd`, `herramienta`, `is_error`, `error_msg`.
- `hallazgos`: `hallazgo_id`, `modulo`, `tipo`, `severidad` (`alta`, `media` o `baja`), `doc_id`,
  `pagina`, `cita_textual`, `explicacion`, `candidato_id`, `estado`.
- `candidatos`: `candidato_id`, `modulo`, `tipo`, `estado`, `motivo` (en `evals/corridas/` y en `estado/conector.sqlite` filtrada por `caso_id`).
- `conector` (en `estado/conector.sqlite`): claves `modo:<CODIGO>`, `caso` y `modo` para asociar cada licitación al perfil en que fue revisada.

Se espera que cada fila se confirme (commit) apenas se escribe, como ocurre hoy. Si dejara de ser
así, el progreso en vivo solo aparecería al final.

## 4. Lo que el frontend agrega por su cuenta

- Las decisiones humanas (aprobar, editar o descartar, con su motivo) se guardan en el navegador.
  El agente no las ve todavía.
- Los módulos A y B, la ficha completa y los entregables se muestran con **datos ilustrativos**,
  marcados como tales, hasta que el harness los produzca.
