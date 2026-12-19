# Resumen del trabajo: licitaciones de obras públicas 2020–2025

Proyecto: agente de riesgo para constructoras que ofertan en obras públicas (Hack CChC 2026).
Fecha del resumen: 19-12-2026.

---

## 1. Datos de partida

- **Fuente:** CSV de Mercado Público en las carpetas `licitaciones/2020 1` a `2025 2`, sector Obras Públicas.
- **Volumen:** 62 archivos, 234.976 filas (una por ítem × oferta), 20.360 licitaciones.
- **Formato:** Latin-1, separador `;`, vacíos marcados con `\x00` y fechas en dos formatos distintos.

### Problemas de calidad encontrados

| Problema | Qué se hizo |
|---|---|
| La carpeta "2021 2" es una copia exacta de "2020 2" (que en realidad cubre jul–dic 2021) | Se excluyó "2021 2" |
| Faltan períodos: jul–dic 2020, jun 2024 y abr–jun 2025 | Se informa como limitación |
| Los CSV solo traen licitaciones con al menos una oferta | Las desiertas sin oferentes se buscaron aparte en la API |
| La columna `MontoEstimadoVisible` es idéntica a `SubContratacion` (columna desplazada) | No se usa |
| Montos en 0 por error de exportación | Se corrigieron con 79 fichas de Mercado Público |
| El CSV a veces trae el monto neto y la ficha el bruto (48 casos difieren) | Se corrigió con la ficha |
| Montos simbólicos ($1) | Se marcaron |
| **Nuevo: el "monto estimado" del CSV no es el presupuesto oficial en muchas adjudicadas** | Ver sección 7 |

---

## 2. Licitaciones desiertas

- **Total:** 224 desiertas con ofertas (~1,1% de 19.730 licitaciones adjudicadas o desiertas).
- **Desiertas sin oferentes:** quedan fuera de los CSV. Se preparó `descargar_desiertas_api.py` para bajarlas con tu ticket; se analizaron 12 + 14 CSV que descargaste.
- **Verificación de montos:** se revisaron 146 fichas de licitaciones sin monto:
  - 79 tenían monto publicado,
  - 53 no lo publicaban,
  - 14 no se pudieron leer.
- **Montos L1:** la API entregó el monto de 8 de 9 licitaciones L1 desiertas; sus fichas no lo muestran.

### Causas oficiales (224 actas de deserción leídas)

| Causa final | N° |
|---|---|
| Ofertas inadmisibles | 68 |
| Adjudicatario falla (no firma o no entrega garantía) | 41 |
| No determinable | 26 |
| Error en las bases | 24 |
| Precio sobre el presupuesto | 24 |
| Falta de competencia | 22 |
| Decisión del organismo | 19 |

- **Causas inferidas vs actas:** las causas inferidas solo con datos coincidieron con las actas en 22 de 133 casos, por eso se usaron las actas oficiales.
- **Qué implica:** la mayoría de las causas ocurre **después** de publicar la licitación, lo que limita cualquier predicción hecha al momento de publicar.

**Entregables:**
- `Desiertas por causa 2020-2025.xlsx` (primera versión, causas inferidas)
- `(revisado con fichas)` y `(con actas oficiales)`
- `Licitaciones desiertas 2020-2025 - informe final.xlsx`, con las hojas Hallazgos, Resumen, Desiertas, Panorama, Modelo, Calidad de datos, Verificación montos y Criterios

---

## 3. Análisis exploratorio (EDA)

- **Herramientas:** Python con polars y gráficos con matplotlib.
- **Tipos de variables:** numéricas, categóricas (transformadas a dummies u ordinales) y binarias.
- **Correlaciones según el tipo de par:**
  - Pearson (numérica–numérica),
  - Spearman (relaciones monótonas),
  - Kendall tau-b (ordinales y binarias con muchos empates).
- **Entregables:**
  - `EDA_licitaciones_desiertas_v2.ipynb`
  - `EDA_licitaciones_desiertas_v2_informe.html` (sin código)
  - `correcciones_montos_fichas.csv` y `causas_desiertas.csv`, necesarios para ejecutar el notebook

---

## 4. Primer modelo: desiertas (logística + árboles)

- **Diseño:** regresión logística con tramos de monto, institución y rubro, comparada con un modelo de árboles (HistGradientBoosting). Solo variables conocidas al publicar, evaluado con PR-AUC por el desbalance.
- **Resultado:** PR-AUC de 0,016–0,020, es decir 2 a 2,6 veces el azar (~0,010). Un 0,31 inicial estaba inflado por un artefacto de los datos.
- **Entregable:** `Modelos_licitaciones_desiertas.ipynb/.html`

---

## 5. Modelo v2: lasso + AIC/BIC

**Datos:**
- **Entrenamiento:** 2020–2023: 13.984 licitaciones, 133 desiertas.
- **Prueba:** 2024–2025: 5.684 licitaciones, 56 desiertas. No se usó en ninguna etapa del ajuste.
- **Excluidas:** 62 sin monto.

**Problemas atacados:**
- Montos con error de exportación.
- Pocas variables útiles: se creó el historial de desiertas de la unidad de compra, usando solo licitaciones ya resueltas antes de cada publicación.
- Multicolinealidad: VIF de 106 en tipo O1 y de 57 en rubro Obras.
- Categorías con pocos casos: se agruparon las de menos de 150.
- Duración del contrato faltante: imputación más indicador.
- Sobreajuste: regla de 1 error estándar y prueba temporal.
- Inestabilidad de la selección: semilla fija y selección por estabilidad (100 remuestreos, umbral de 60%).
- Orden aleatorio de filas en polars: se fijó el orden.

**Comparación de modelos:**

| Modelo | Parámetros | AIC | BIC | PR-AUC prueba |
|---|---|---|---|---|
| M0 sin variables | 1 | 1505,0 | 1512,6 | 0,010 |
| M1 tramo + institución + rubro | 20 | 1470,6 | 1621,5 | 0,017 |
| M2 M1 + historial de la unidad | 22 | 1456,1 | 1622,1 | 0,017 |
| M3 todas las variables | 42 | 1463,5 | 1780,5 | 0,025 (IC muy amplio) |
| M4 lasso λ mínimo | 19 | 1432,7 | 1576,1 | 0,017 |
| M5 lasso λ 1-SE | 12 | 1432,3 | 1522,9 | 0,020 |
| M6 lasso estable | 11 | 1432,9 | 1515,9 | 0,020 |
| **M7 = M6 sin las 4 variables no significativas** | **7** | **1429,5** | **1482,3** | **0,019** |

**Por qué M7:**
- Se quitaron duración del contrato, su indicador de faltante, días de publicación y número de ítems: el test de razón de verosimilitud no detecta pérdida de ajuste (p = 0,34).
- M7 le gana al modelo sin variables por 30 puntos de BIC.

**Coeficientes de M7** (todos significativos al 5%):
- historial de la unidad: tasa de desiertas (+) y volumen (+),
- log del monto (−),
- SERVIU (+),
- tramo bajo $5 millones (−),
- moneda distinta de pesos (+).

**Desempeño en prueba:** ROC-AUC ≈ 0,64. El 10% de mayor riesgo captura 15 de 56 desiertas (27%), con precisión de 2,6% contra 1,0% de base.

**Lectura:** sirve como semáforo de riesgo, no como predicción.

**Advertencia:** las variables de monto de M7 están afectadas por el problema de la sección 7, así que hay que volver a estimarlo.

**Entregables:** `Modelo_v2_lasso_AIC_BIC.ipynb` y `Modelo_v2_lasso_AIC_BIC_informe.html` (sin código, con la tabla Logit de statsmodels).

---

## 6. Cambio de enfoque: riesgo para la constructora

- **Conclusión de la discusión:** que una licitación quede desierta le sirve poco a una constructora. Lo que importa es el riesgo de perder plata al tomar el proyecto.
- **Enfoque híbrido acordado:**
  - **Logit:** "¿con qué precio gano?", es decir, la probabilidad de ganar según el descuento sobre el presupuesto, la competencia y el contexto.
  - **Monte Carlo:** "¿cuánto puedo perder si gano?", con la distribución del margen según la variación de costos, plazo y reajustes.
  - **Resultado combinado:** valor esperado = probabilidad de ganar × margen esperado − costo de ofertar, más la probabilidad de pérdida si se gana.
- **Nota:** el Monte Carlo no reduce la incertidumbre, la mide. Se reduce con mejor información de entrada.
- **Datos que no están en Mercado Público:** costos reales, sobrecostos, multas y aumentos de plazo. En el Monte Carlo entran como supuestos editables hasta conseguir datos de ejecución (del MOP o de la propia constructora).

---

## 7. Hallazgo crítico: el monto del CSV no es el presupuesto

**Evidencia:**
- En el **58% de las ofertas ganadoras**, la oferta es exactamente igual al "monto estimado" del CSV. Entre las perdedoras pasa solo en el 3%.
- En 10.715 licitaciones, la única oferta igual al monto es justamente la ganadora.
- En una muestra de 50 fichas, la ficha publica un presupuesto distinto y mayor. Por ejemplo, en la 642-38-LR25 el CSV dice $339,4 millones, que es la oferta ganadora, y la ficha dice $383,5 millones.

**Qué implica:**
- En muchas licitaciones adjudicadas, el CSV trae el **monto adjudicado** en vez del presupuesto.
- Usarlo para calcular el descuento sería una trampa: el modelo "aprendería" que gana quien oferta igual al presupuesto.

**Cuánto se publica el presupuesto** (muestra de 247 fichas):

| Tipo | Con presupuesto visible |
|---|---|
| MOP O1 | ~67% (41 de 61) |
| LE | ~29% |
| LP | ~36% |
| LQ | ~33% |
| L1 | 0% |

- **Dato extra de las fichas MOP O1:** traen el tipo de contrato. En la muestra, 42 son de precios unitarios y 19 de suma alzada.

**Solución:** bajar el presupuesto real con la API oficial usando `descargar_presupuestos_api.py` y `ids_obras_2020_2025.txt`. Son 5.191 licitaciones, dentro del límite diario de la API, y el script pide el ticket al ejecutarse.

**Nota sobre el método:** se intentó leer las fichas directamente desde el sitio. Se lograron ~250, pero era lento, y una versión más rápida fue bloqueada por exceso de carga sobre el sitio, así que se detuvo.

---

## 8. Plan del modelo de riesgo

1. **Universo:** 5.191 licitaciones de obras: rubros Obras, Obras MINVU y Servicios de construcción y mantención, más las MOP O1 y O2.
2. **Base a nivel de oferta** (polars): una fila por licitación y proveedor. En los CSV completos son 77.447 ofertas, de las cuales 28% ganan y 8% son rechazadas.
3. **Variable clave:** descuento = oferta / presupuesto oficial de la API.
4. **Variables conocidas antes de ofertar:**
   - tramo, institución y tipo de contrato,
   - plazo,
   - historial de la unidad,
   - experiencia previa del proveedor,
   - competencia esperada.
5. **Reducción de dimensionalidad:**
   - correlaciones Spearman, Kendall y Cramér V,
   - VIF,
   - lasso con validación cruzada agrupada por licitación,
   - selección por estabilidad,
   - poda iterativa con AIC, BIC y test de razón de verosimilitud,
   - errores agrupados por licitación.
6. **Monte Carlo:**
   - el precio ofertado entra al logit, que entrega la probabilidad de ganar,
   - costos por partida con distribuciones correlacionadas,
   - salidas: margen, probabilidad de pérdida, peor 10% de los escenarios, y tornado con correlaciones de Spearman.
7. **Validación:** entrenamiento 2020–2023, prueba 2024–2025, y calibración.

## 9. Las 10 revisiones de supuestos

| # | Supuesto | Qué se encontró | Decisión |
|---|---|---|---|
| 1 | El logit mide el riesgo de perder plata | No directamente | El logit modela la probabilidad de ganar y el Monte Carlo el margen |
| 2 | El monto del CSV es el presupuesto | **Falso** (verificado en fichas) | Usar el presupuesto real de la API |
| 3 | Toda licitación publica su presupuesto | Solo ~1/3 (2/3 en MOP O1) | Tratar explícitamente el caso "sin presupuesto" |
| 4 | Oferta y presupuesto en la misma base | Ofertas netas; algunos presupuestos con IVA (cociente 0,84) | Detectarlo con la distribución del cociente y marcarlo |
| 5 | Una fila = una oferta | Los datos vienen por ítem, con adjudicación parcial | Sumar por proveedor; modelo principal con licitaciones de 1 a 3 ítems (95%) |
| 6 | Las variables se conocen antes de ofertar | El número de oferentes y los precios rivales no | Excluirlos; usar competencia esperada según el historial |
| 7 | Las ofertas son independientes | Compiten entre sí y hay un solo ganador | Validación cruzada y errores agrupados por licitación |
| 8 | Toda oferta puede ganar | 8% rechazadas, 224 licitaciones desiertas | Contarlas como no ganadas y reportar el rechazo aparte |
| 9 | Las relaciones son estables en el tiempo | Alza de costos 2020–21 y reajuste nuevo del MOP | Prueba temporal y recalibración |
| 10 | El Monte Carlo tiene datos de costos | No los hay en Mercado Público | Supuestos editables por partida; reajuste como cobertura parcial; tipo de contrato como variable |

---

## 10. Pendientes

1. Ejecutar `descargar_presupuestos_api.py` y dejar `presupuestos_api_obras.csv` en la carpeta `licitaciones`.
2. Validar el presupuesto de la API contra las fichas ya revisadas.
3. Volver a estimar el modelo de desiertas (M7) con el presupuesto correcto.
4. Construir y ejecutar el logit de probabilidad de ganar y el Monte Carlo del margen.
5. Conseguir datos de ejecución de obras (resoluciones de modificación del MOP o historial de la constructora) para reemplazar los supuestos del Monte Carlo.

## 11. Archivos entregados

| Archivo | Contenido |
|---|---|
| `descargar_desiertas_api.py` | Descarga las desiertas sin oferentes (API) |
| `descargar_presupuestos_api.py` + `ids_obras_2020_2025.txt` | Descarga el presupuesto real y el monto adjudicado (API) |
| `Verificacion licitaciones sin monto.csv` | Revisión de 146 fichas |
| `Desiertas por causa 2020-2025*.xlsx` | Causas de las desiertas (3 versiones) |
| `Licitaciones desiertas 2020-2025 - informe final.xlsx` | Excel consolidado |
| `EDA_licitaciones_desiertas_v2.ipynb` + `_informe.html` | Análisis exploratorio |
| `Modelos_licitaciones_desiertas.ipynb/.html` | Logística vs árboles |
| `Modelo_v2_lasso_AIC_BIC.ipynb` + `_informe.html` | Lasso, AIC/BIC, M7 |
| `correcciones_montos_fichas.csv`, `causas_desiertas.csv` | Archivos de apoyo de los notebooks |
