# Modelo de riesgo de licitación desierta (M7)

Regresión logística que estima la probabilidad de que una licitación de obras quede **desierta**, con variables conocidas al momento de publicar. Se entrenó con datos de Mercado Público 2020–2023 y se probó con 2024–2025.

> **Uso recomendado:** semáforo de riesgo, no predicción. La tasa base es ~1% y el modelo discrimina débilmente (ROC-AUC 0,64).

## M7 y M8

M8 (`predecir_m8.py`, `entrenar.py`) se entrenó el 19-12-2026 con la base masiva (`docs/datos-masivos.md`): todas las
desiertas, con y sin ofertas, y el presupuesto publicado. **El semáforo del chat sigue usando M7**: cambiarlo es una
decisión pendiente, porque sus umbrales están calibrados para una tasa base de ~1%.

| | M7 | M8 |
|---|---|---|
| Qué cuenta | desiertas con ofertas, sector Obras Públicas | todas las desiertas, 12 rubros de obras |
| Entrenamiento | 13.984 (133 desiertas) | 37.596 (12.271 desiertas) |
| Tasa en prueba | 1,0% | 24,1% (2025–2026) |
| ROC-AUC en prueba | 0,64 | 0,62 (IC 95%: 0,59–0,64) |
| Desiertas en el 10% de más riesgo | 2,6% | 42,7% |

Más datos **no** mejoraron la discriminación: las dos cifras de ROC-AUC son de universos distintos, pero ninguna
pasa de un semáforo débil. M8 sobrestima: predice 28,3% en promedio contra 24,1% observado. Lo que más pesa es el
historial de la unidad de compra; el monto casi no aporta y que se publique el presupuesto no es significativo.

```bash
python -m modelos.riesgo_desierta.predecir_m8 966131-1-LP24 80000000 --organismo "I Municipalidad de Castro"
```

## Uso rápido

```python
from modelos.riesgo_desierta.predecir import predecir_riesgo

r = predecir_riesgo("1019-86-LE24", monto=45_000_000, moneda="CLP", institucion="SERVIU")
r.probabilidad      # 0.0227
r.veces_tasa_base   # 2.1  → nivel "alto"
r.contribuciones    # aporte de cada variable al logit
```

Por consola:

```bash
python -m modelos.riesgo_desierta.predecir 1019-86-LE24 45000000 --institucion SERVIU
```

**Parámetros:**
- `institucion`: `MOP`, `SERVIU`, `MINVU Subsecretaría` u `Otra`. JUNJI y los demás organismos van como `Otra`.
- `moneda`: cualquier valor distinto de `CLP` (por ejemplo UF = `CLF`) activa la variable "otra moneda".
- `monto`: presupuesto publicado. Si no se publica, usa `None`.

**Niveles:**
- **bajo:** menos de 1,2 veces la tasa base
- **medio:** entre 1,2 y 2 veces
- **alto:** 2 veces o más

Solo usa la librería estándar de Python; no agrega dependencias al proyecto.

## El modelo

| Variable | Coeficiente | Efecto |
|---|---|---|
| Tasa histórica de desiertas de la unidad de compra (suavizada, estandarizada) | +0,240 | Más riesgo |
| Volumen histórico de la unidad, log(n+1) (estandarizado) | +0,230 | Más riesgo |
| log10 del monto en pesos (estandarizado) | −0,472 | Montos altos, menos riesgo |
| Institución SERVIU | +0,580 | OR 1,8 |
| Monto ≤ $5 millones | −1,317 | OR 0,27 |
| Monto en moneda distinta de pesos | +0,726 | OR 2,1 |
| Constante | −4,784 | |

**Historial de la unidad:** tasa suavizada = (desiertas + 50 × 0,0108) / (n + 50). Para licitaciones nuevas se calcula con `modelo/historial_unidades.csv`, que tiene 247 unidades y sus licitaciones resueltas 2020–2025. Una unidad que no aparece queda con la tasa base.

**Cómo se eligió:**
1. Lasso con validación cruzada y regla de 1 error estándar.
2. Selección por estabilidad (100 remuestreos, umbral de 60%).
3. Poda de las variables no significativas con test de razón de verosimilitud (p = 0,34).
4. Comparación con AIC y BIC: M7 tiene el menor AIC y el menor BIC, y le gana al modelo sin variables por 30 puntos de BIC.

**Desempeño en prueba (2024–2025):**
- PR-AUC 0,019 (IC 95%: 0,014–0,031), contra 0,0099 del azar.
- ROC-AUC 0,64.
- El 10% de mayor riesgo captura 15 de 56 desiertas.

## ⚠️ Advertencia: reestimar antes de producción

El monto de entrenamiento viene de la columna `MontoEstimadoLicitacion` de los CSV de Mercado Público. En muchas licitaciones **adjudicadas**, esa columna trae el **monto adjudicado** en vez del presupuesto oficial (verificado contra fichas).

Por eso los coeficientes de monto están sesgados. Para corregirlo:
1. Ejecutar `scripts/descargar_presupuestos_api.py`, que necesita un ticket de la API de Mercado Público.
2. Reemplazar el monto por `MontoEstimado` de la API.
3. Volver a correr `notebooks/construir_notebook_modelo.py`.

## Contenido

| Ruta | Qué es |
|---|---|
| `predecir.py` | Predictor (función y consola) |
| `modelo/modelo_m7.json` | Coeficientes, estandarización, parámetros del historial, métricas y advertencia |
| `modelo/historial_unidades.csv` | Licitaciones resueltas y desiertas por unidad de compra |
| `modelo/verificacion_m7.csv` | Filas de prueba con la probabilidad de statsmodels; las usa el test |
| `notebooks/Modelo_v2_lasso_AIC_BIC.ipynb` | Notebook ejecutado: VIF, lasso, estabilidad, AIC/BIC, poda y exportación |
| `notebooks/construir_notebook_modelo.py` | Genera el notebook anterior |
| `notebooks/EDA_licitaciones_desiertas_v2.ipynb` | Análisis exploratorio |
| `scripts/descargar_presupuestos_api.py` + `ids_obras_2020_2025.txt` | Descarga el presupuesto real y el monto adjudicado (API) |
| `scripts/descargar_desiertas_api.py` | Descarga las desiertas sin oferentes (API) |
| `datos_apoyo/` | Correcciones de montos con fichas y causas oficiales de las 224 desiertas |
| `RESUMEN_TRABAJO.md` | Resumen de todo el análisis, el hallazgo del monto y el plan del modelo de riesgo para la constructora |

## Reentrenar

Se necesitan los CSV de Mercado Público en una carpeta con subcarpetas `2020 1` … `2025 2`, más los dos archivos de `datos_apoyo/` en esa misma carpeta.

```bash
pip install polars pandas numpy scipy scikit-learn statsmodels matplotlib nbformat nbconvert
cd modelos/riesgo_desierta/notebooks
python construir_notebook_modelo.py
DATA_DIR="ruta/a/licitaciones" jupyter nbconvert --to notebook --execute --inplace Modelo_v2_lasso_AIC_BIC.ipynb
# el notebook escribe modelo/modelo_m7.json, historial_unidades.csv y verificacion_m7.csv en notebooks/modelo/
```

Después del reentrenamiento, copiar esos tres archivos a `modelos/riesgo_desierta/modelo/` y agregar `imputacion_log10_monto_otra_moneda`, `metricas_prueba` y `advertencia` al JSON.

## Tests

```bash
pytest tests/test_riesgo_desierta.py
```

Los tests comprueban que el predictor reproduce las probabilidades de statsmodels y que responde en la dirección esperada a cada variable.
