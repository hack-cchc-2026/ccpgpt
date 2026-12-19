# MOP Vigencia (servidor MCP)

Servidor MCP que consulta el Registro de Contratistas y Consultores del MOP y las licitaciones activas de Mercado Público.

## Tools

| Tool | Qué hace |
|---|---|
| `verificar_vigencia_mop(rut)` | Consulta [certificadosproveedores.mop.gob.cl](https://certificadosproveedores.mop.gob.cl/) con Playwright, lee el certificado PDF con pypdf y devuelve: registro, vigencia, capacidad económica, especialidades y categorías. |
| `buscar_licitaciones_activas(palabra_clave, limite)` | Lista licitaciones activas de Mercado Público y las filtra por palabra clave. |
| `ver_detalle_licitacion(codigo)` | Muestra el resumen de una licitación. |
| `evaluar_licitaciones_para_ofertante(rut, palabra_clave, limite)` | Cruza el perfil MOP del ofertante con los requisitos DS 75 (registro, especialidad y categoría) que detecta en las fichas. No excluye ninguna licitación: marca cada brecha. |

Las 3 tools de Mercado Público necesitan un ticket de la API. `verificar_vigencia_mop` no lo necesita.

Si solo quieres verificar la vigencia MOP, usa la versión de la carpeta [`solo-vigencia/`](solo-vigencia/). No necesita ticket ni `.env`.

## Instalación

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate      # macOS / Linux
pip install -r requirements.txt
playwright install chromium
```

Copia `.env.example` a `.env` y pon tu ticket de Mercado Público en `MP_TICKET`. El archivo `.env` está en `.gitignore`: nunca lo subas.

## Conectar en Claude Code

```bash
claude mcp add mop-vigencia -- C:\ruta\a\mop-vigencia\.venv\Scripts\python.exe C:\ruta\a\mop-vigencia\server.py
```

Para revisar que quedó conectado, ejecuta `claude mcp list` o escribe `/mcp` dentro de Claude Code.

## Cachés

Las cachés se guardan en `licitaciones_cache.db` y están excluidas del repositorio:
- el perfil MOP de cada RUT, una vez al día;
- los requisitos DS 75 de cada licitación.

Los requisitos se detectan con regex en la ficha: confirma siempre en las bases.
