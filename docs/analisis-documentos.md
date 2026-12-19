# Análisis de documentos largos y sin formato estándar

Las bases, EETT y anexos de Mercado Público no comparten plantilla y pueden pasar las 100 páginas. El sistema no le
entrega los archivos completos al modelo: los ordena antes, y el modelo lee solo las páginas que importan.

```
PDF/Word/Excel → texto por página → docs_mapa → docs_temas → docs_leer_pagina → hallazgo_registrar → hallazgos_ver
                 (agente/ingesta)   qué hay     dónde está   cláusula completa   cita verificada      qué faltó leer
```

| Herramienta | Qué entrega | Código |
| --- | --- | --- |
| `docs_mapa` | Qué es cada documento **según su contenido**, secciones con página, páginas ilegibles | `agente/ingesta/estructura.py` |
| `docs_temas` | Los mejores fragmentos literales de 23 temas críticos, con página y estado | `agente/reglas/temas.py` |
| `docs_buscar` | Búsqueda por palabra; si faltan resultados agrega plurales y sinónimos (`coincidencia: ampliada`) | `agente/ingesta/terminos.py` |
| `hallazgos_ver` | Suma `cobertura`: temas ubicados cuya página nadie leyó, temas no encontrados y páginas ilegibles | `ejecutor.cobertura()` |

Todo eso son reglas, sin LLM: el mismo documento da siempre lo mismo. **El código ubica; el modelo interpreta; F4 verifica la cita.**

| `estado` del tema | Significa |
| --- | --- |
| `encontrado` | Hay un título del tema, o un pasaje que obliga, prohíbe o trae cifras |
| `solo_mencion` | Se nombra de pasada: leer la página antes de afirmar algo |
| `no_encontrado` | Ningún texto legible lo nombra. **No prueba que no exista** |

**Agregar un tema o un sinónimo:** una línea en `TEMAS` (`agente/reglas/temas.py`) o en `SINONIMOS` (`agente/ingesta/terminos.py`).
Los temas están en el prefijo del modelo: después corre `ACTUALIZAR_GOLDEN=1 pytest tests/test_prefijo.py`.

**Documentos llamados «documento1.pdf»:** si el nombre no dice qué es, manda el contenido. Así las reglas de admisibilidad y
el cruce itemizado–EETT también los usan.

**Límites:** los títulos se detectan con reglas y puede faltar alguno. Las tablas de un PDF se leen como texto, sin columnas.
Un plano solo aporta su texto. Los temas son contractuales: las partidas de las EETT se recorren con `docs_mapa`.

**Pruebas:** `pytest tests/test_analisis_documentos.py`. Para medir con documentos propios: `python -m evals.medir_documentos CARPETA`.
