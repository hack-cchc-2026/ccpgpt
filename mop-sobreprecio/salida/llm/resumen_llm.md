# MOP: sobreprecio y término anticipado, con revisión de pares por un modelo local

18-dic-2026. Revisor: qwen4-35b-a3b en LM Studio (local, temperatura 0), una llamada por par. El modelo solo ve los nombres, la unidad, la región y las fechas publicadas en ChileCompra. Su juicio es una lectura de texto, no un dato nuevo. Código: `scripts/juez_llm.py` y `scripts/combinar_llm.py`.

## Piloto: 50 pares con respuesta conocida

| Mi etiqueta | Modelo: sí | Modelo: duda | Modelo: no |
| --- | --- | --- | --- |
| Misma obra (25) | 22 | 3 | 0 |
| Obra distinta (25) | 5 | 3 | 17 |

De los 5 «sí» donde yo había puesto «no»:
- 2 parecen errores míos: Caleta Gonzalo y una segunda terminación de Las Huellas.
- 2 son ambiguos por tramo: Hualapulli tiene dos contratos con distinto tramo.
- 1 es error del modelo: tomó Cautín III y Lacustre III como la misma obra.

El modelo es más permisivo que las reglas cuando cambia el sector o el tramo.

## Revisión completa

267 pares: los 25 que eligieron las reglas y 242 dudosos que pasan región, fecha, ruta y etapa, con puntaje de 0,3 o más.

- Elegidos por las reglas: el modelo confirma 22, duda en 3, rechaza 0.
- Dudosos: el modelo acepta 11, duda en 26, rechaza 205.

## Resultado

Originales: obras MOP adjudicadas en Mercado Público, publicadas en 2019 a 2024, con razón calculable (4.557). La razón es monto adjudicado / MontoEstimado.

| Variante | Bajo 1 | Entre 1 y 1,2 | Sobre 1,2 | Odds ratio sobre 1,2 vs bajo 1 (IC95% referencia) |
| --- | --- | --- | --- | --- |
| Reglas (cruce v2) | 10 de 3.175 (0,31%) | 5 de 849 (0,59%) | 3 de 533 (0,56%) | 1,79 (0,49 a 6,53) |
| Solo pares que acepta el modelo | 9 (0,28%) | 6 (0,71%) | 4 (0,75%) | 2,66 (0,82 a 8,67) |
| Consenso: reglas que el modelo no rechaza + dudosos que acepta | 11 (0,35%) | 7 (0,82%) | 4 (0,75%) | 2,18 (0,69 a 6,86) |

El consenso suma 5 obras y no quita ninguna (24 originales con término, 22 con razón calculable):
- Ruta Q-119 Chillancito (bajo 1). Plausible.
- Ruta 7 Caleta Gonzalo (sobre 1,2). Plausible.
- Escuela San Antonio de la Villa Barraza, Ovalle (sin monto adjudicado). Plausible.
- Caminos indígenas 2020 Arauco (entre 1 y 1,2). Plausible.
- Seguridad vial provincia de Coyhaique (entre 1 y 1,2). Dudoso: la licitación de terminación no nombra la provincia.

## Lectura

En las tres variantes, las obras adjudicadas sobre el presupuesto tienen una tasa de término anticipado mayor (0,56% a 0,75%) que las adjudicadas bajo el presupuesto (0,28% a 0,35%). Pero en ninguna el intervalo de confianza excluye 1: con 3 o 4 casos en el grupo «sobre 1,2», la diferencia puede ser azar.

El modelo no cambia el límite principal. El dato de término sigue saliendo de licitaciones de terminación detectables por su nombre. Se encuentran 24 obras con término en originales de 6 años, mientras la prensa informa 163 contratos MOP abandonados solo entre 2021 y julio de 2023. El modelo ayuda a decidir si dos nombres son la misma obra, pero no puede ver los términos que nunca generaron una licitación con nombre reconocible.

RUT de la variante consenso: `rut_llm.csv` (19 RUT, para revisar a mano en el Boletín Concursal). Pares con el veredicto y la razón del modelo: `pares_llm.csv`.
