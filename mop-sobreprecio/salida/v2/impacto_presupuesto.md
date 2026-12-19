# Impacto del presupuesto bajo del MOP: desierta, atraso y término

18-dic-2026. Licitaciones de obra del MOP en Mercado Público, publicadas en 2019 a 2024. Fuente: descargas de licitaciones de ChileCompra. «Presupuesto» = `MontoEstimado`. Código: `scripts/impacto_presupuesto.py` y `scripts/factores_termino.py`. Salidas en `salida/v2/`: `impacto_*.csv`, `factores_*.csv`, `sensibilidad_presupuesto.csv`, `proyectos_llamados.csv`.

## Resumen

| Resultado | Presupuesto alcanza | Presupuesto se queda corto | Fuerza de la evidencia |
| --- | --- | --- | --- |
| 1. Queda desierta | 6,1% de las licitaciones | 27,8% si la oferta más baja supera el presupuesto en más de 20% | Fuerte: miles de casos, gradiente claro |
| 2. Atraso en adjudicar (mediana, obras de 100 a 1.000 millones) | 157 días | 298 días si se adjudica más de 20% sobre el presupuesto | Fuerte, pero la causa del atraso no está en los datos |
| 3. Término anticipado | 0,35% | 0,75% | Débil: unas 20 obras con término detectado |
| 3b. Quiebra de la empresa | No medida | No medida | Falta revisar los RUT en el Boletín Concursal |
| 4. Sobrecosto al relicitar | – | Se termina adjudicando a 1,245 veces el primer presupuesto (mediana, 29 proyectos) | Media: pocos casos medibles |
| 5. Sobrecosto por abandono | – | Solo lo que falta construir cuesta 1,07 veces el contrato original completo (mediana, 15 obras) | Media: pocos casos, sin dato de avance |

## Cadena de impactos

El presupuesto bajo no tiene un solo efecto: arrastra una cadena, y cada eslabón suma costo.

1. **Presupuesto desactualizado o sin análisis estresado de costos.**
2. **Licitación desierta** (4 a 5 veces más probable), o **adjudicación sobre el presupuesto** tras conseguir más recursos (4 a 5 meses más).
3. **Relicitación:** el MOP termina pagando lo que el mercado pedía, solo que meses después.
4. **Ejecución con precio ajustado:** si la constructora entra con un precio que no cubre el alza de costos, el riesgo es el abandono o el término anticipado (indicio, sección 3).
5. **Terminación:** el saldo de la obra se vuelve a licitar, casi dos años después y a un precio igual o mayor que el contrato original completo (sección 5).

## 1. Desierta: crece con la distancia entre la oferta más baja y el presupuesto

Licitaciones adjudicadas o desiertas con ofertas valoradas (5.052).

| Oferta más baja / presupuesto | Licitaciones | Desiertas | Tasa |
| --- | --- | --- | --- |
| menos de 0,9 | 2.840 | 161 | 5,7% |
| 0,9 a 1 | 806 | 63 | 7,8% |
| 1 a 1,1 | 514 | 46 | 8,9% |
| 1,1 a 1,2 | 305 | 36 | 11,8% |
| 1,2 a 1,5 | 394 | 92 | 23,4% |
| más de 1,5 | 193 | 71 | 36,8% |

Con presupuestos no redondeados (3 o más cifras), el resultado se mantiene: 5,1% frente a 26,1%. Cuando la oferta más baja supera el presupuesto en más de 20%, la licitación queda desierta cuatro a cinco veces más seguido.

Dos límites:
- Las descargas no traen licitaciones sin ninguna oferta. Las desiertas porque «nadie se presentó» faltan, así que esto subestima el impacto.
- Hasta 1,2 el MOP todavía adjudica la mayoría. Es consistente con que pueda suplementar hasta cierto margen, pero esto no está verificado.

## 2. Atraso: adjudicar sobre el presupuesto toma meses más

Días entre publicación y adjudicación, mediana, según tamaño (monto estimado):

| Tamaño | Bajo el presupuesto | 1 a 1,2 | Más de 20% sobre |
| --- | --- | --- | --- |
| menos de 100 millones | 23 (n=1.367) | 27 (n=74) | 34 (n=60) |
| 100 a 1.000 millones | 157 (n=1.108) | 254 (n=386) | 298 (n=221) |
| más de 1.000 millones | 280 (n=700) | 326 (n=389) | 434 (n=252) |

Dentro del mismo tamaño, adjudicar más de 20% sobre el presupuesto toma entre 4 y 5 meses más en obras medianas y grandes. El dato es consistente con un proceso de pedir más recursos antes de adjudicar. Pero ChileCompra no registra por qué se demoró: puede ser la gestión de fondos, la toma de razón u otra cosa.

Relicitación del mismo proyecto: se agruparon llamados con la misma unidad y un nombre casi igual (`proyectos_llamados.csv`, para revisar a mano).
- Primer llamado desierto con todas las ofertas sobre el presupuesto: 211 proyectos. Solo 33 (16%) aparecen adjudicados después en Mercado Público, con una mediana de 316 días desde el primer llamado.
- Adjudicado al primer llamado: mediana de 143 días.

El 84% restante puede haberse adjudicado fuera del portal, con otro nombre, o nunca. Estos datos no permiten distinguirlo.

## 3. Término anticipado: factores y peso del presupuesto

Obras adjudicadas publicadas en 2019 a 2021 (2.489; seguimiento hasta dic-2025). Hay 21 con término detectado, en la variante consenso del cruce. Se usó regresión logística de Firth, que tiene menos sesgo con pocos eventos. Las odds ratio son referenciales.

| Factor | Solo (con año) | Junto a los demás |
| --- | --- | --- |
| Presupuesto: por cada 20% más pagado sobre el estimado | 1,39 (1,11 a 1,73) | 1,33 (1,00 a 1,77) |
| Tamaño: por cada vez que se duplica el monto estimado | 1,62 (1,31 a 1,99) | 1,51 (1,23 a 1,85) |
| Unidad de Vialidad (vs. otras direcciones) | 4,82 (1,32 a 17,6) | 2,66 (0,76 a 9,36) |
| Oferentes (por cada uno más) | 1,08 (0,93 a 1,26) | 0,98 (0,80 a 1,19) |
| Ganadora más de 10% bajo la segunda oferta | 1,18 (0,48 a 2,91) | 1,26 (0,49 a 3,22) |
| Sin segunda oferta aceptada | 0,53 (0,14 a 1,93) | 0,60 (0,14 a 2,61) |
| Cartera del RUT (obras MOP ganadas en los 12 meses previos) | 0,99 (0,90 a 1,08) | 0,95 (0,86 a 1,04) |

Sensibilidad del efecto del presupuesto (36 variantes en `sensibilidad_presupuesto.csv`): por cada 20% sobre el estimado, la odds ratio ajustada queda entre 1,25 y 1,54 según la etiqueta (reglas, modelo o consenso) y la muestra (2019 a 2021, presupuesto no redondeado, o 2019 a 2024). El límite inferior del intervalo queda entre 0,87 y 1,01. La dirección es estable, pero el efecto queda en el borde de lo distinguible del azar.

Lectura: el factor más claro es el tamaño, porque las obras grandes terminan anticipadamente más. El presupuesto bajo apunta en la misma dirección en todas las variantes: más sobreprecio, más término. No hay señal de que el término venga de ofertas temerarias ni de constructoras sobreextendidas. Hay 2,3 eventos por variable cuando la regla usual pide 10, así que esto es exploratorio.

## 4. Sobrecosto al relicitar: el presupuesto bajo no ahorra

Proyectos cuyo primer llamado quedó desierto con todas las ofertas sobre el presupuesto, y que se adjudican en un llamado posterior con montos comparables (29):
- El monto adjudicado final es 1,245 veces el primer presupuesto (mediana).
- El MOP subió el presupuesto entre llamados en 13 de 29 casos.
- En total pagó unos $7 mil millones sobre los primeros presupuestos, con una mediana de 316 días desde el primer llamado.

Comparación: cuando el primer llamado quedó desierto por otra causa (66), el monto final queda en 0,84 veces el primer presupuesto. Ahí el problema no era el monto.

Lectura: cuando el presupuesto es bajo, el Estado igual termina pagando el precio de mercado, solo que meses después. La plata no se ahorra: se pierde tiempo.

## 5. Sobrecosto por abandono: terminar la obra cuesta otra obra

Obras con término detectado (variante consenso) cuya licitación de terminación se adjudicó con monto (15):
- Lo que faltaba construir se adjudicó a 1,07 veces el contrato original completo (mediana).
- El costo total para el Estado es ese monto más lo ya pagado del contrato original. El avance pagado no está en ChileCompra, así que esta cifra es un piso del sobrecosto.
- La licitación de terminación se publica una mediana de 674 días después de adjudicar el original.

Casos para revisar a mano:
- Caleta Gonzalo (Ruta 7): terminación adjudicada en $46 mil millones, contra $13 mil millones estimados. Puede ser un error de dato.
- Caletas Tirúa, Punta Lavapié y Tubul: cuatro llamados de terminación, tres revocados.

Las secciones 4 y 5 se calcularon a partir de `proyectos_llamados.csv` y `llm/pares_llm.csv`, con un cálculo aparte que todavía no está guardado como script.

## Qué valida y qué no

- **Validado:** un presupuesto bajo deja licitaciones desiertas (4 a 5 veces más) y atrasa la adjudicación (4 a 5 meses más en obras medianas y grandes).
- **Validado con pocos casos:** el presupuesto bajo no ahorra. Al relicitar se paga 24,5% más que el primer presupuesto, y terminar una obra abandonada cuesta al menos lo mismo que el contrato original completo.
- **Indicio no concluyente:** más sobreprecio, más término anticipado (odds ratio de 1,3 a 1,5 por cada 20%).
- **No medido:** el sobrecosto de las obras que sí terminan (aumentos de obra y modificaciones de contrato). ChileCompra no lo publica; habría que pedirlo al MOP o a la Contraloría.
- **No medido:** la quiebra de la empresa. Además, el término anticipado detectado es una fracción de lo real: 24 obras, contra 163 contratos MOP abandonados que informó la prensa solo entre 2021 y julio de 2023. Para cerrar la rama 3 hacen falta la base de término de contratos (solicitud CIC N°17) y la revisión de los RUT en el Boletín Concursal.
