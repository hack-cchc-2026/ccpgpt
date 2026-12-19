# CLAUDE.md

Servidor MCP (`server.py`) para el RENAC del MINVU (DS 127/1977) y las licitaciones publicadas en https://proveedores-tecnicos.minvu.gob.cl/ultimas-licitaciones-2/. Todo es scraping de páginas públicas: sin tickets, sin `.env`, sin API keys.

## Reglas al responder

- Cuando el usuario entregue un RUT, consulta **primero** `verificar_renac_minvu` (solo el estado RENAC) o `evaluar_licitaciones_minvu` (estado RENAC + licitaciones etiquetadas). No respondas sobre su inscripción, rubros o elegibilidad sin haber llamado a una de ellas.
- El RUT va sin puntos ni dígito verificador (ej.: `77.544.827-K` → `77544827`).
- **Nunca excluyas licitaciones por categoría ni por rubro.** Muéstralas todas con su etiqueta (`[No inscrito en RENAC]`, `[RENAC no vigente]`, `[Rubro coincide]`, `[Brecha de rubro]`, `[Revisar bases]`). El único filtro permitido es la palabra clave que indique el usuario.
- `[Revisar bases]` significa que la ficha del portal no indica rubro: los requisitos reales están en las bases de Mercado Público. No lo presentes como "cumple" ni como "no cumple".

## Herramientas

| Tool | Qué hace |
|---|---|
| `verificar_renac_minvu(rut)` | Estado, rol, región y rubros RENAC (Playwright sobre appregistrostecnicos.minvu.cl). No modificar su comportamiento. |
| `buscar_licitaciones_minvu(palabra_clave="", limite=5)` | Últimas licitaciones: ID, nombre, organismo, cierre y link. |
| `evaluar_licitaciones_minvu(rut, palabra_clave="", limite=5)` | Los dos pasos anteriores + extracción por regex (sin LLM) de RENAC/DS 127, rubro y categoría en cada ficha. |

## Caché (`renac_cache.db`)

- `perfiles_minvu`: respuesta de `verificar_renac_minvu` por RUT y día.
- `requisitos_ds127`: ficha parseada por ID de licitación; una ficha no se vuelve a descargar. Para forzar una nueva descarga, borra la fila (o la tabla).

## Selectores del portal de licitaciones (verificados en vivo)

- Listado: `<article id="post-N">` → `h2.entry-title a` (link + nombre) y `.post-content-inner` (extracto, puede venir truncado). Paginación: `page/N/?et_blog`.
- Ficha: texto dentro de `.entry-content` → `Licitación ID:`, `Responsable de esta licitación:`, `Fecha de Cierre:`, `Descripción:` y el botón "Ver oferta en Mercado Público". El marcado del ID varía entre fichas, por eso se extrae por texto.
