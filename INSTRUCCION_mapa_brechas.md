# Instrucción: cerrar las brechas de medición del problema

18-dic-2026. Sigue a `INSTRUCCION_mapa_fallas.md` y a la investigación de `informe/investigacion-completa.md`. Léelas antes de empezar.

## Objetivo

Subir lo que tenemos cuantificado del problema («el presupuesto del Estado llega desfasado a la obra pública») de **cerca de 50% hoy** a **70% o más** antes del pitch, sin perder rigor. Hay que priorizar lo que le sirve al jurado:

1. Que el arnés **predice** algo antes de publicar la licitación, no solo que el problema existe.
2. Cuánto le **cuesta** el problema al país, en pesos.
3. Qué parte del abandono y de la quiebra se explica por el presupuesto.

## Dónde estamos

Puntaje = qué tan medida está cada dimensión (0% = sin cifra, 100% = medida con datos completos y sin sesgos conocidos). El peso dice cuánto importa para el problema.

| # | Dimensión | Peso | Hoy | Meta | Paso que la mueve |
|---|---|---|---|---|---|
| 1 | Tamaño de la brecha entre presupuesto y mercado | 12 | 85% | 90% | 10 |
| 2 | Desierta por presupuesto bajo | 12 | 85% | 90% | 5, 6 |
| 3 | Atraso en adjudicar | 8 | 70% | 80% | 2 |
| 4 | Sobrecosto al relicitar | 6 | 50% | 60% | 8 |
| 5 | Sobrecosto de las obras que sí terminan | 8 | 10% | 15% | 12 (Transparencia) |
| 6 | Término anticipado o abandono | 10 | 30% | 35% | 3, 12 |
| 7 | Quiebra | 4 | 10% | 50% | 3 |
| 8 | Costo de terminar una obra abandonada | 4 | 35% | 40% | 8 |
| 9 | Por qué queda corto el presupuesto | 10 | 60% | 70% | 4, 10 |
| 10 | Quién pagó | 6 | 55% | 70% | 4 |
| 11 | Alza de materiales | 4 | 75% | 90% | 4 |
| 12 | Otros mandantes (municipios, JUNJI, SERVIU, Salud) | 6 | 35% | 55% | 7 |
| 13 | Costo social (atraso, personas afectadas) | 4 | 5% | 50% | 2 |
| 14 | Si la solución funciona (backtest y demanda) | 6 | 10% | 60% | 1, 9 |
| | **Total ponderado** | 100 | **≈ 50%** | **≈ 70%** | |

Al terminar cada paso, actualiza la columna «Hoy» en `mop-sobreprecio/salida/v3/estado_cuantificacion.md`, con una línea que justifique el nuevo puntaje.

## Reglas de trabajo

Valen todas las de `INSTRUCCION_mapa_fallas.md` (medir antes de concluir, grupo de referencia, corregir el IVA, saber qué traen los datos de ChileCompra, privacidad, fuentes leídas enteras). Además:

1. **Ex-ante es ex-ante.** Un predictor del arnés solo puede usar lo que se sabe el día en que se publica la licitación: unidad, región, tipo de obra según el nombre, monto estimado, fecha y obras **anteriores**. Nunca las ofertas de la misma licitación, su estado ni su fecha de adjudicación.
2. **Validación temporal.** Se entrena con licitaciones publicadas hasta dic-2022 y se prueba con 2023-2024. No se mezclan al azar.
3. **Cada cifra dice qué cuenta** (licitaciones, proyectos, obras, contratos, ofertas o empresas), **de qué período** y **de qué fuente**. Si no lo dice, se corrige o se saca.
4. **Medido, estimado o sin datos.** Una cifra que sale de supuestos (por ejemplo, la tasa social de descuento) se marca **ESTIMADO** y lista sus supuestos. Si se cambia un supuesto razonable, se muestra cuánto cambia el resultado.
5. **Nada de intervalos de confianza sobre censos.** Si hay muestra o validación fuera de muestra, intervalo por bootstrap (1.000 repeticiones) y n.
6. **Un script por paso**, en `mop-sobreprecio/scripts/`, que se pueda volver a correr con `python3 -I`. En este equipo `python3 -I` no ve pandas: usa la biblioteca estándar o declara la dependencia al inicio del script.
7. **Salidas en `mop-sobreprecio/salida/v3/`**, un `.md` por paso con: pregunta, datos, método, resultado, límites y el puntaje antes y después.
8. **Lo que va a un tercero lo envía Matías.** Las solicitudes por Transparencia y los correos se dejan redactados en `salida/v3/solicitudes/`, no se envían.

## Datos que ya existen

| Archivo | Qué tiene |
|---|---|
| `mop-sobreprecio/datos/AAAA-M.zip` | Descargas mensuales de ChileCompra (`lic-da`), 2019-1 a 2025-12 (84 archivos). Leer el zip directo, sin descomprimir |
| `analisis/datos/chilecompra/` | Algunos meses de 2015 a 2024 (embudo municipal) |
| `mop-sobreprecio/salida/v2/licitaciones_obras_mop.csv` | 8.960 licitaciones de obra MOP: código, unidad, región, nombre, tipo, estado, fechas, monto estimado y adjudicado, oferentes |
| `mop-sobreprecio/salida/v2/ofertas_obras_mop.csv` | 30.118 ofertas: código, RUT, valor, aceptada, seleccionada. **Tiene RUT: no se sube al repositorio** |
| `mop-sobreprecio/salida/v2/proyectos_llamados.csv` | Llamados agrupados por proyecto (relicitaciones) |
| `mop-sobreprecio/salida/llm/pares_llm.csv` | Pares original-terminación con veredicto del modelo local |
| `mop-sobreprecio/salida/llm/rut_llm.csv` | 19 RUT de constructoras con obras con término detectado |
| `mop-sobreprecio/scripts/causas_desfase.py` | Clasificación de tipo de obra por nombre y modelo de la brecha (reutilizar) |
| `mop-sobreprecio/scripts/impacto_presupuesto.py` | Tablas de desierta, días y llamados (reutilizar) |

## Pasos

Ordenados por prioridad. Los pasos 1 a 9 se pueden hacer durante la hackathon; los 10 a 13 necesitan datos externos o semanas.

### Paso 1. Backtest ex-ante del riesgo de desierta y de atraso (prioridad máxima)

**Por qué:** la tabla de desiertas (5,7% a 36,8%) usa la oferta más baja, que nadie conoce antes de publicar. El arnés tiene que predecir con la **brecha esperada**. Hoy no sabemos si eso funciona.

**Cómo:**
1. Universo: licitaciones de obra MOP tipo O1, adjudicadas o desiertas, 2019-2024. Reportar aparte cuántas quedan fuera por estar «Cerradas» o «Revocadas».
2. Brecha esperada de cada licitación = mediana de la razón (mediana de ofertas / presupuesto) de las licitaciones **publicadas antes que ella**, en los 24 meses previos, con la misma dirección y tipo de obra. Si hay menos de 10, ampliar a dirección sola; si no, a todo el MOP. Guardar qué nivel se usó.
3. Agregar como predictores: log del monto estimado, región, semestre y el sesgo histórico de la unidad (parte H4b de `causas_desfase.md`, calculado solo con el pasado).
4. Modelo de desierta: regresión logística con esos predictores. Entrenar hasta dic-2022 y probar en 2023-2024.
5. Medir en prueba:
   - AUC con intervalo por bootstrap.
   - Puntaje de Brier, comparado con un modelo que solo usa la tasa del año anterior.
   - Calibración por deciles: probabilidad predicha frente a tasa observada.
   - La tabla de 6 tramos rehecha con la brecha **esperada** en vez de la oferta más baja.
6. Atraso: predecir los días hasta adjudicar con los mismos predictores. Reportar el error absoluto mediano frente a la mediana por tramo de tamaño.

**Salida:** `scripts/backtest_exante.py`, `salida/v3/backtest_exante.md`, `salida/v3/backtest_calibracion.csv`.

**Listo cuando:** el `.md` da el AUC y el Brier en prueba con n e intervalo, la gráfica de calibración en tabla y una frase para el pitch. Si el AUC queda bajo 0,65, decirlo tal cual: el arnés serviría para actualizar el presupuesto, no para predecir desiertas.

### Paso 2. Costo social del atraso (ESTIMADO)

**Cómo:**
1. Para cada licitación adjudicada más de 20% sobre el presupuesto: días extra = días hasta adjudicar − mediana de días de las adjudicadas bajo el presupuesto del mismo tramo de tamaño (tabla de la parte 7 del informe).
2. Costo del atraso ≈ monto adjudicado × ((1 + r)^(días extra / 365) − 1), con r = tasa social de descuento vigente del Ministerio de Desarrollo Social y Familia. **Verifica la tasa en el documento oficial de precios sociales y cítalo**; no la pongas de memoria.
3. Sumar por año. Mostrar sensibilidad con r ± 2 puntos y con la mediana del tramo cambiada por el percentil 25 y 75.
4. Sumar el mismo cálculo para las desiertas que terminan adjudicadas (316 días de mediana, parte 7).
5. Si es posible, agregar personas afectadas en 5 obras de ejemplo (beneficiarios de la ficha del Banco Integrado de Proyectos o de la prensa), marcadas como ejemplos, no muestra.

**Salida:** `scripts/costo_atraso.py`, `salida/v3/costo_atraso.md`.

**Listo cuando:** hay una cifra en pesos por año, marcada ESTIMADO, con sus supuestos y su sensibilidad.

### Paso 3. Quiebras: revisar los 19 RUT en el Boletín Concursal

**Cómo:**
1. Para cada RUT de `salida/llm/rut_llm.csv`, buscar en el Boletín Concursal (boletinconcursal.cl) si tiene procedimiento de liquidación o reorganización, con fecha y tribunal.
2. Comparar la fecha del procedimiento con la fecha de adjudicación del original y la de la licitación de terminación.
3. Hacer lo mismo con una muestra de control: 40 RUT que ganaron obras MOP en 2019-2021 sin término detectado, elegidos al azar con semilla fija y del mismo tramo de tamaño.
4. Cruzar con la cifra de prensa: unos 83 contratos MOP de empresas en liquidación (2022 y primer semestre de 2023) frente a 163 abandonados.

**Privacidad:** en el `.md` van solo personas jurídicas. Si un RUT es de persona natural, se cuenta pero no se nombra.

**Salida:** `salida/v3/quiebras.md` (sin RUT de personas naturales) y `salida/v3/quiebras_rut.csv` (no se sube).

**Listo cuando:** se sabe cuántas de las obras con término detectado tienen detrás una empresa en liquidación, frente a la tasa del grupo de control.

### Paso 4. Serie mensual del INE y alza absorbida por las empresas (ESTIMADO)

**Cómo:**
1. Descargar desde el INE la serie mensual del Índice de Precios de Materiales e Insumos de Construcción, con el componente de obras de ingeniería civil, 2019 a 2025. Guardar el archivo original y su URL en `datos/ine/`.
2. Buscar el peso de los materiales en el costo de una obra civil (INE, CChC o Dirección de Planeamiento del MOP). Si no aparece, usar 30%, 40% y 50% como escenarios y decirlo.
3. Para los 882 contratos O1 adjudicados entre jul-2019 y ago-2021: alza de materiales entre el mes de adjudicación y sep-2021, multiplicada por el peso de los materiales y por la parte del contrato que se ejecutó en ese período. Suponer ejecución lineal en el plazo; si el plazo no está, usar la mediana por tamaño y decirlo.
4. Rehacer con la serie mensual la tabla de la parte 8 (desiertas y sobreprecio por semestre frente al índice), con el desfase en meses que mejor calce.

**Salida:** `scripts/absorbido_empresas.py`, `salida/v3/absorbido_empresas.md`.

**Listo cuando:** hay un rango en pesos de lo que absorbieron las empresas, marcado ESTIMADO, y la parte 10 del informe puede decir «las empresas absorbieron entre X e Y».

### Paso 5. Actas de desiertas del MOP

**Cómo:**
1. Muestra de 30 licitaciones O1 desiertas de 2021-2024, al azar con semilla fija, estratificada: 15 con todas las ofertas sobre el presupuesto y 15 con alguna oferta dentro.
2. Leer el acta de deserción en Mercado Público, igual que en `analisis/salida/junji_actas.md`.
3. Clasificar el motivo: precio, error formal (cuál), requisito técnico, falta de fondos, otro.

**Salida:** `salida/v3/mop_actas.md`.

**Listo cuando:** se sabe qué parte de las desiertas del MOP se declara por precio según el acta, y si eso confirma la lectura de los datos (51% a 62% con todas las ofertas sobre el presupuesto).

### Paso 6. Licitaciones sin ofertas

**Por qué:** las descargas no traen licitaciones sin ninguna oferta, así que la tasa de desiertas está subestimada.

**Cómo:** para 6 meses repartidos entre 2019 y 2024, contar las licitaciones de obra MOP en la publicación OCDS de ChileCompra (o en la API, si se consigue el ticket) y compararlas con las de las descargas. La diferencia son las licitaciones sin ofertas.

**Salida:** `scripts/sin_ofertas.py`, `salida/v3/sin_ofertas.md`.

**Listo cuando:** hay una tasa de desiertas corregida por mes, o se explica por qué no se pudo.

### Paso 7. Otros mandantes

**Cómo:** repetir las tablas de brecha y desierta (partes 6, 7 y 9 del informe) para municipios, JUNJI, SERVIU y Servicios de Salud, 2019-2024, con la corrección de IVA de `analisis/scripts/precio_iva.py`. Mantener separados los dos embudos:
- **No se contrata** (presupuesto corto, pocos oferentes).
- **Se contrata mal** (ofertas rechazadas por forma, empresas que no firman).

**Salida:** `scripts/otros_mandantes.py`, `salida/v3/otros_mandantes.md`.

**Listo cuando:** para cada mandante se sabe si la desierta se explica más por presupuesto o por admisibilidad, con n por grupo. Así el pitch puede decir con qué mandante el arnés funciona y con cuál no.

### Paso 8. Reproducibilidad y coherencia

1. Pasar a script (`scripts/relicitacion_abandono.py`) los cálculos de las secciones 4 y 5 de la parte 7: 1,245 veces en 29 proyectos y 1,07 veces en 15 obras. Hoy no están guardados.
2. Revisar a mano el caso Caleta Gonzalo ($46 mil millones contra $13 mil millones) y decidir si queda o sale.
3. Unificar el número de originales con término: la parte 10 dice «18 de 27» y el resto del informe dice 24. Dejar una sola cifra con su definición.
4. Correr de nuevo la verificación de cifras de `informe/verificacion.txt` después de cada cambio.

**Listo cuando:** cada cifra del README sale de un script que se puede volver a correr, y no hay dos cifras distintas para la misma cosa.

### Paso 9. Validación con usuarios en la hackathon

**Cómo:**
1. Escribir una guía de entrevista de 10 minutos en `salida/v3/entrevistas/guia.md`. Preguntas centrales:
   - ¿Cómo decides hoy si ofertar en una licitación pública?
   - ¿Te ha pasado ganar una obra con un presupuesto que no alcanzaba? ¿Qué hiciste?
   - Si ves la probabilidad de desierta y el precio esperado, ¿qué decisión cambias?
   - ¿Quién en tu empresa usaría esto, y cuánto vale para ti?
2. Entrevistar a 5 o más personas (constructoras, mentores de la CChC, alguien del lado del mandante si hay).
3. Anotar cada entrevista sin nombres de personas, solo su rol y el tamaño de su empresa.

**Listo cuando:** hay un resumen con cuántos dijeron que lo usarían, para qué decisión y qué dato les faltó.

### Paso 10. Fecha de cálculo del presupuesto con el Banco Integrado de Proyectos (después de la hackathon)

**Por qué:** ChileCompra no publica con qué precios se calculó el presupuesto. Las fichas IDI del Banco Integrado de Proyectos tienen el costo aprobado y la fecha de evaluación. Con eso, la causa «precios viejos» (H1) se mide directo.

**Cómo:** probar con 50 licitaciones MOP si se pueden enlazar con su ficha IDI (código BIP en el nombre o en las bases, o por nombre y comuna). Si el enlace funciona en más de la mitad, extenderlo y medir la brecha según los meses entre la evaluación y la publicación.

**Listo cuando:** se sabe si el enlace es viable y, si lo es, cuánto sube la brecha por cada año de antigüedad del presupuesto.

### Paso 11. Fuentes académicas (después de la hackathon)

Leer enteros, desde el PDF guardado en `~/Papers/`, antes de citarlos:
- Decarolis (2014), «Awarding Price, Contract Performance, and Bids Screening», *American Economic Journal: Applied Economics*.
- Riveros y otros (2022), «Critical factors influencing early contract termination in public…», *Buildings* 12(5):614.

Buscar una tasa comparable de término anticipado de contratos de obra en otro país. Si no se encuentra, decirlo explícitamente.

### Paso 12. Solicitudes por Transparencia (redactar; las envía Matías)

Dejar en `salida/v3/solicitudes/` el texto listo para:
1. **Contraloría, base del CIC N°17:** los 812 procesos con ID de Mercado Público, servicio, región, monto original, fecha de adjudicación y de término, causa, RUT, avance al término y recontratación (ID, monto, fecha).
2. **MOP o DGOP:** estado de cada contrato de obra 2019-2024 (en ejecución, recepcionado, terminado anticipadamente), monto final, modificaciones de contrato y aumentos de obra, y montos pagados por reajuste retroactivo y polinómico.

Con esto suben las dimensiones 5, 6, 8 y 10. El plazo legal es de 20 días hábiles, prorrogables por 10.

### Paso 13. Peso de los materiales en obras civiles

Si el paso 4 no encontró la cifra, pedirla a la CChC o a la Dirección de Planeamiento del MOP, o estimarla con presupuestos detallados de las bases técnicas de 10 obras (partidas de hormigón, acero y asfalto sobre el total).

## Entregables

- `mop-sobreprecio/scripts/`: un script por paso, que se pueda volver a correr.
- `mop-sobreprecio/salida/v3/`: un `.md` por paso y `estado_cuantificacion.md` con la tabla de puntajes al día.
- Una sección nueva en `informe/investigacion-completa.md` por cada paso terminado, y el README de `ccpgpt/` actualizado solo con cifras que salgan de un script.

## Qué no hacer

- No usar en el arnés ninguna variable que solo se conoce después de publicar.
- No presentar el término anticipado ni la quiebra como probabilidad mientras no haya datos de la Contraloría: se muestran como señal.
- No juntar municipios y MOP en una sola cifra: tienen causas distintas.
- No estimar de memoria. Si un dato no se encuentra, se escribe SIN DATOS y qué haría falta.
