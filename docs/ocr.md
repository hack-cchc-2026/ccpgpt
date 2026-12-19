# OCR de PDFs escaneados (F0)

Muchas bases y resoluciones se publican escaneadas: el PDF es una imagen por página y no trae texto. Sin OCR, F0 las indexaba vacías y el agente no podía buscar ni citar nada en ellas.

## Cómo funciona

`agente/ingesta/pdf.py` lee cada página con PyMuPDF. Si una página tiene menos de 20 caracteres de texto y trae imágenes, la reconoce con OCR local (`agente/ingesta/ocr.py`). No usa red.

| Motor | Cuándo se usa |
|---|---|
| `vision` | macOS. Es el OCR del sistema (Vision), vía `pyobjc-framework-Vision`, que se instala con el proyecto. Reconoce español. |
| `tesseract` | Si está instalado el binario con el idioma español (`spa`). |

`CCPGPT_OCR` elige: `auto` (por defecto), `vision`, `tesseract` o `0` para apagarlo. Los tests lo apagan.

Cada página queda con `lectura`: `texto` (capa de texto del PDF), `ocr` o `sin_texto` (escaneada y sin motor; `requiere_ocr` sigue en 1). El texto OCR pasa por el mismo borrado de datos personales que el resto.

## Qué ve el agente

`docs_leer_pagina` marca las páginas OCR con `lectura: "ocr"` y un aviso: el texto puede tener errores, sobre todo en cifras, y si un hallazgo depende de una cifra de esa página debe decirlo para que la persona revisora la confirme en el PDF. F4 verifica las citas contra el texto OCR guardado, así que una cita copiada de esa página pasa; una cifra cambiada no pasa (las cifras de la cita deben estar tal cual en la página).

## Caché

El texto reconocido se guarda en `.cache/ocr/<sha256 del archivo>.<motor>.json`, fuera del repositorio (`.gitignore`), porque es texto crudo antes del borrado de datos personales. Reingerir el mismo archivo no repite el OCR.

## Medido (18-dic-2026, Mac, motor vision)

Resolución de 6-36-LP26, 67 páginas escaneadas:

- Primera ingesta: 20,6 s (el primer reconocimiento carga el modelo; después unos 0,3 s por página). Con caché: 0,0 s.
- Antes no se encontraba nada; ahora «garantía de seriedad» (p. 5), «plazo de ejecución» (p. 39–40), «fiel cumplimiento» y «multas» (p. 17–18) y «criterios de evaluación» (p. 25) dan resultados, y una cita copiada de una página OCR pasa F4.
- La calidad es buena en texto corrido. En encabezados a dos columnas el orden de las líneas puede mezclarse.

## Pruebas

`tests/test_ocr.py` usa un motor falso. La prueba con Vision real se corre aparte:

```bash
CCPGPT_TEST_OCR_REAL=1 .venv/bin/python -m pytest tests/test_ocr.py -k vision_real
```
