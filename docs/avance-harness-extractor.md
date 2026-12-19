# Avance del Harness, Extractor, Conector MCP y Panel Web

**Fecha:** 19 de diciembre de 2026  
**Referencias técnicas:** [`docs/extractor.md`](extractor.md) · [`docs/conector.md`](conector.md) · [`docs/contrato-puente.md`](contrato-puente.md).

---

## 1. Arquitectura integrada actual

El repositorio opera con **un solo núcleo determinista y sin red (`agente/`)** alimentado por dos entradas:

- **Conector MCP local (`python -m conector`):** para que cualquier persona revise licitaciones desde la IA que ya usa (Claude, Codex, Copilot, Cursor, Gemini CLI) sin API key.
- **Panel web (`frontend/`) + `evals.correr_caso`:** bandeja visual de aprobación humana y trazas en vivo por SSE; además lee directamente `fotos/` y `estado/conector.sqlite` para aprobar hallazgos creados vía MCP.

### Módulos principales en código

| Módulo | Qué aporta |
| --- | --- |
| `extractor/` (`ficha.py`, `ocds.py`, `busqueda.py`, `adjuntos.py`, `foto.py`, `red.py`, `normalizar.py`) + `extension-chrome/` | Buscador público de Mercado Público (por región, comunas, zona, estado, texto), extracción de Ficha HTML + OCDS (`tender`/`award`) sin ticket ni CAPTCHA (~2 s/licitación), detección de discrepancias ficha vs OCDS, y flujo humano asistido por extensión Chrome para bajar adjuntos (`.pdf`, `.docx`, `.csv`, `.xlsx`; `.xls` antiguo omitido con aviso claro). |
| `agente/ingesta/` (`indice.py`, `pdf.py`, `ocr.py`, `docx.py`, `planillas.py`, `pii.py`) | F0 determinista: PyMuPDF + **OCR local** (macOS Vision / Tesseract con caché por `sha256`), lectura nativa de `.docx`, itemizados en **Excel `.xlsx`** (con detección de encabezados sucios/sinónimos y descarte de filas de resumen) + CSV/TSV chilenos, borrado de PII sin falsos positivos de código BIP, FTS5 con indicador `coincidencia: "todas" \| "parcial"` e ingesta incremental por `sha256` (`file_digest`). |
| `agente/reglas/` (`consistencia.py`, `validacion.py`) | F2 módulo C (itemizado vs EETT con regex precompiladas) y motor determinista de calidad de datos (`monto_no_publicado`, `monto_redondeado`, `posible_mezcla_iva`, `mandante_fuera_entrenamiento`, `tipo_licitacion_fuera_entrenamiento`, `fechas_fuera_de_orden`, `discrepancia_fuentes`). |
| `agente/herramientas/` (`catalogo.py`, `ejecutor.py`, `registro.py`) + `agente/verificacion/` (`citas.py`, `numeros.py`) | 7 herramientas activas (el modelo solo ve implementadas): `docs_buscar`, `docs_leer_pagina` (lote en 1 query SQLite, deduplicado, avisos OCR), `itemizado_ver` (subtotales y `total_general` en 1 llamada), `licitacion_ver` (incl. `todo` y `avisos`), **`dato_validar`**, `hallazgo_registrar` (F4 con hasta 3 `citas_adicionales`, verificación de cifras y lecturas memoizadas) y `candidato_descartar`. |
| `agente/ciclo.py` | Ciclo manual resiliente (atrapa errores internos y de API, reintento con `32000` tokens), verificación PII incremental $O(N)$ y `hash_prefijo` calculado una sola vez por fase. |
| `conector/` (`servidor.py`, `sesion.py`) | Servidor MCP local por stdio con 12 herramientas (5 propias + las 7 implementadas del harness). Persiste hallazgos, candidatos y `modo:<código>` en `estado/conector.sqlite`. |
| `frontend/servidor/agente.ts` + `frontend/src/` | Puente Vite que lista tanto `evals/casos/` como `fotos/` del conector, carga hallazgos/candidatos desde `estado/conector.sqlite`, sirve `.pdf`/`.csv`/`.xlsx`/`.docx` y oculta el modo «Grabado» (`repetir`) cuando `evals/grabaciones/` está vacía. |

---

## 2. Estado de verificación

- **Suite Python (`pytest`):** cubre ingesta (`.pdf`, `.docx`, `.csv`, `.tsv`, `.xlsx`, `.xls`, OCR, PII/BIP, caché `sha256`), F2 consistencia y validación, F4 citas múltiples y números, extractor, buscador, adjuntos y conector MCP.
- **Prueba en vivo por MCP stdio:** verificada de punta a punta (handshake `~390 ms`, herramientas locales `~1 ms`, búsqueda en Biobío `~1.4 s`, descarga `6-36-LP26` `~2.6 s`, `dato_validar` detectando las 4 banderas reales).
- **Puente del panel web:** verificado leyendo `fotos/` + `estado/conector.sqlite` y ocultando «Grabado» sin grabaciones.

---

## 3. Pendientes abiertos

1. **Grabación real en `evals/grabaciones/`:** requiere una `ANTHROPIC_API_KEY` en `.env` (no commiteada) para ejecutar `.venv/bin/python -m evals.correr_caso --caso C01 --modulo C --cliente grabar` al congelar el harness. Mientras no exista, el panel oculta «Grabado» en vez de fallar.
2. **Herramientas del catálogo aún pendientes (6):** `normativa_consultar`, `perfil_empresa_ver`, `correcciones_consultar`, `riesgo_predecir`, `riesgo_ponderar` y `dato_corregir_proponer` (módulos A y B).
3. **Persistencia de decisiones humanas hacia el harness:** hoy aprobar/editar/descartar en el panel se guarda en el navegador; falta devolver esas decisiones a la tabla `correcciones` de SQLite.
