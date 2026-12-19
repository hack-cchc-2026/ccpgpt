# Extractor de Mercado Público

18-dic-2026. Implementa la decisión del 18-dic (`investigacion-harness.md`, última sección): **la red vive solo en el extractor**. Lo dispara el código con el número de la licitación, nunca el LLM. El extractor deja una **foto local** y el resto del harness la lee sin red.

```
código ──► extractor (red: solo GET, dominios fijos: MP + mindicador UF) ──► fotos/<código>/licitacion.json
                                                                               │
                persona baja los PDF/xlsx (CAPTCHA) ─► adjuntar ───────────────┤
                                                                               ▼
                               F0 ingesta ─► F2 reglas ─► F3 LLM: licitacion_ver, docs_buscar…
```

## Uso

```bash
.venv/bin/python -m extractor extraer 6-36-LP26 5048-94-O126
.venv/bin/python -m extractor adjuntos 6-36-LP26
.venv/bin/python -m extractor adjuntar 6-36-LP26 ~/Descargas/bases.pdf --tipo bases_administrativas
```

`extraer` acepta varios códigos, los consulta de a uno e imprime el resumen del lote: cuántos quedaron con foto, la latencia mediana y el estado de cada fuente. Sirve como benchmark. `--json` entrega el resumen en JSON.

`adjuntos` baja los documentos con una persona en el ciclo. Abre en su navegador el listado de anexos de la licitación, vigila `~/Downloads` (`--descargas` para otra carpeta) y registra en la foto lo que llegue: descomprime los zip, clasifica cada archivo por su nombre y lo pasa a `adjuntar`. Termina 20 s después de la última descarga, o a los 600 s (`--timeout`) si no llega nada. `--archivos` registra archivos ya bajados sin abrir el navegador.

La persona solo escribe el CAPTCHA. Para guiarla está la extensión de Chrome en [`extension-chrome/`](../extension-chrome/README.md): sobre la misma página de Mercado Público marca todos los documentos, destaca el campo del código, muestra un panel con los pasos y hace que Enter pulse «Descargar seleccionados» (sin ella, Enter usa el «Ver» de la primera fila y baja un solo archivo). No lee la imagen ni rellena el campo. Quien no la tenga puede usar `adjuntos --guia`, que abre una página con los 3 pasos dibujados.

Cuando faltan los adjuntos, `licitacion_ver` le dice al agente que pida al usuario correr `adjuntos`; el agente no puede bajarlos.

## Fuentes

Ninguna pide ticket, login ni CAPTCHA.

| Fuente | URL | Qué aporta |
| --- | --- | --- |
| Ficha pública | `www.mercadopublico.cl/…/DetailsAcquisition.aspx?idlicitacion=<código>` | Fechas del cronograma, `PresupuestoMOP` en licitaciones O1, criterios de evaluación con ponderación, garantías, requisitos de la oferta, cláusulas, condiciones (financiamiento, tipo de contratación, código SAFI del MOP), reclamos por pago atrasado y demandas ante el TDCP |
| OCDS, llamado | `api.mercadopublico.cl/APISOCDS/OCDS/tender/<código>` | Nombre, monto original y moneda, ítems, periodos y el id del comprador |
| OCDS, adjudicación | `api.mercadopublico.cl/APISOCDS/OCDS/award/<código>` | Monto original, moneda y fecha adjudicados, número de oferentes (sin nombres) |
| Conversión UF | `mindicador.cl/api/uf/<fecha>` | Valor oficial de la UF para convertir presupuestos y adjudicaciones en `CLF` a CLP (si falla la red, `monto_clp` queda en `null`, nunca se guarda UF como pesos) |

- **Precedencia:** manda la ficha, porque es lo que ve el ofertante, y OCDS completa lo que falta.
- **Discrepancias:** si las dos fuentes traen valores distintos, la foto guarda ambos en `discrepancias` y `licitacion_ver` los muestra como `avisos`. Caso real: en 6-36-LP26 la ficha dice que adjudica el 31-03-2027 y OCDS dice 01-02-2027. No sabemos cuál refleja mejor los cambios de cronograma, así que se muestran las dos.
- **Trazabilidad:** cada fuente queda registrada con URL, código HTTP, milisegundos, bytes y sha256, y su respuesta cruda va a `crudo/`.

Medido en vivo el 18-dic-2026 con 3 licitaciones reales: unos **2 s por licitación**, con las 3 fuentes respondiendo. Casi todo ese tiempo es la pausa de 1 s entre llamadas al mismo dominio.

## Qué ve el LLM

`licitacion_ver` lee la foto por secciones: `resumen`, `fechas`, `montos`, `evaluacion`, `condiciones`, `documentos` y `fuentes`. Con `todo` trae todas en una sola llamada. Cuando hay discrepancias, cada respuesta trae `avisos`. Este cambio actualizó el golden del prefijo (`tests/golden/`), así que invalida la caché una vez.

## Límites

- **Adjuntos (bases, EETT, itemizado, láminas):** se probaron en Chrome el 18-dic-2026 con 6-36-LP26.
  - En la ficha, el ícono de anexos abre `ViewAttachmentLC.aspx`, que lista sin CAPTCHA los archivos con su nombre, tipo, descripción, tamaño y fecha.
  - El botón **Ver** de cada fila descarga ese archivo sin CAPTCHA. «BASES TÉCNICAS…pdf» bajó con 1.050.027 bytes (el listado decía 1025 KB): 21 páginas con texto, sin OCR, y F0 lo indexó en 82 ms.
  - **Descargar seleccionados** (en lote) sí pide un CAPTCHA de imagen.
  - Pedida fuera de un navegador (`urllib` o `curl`), la página del listado no muestra las filas.

  El extractor no baja adjuntos ni toca el CAPTCHA. La foto queda con `adjuntos.estado = "pendiente_humano"` y la `url_ficha`. Una persona los baja desde su navegador (comando `adjuntos`) o los registra uno a uno con `adjuntar`, que copia el archivo, calcula su sha256 y no duplica. Volver a extraer no borra lo registrado.
  - Una descarga cancelada que deja un `.crdownload` hace que `adjuntos` espere hasta el timeout.
- **Formatos:** `adjuntar` acepta PDF (con OCR local si es escaneado), Word `.docx`, e itemizados en Excel `.xlsx` o CSV/TSV chilenos. Los `.xls` antiguos, `.doc`, planos `.dwg` e imágenes quedan omitidos con aviso claro.
- **Licitaciones adjudicadas:** la ficha deja de mostrar criterios, garantías y condiciones. Lo que queda es OCDS (monto adjudicado, número de oferentes) y las fechas.
- **Datos personales:** se descartan los nombres, correos y teléfonos de los funcionarios de la ficha, y el RUT del organismo. De OCDS no se guardan contactos ni proveedores, porque también ofertan personas naturales. La respuesta cruda sí los trae, y por eso `fotos/` está en `.gitignore`. Las fixtures de `tests/fixtures/mercadopublico/` están saneadas.
- **Código BIP y `pii.py`:** los códigos BIP (`40077951-0`) quedan excluidos explícitamente del patrón de RUT tanto en texto plano como serializados en JSON (`"codigo_bip": "40077951-0"`).
- **API clásica con ticket:** no se usa. Agregaría el detalle de órdenes de compra y proveedores, pero exige pedidos en serie (responde 429 «peticiones simultáneas»).
- **TLS:** el certificado de `api.mercadopublico.cl` cuelga de «Certum Trusted Root CA», que falta en `/etc/ssl/cert.pem` de macOS. Se usa el bundle de `certifi`, y la verificación nunca se apaga.
