# Pendientes de integración del harness

Revisión de `main` del 19-12-2026 (commit `e23f21c`). Qué piezas no se hablan todavía, para qué
lo queremos y cuándo está listo cada arreglo.

## Cómo está hoy

```
Persona con su IA (Claude, ChatGPT, Copilot)        Panel web (frontend/)
        │ MCP                                                │ evals.correr_caso
        ▼                                                    ▼
licitaciones_buscar → licitacion_descargar              evals/casos/C01 (sintético)
        │                                                    │
        ▼                                                    ▼
fotos/<código> ◄── python -m extractor adjuntos (CAPTCHA humano + extensión de Chrome)
        │
        ▼
caso_abrir → F0 índice → F2 candidatos → F3 herramientas → F4 verificación de citas
```

Probado de punta a punta por MCP: buscar → descargar → adjuntar → abrir → herramientas → F4.
Suite: 211 tests pasan, 2 omitidos.

Lo que falla está en los bordes: los formatos que llegan de Mercado Público y el panel web.

---

## 1. Itemizado en Excel

**Prioridad: alta. Sin esto, el módulo C no sirve con licitaciones reales.**

**Qué pasa.** La ingesta solo lee el itemizado en CSV (`agente/ingesta/planillas.py`). En
Mercado Público el itemizado o presupuesto oficial casi siempre viene en `.xlsx` o `.xls`.
`python -m extractor adjuntos` lo omite y la licitación queda sin itemizado.

**Para qué lo queremos.** El módulo C compara el itemizado con las EETT y las láminas:
partidas, cantidades y unidades. Las reglas F2 (`agente/reglas/consistencia.py`) parten del
itemizado. Sin él no hay candidatos, `itemizado_ver` responde vacío y el agente no puede
detectar los descuadres de cantidades, que son el corazón del producto para una
constructora. Hoy C01 funciona solo porque su itemizado es un CSV hecho a mano.

**Qué hacer.**
- Lector `.xlsx` en `agente/ingesta/planillas.py` que entregue las mismas partidas que el CSV:
  código, capítulo, descripción, unidad, cantidad, precio unitario y si es título.
- Detectar la fila de encabezados: los itemizados reales traen logos, títulos y notas antes
  de la tabla.
- `.xls` antiguo: convertirlo o, como mínimo, avisar con un mensaje claro.
- Agregar `.xlsx` a `EXTENSIONES["itemizado"]` en `extractor/foto.py`.
- Dependencia nueva: `openpyxl` en `pyproject.toml`.

**Listo cuando.** Un itemizado real de Mercado Público en `.xlsx` entra con
`python -m extractor adjuntos`, `itemizado_ver` muestra los capítulos con sus subtotales y F2
genera candidatos contra las EETT. Además, un test con un `.xlsx` que tenga filas de
encabezado sucias.

---

## 2. Grabación para el modo «Grabado» del panel

**Prioridad: alta para la demo.**

**Qué pasa.** El panel ofrece tres modos: en vivo, grabado y simulado. `evals/grabaciones/`
está vacía, así que «Grabado» se cae con `GrabacionFaltante`. «En vivo» necesita una clave de
API en `.env`, que no hay. Hoy solo funciona el simulado, que no corre el harness.

**Para qué lo queremos.** Es el plan B de la demo: si falla la red o la API frente al jurado,
el panel repite una corrida real del agente, con sus herramientas, sus hallazgos y el
rechazo de F4, sin gastar tokens. Sin grabación, la única demo que no depende de internet es
la simulada, y esa no muestra nuestro harness.

**Qué hacer.**
1. Conseguir una clave de API una vez y ponerla en `.env` (nunca en el repo).
2. `.venv/bin/python -m evals.correr_caso --caso C01 --modulo C --cliente grabar`
3. Verificar que `--cliente repetir` reproduce la corrida sin red.
4. Decidir si la grabación va al repo. No trae datos personales porque C01 es sintético.
5. Opcional: que el panel oculte «Grabado» cuando no hay grabación, en vez de fallar.

**Ojo.** La grabación depende del prefijo exacto: system, herramientas y mensajes. Si cambia
la descripción de una herramienta o el prompt, la grabación deja de servir y hay que grabar
de nuevo. Conviene grabar al final, con el harness congelado.

**Listo cuando.** En el panel, «Grabado» corre C01 de principio a fin sin red y muestra los
hallazgos.

---

## 3. El panel web no ve lo que trae el conector

**Prioridad: media. Importa para el relato del producto.**

**Qué pasa.** Son dos caminos separados:
- **Conector MCP:** la persona busca y descarga con su IA. Las licitaciones quedan en `fotos/`
  y los hallazgos en `estado/conector.sqlite`.
- **Panel web:** solo lista `evals/casos/` y lee los hallazgos de `evals/corridas/*.sqlite`.

Una licitación real que la persona revisó con su IA no aparece en el panel, y sus hallazgos
tampoco.

**Para qué lo queremos.** El producto dice que la IA revisa y una persona aprueba. La
aprobación se hace en el panel (Bandeja → Hallazgos → aprobar, editar o descartar). Si los
hallazgos del conector no llegan ahí, la persona no tiene dónde aprobarlos. Además, el panel
quedaría mostrando solo un caso sintético en vez de licitaciones reales.

**Qué hacer.**
- En `frontend/servidor/agente.ts`, listar también `fotos/<código>/licitacion.json`: misma
  forma, ya está en el contrato.
- Leer los hallazgos y candidatos de `estado/conector.sqlite`: mismas tablas y columnas que
  `evals/corridas`, filtradas por `caso_id`.
- Actualizar `docs/contrato-puente.md` con las dos fuentes nuevas.
- Más adelante: que las decisiones humanas vuelvan al harness. Hoy se guardan solo en el
  navegador.

**Listo cuando.** Una licitación descargada con `licitacion_descargar` y revisada por MCP
aparece en la Bandeja del panel con sus hallazgos pendientes para aprobar.

---

## Menores

- **Herramientas sin implementar.** Hay 6 en el catálogo: `normativa_consultar`,
  `perfil_empresa_ver`, `correcciones_consultar`, `riesgo_predecir`, `riesgo_ponderar` y
  `dato_corregir_proponer`. Están ocultas a propósito; los módulos A y B dependen de ellas.
- **Evals solo con el módulo C.** `evals.correr_caso` acepta `--modulo C`. A y B se muestran
  con datos ilustrativos en el panel.
- **Obras regionales fuera del filtro por comuna.** Las obras del MOP, el SERVIU o el GORE que
  solo nombran el sector, no la comuna, quedan fuera. La búsqueda lo avisa.
- **`docs/avance-harness-extractor.md` desactualizado.** No menciona el conector, la búsqueda
  ni el OCR.

## Orden sugerido

1. Itemizado en Excel: desbloquea el módulo C con datos reales.
2. Conector → panel: cierra el ciclo humano.
3. Grabación: al final, con el harness congelado, para que la demo no se rompa.
