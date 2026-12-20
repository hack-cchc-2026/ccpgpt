# Base de datos de competidores (`agente/datos/competidores_mop.json`)

Documentación técnica de cómo se construye, limpia, calcula, valida y consume la base histórica de perfiles de competidores usada por la herramienta MCP `competidores_analizar`.

* **Archivo generado:** `agente/datos/competidores_mop.json` (2,72 MB, JSON compacto determinista)
* **Script constructor:** `agente/datos/construir_competidores.py`
* **Motor en tiempo de ejecución:** `agente/reglas/competidores.py` (100 % librería estándar de Python, sin red ni pandas)
* **Cómo regenerar:**
  ```bash
  cd ccpgpt-extractor
  .venv/bin/python -m agente.datos.construir_competidores
  ```

---

## 1. Fuentes de entrada

La base combina dos orígenes públicos de Mercado Público ya procesados en el workspace, con prioridad explícita a la fuente MOP verificada:

| Orden | Fuente | Archivos leídos | Periodo | Qué aporta |
|---|---|---|---|---|
| **1 (primaria)** | Obras MOP v2 | `mop-sobreprecio/salida/v2/licitaciones_obras_mop.csv` y `ofertas_obras_mop.csv` | 2019–2024 | Ofertas de obras del MOP (en particular tipo `O1`, con `MontoEstimado` verificado y 0 % de mezcla con montos adjudicados). Se incluyen todas las empresas con **≥ 2 ofertas** (`1.368` empresas). |
| **2 (complemento)** | ChileCompra Obras | `datos/chilecompra/procesado/licitaciones.pkl` y `ofertas.pkl` (opcional, solo si existe `pandas`) | 2020–2022 | 1) Mapa `RUT → NombreProveedor` (razón social más frecuente) para darle nombre real a los RUTs del MOP que no adjudicaron.<br>2) Empresas adicionales en licitaciones con `Obras == "2"` (municipalidades, SERVIU, GORE, etc.) que no estén ya en MOP y tengan **≥ 3 ofertas** (`2.492` empresas). |

### Resultado consolidado actual (`version: "1.0"`)
* **Total de empresas:** `3.860` (`612` `mop_o1` + `756` `mop` + `2.492` `chilecompra_obras`).
* **Licitaciones MOP procesadas:** `7.901`.
* **Distribución por perfil:** `401` agresivas, `966` competitivas, `1.335` moderadas, `478` conservadoras y `680` con historial insuficiente (`< 3` licitaciones con rivales).

---

## 2. Pipeline de limpieza y agregación

Cada licitación pasa por 4 pasos deterministas antes de acumular estadísticas por RUT:

1. **Normalización de RUT:** todo RUT se limpia de espacios/símbolos y se formatea al estándar `12.345.678-K` (`normalizar_rut`). Se descartan registros sin RUT o con `valor_ofertado <= 0`.
2. **Deduplicación dentro de la licitación:** si una misma empresa aparece en más de una fila para la misma licitación (por ejemplo, múltiples líneas/ítems), se conserva una sola oferta por `(CodigoExterno, RutProveedor)` priorizando la oferta aceptada y, a igualdad, el menor monto.
3. **Filtro de errores de escala por licitación:** se calcula la mediana bruta de las ofertas de la licitación y se descartan ofertas fuera del rango `[0,30 × mediana, 3,00 × mediana]`. Esto elimina errores típicos de carga en Mercado Público (ofertar en UF cuando el resto oferta en CLP, ofertas de `$1` o errores de ceros).
4. **Cálculo de dos métricas por oferta limpia:**
   * **Sesgo relativo contra rivales (solo licitaciones con ≥ 2 oferentes limpios):**
     $$\text{log\_rel}_{i,l} = \ln(\text{valor}_{i,l}) - \frac{1}{n_l - 1}\sum_{j \neq i} \ln(\text{valor}_{j,l})$$
     Es el desvío logarítmico de la oferta de la empresa $i$ respecto a la media geométrica de **sus rivales en la misma licitación** (leave-one-out). No depende de `MontoEstimado` ni de inflación entre años.
   * **Razón contra presupuesto oficial:**
     $$r_{i,l} = \frac{\text{valor}_{i,l}}{\text{MontoEstimado}_l}$$
     Solo se conserva si `MontoEstimado > 0` y $r_{i,l} \in [0{,}40;\; 2{,}50]$. Si la empresa tiene observaciones en licitaciones tipo `O1`, se usan **estrictamente esas** para la razón oficial (`ratios_of_o1`), evitando mezclarla con presupuestos menos confiables.

---

## 3. Estimadores Empirical Bayes (suavizado para muestras chicas)

Una empresa con 2 o 3 ofertas puede parecer artificialmente extrema por azar. Para evitar sobreajustar, las métricas principales se suavizan hacia los *priors* globales de MOP O1 con peso de prior $m = 5$:

* **Prior global de razón oficial (MOP O1):** `prior_ratio_oficial_o1 = 1,0622` ($\mu_0 = \ln(1{,}0622) = 0{,}0603$).
* **Prior de dispersión contra rivales:** `prior_sigma_log_rel = 0,2329`.
* **Prior de dispersión contra oficial:** `0,17`.

Para una empresa $i$ con $n_{\text{riv}}$ licitaciones con rivales y $n_{\text{of}}$ licitaciones con razón oficial:

$$\widehat{\text{eb\_log\_rel}}_i = \frac{n_{\text{riv}} \cdot \overline{\text{log\_rel}}_i}{n_{\text{riv}} + 5}, \qquad \text{eb\_sesgo\_vs\_rivales\_pct}_i = \left(e^{\widehat{\text{eb\_log\_rel}}_i} - 1\right) \cdot 100$$

$$\widehat{\text{eb\_log\_of}}_i = \frac{n_{\text{of}} \cdot \overline{\ln r}_i + 5 \cdot \mu_0}{n_{\text{of}} + 5}, \qquad \text{eb\_ratio\_oficial}_i = e^{\widehat{\text{eb\_log\_of}}_i}$$

*(Si una empresa no tiene ningún `MontoEstimado` válido, se ancla al prior desplazado por su sesgo contra rivales: $\widehat{\text{eb\_log\_of}}_i = \mu_0 + \widehat{\text{eb\_log\_rel}}_i$.)*

La varianza individual también se regulariza con Empirical Bayes:

$$\hat{\sigma}_i = \sqrt{\frac{n \cdot s_i^2 + 5 \cdot \sigma_0^2}{n + 5}}$$

### Clasificación de `perfil`
Según `eb_sesgo_vs_rivales_pct` (requiere `n_con_rivales >= 3`):

| Perfil | Regla |
|---|---|
| `insuficiente` | `n_con_rivales < 3` |
| `agresivo` | `<= -6,0 %` vs rivales |
| `competitivo` | `(-6,0 %, -1,0 %]` vs rivales |
| `moderado` | `(-1,0 %, +4,0 %]` vs rivales |
| `conservador` | `> +4,0 %` vs rivales |

---

## 4. Esquema del JSON (`competidores_mop.json`)

Estructura de nivel superior:
* `version`: `"1.0"`
* `fuentes`: descripción textual de los orígenes.
* `metadatos`: conteos totales, priors globales, `sigma_choque_obra` (`0,14`) y métricas de validación out-of-time.
* `empresas`: diccionario indexado por RUT normalizado (`"76.933.962-0": { ... }`).

Ejemplo real de ficha por empresa:
```json
{
  "rut": "76.933.962-0",
  "nombre": "MOUNTAIN ROAD SPA",
  "fuente": "mop_o1",
  "fuente_oficial": "mop_o1",
  "n_ofertas": 29,
  "n_o1": 29,
  "n_con_rivales": 29,
  "n_oficial": 29,
  "anios": [2019, 2020],
  "perfil": "agresivo",
  "eb_sesgo_vs_rivales_pct": -21.68,
  "med_vs_rivales_pct": -27.28,
  "p25_vs_rivales_pct": -31.46,
  "p75_vs_rivales_pct": -17.4,
  "sigma_log_rel": 0.1606,
  "eb_ratio_oficial": 0.7822,
  "med_ratio_oficial": 0.7039,
  "p25_ratio_oficial": 0.6812,
  "p75_ratio_oficial": 0.8256,
  "sigma_log_oficial": 0.1359,
  "tasa_mas_barato": 0.6552,
  "tasa_admisible": 1.0,
  "tasa_gana_adjudicadas": 0.2609,
  "regiones_top": ["Región de Arica y Parinacota", "Región de Tarapacá", "Región de Atacama"],
  "organismos_top": [
    "Dirección de Vialidad - XV Región - Lic de Obras",
    "Dirección de Vialidad - I Región - Lic de Obras",
    "Dirección de Obras Portuarias - Copiapo"
  ]
}
```

### Diccionario de campos por empresa
* `fuente`: origen del registro (`mop_o1`, `mop` o `chilecompra_obras`).
* `fuente_oficial`: origen de los ratios contra `MontoEstimado`.
* `n_ofertas`, `n_o1`, `n_con_rivales`, `n_oficial`: tamaños de muestra para cada métrica.
* `anios`: `[primer_año, último_año]` observados.
* `eb_sesgo_vs_rivales_pct`, `med_vs_rivales_pct`, `p25_vs_rivales_pct`, `p75_vs_rivales_pct`: desvío porcentual frente a rivales en la misma licitación (suavizado EB, mediana y rango intercuartil).
* `eb_ratio_oficial`, `med_ratio_oficial`, `p25_ratio_oficial`, `p75_ratio_oficial`: razón `oferta / MontoEstimado`.
* `sigma_log_rel`, `sigma_log_oficial`: dispersión logarítmica regularizada usada en el cálculo probabilístico.
* `tasa_mas_barato`: fracción de licitaciones con rivales donde presentó la oferta mínima.
* `tasa_admisible`: fracción de ofertas con `aceptada == True`.
* `tasa_gana_adjudicadas`: fracción de licitaciones adjudicadas donde resultó `seleccionada == True`.
* `regiones_top`, `organismos_top`: hasta 3 regiones y 3 organismos más frecuentes (se usan también para desempatar búsquedas por nombre).

---

## 5. Cómo la usa el motor (`agente/reglas/competidores.py`)

En tiempo de ejecución la base se carga una sola vez en memoria (`@lru_cache`) y se indexa por RUT y tokens normalizados de nombre (sin tildes ni palabras genéricas como `spa`, `ltda`, `constructora`, `ingenieria`).

Cuando la herramienta `competidores_analizar` recibe una lista de competidores (o un Acta de Visita a Terreno):

1. Identifica cada rival (por RUT exacto/módulo 11 o búsqueda por nombre; reporta explícitamente los no encontrados).
2. Modela la razón `oferta / presupuesto_oficial` de cada rival $i$ en escala logarítmica:
   $$\ln R_i = \ln(\text{eb\_ratio\_oficial}_i) + U + \varepsilon_i$$
   donde $U \sim \mathcal{N}(0,\, \sigma_{\text{obra}}^2)$ ($\sigma_{\text{obra}} = 0{,}14$) es el choque común del presupuesto de esa obra y $\varepsilon_i \sim \mathcal{N}(0,\, \sigma_{\text{log\_rel},i}^2)$ es la variación propia del rival.
3. Integra $U$ con cuadratura normal determinista de 15 puntos para calcular:
   $$P(\text{mi oferta} < \min_i R_i) = \frac{1}{15} \sum_{k=1}^{15} \prod_{i} \left[(1 - q) + q \cdot \left(1 - \Phi\!\left(\frac{\ln r_{\text{propia}} - (\mu_i + \sigma_{\text{obra}} z_k)}{\sigma_{\text{log\_rel},i}}\right)\right)\right]$$
   donde $q$ (`prob_asistente_oferte`) es `1,0` si la lista es de rivales confirmados o `0,75` por defecto cuando sale de un acta de visita a terreno.
4. Invierte esa curva por búsqueda binaria para obtener el piso esperado de la oferta mínima rival (`P25`, `mediana`, `P75`) en razón y en CLP.

---

## 6. Validación empírica fuera de tiempo (MOP O1)

Antes de construir la herramienta se validó la hipótesis entrenando los perfiles **solo con 2019–2022** y midiendo en licitaciones futuras **2023–2024** (`5.105` ofertas en `MOP O1`):

* **Cobertura de conocidos:** `78,2 %` de las ofertas futuras vinieron de empresas con ≥ 3 ofertas previas.
* **Varianza explicada por identidad de la empresa (ICC):** `19,6 %` dentro de la misma licitación (`F = 11,1`) y `28,4 %` frente a presupuesto oficial (`F = 17,2`).
* **Persistencia temporal:** correlación `r = 0,63` entre sesgo pasado y futuro (`k = 165` empresas frecuentes).
* **Separación por cuartiles en 2023–2024:** el cuartil más agresivo (Q1) ofertó en mediana `−11,0 %` bajo rivales (`40,0 %` veces más barata) vs `+8,8 %` del cuartil conservador (Q4, `9,9 %` veces más barata).
* **Duelos cara a cara (`8.912` pares):** la históricamente más barata ofertó más bajo el `65,2 %` de las veces (`74,4 %` cuando la brecha histórica era ≥ 8 %).
* **Señal en adjudicadas 2023–2024 (`2.862` ofertas):** comparar la oferta propia contra el mínimo histórico de los rivales presentes sube el ROC-AUC de `0,673` a `0,714`.

---

## 7. Limitaciones actuales y mejoras pendientes

1. **Corte temporal desfasado (2022 / 2024):**
   * `ofertas.pkl` solo cubre 2020–2022 y `ofertas_obras_mop.csv` corta en 2024 porque `mop-sobreprecio/scripts/ofertas_mop.py` tenía filtro fijo `2019 <= año <= 2024`.
   * **Solución directa:** los ZIP mensuales de ChileCompra hasta **diciembre de 2025** (`datos/chilecompra/lic-zip/2025-12.zip`) ya están en disco con todas las columnas de ofertas; migrar `construir_competidores.py` para leer los ZIP `2019–2025` actualiza todo el universo sin descargas externas.
2. **Ponderación por recencia:** hoy todas las ofertas pesan igual (una de 2019 pesa lo mismo que una de 2024). Conviene aplicar decaimiento exponencial (vida media ~1,5–2 años) y alertar cuando el último año activo de una empresa tenga más de 18 meses de antigüedad.
3. **Etiqueta `fuente_oficial` en `chilecompra_obras`:** hoy toda licitación con `Tipo == "O1"` (incluyendo SERVIU/municipios dentro de `ofertas.pkl`) marca `fuente_oficial = "mop_o1"`; conviene separar `o1_mop` vs `o1_otros`.
4. **Cobertura 2026 en vivo:** en producción, complementar el refresco mensual de los ZIP de `datos-abiertos.chilecompra.cl` con consultas puntuales de adjudicadas recientes vía API pública de Mercado Público / OCDS.
