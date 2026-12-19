# MOP Vigencia (servidor MCP)

Servidor MCP con una sola tool, `verificar_vigencia_mop(rut)`. Consulta el portal público [certificadosproveedores.mop.gob.cl](https://certificadosproveedores.mop.gob.cl/) con Playwright, lee el certificado de vigencia en PDF con pypdf y devuelve:

- el registro (Obras Mayores, Obras Menores o Consultores);
- el estado de la inscripción y hasta qué fecha es válido el certificado;
- la capacidad económica;
- las especialidades y sus categorías.

No necesita claves ni archivo `.env`. Cada RUT se consulta en el portal una vez al día: el resultado queda en `mop_cache.db`, junto a `server.py`.

## Instalación

Requiere Python 3.10 o superior.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

## Conectar en Claude Code

Desde la carpeta del proyecto, con rutas absolutas:

```bash
# Windows
claude mcp add mop-vigencia -- C:\ruta\a\mop-solo-para-github\.venv\Scripts\python.exe C:\ruta\a\mop-solo-para-github\server.py

# macOS / Linux
claude mcp add mop-vigencia -- /ruta/a/mop-solo-para-github/.venv/bin/python /ruta/a/mop-solo-para-github/server.py
```

Para revisar que quedó conectado, ejecuta `claude mcp list` o escribe `/mcp` dentro de Claude Code. Luego puedes pedir, por ejemplo: *"Verifica la vigencia MOP del RUT 12.345.678-5"*.

## Aviso

La herramienta lee el portal web del MOP. Si el portal o el formato del certificado cambian, puede dejar de funcionar. Confirma siempre los datos en el certificado oficial.
