# Hipótesis: el presupuesto del Estado está bajo el precio real de la obra

18-dic-2026. Licitaciones de obra del MOP en Mercado Público, publicadas en 2019 a 2024. Fuente: descargas de licitaciones de ChileCompra. «Presupuesto» = `MontoEstimado`. Código: `scripts/hipotesis_presupuesto.py`; salida completa en `hipotesis_presupuesto.txt`.

## Rama 1: ¿las desiertas lo son porque las ofertas venían sobre el presupuesto?

Hay 542 desiertas, 469 de ellas con ofertas valoradas.

| Qué pasó en la desierta | Todas | Solo presupuestos de 3+ cifras |
| --- | --- | --- |
| Todas las ofertas venían sobre el presupuesto | 241 (51%) | 195 (62%) |
| Había una oferta aceptada dentro del presupuesto | 170 (36%) | 92 (29%) |
| Alguna oferta dentro del presupuesto, pero todas rechazadas | 46 (10%) | 15 (5%) |
| La única aceptable venía sobre el presupuesto | 12 (3%) | 12 (4%) |

**Lectura.** En el MOP, la mayoría de las desiertas se explica por presupuesto bajo: entre la mitad y dos tercios no recibió ninguna oferta dentro del monto. En los municipios (cálculo anterior, licitaciones LR 2020 a 2022) pasaba lo contrario: en el 62% de las desiertas la oferta más baja cabía en el presupuesto, y la mitad de las desiertas tenía todas sus ofertas rechazadas.

Las descargas no traen licitaciones sin ofertas. Las desiertas en que «nadie se presentó» no están, así que esta rama subestima el problema.

## Rama 2: adjudicadas sobre el presupuesto

| Año | Adjudicadas | Sobre el presupuesto | Más de 20% sobre |
| --- | --- | --- | --- |
| 2019 | 802 | 24% | 6% |
| 2020 | 935 | 25% | 8% |
| 2021 | 752 | 32% | 12% |
| 2022 | 751 | 36% | 17% |
| 2023 | 602 | 37% | 19% |
| 2024 | 715 | 30% | 10% |

La parte adjudicada más de 20% sobre el presupuesto se triplica entre 2019 y 2023, cuando subieron los costos de construcción, y baja en 2024. Es lo esperable si los presupuestos se calculan con precios viejos.

Término anticipado según el grupo (cruce con revisión del modelo local, variante consenso): 0,35% bajo el presupuesto, 0,82% entre 1 y 1,2, 0,75% más de 20% sobre. La odds ratio de más de 20% sobre frente a bajo el presupuesto es 2,2, con IC95% de 0,69 a 6,9: no se distingue del azar.

## ¿Las que terminaron ganaron con una oferta agresiva?

| | Con término (23) | Sin término (3.635) |
| --- | --- | --- |
| Ganadora / segunda oferta aceptada (mediana) | 0,96 | 0,95 |
| Ganadora más de 10% bajo la segunda | 26% | 34% |
| Oferentes por licitación (mediana) | 4 | 3 |

No hay señal de que las obras que terminaron anticipadamente se hayan ganado bajando el precio más que el resto.

## Límites

- En el 30% de las adjudicadas, `MontoEstimado` está redondeado a 1 o 2 cifras, y hay ofertas que parecen mezclar montos con y sin IVA (408 ofertas en torno a 0,84 del presupuesto). Por eso se repite la rama 1 solo con presupuestos de 3 o más cifras.
- El término anticipado sale de licitaciones de terminación detectables por su nombre: 24 obras. La prensa informa 163 contratos MOP abandonados entre 2021 y julio de 2023.
- La quiebra no está medida: los RUT (`llm/rut_llm.csv`) esperan revisión manual en el Boletín Concursal.
