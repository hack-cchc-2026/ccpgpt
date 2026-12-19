# Alza de materiales 2020–2023 y desfase de los presupuestos MOP

18-dic-2026. Cruza índices públicos de precios de materiales con las licitaciones de obra del MOP en Mercado Público. Las cifras de índices vienen de los documentos citados; las del MOP, de las descargas de ChileCompra (`brecha_por_semestre.csv`).

## 1. Cuánto subieron los materiales (datos públicos)

**Índice de Precios de Materiales e Insumos de Construcción (IPMIC), INE.** Base promedio 2019 = 100, valor de diciembre de cada año. Fuente: SEREMI de Desarrollo Social y Familia RM (2024), con datos del INE.

| | Dic 2019 | Dic 2020 | Dic 2021 | Dic 2022 | Dic 2023 |
| --- | --- | --- | --- | --- | --- |
| IPMIC total | 102,7 | 109,9 | 144,6 | 163,4 | 158,7 |
| Variación en el año | – | 7,0% | 31,6% | 13,0% | −2,9% |

**Por material o tipo de obra, diciembre 2020 a diciembre 2023** (misma fuente):

| Componente | Dic 2020 | Dic 2023 | Variación | Peso en obras civiles (INE) |
| --- | --- | --- | --- | --- |
| Hormigón premezclado | 114,5 | 198,6 | **+73,5%** | 0,081 |
| Mezclas asfálticas | 94,8 | 156,5 | **+65,1%** | 0,051 |
| Productos de hierro y acero | 116,5 | 159,6 | +37,0% | 0,161 (el mayor) |
| Productos metálicos de uso estructural | 110,1 | 146,9 | +33,4% | 0,115 |
| Cemento, cal y yeso | 108,3 | 140,0 | +29,2% | 0,058 |
| Construcción de obras de ingeniería civil (índice) | 108,2 | 160,7 | **+48,6%** | – |
| IPMIC total | 109,9 | 158,7 | +44,4% | – |

Los pesos vienen de la Biblioteca del Congreso Nacional (BCN), marzo y noviembre de 2022, con datos del INE.

**Variación en 12 meses en el peak** (BCN, con datos del INE):
- Hormigón premezclado: 50,2% en diciembre de 2021, 52% en enero de 2022, 45% en febrero de 2022 y 29,1% en septiembre de 2022.
- Hierro y acero: 44,9% en diciembre de 2021 y 13,1% en septiembre de 2022.
- Mezclas asfálticas: 35,2% en septiembre de 2022.
- Índice de obras civiles: 33,8% en diciembre de 2021 y 24,5% en septiembre de 2022.

**Comparación con la inflación general** (CChC e INE): en 2021, el índice de costo de edificación en altura de la CChC subió 18,3% y su componente de materiales 32,9%, mientras el IPC subió 7,2%.

## 2. Qué pasó con los presupuestos MOP en el mismo período

Licitaciones de obra MOP en Mercado Público, por año de publicación:

| Año | IPMIC dic | Desiertas / (adjudicadas + desiertas) | Adjudicadas más de 20% sobre el presupuesto | Licitaciones con la oferta más baja sobre el presupuesto |
| --- | --- | --- | --- | --- |
| 2019 | 102,7 | 6,1% | 6,2% | 19,0% |
| 2020 | 109,9 | 7,7% | 7,6% | 22,4% |
| 2021 | 144,6 | **15,6%** | 12,5% | 31,9% |
| 2022 | 163,4 | 14,2% | 17,0% | 33,4% |
| 2023 | 158,7 | 10,7% | **19,1%** | **35,1%** |
| 2024 | – | 9,3% | 10,5% | 25,9% |

Por semestre (`brecha_por_semestre.csv`): las desiertas pasan de 8,0% en el segundo semestre de 2020 a 15,7% en el primero de 2021, justo cuando los materiales empiezan a subir. Se mantienen entre 14% y 17% hasta el primer semestre de 2023 y bajan a 8,3% en el segundo.

Validación externa: el MOP informó en agosto de 2022 que la parte de ofertas adjudicadas con sobreprecio mayor a 20% fue de 10% en 2019, 16% en 2021 y 14% en lo que iba de 2022 (Diario Financiero, 25-ago-2022). Con estos datos da 6%, 12% y 17%: el mismo orden de magnitud y la misma tendencia.

## 3. Lectura

1. **El desfase sigue al alza de materiales.** Cuando el índice de obras civiles sube cerca de 34% en 12 meses (fines de 2021), los presupuestos quedan cortos: las desiertas se duplican (de 6–8% a 14–16%) y la oferta más baja supera el presupuesto en un tercio de las licitaciones.
2. **La respuesta del Estado llega con retraso, y cambia «desierta» por «más plata».** En 2021 el efecto principal son las desiertas. En 2022 y 2023 crecen las adjudicaciones más de 20% sobre el presupuesto (17% y 19%), mientras las desiertas bajan. Calza con las medidas del MOP: desde julio de 2022 se permitió adjudicar con hasta 20% más sin reevaluar el proyecto, y desde agosto de 2022 se agregó reajuste polinómico a los contratos nuevos de más de 6 meses (DF, 25-ago-2022). En noviembre de 2022 se extendió el reajuste en forma retroactiva a 1.423 contratos vigentes, con un costo estimado de unos US$380 millones (Hacienda, 15-nov-2022). A febrero de 2023 había 430 contratos acogidos, por más de $83 mil millones (DF, 23-mar-2023).
3. **El problema no termina cuando el índice deja de subir.** En 2023 el IPMIC baja 2,9%, pero el nivel sigue 44% sobre diciembre de 2020. Un presupuesto calculado con precios de 2020 seguía corto en 2023, y por eso el peak de sobreprecio adjudicado es en 2023 y no en 2021.
4. **Orden de magnitud (estimación, no medición).** Si los materiales pesan entre 30% y 50% del costo de una obra (30% en el índice de edificación de la CChC; en obras civiles no tengo el dato), un alza de 44% a 49% en materiales desfasa el costo total entre 13% y 24%. Es el mismo rango en que el MOP terminó adjudicando.

## 4. Límites

- Son series agregadas por año o semestre: muestran coincidencia en el tiempo, no causalidad obra por obra. Con 6 años hay muy pocos puntos para una regresión.
- No sé con qué precios se calculó cada presupuesto: ChileCompra no publica la fecha de cálculo. La brecha real depende de cuánto tiempo pasó entre el cálculo y la publicación.
- Las medidas del MOP (julio, agosto y noviembre de 2022) y la baja de los materiales en 2023 coinciden en el tiempo, así que no se puede separar cuánto bajaron las desiertas por cada una.
- Los valores mensuales leídos de los gráficos del BCN no se usaron. Solo se usaron cifras escritas como texto o en tablas.

## Fuentes

- SEREMI de Desarrollo Social y Familia RM (sep-2024), *Costos de la Construcción, período 2013-2023*: https://nubeinversiones.cl/webnube/2024/09/27/costos-de-la-construccion-periodo-2013-2023/
- BCN, Asesoría Técnica Parlamentaria (mar-2022), *Evolución del Índice de precios de materiales de la construcción: actualización a febrero de 2022*: https://obtienearchivo.bcn.cl/obtienearchivo?id=repositorio/10221/33054/2/BCN_materiales_de_la_construccion_actualizcion_f.pdf
- BCN (nov-2022), *actualización a septiembre de 2022*: https://obtienearchivo.bcn.cl/obtienearchivo?id=repositorio/10221/33742/1/BCN_materiales_de_la_construccion_actualizcion_a_septiembre_de_2022_final_.pdf
- Diario Financiero (9-dic-2021), alzas de materiales según la CChC: https://www.df.cl/empresas/construccion/gremio-de-la-construccion-alerta-que-materiales-no-paran-de-subir-de
- Diario Financiero (25-ago-2022), MOP y reajuste polinómico: https://www.df.cl/empresas/industria/ministro-garcia-del-mop-y-reajuste-polinomico-de-contratos-es-una
- Ministerio de Hacienda (15-nov-2022), reajuste de contratos MOP: https://www.hacienda.cl/noticias-y-eventos/noticias/hacienda-mop-reajuste-contratos
- Diario Financiero (23-mar-2023), reajuste excepcional fuera del MOP: https://www.df.cl/empresas/construccion/hacienda-alista-reajuste-excepcional-para-contratos-de-obras-publicas-no
- INE, Índice de Precios de Productor: https://www.ine.gob.cl/estadisticas/economia/indices-de-precio-e-inflacion/indice-de-precios-de-productor
