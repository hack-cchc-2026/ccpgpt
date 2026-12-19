# Por qué queda corto el presupuesto del MOP

18-dic-2026. Licitaciones de obra MOP tipo O1 («Licitación Pública MOP»), publicadas en 2019 a 2024, adjudicadas o desiertas, con 2 o más ofertas: 2.727. Fuente: descargas de licitaciones de ChileCompra. Código: `scripts/causas_desfase.py` (`python3 -I causas_desfase.py ../salida O1`). Salidas: `causas_*_O1.csv`, `causas_log_O1.txt`. La versión con todos los tipos de licitación está en los archivos sin `_O1`.

## Medida

**Brecha = mediana de las ofertas / presupuesto oficial (`MontoEstimado`).** Es el precio que pide el mercado frente a lo que calculó el MOP. Se usa la mediana y no la oferta más baja, para que una oferta temeraria no la distorsione. Con la oferta más baja, los resultados van en la misma dirección.

- Mediana: **1,069**, es decir, el mercado pide 7% más que el presupuesto.
- En el 64% de las licitaciones la mediana de ofertas supera el presupuesto, y en el 26% lo supera en más de 20%.
- Dispersión: p10 0,84, p25 0,94, p75 1,21, p90 1,39.

Por qué solo O1: en las otras licitaciones (LE, LP y demás), las ofertas parecen ir sin IVA y el presupuesto con IVA. En 373 de 1.264 hay alguna oferta justo en 0,84 del presupuesto, y la brecha mediana queda en 0,80. Mezclarlas fabricaba falsos efectos. En O1 esto pasa en 146 de 2.727.

## Resultado: cuánto pesa cada causa

Modelo conjunto: todas las causas a la vez. Los efectos son el % de cambio de la brecha frente a la referencia indicada.

| Causa | Efecto | Parte de la variación que explica (aporte único) |
| --- | --- | --- |
| **H1 Precios viejos** (semestre; referencia: 1er semestre 2019) | +3 a +5% en 2019-2021; **+15 a +20% desde 2022**; +14 a +16% en 2024 | **6,6%** (la mayor) |
| **H5 Región** | Araucanía, Maule y Atacama más altas; Valparaíso más baja (todas las regiones en `causas_modelo_O1.csv`) | 3,9% |
| **H6 Competencia** (referencia: 2 ofertas) | 3 ofertas −2%; 4 a 5 ofertas −8%; 6 o más **−11%** (−22% con la oferta más baja) | 3,7% |
| **H4 Dirección MOP** (referencia: Vialidad) | Obras Hidráulicas −13%; Aeropuertos −9%; Obras Portuarias +6% | 3,0% |
| **H3 Tipo de obra** (referencia: conservación vial) | Agua potable rural +13%; **puentes +10%**; pavimentación +4% | 1,2% |
| H7 Tamaño | Sin efecto propio una vez descontado lo demás | 0,2% |
| H2 Presupuesto redondeado | Sin efecto en O1 | 0,0% |
| **Todo junto** | R² = 0,245 | **El 75% de la variación es propio de cada proyecto: ±21% típico** |

Pruebas de sensibilidad: con la oferta más baja, sin licitaciones con posible mezcla de IVA y solo con presupuestos detallados, los efectos de tiempo, puentes y competencia se mantienen con la misma dirección y tamaño parecido.

**H4b, sesgo de la unidad que presupuesta.** En 17 unidades con 15 o más licitaciones en cada periodo, el sesgo propio de la unidad en 2019-2021 se correlaciona 0,50 con el de 2022-2024, ya descontados semestre, tipo, tamaño y competencia. Algunas unidades presupuestan sistemáticamente bajo:
- Vialidad Nivel Central: +11% y luego +28%.
- Vialidad del Maule: +7% y luego +15%.

Otras lo hacen sistemáticamente alto: Obras Hidráulicas de Aysén, −12% y −11%.

**H1b, relicitaciones del mismo proyecto (461).**
- El 39% se vuelve a licitar con **el mismo presupuesto**.
- Cuando el presupuesto cambia, sube una mediana de 11%.
- Si el segundo llamado sale antes de 6 meses, la mediana de ofertas no cambia (0%). El problema no es que el presupuesto envejezca entre un llamado y otro: el monto ya estaba corto en el primer llamado.
- Entre 6 y 12 meses, las ofertas suben 6% y el presupuesto 11%.

## Lectura: por qué ocurre

1. **El presupuesto no siguió al nuevo nivel de precios.** Entre 2019 y 2021 la brecha extra es de 3% a 5%. Desde 2022 salta a 15-20% y no vuelve, aunque los materiales bajaron 2,9% en 2023: siguen 44% sobre diciembre de 2020. Que en 2024 siga en +14-16% sugiere que las bases de precios con que se calculan los presupuestos no se actualizaron al nivel posterior a 2021. Esto es inferencia y habría que confirmarlo con las bases de cálculo del MOP.
2. **La mayor parte del desfase es error de estimación de cada proyecto.** Las causas sistemáticas explican un cuarto de la variación. El resto, ±21% típico, es propio de cada licitación: cubicaciones, diseño, condiciones del sitio y precios unitarios particulares. Ninguna corrección general (un índice) lo elimina. Hace falta revisar cada presupuesto contra obras parecidas.
3. **Hay unidades que presupuestan sistemáticamente bajo** (correlación 0,50 entre periodos). Es un problema de práctica o de capacidad técnica de la unidad, no de mala suerte.
4. **Las obras especializadas quedan más cortas.** Puentes (+10%) y agua potable rural (+13%) usan más hormigón y acero, y tienen pocas obras comparables.
5. **Parte de la brecha es poca competencia, no mal presupuesto.** Con 6 o más ofertas, el mercado pide 11% menos que con 2. Ojo: la causalidad puede ir al revés, porque un presupuesto bajo espanta oferentes. Esta cifra no separa las dos cosas.

## Límites

- La brecha compara contra ofertas, no contra el costo real de ejecución.
- ChileCompra no publica la fecha ni las bases de precio con que se calculó cada presupuesto. Con eso, H1 se mediría directamente.
- El tipo de obra sale de palabras del nombre (clasificación aproximada); «otro» tiene 440 licitaciones.
- Los intervalos de confianza son de mínimos cuadrados ordinarios, sin ajuste por agrupamiento: son referencia.
