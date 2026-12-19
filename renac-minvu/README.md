# renac-minvu-tool

Servidor MCP que verifica si un RUT está inscrito y vigente en el **RENAC** (Registro Nacional de Contratistas del MINVU, DS 127/1977), consultando directamente el portal público del MINVU.

No usa tickets, `.env` ni APIs externas. Las respuestas se guardan por RUT y día en `renac_cache.db` (tabla `perfiles_minvu`), así que una misma consulta en el mismo día no vuelve a abrir Chromium.

## Instalación (Windows / PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\playwright install chromium
```

## Conectar en Claude Code

Desde la carpeta del proyecto:

```powershell
claude mcp add renac-minvu -- "$PWD\.venv\Scripts\python.exe" "$PWD\server.py"
```

Verifica con `claude mcp list`.

## Uso

Herramienta `verificar_renac_minvu`: escribe tu RUT sin puntos ni dígito verificador (ejemplo: `99579630`).

Respuestas posibles:

- `El RUT … (RAZÓN SOCIAL) SÍ registra inscripción en el RENAC (MINVU): VIGENTE, rol …, región …; rubros: …`
- `El RUT … (RAZÓN SOCIAL) figura en el portal del MINVU, pero NO se encuentra vigente en el RENAC.`
- `El RUT … NO registra inscripciones en el RENAC (MINVU).`

### Licitaciones MINVU

Fuente: https://proveedores-tecnicos.minvu.gob.cl/ultimas-licitaciones-2/ (página pública). Las fichas se cachean por ID de licitación en `renac_cache.db` (tabla `requisitos_ds127`): las cerradas no se vuelven a descargar y las abiertas se actualizan una vez al día.

- `buscar_licitaciones_minvu(palabra_clave="", limite=5)`: últimas licitaciones con ID, nombre, organismo, fecha de cierre y link. Solo filtra por palabra clave (en nombre, organismo o descripción; sin distinguir tildes), nunca por rubro ni categoría. `limite` va de 1 a 20 (fuera de ese rango se ajusta y se avisa). Las que ya cerraron se marcan `[Cerrada]`, sin ocultarlas.
- `evaluar_licitaciones_minvu(rut, palabra_clave="", limite=5)`: verifica el RUT en el RENAC, busca las licitaciones y etiqueta cada una sin ocultar ninguna:
  - `[No inscrito en RENAC]` / `[RENAC no vigente]` según el estado del ofertante.
  - `[Rubro coincide]` o `[Brecha de rubro]` si la ficha indica rubro (A1, A2, B1, B2, C1…), con una nota cuando la categoría exigida es mayor que la del ofertante.
  - `[Revisar bases]` si la ficha no indica rubro (o no se pudieron leer los rubros del ofertante); en ese caso los requisitos están en las bases de Mercado Público.
  - `[Estado RENAC no disponible]` si falló la consulta al RENAC.

  Devuelve dos bloques: `Estado RENAC:` y `Licitaciones evaluadas:`.

## Pruebas (sin red)

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```
