# El presupuesto del Estado y la obra pública: desfase, impacto y quién lo paga

Hack CChC 2026. Investigación completa, 18-dic-2026. Este documento reúne todos los informes de la investigación en orden; cada parte conserva sus cifras, fuentes y límites tal como se calcularon. Las rutas de archivos se refieren a la carpeta del proyecto.

> **Corrección:** en «Revisión crítica de los informes previos», la instrucción A1 proponía 27,8% de licitaciones municipales desiertas en 2020-2021. Estaba equivocada: el dato correcto es 238 de 753 = 31,6%. Lo confirma el embudo propio de la parte 2.

> **Nota:** la parte «v1: primer cruce» quedó reemplazada por v2 y por la revisión con modelo local. Se incluye para dejar registro del método.

## Índice

1. [Resumen ejecutivo](#parte-1)
2. [Datos y método: embudo municipal y validación contra la FNE](#parte-2)
3. [Medir el término anticipado (v1: primer cruce)](#parte-3)
4. [Medir el término anticipado (v2: cruce mejorado)](#parte-4)
5. [Medir el término anticipado (revisión con modelo local)](#parte-5)
6. [La hipótesis del presupuesto bajo](#parte-6)
7. [El impacto: desierta, atraso, relicitación y abandono](#parte-7)
8. [El alza de materiales 2020-2023](#parte-8)
9. [Por qué queda corto el presupuesto](#parte-9)
10. [¿Quién pagó el alza?](#parte-10)
11. [Cuando el MOP pagó más, ¿las obras se terminaron?](#parte-11)
12. [La propuesta: arnés de presupuesto y riesgo](#parte-12)
13. [Revisión crítica de los informes previos](#parte-13)

---

<a id="parte-1"></a>

## 1. Resumen ejecutivo

*Fuente: `scripts/informe_qwen/resumen_clave.md`*


Pregunta: el presupuesto oficial del Estado (MOP) queda bajo el precio real de la obra, y eso arrastra una cadena: licitación desierta, relicitación, adjudicación con más plata, ejecución con precio ajustado, abandono y terminación.

Datos: descargas mensuales de licitaciones de ChileCompra (Mercado Público), 2015-2025; obras MOP 2019-2024; índices de precios de materiales del INE (vía BCN y SEREMI Desarrollo Social RM); prensa y Ministerio de Hacienda para los reajustes.

1. Desiertas por presupuesto bajo (MOP): cuando la oferta más baja supera el presupuesto en más de 20%, la licitación queda desierta en 27,8% de los casos, contra 6,1% cuando el presupuesto alcanza. La tasa va de 5,7% (oferta más baja bajo 0,9 del presupuesto) a 36,8% (sobre 1,5).
2. En municipios (obras LR 2020-2022) es distinto: en 62% de las desiertas la oferta más baja cabía en el presupuesto; el problema ahí son ofertas rechazadas.
3. Atraso: adjudicar más de 20% sobre el presupuesto toma una mediana de 298 días contra 157 en obras de 100 a 1.000 millones, y 434 contra 280 en obras de más de 1.000 millones.
4. Relicitar no ahorra: los proyectos cuyo primer llamado fue desierto con todas las ofertas sobre el presupuesto se adjudican a 1,245 veces el primer presupuesto (mediana, 29 proyectos).
5. Abandono: el saldo de una obra abandonada se adjudicó a 1,07 veces el contrato original completo (mediana, 15 obras), unos 674 días después.
6. Materiales: entre diciembre de 2020 y diciembre de 2023 el hormigón premezclado subió 73,5% y los materiales para obras de ingeniería civil 48,6% (INE). En 2021 el índice de materiales subió 31,6%.
7. Las obras MOP adjudicadas más de 20% sobre el presupuesto pasaron de 6% en 2019 a 19% en 2023 y 10% en 2024.
8. Por qué queda corto el presupuesto (licitaciones O1 del MOP): el mercado pide en mediana 1,069 veces el presupuesto. Desde 2022 la brecha queda 15% a 20% más alta que en 2019 y no vuelve. Pero las causas sistemáticas explican solo un cuarto de la variación (R² 0,245): el resto es error propio de cada proyecto, de ±21% típico. Hay unidades que presupuestan bajo de forma persistente (correlación 0,50 entre periodos). Puentes +10%; con 6 o más ofertas el mercado pide 11% menos que con 2.
9. Quién pagó: el MOP pagó $726 mil millones sobre los presupuestos al adjudicar (O1, 2019-2024) y el reajuste retroactivo sumaba 430 contratos y más de $83 mil millones a febrero de 2023. Las empresas absorbieron el alza anterior a septiembre de 2021 en 882 contratos por $1.062 mil millones expuestos; ese monto no es público.
10. ¿Se terminaron las obras cuando el MOP pagó más? El abandono detectado a 24 meses fue 0,44% (contratos de ene-2019 a ago-2021), 0,61% (sep-2021 a jul-2022, sin reajuste) y 0,10% (ago-2022 a dic-2023, con reajuste). Ninguna de 101 relicitaciones con presupuesto subido aparece abandonada. Sugerente, no concluyente (p = 0,069).
11. Lo que no se pudo medir: quiebras (falta revisar 19 RUT en el Boletín Concursal), término real de contratos (se detectan 24 obras con término contra 163 contratos MOP abandonados informados por prensa entre 2021 y julio de 2023), sobrecosto de obras terminadas y lo que absorbieron las empresas.
12. Propuesta: un arnés de presupuesto y riesgo con dos usuarios. El ofertante ve precio esperado, probabilidad de desierta, atraso y riesgo. El Estado actualiza su presupuesto a hoy con índices de costos y lo compara con obras parecidas antes de publicar.

---

<a id="parte-2"></a>

## 2. Datos y método: embudo municipal y validación contra la FNE

*Fuente: `analisis/resultados-embudo-chilecompra.md`*


18-dic-2026. Primer cálculo desde datos crudos, para contrastar el informe v2.

### Datos y método

- Fuente: descargas mensuales de licitaciones de ChileCompra (`https://transparenciachc.blob.core.windows.net/lic-da/AAAA-M.zip`), 36 archivos de 2020-1 a 2022-12, 657 MB, versión publicada el 16-abr-2026. Guardados en `datos/chilecompra/lic-zip/`.
- Cada CSV trae una fila por licitación × ítem × oferta. El script `scripts/embudo_chilecompra.py` arma una fila por licitación (`datos/chilecompra/procesado/licitaciones.pkl`, 350.750 licitaciones) y una por licitación de obra × proveedor (`ofertas.pkl`).
- Filtro igual al de la FNE: `sector = Municipalidades`, `Tipo = LR`, `Obras = 2`. El año es el de `FechaPublicacion`.
- Comparación con la FNE: `scripts/comparar_fne.py`.

### 1. El script reproduce a la FNE

| | FNE (NC-482-20) | ChileCompra (cálculo nuestro) |
| --- | --- | --- |
| Licitaciones 2020 / 2021 / 2022 | 426 / 366 / 394 = 1.186 | 404 / 347 / 488 = 1.239 |
| Adjudicadas | 697 | 745 |
| Desiertas | 387 | 439 |
| Cerradas o revocadas | 102 | 54 |
| Desiertas / (adjudicadas + desiertas), 2020 y 2021 | 31,6% | 31,2% (de 715) |
| Desiertas / (adjudicadas + desiertas), 2022 | 45,0% | 46,1% (de 469) |
| Licitaciones con 2 o menos oferentes aceptados | 65% | 67% |
| Mediana de oferentes aceptados | 2 | 2 |

Las tasas de desiertas y la concentración de oferentes calzan. La diferencia en 2022 (488 contra 394) es esperable: la FNE cortó en diciembre de 2022, cuando parte de las licitaciones de fin de año no tenía resultado. Nuestros datos tienen el estado a abril de 2026.

### 2. Lo que no calza con el informe

**Promedios de oferentes.** La FNE dice 4,2 oferentes y 2,8 aceptados por licitación. Con todas las licitaciones da 3,3 y 2,2. Con solo las adjudicadas da 4,0 y 2,9, cerca de la FNE. Probablemente la FNE promedió sobre adjudicadas. El informe tiene que decir sobre qué base está el promedio.

**Brecha regional.** El informe dice, en el resumen, 4,4 ofertas admisibles en la Región Metropolitana contra 2,4 en regiones. Con estos datos la brecha es mucho menor: 2,5 contra 2,1 con todas las licitaciones, y 3,4 contra 2,8 con solo las adjudicadas. La frase «hay poca competencia fuera de Santiago» se sostiene en dirección, pero no en tamaño. Hay que revisar cómo calculó la FNE el párrafo 155 antes de usar el 4,4.

**`NumeroOferentes`.** La sección 7 del informe dice que ese campo cuenta proveedores adjudicados. Es falso: coincide con el número de RUT que ofertaron en el 99,3% de las licitaciones.

### 3. Hallazgo nuevo: la mitad de las desiertas no tuvo ninguna oferta aceptada

De las 439 licitaciones desiertas:

| Oferentes aceptados | Desiertas |
| --- | --- |
| 0 (todas las ofertas rechazadas) | 226 (51%) |
| 1 | 116 (26%) |
| 2 o más | 97 (22%) |

En la mitad de las desiertas sí llegaron ofertas, pero todas fueron rechazadas. Eso apunta a admisibilidad (errores formales, requisitos de las bases, experiencia o garantías), no solo a presupuesto.

Prueba de presupuesto (licitaciones de un solo ítem; supone que la oferta va sin IVA y el monto estimado con IVA, lo que explica que la mediana de oferta/presupuesto sea 0,840 = 1/1,19):

- En el 62% de las desiertas con ofertas valoradas, la oferta más baja estaba dentro del presupuesto. En el 23%, más de 20% sobre él.
- Entre las desiertas sin ninguna oferta aceptada, el 64% tenía una oferta dentro del presupuesto.
- Entre las desiertas con una o más ofertas aceptadas, la aceptada más baja estaba dentro del presupuesto en el 56%.

Si esto se confirma, el presupuesto corto explica una parte de las desiertas municipales, no la mayoría, y el factor 1 del ranking no debería ir primero en municipios. La admisibilidad (factor 11 en el informe, con peso «bajo») sube mucho.

**Anclaje al presupuesto.** El 23% de las ofertas queda a menos de 0,5% del presupuesto oficial (ajustado por IVA). Las constructoras ofertan el presupuesto publicado.

### 4. Límites de este cálculo

- **Las descargas no traen licitaciones sin ninguna oferta.** Ninguna de las 350.750 licitaciones tiene cero ofertas. Las desiertas sin oferentes no están, así que la tasa real de desiertas puede ser mayor. Hay que contrastarlo con la API de Mercado Público o la publicación OCDS para algunos meses.
- **IVA.** El ajuste por 1,19 es una inferencia. Algunas bases piden la oferta con IVA, lo que mete ruido en las colas: por ejemplo, el 22,8% de las ganadoras aparece sobre el presupuesto, lo que sugiere mezcla. Las cifras de la sección 3 sobre presupuesto son preliminares.
- **«Rechazada» no dice por qué.** El motivo está en el acta de evaluación, no en la descarga. Hay que leer una muestra de actas (por ejemplo, 30 desiertas sin oferta aceptada) para separar errores formales, requisitos técnicos y precio.
- Estado a abril de 2026, no a la fecha de la FNE.

### Siguientes pasos

1. Leer 30 actas de desiertas sin oferta aceptada para saber por qué se rechazaron las ofertas.
2. Contrastar con la API o la publicación OCDS cuántas licitaciones sin ofertas faltan.
3. Descargar 2015 a 2025 (unos 2 a 3 GB) para el historial por RUT y la marca de obras «para terminar», y probar la hipótesis de la cartera de la constructora.

---

<a id="parte-3"></a>

## 3. Medir el término anticipado (v1: primer cruce)

*Fuente: `mop-sobreprecio/salida/resumen.md`*


> Hay una versión 2 del cruce (pasos 4 a 6) en `v2/resumen_v2.md`: odds ratio 1,79 (IC95% 0,49 a 6,53) con 19 obras con término revisadas. Los pasos 1 a 3 de este archivo siguen vigentes.

18-dic-2026. Fuente de todas las cifras: descargas mensuales de licitaciones de ChileCompra (`lic-da`), 72 archivos de 2019-1 a 2024-12, versión publicada en abril de 2026. Código en `scripts/`, resultados en `salida/`.

### Respuesta corta

Con estos datos no se puede afirmar. Las licitaciones adjudicadas sobre el presupuesto tienen una tasa de término algo mayor: 0,56% sobre 1,2 contra 0,16% bajo 1, con una odds ratio de 3,6. Pero son 3 y 5 casos, el intervalo de confianza va de 0,86 a 15, y el cruce que detecta los términos encuentra muy pocos. La dirección se repite en los dos chequeos de robustez, pero la evidencia es débil.

### 1. Columnas confirmadas (lic_2021-3.csv)

| Pedido | Columna |
| --- | --- |
| Código de licitación | `CodigoExterno` |
| Organismo | `CodigoOrganismo`, `NombreOrganismo` (la dirección del MOP está en `NombreUnidad`) |
| Nombre | `Nombre` |
| Tipo | `Tipo` (código, por ejemplo O1, LE) y `Tipo de Adquisicion` |
| Obras | `Obras` (0 o 2) y `CodigoProductoONU` (UNSPSC; se usó prefijo 72) |
| Monto estimado | `MontoEstimado` (a veces en notación científica con coma, por ejemplo `9,5e+07`) |
| Estado | `Estado` |
| Monto adjudicado por línea | `MontoLineaAdjudica` |
| Proveedor adjudicado | `RutProveedor`, `NombreProveedor`, con `Oferta seleccionada` = Seleccionada |
| Fecha de adjudicación | `FechaAdjudicacion` |

Cambios frente a las instrucciones:
- Los zip no se descomprimieron: se leen directo, porque descomprimidos ocupan unos 25 GB.
- Los zip de 2020 a 2022 ya estaban bajados con curl; se enlazaron en `datos/` en vez de bajarlos de nuevo.
- Los scripts usan solo la biblioteca estándar, porque `python3 -I` no ve pandas en este equipo.

### 2. Universo

MOP = `NombreOrganismo` que empieza con «MINISTERIO DE OBRAS PUBLICAS» (12 códigos de organismo; se excluyó Concesiones). Obras = `Obras` = 2 o UNSPSC 72. Cuenta licitaciones; el año es el de publicación.

- Licitaciones de obra MOP, cualquier estado: 8.050. Adjudicadas: 4.644. Cerradas: 2.288. Revocadas: 568. Desiertas: 549.
- El 75% son del tipo «Licitación Pública MOP» (O1).

| Año | Adjudicadas | Sin MontoEstimado | Sin monto adjudicado |
| --- | --- | --- | --- |
| 2019 | 814 | 2 | 10 |
| 2020 | 961 | 1 | 25 |
| 2021 | 760 | 1 | 7 |
| 2022 | 761 | 2 | 8 |
| 2023 | 619 | 5 | 12 |
| 2024 | 729 | 4 | 10 |

**Advertencia: hay muchas licitaciones O1 «Cerradas».** 2.214 licitaciones O1 están cerradas, sin adjudicación en Mercado Público. Es probable que el MOP las haya adjudicado fuera del portal. El universo de adjudicadas está incompleto, y no sabemos si de forma pareja entre grupos.

### 3. Sobreprecio

Razón = suma de `MontoLineaAdjudica` de las ofertas seleccionadas / `MontoEstimado`. 4.557 licitaciones con razón calculable.

| Año | Bajo 1 | Entre 1 y 1,2 | Sobre 1,2 | Total |
| --- | --- | --- | --- | --- |
| 2019 | 610 | 142 | 50 | 802 |
| 2020 | 698 | 166 | 71 | 935 |
| 2021 | 513 | 145 | 94 | 752 |
| 2022 | 479 | 144 | 128 | 751 |
| 2023 | 379 | 108 | 115 | 602 |
| 2024 | 496 | 144 | 75 | 715 |
| Total | 3.175 | 849 | 533 | 4.557 |

La parte sobre 1,2 sube de 6% en 2019 a 17% en 2022 y 19% en 2023, y baja a 10% en 2024.

**Advertencia: el MontoEstimado no siempre es el presupuesto oficial.**
- En 1.381 de las 4.644 adjudicadas (30%) tiene 1 o 2 cifras significativas, por ejemplo 95.000.000. Parece una estimación redondeada.
- 200 razones quedan bajo 0,3 o sobre 3, lo que sugiere errores de unidad.
- La mediana de la razón es 0,88.
- 226 razones están cerca de 0,84 (=1/1,19), lo que sugiere que en esos casos un monto lleva IVA y el otro no.

### 4. Término anticipado (aproximación)

- 66 licitaciones de obra MOP tienen «término» o «terminación» en el nombre. Ninguna usa «saldo de obra», «continuación» ni «reanudación».
- Se cruzaron con originales adjudicadas del mismo `CodigoOrganismo`, publicadas después de la adjudicación original, con similitud de nombre (difflib, sin palabras de término, artículos ni signos).
- Hay 311 pares con similitud de 0,60 o más en `paso4_pares_para_revisar.csv`. Los 16 con 0,80 o más marcan 13 originales «con término».

Lectura preliminar a simple vista; la revisión manual es tuya:
- **Parecen correctos:** Mafil T-346 (Claro Vicuña Valenzuela), caletas de Tirúa, puente mecano Aguas Frescas, CC Indígena Arauco y caminos de Hualqui.
- **Parecen falsos** (unen contratos distintos): Arauco Norte con Arauco Centro, Ruta T-85 con Ruta A-133, Costa Sur con Lacustre, y Teno IV con Cuenca Baker.
- **Dudosos:**
  - Seguridad Vial Etapa I y Etapa II quedaron unidas a la misma licitación de terminación; a lo más una es correcta.
  - En Cochrane y en Angelmó, la licitación de terminación se publicó 4 a 5 días después de la adjudicación original.

**El cruce detecta muy poco.** Marca 13 contratos en 6 años. La prensa reporta 163 contratos MOP abandonados solo entre 2021 y julio de 2023. La mayoría de las relicitaciones no lleva esas palabras, o su original es anterior a 2019. Además, los originales de 2023 y 2024 tuvieron poco tiempo para mostrar un término dentro del periodo.

### 5. Resultado

| Grupo | Licitaciones | Con término | Tasa | Odds |
| --- | --- | --- | --- | --- |
| Bajo 1 | 3.175 | 5 | 0,16% | 0,0016 |
| Entre 1 y 1,2 | 849 | 5 | 0,59% | 0,0059 |
| Sobre 1,2 | 533 | 3 | 0,56% | 0,0057 |

Odds ratio sobre 1,2 frente a bajo 1: **3,59**. IC95% de Woolf, solo como referencia: 0,86 a 15,06. El intervalo incluye 1, así que no se distingue del azar.

Chequeos de robustez (`sensibilidad.csv`):

| Variante | Odds ratio | IC95% (referencia) |
| --- | --- | --- |
| Solo presupuestos de 3 o más cifras y razón entre 0,3 y 3 (3.155 licitaciones) | 2,71 | 0,65 a 11,39 |
| Sin los 4 pares que parecen falsos | 2,99 | 0,55 a 16,34 |

El cruce del paso 4 es una aproximación: Mercado Público no publica cómo termina un contrato. Las tasas miden cuántas obras tuvieron una licitación de terminación detectable por su nombre, no cuántas terminaron anticipadamente.

### 6. RUT para revisar en el Boletín Concursal

13 RUT en `paso6_rut_contratos_con_termino.csv`. Incluye a Claro Vicuña Valenzuela S.A. (80.207.900-1), que según la prensa quebró en 2022. Incluye también los RUT de los pares que parecen falsos (Flesan, Bitumix, AFIN, Alto Belén): sácalos si confirmas que el par no corresponde.

### Qué mejoraría la medición

1. Revisar a mano los 311 pares y fijar cuáles son correctos.
2. Exigir que coincidan los códigos de ruta o los nombres de lugar (T-346, Q-652), no solo la similitud general.
3. Buscar también continuaciones en 2025, que ya están descargadas, para reducir los originales que no tuvieron tiempo de mostrar un término.
4. Usar como dato de término la base del CIC N°17 de la Contraloría (por Transparencia). Con los datos abiertos, el número de casos detectados no alcanza para una conclusión.

---

<a id="parte-4"></a>

## 4. Medir el término anticipado (v2: cruce mejorado)

*Fuente: `mop-sobreprecio/salida/v2/resumen_v2.md`*


18-dic-2026. Fuente: descargas mensuales de licitaciones de ChileCompra (`lic-da`), 84 archivos de 2019-1 a 2025-12. Cuenta licitaciones de obra del MOP: `NombreOrganismo` que empieza con «MINISTERIO DE OBRAS PUBLICAS» y `Obras` = 2 o UNSPSC 72. Código: `scripts/cruce_v2.py`. Reemplaza los pasos 4 a 6 de `salida/resumen.md`; los pasos 1 a 3 no cambian.

### Respuesta corta

Sigue sin poder afirmarse. Con un cruce más limpio, la tasa de término es 0,56% en las adjudicadas sobre 1,2 y 0,31% en las adjudicadas bajo el presupuesto. La odds ratio es 1,8, con IC95% de 0,49 a 6,5. Son 3 y 10 casos. La odds ratio bajó de 3,6 (versión 1) a 1,8 al sacar los pares falsos y sumar casos reales.

### Qué cambió en el cruce

| | Versión 1 | Versión 2 |
| --- | --- | --- |
| Originales | Adjudicadas 2019 a 2024 | Igual |
| Licitaciones de terminación buscadas | 2019 a 2024, 66 | 2019 a 2025, 95 |
| Palabras | término, terminación, saldo de obra, continuación, reanudación | Además: formas cortadas o con error (`Termin.`, `Terminac.`, `Terminiación`, `- TERMINA` al final), finalización, obras inconclusas. Se excluyen terminal(es) y terminaciones |
| Reglas duras | Mismo organismo, terminación posterior a la adjudicación | Además: misma región; terminación al menos 60 días después de adjudicar; número de ruta compatible (N-683 = Ruta 683 = 683); etapa compatible |
| Parecido | Similitud de texto ≥ 0,80 | Mitad similitud de texto y mitad palabras distintivas comunes, más un bono por número de ruta común. Se exigen 2 palabras distintivas comunes (sin nombres de región ni provincia) o un número de ruta común. Se expanden abreviaturas (Cons., Mej., Rep., CBI, Pte.) |
| Asignación | Una terminación podía marcar varios originales | Cada terminación va a un solo original, el de mayor puntaje; los empates quedan marcados |

Resultado del cruce:
- 95 licitaciones de terminación encontradas.
- 25 asignadas a un original, que corresponden a 19 originales. Varias obras tuvieron más de una licitación de terminación: Tirúa 4, y Aguas Frescas, Allipén y Hualapulli 2 cada una.
- 70 sin original encontrado: el original es anterior a 2019, se licitó fuera de Mercado Público o tiene otro nombre.

Revisé los 25 pares a simple vista y todos parecen corresponder a la misma obra. La revisión final es tuya, en `paso4_v2_pares_para_revisar.csv`: los elegidos van primero y los rechazados traen el motivo.

Se pierde un par plausible: Mejoramiento Ruta 7 Caleta Gonzalo con Terminación Caleta Gonzalo. Comparten solo una palabra distintiva.

### Resultado (paso 5, versión 2)

Originales adjudicadas 2019 a 2024 con razón calculable: 4.557. De los 19 originales con término, 18 tienen razón calculable; Escuela Monte Patria no tiene monto adjudicado.

| Grupo | Licitaciones | Con término | Tasa | Odds |
| --- | --- | --- | --- | --- |
| Bajo 1 | 3.175 | 10 | 0,31% | 0,0032 |
| Entre 1 y 1,2 | 849 | 5 | 0,59% | 0,0059 |
| Sobre 1,2 | 533 | 3 | 0,56% | 0,0057 |

Odds ratio sobre 1,2 frente a bajo 1: **1,79**. IC95% de Woolf, solo como referencia: 0,49 a 6,53.

Sensibilidad, solo con MontoEstimado de 3 o más cifras significativas y razón entre 0,3 y 3 (3.155 licitaciones): 0,46%, 0,53% y 0,69%. Odds ratio 1,50, con IC95% de 0,41 a 5,57.

Por año de publicación del original, los términos encontrados son 3 (2019), 9 (2020), 6 (2021) y 0 en 2022, 2023 y 2024. La ausencia desde 2022 puede deberse a que esos contratos aún no terminaban, o a que su terminación todavía no se licitaba a diciembre de 2025. No indica que hayan dejado de ocurrir términos.

### Por qué no alcanza

- **Cobertura.** El cruce encuentra 19 obras con término en 6 años de originales. La prensa reporta 163 contratos MOP abandonados solo entre 2021 y julio de 2023. El cruce ve una fracción chica de los términos, y no sabemos si esa fracción es pareja entre grupos de sobreprecio.
- **Presupuesto.** En el 30% de las adjudicadas, el MontoEstimado tiene 1 o 2 cifras significativas, y hay casos con IVA mezclado (ver `salida/resumen.md`).
- **Universo.** 2.214 licitaciones O1 están cerradas sin adjudicación en Mercado Público.
- **Tamaño.** Con 3 casos en el grupo sobre 1,2, cualquier odds ratio entre 0,5 y 6,5 es compatible con los datos.

### RUT para revisar en el Boletín Concursal (paso 6, versión 2)

15 RUT en `paso6_v2_rut_contratos_con_termino.csv`. El que más se repite es Santa Fe S.A. (99.541.910-6), con 3 obras con término: Ruta L-11 Linares, Hualapulli-Emulpan y Lacustre III. Le siguen Miguel Ángel (76.202.690-2), con los 2 mecanos de Aysén, y Claro Vicuña Valenzuela (80.207.900-1), con Mafil T-346. Falta COSAL S.A. (Escuela Monte Patria), que no entra en la tabla porque su original no tiene monto adjudicado.

### Para que la respuesta sea concluyente

La base del CIC N°17 de la Contraloría trae los términos anticipados con su ID de Mercado Público y su causa. Con ella, el dato de término deja de depender del nombre de la licitación siguiente.

---

<a id="parte-5"></a>

## 5. Medir el término anticipado (revisión con modelo local)

*Fuente: `mop-sobreprecio/salida/llm/resumen_llm.md`*


18-dic-2026. Revisor: qwen4-35b-a3b en LM Studio (local, temperatura 0), una llamada por par. El modelo solo ve los nombres, la unidad, la región y las fechas publicadas en ChileCompra. Su juicio es una lectura de texto, no un dato nuevo. Código: `scripts/juez_llm.py` y `scripts/combinar_llm.py`.

### Piloto: 50 pares con respuesta conocida

| Mi etiqueta | Modelo: sí | Modelo: duda | Modelo: no |
| --- | --- | --- | --- |
| Misma obra (25) | 22 | 3 | 0 |
| Obra distinta (25) | 5 | 3 | 17 |

De los 5 «sí» donde yo había puesto «no»:
- 2 parecen errores míos: Caleta Gonzalo y una segunda terminación de Las Huellas.
- 2 son ambiguos por tramo: Hualapulli tiene dos contratos con distinto tramo.
- 1 es error del modelo: tomó Cautín III y Lacustre III como la misma obra.

El modelo es más permisivo que las reglas cuando cambia el sector o el tramo.

### Revisión completa

267 pares: los 25 que eligieron las reglas y 242 dudosos que pasan región, fecha, ruta y etapa, con puntaje de 0,3 o más.

- Elegidos por las reglas: el modelo confirma 22, duda en 3, rechaza 0.
- Dudosos: el modelo acepta 11, duda en 26, rechaza 205.

### Resultado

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

### Lectura

En las tres variantes, las obras adjudicadas sobre el presupuesto tienen una tasa de término anticipado mayor (0,56% a 0,75%) que las adjudicadas bajo el presupuesto (0,28% a 0,35%). Pero en ninguna el intervalo de confianza excluye 1: con 3 o 4 casos en el grupo «sobre 1,2», la diferencia puede ser azar.

El modelo no cambia el límite principal. El dato de término sigue saliendo de licitaciones de terminación detectables por su nombre. Se encuentran 24 obras con término en originales de 6 años, mientras la prensa informa 163 contratos MOP abandonados solo entre 2021 y julio de 2023. El modelo ayuda a decidir si dos nombres son la misma obra, pero no puede ver los términos que nunca generaron una licitación con nombre reconocible.

RUT de la variante consenso: `rut_llm.csv` (19 RUT, para revisar a mano en el Boletín Concursal). Pares con el veredicto y la razón del modelo: `pares_llm.csv`.

---

<a id="parte-6"></a>

## 6. La hipótesis del presupuesto bajo

*Fuente: `mop-sobreprecio/salida/v2/hipotesis_presupuesto.md`*


18-dic-2026. Licitaciones de obra del MOP en Mercado Público, publicadas en 2019 a 2024. Fuente: descargas de licitaciones de ChileCompra. «Presupuesto» = `MontoEstimado`. Código: `scripts/hipotesis_presupuesto.py`; salida completa en `hipotesis_presupuesto.txt`.

### Rama 1: ¿las desiertas lo son porque las ofertas venían sobre el presupuesto?

Hay 542 desiertas, 469 de ellas con ofertas valoradas.

| Qué pasó en la desierta | Todas | Solo presupuestos de 3+ cifras |
| --- | --- | --- |
| Todas las ofertas venían sobre el presupuesto | 241 (51%) | 195 (62%) |
| Había una oferta aceptada dentro del presupuesto | 170 (36%) | 92 (29%) |
| Alguna oferta dentro del presupuesto, pero todas rechazadas | 46 (10%) | 15 (5%) |
| La única aceptable venía sobre el presupuesto | 12 (3%) | 12 (4%) |

**Lectura.** En el MOP, la mayoría de las desiertas se explica por presupuesto bajo: entre la mitad y dos tercios no recibió ninguna oferta dentro del monto. En los municipios (cálculo anterior, licitaciones LR 2020 a 2022) pasaba lo contrario: en el 62% de las desiertas la oferta más baja cabía en el presupuesto, y la mitad de las desiertas tenía todas sus ofertas rechazadas.

Las descargas no traen licitaciones sin ofertas. Las desiertas en que «nadie se presentó» no están, así que esta rama subestima el problema.

### Rama 2: adjudicadas sobre el presupuesto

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

### ¿Las que terminaron ganaron con una oferta agresiva?

| | Con término (23) | Sin término (3.635) |
| --- | --- | --- |
| Ganadora / segunda oferta aceptada (mediana) | 0,96 | 0,95 |
| Ganadora más de 10% bajo la segunda | 26% | 34% |
| Oferentes por licitación (mediana) | 4 | 3 |

No hay señal de que las obras que terminaron anticipadamente se hayan ganado bajando el precio más que el resto.

### Límites

- En el 30% de las adjudicadas, `MontoEstimado` está redondeado a 1 o 2 cifras, y hay ofertas que parecen mezclar montos con y sin IVA (408 ofertas en torno a 0,84 del presupuesto). Por eso se repite la rama 1 solo con presupuestos de 3 o más cifras.
- El término anticipado sale de licitaciones de terminación detectables por su nombre: 24 obras. La prensa informa 163 contratos MOP abandonados entre 2021 y julio de 2023.
- La quiebra no está medida: los RUT (`llm/rut_llm.csv`) esperan revisión manual en el Boletín Concursal.

---

<a id="parte-7"></a>

## 7. El impacto: desierta, atraso, relicitación y abandono

*Fuente: `mop-sobreprecio/salida/v2/impacto_presupuesto.md`*


18-dic-2026. Licitaciones de obra del MOP en Mercado Público, publicadas en 2019 a 2024. Fuente: descargas de licitaciones de ChileCompra. «Presupuesto» = `MontoEstimado`. Código: `scripts/impacto_presupuesto.py` y `scripts/factores_termino.py`. Salidas en `salida/v2/`: `impacto_*.csv`, `factores_*.csv`, `sensibilidad_presupuesto.csv`, `proyectos_llamados.csv`.

### Resumen

| Resultado | Presupuesto alcanza | Presupuesto se queda corto | Fuerza de la evidencia |
| --- | --- | --- | --- |
| 1. Queda desierta | 6,1% de las licitaciones | 27,8% si la oferta más baja supera el presupuesto en más de 20% | Fuerte: miles de casos, gradiente claro |
| 2. Atraso en adjudicar (mediana, obras de 100 a 1.000 millones) | 157 días | 298 días si se adjudica más de 20% sobre el presupuesto | Fuerte, pero la causa del atraso no está en los datos |
| 3. Término anticipado | 0,35% | 0,75% | Débil: unas 20 obras con término detectado |
| 3b. Quiebra de la empresa | No medida | No medida | Falta revisar los RUT en el Boletín Concursal |
| 4. Sobrecosto al relicitar | – | Se termina adjudicando a 1,245 veces el primer presupuesto (mediana, 29 proyectos) | Media: pocos casos medibles |
| 5. Sobrecosto por abandono | – | Solo lo que falta construir cuesta 1,07 veces el contrato original completo (mediana, 15 obras) | Media: pocos casos, sin dato de avance |

### Cadena de impactos

El presupuesto bajo no tiene un solo efecto: arrastra una cadena, y cada eslabón suma costo.

1. **Presupuesto desactualizado o sin análisis estresado de costos.**
2. **Licitación desierta** (4 a 5 veces más probable), o **adjudicación sobre el presupuesto** tras conseguir más recursos (4 a 5 meses más).
3. **Relicitación:** el MOP termina pagando lo que el mercado pedía, solo que meses después.
4. **Ejecución con precio ajustado:** si la constructora entra con un precio que no cubre el alza de costos, el riesgo es el abandono o el término anticipado (indicio, sección 3).
5. **Terminación:** el saldo de la obra se vuelve a licitar, casi dos años después y a un precio igual o mayor que el contrato original completo (sección 5).

### 1. Desierta: crece con la distancia entre la oferta más baja y el presupuesto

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

### 2. Atraso: adjudicar sobre el presupuesto toma meses más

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

### 3. Término anticipado: factores y peso del presupuesto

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

### 4. Sobrecosto al relicitar: el presupuesto bajo no ahorra

Proyectos cuyo primer llamado quedó desierto con todas las ofertas sobre el presupuesto, y que se adjudican en un llamado posterior con montos comparables (29):
- El monto adjudicado final es 1,245 veces el primer presupuesto (mediana).
- El MOP subió el presupuesto entre llamados en 13 de 29 casos.
- En total pagó unos $7 mil millones sobre los primeros presupuestos, con una mediana de 316 días desde el primer llamado.

Comparación: cuando el primer llamado quedó desierto por otra causa (66), el monto final queda en 0,84 veces el primer presupuesto. Ahí el problema no era el monto.

Lectura: cuando el presupuesto es bajo, el Estado igual termina pagando el precio de mercado, solo que meses después. La plata no se ahorra: se pierde tiempo.

### 5. Sobrecosto por abandono: terminar la obra cuesta otra obra

Obras con término detectado (variante consenso) cuya licitación de terminación se adjudicó con monto (15):
- Lo que faltaba construir se adjudicó a 1,07 veces el contrato original completo (mediana).
- El costo total para el Estado es ese monto más lo ya pagado del contrato original. El avance pagado no está en ChileCompra, así que esta cifra es un piso del sobrecosto.
- La licitación de terminación se publica una mediana de 674 días después de adjudicar el original.

Casos para revisar a mano:
- Caleta Gonzalo (Ruta 7): terminación adjudicada en $46 mil millones, contra $13 mil millones estimados. Puede ser un error de dato.
- Caletas Tirúa, Punta Lavapié y Tubul: cuatro llamados de terminación, tres revocados.

Las secciones 4 y 5 se calcularon a partir de `proyectos_llamados.csv` y `llm/pares_llm.csv`, con un cálculo aparte que todavía no está guardado como script.

### Qué valida y qué no

- **Validado:** un presupuesto bajo deja licitaciones desiertas (4 a 5 veces más) y atrasa la adjudicación (4 a 5 meses más en obras medianas y grandes).
- **Validado con pocos casos:** el presupuesto bajo no ahorra. Al relicitar se paga 24,5% más que el primer presupuesto, y terminar una obra abandonada cuesta al menos lo mismo que el contrato original completo.
- **Indicio no concluyente:** más sobreprecio, más término anticipado (odds ratio de 1,3 a 1,5 por cada 20%).
- **No medido:** el sobrecosto de las obras que sí terminan (aumentos de obra y modificaciones de contrato). ChileCompra no lo publica; habría que pedirlo al MOP o a la Contraloría.
- **No medido:** la quiebra de la empresa. Además, el término anticipado detectado es una fracción de lo real: 24 obras, contra 163 contratos MOP abandonados que informó la prensa solo entre 2021 y julio de 2023. Para cerrar la rama 3 hacen falta la base de término de contratos (solicitud CIC N°17) y la revisión de los RUT en el Boletín Concursal.

---

<a id="parte-8"></a>

## 8. El alza de materiales 2020-2023

*Fuente: `mop-sobreprecio/salida/v2/materiales_y_brecha.md`*


18-dic-2026. Cruza índices públicos de precios de materiales con las licitaciones de obra del MOP en Mercado Público. Las cifras de índices vienen de los documentos citados; las del MOP, de las descargas de ChileCompra (`brecha_por_semestre.csv`).

### 1. Cuánto subieron los materiales (datos públicos)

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

### 2. Qué pasó con los presupuestos MOP en el mismo período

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

### 3. Lectura

1. **El desfase sigue al alza de materiales.** Cuando el índice de obras civiles sube cerca de 34% en 12 meses (fines de 2021), los presupuestos quedan cortos: las desiertas se duplican (de 6–8% a 14–16%) y la oferta más baja supera el presupuesto en un tercio de las licitaciones.
2. **La respuesta del Estado llega con retraso, y cambia «desierta» por «más plata».** En 2021 el efecto principal son las desiertas. En 2022 y 2023 crecen las adjudicaciones más de 20% sobre el presupuesto (17% y 19%), mientras las desiertas bajan. Calza con las medidas del MOP: desde julio de 2022 se permitió adjudicar con hasta 20% más sin reevaluar el proyecto, y desde agosto de 2022 se agregó reajuste polinómico a los contratos nuevos de más de 6 meses (DF, 25-ago-2022). En noviembre de 2022 se extendió el reajuste en forma retroactiva a 1.423 contratos vigentes, con un costo estimado de unos US$380 millones (Hacienda, 15-nov-2022). A febrero de 2023 había 430 contratos acogidos, por más de $83 mil millones (DF, 23-mar-2023).
3. **El problema no termina cuando el índice deja de subir.** En 2023 el IPMIC baja 2,9%, pero el nivel sigue 44% sobre diciembre de 2020. Un presupuesto calculado con precios de 2020 seguía corto en 2023, y por eso el peak de sobreprecio adjudicado es en 2023 y no en 2021.
4. **Orden de magnitud (estimación, no medición).** Si los materiales pesan entre 30% y 50% del costo de una obra (30% en el índice de edificación de la CChC; en obras civiles no tengo el dato), un alza de 44% a 49% en materiales desfasa el costo total entre 13% y 24%. Es el mismo rango en que el MOP terminó adjudicando.

### 4. Límites

- Son series agregadas por año o semestre: muestran coincidencia en el tiempo, no causalidad obra por obra. Con 6 años hay muy pocos puntos para una regresión.
- No sé con qué precios se calculó cada presupuesto: ChileCompra no publica la fecha de cálculo. La brecha real depende de cuánto tiempo pasó entre el cálculo y la publicación.
- Las medidas del MOP (julio, agosto y noviembre de 2022) y la baja de los materiales en 2023 coinciden en el tiempo, así que no se puede separar cuánto bajaron las desiertas por cada una.
- Los valores mensuales leídos de los gráficos del BCN no se usaron. Solo se usaron cifras escritas como texto o en tablas.

### Fuentes

- SEREMI de Desarrollo Social y Familia RM (sep-2024), *Costos de la Construcción, período 2013-2023*: https://nubeinversiones.cl/webnube/2024/09/27/costos-de-la-construccion-periodo-2013-2023/
- BCN, Asesoría Técnica Parlamentaria (mar-2022), *Evolución del Índice de precios de materiales de la construcción: actualización a febrero de 2022*: https://obtienearchivo.bcn.cl/obtienearchivo?id=repositorio/10221/33054/2/BCN_materiales_de_la_construccion_actualizcion_f.pdf
- BCN (nov-2022), *actualización a septiembre de 2022*: https://obtienearchivo.bcn.cl/obtienearchivo?id=repositorio/10221/33742/1/BCN_materiales_de_la_construccion_actualizcion_a_septiembre_de_2022_final_.pdf
- Diario Financiero (9-dic-2021), alzas de materiales según la CChC: https://www.df.cl/empresas/construccion/gremio-de-la-construccion-alerta-que-materiales-no-paran-de-subir-de
- Diario Financiero (25-ago-2022), MOP y reajuste polinómico: https://www.df.cl/empresas/industria/ministro-garcia-del-mop-y-reajuste-polinomico-de-contratos-es-una
- Ministerio de Hacienda (15-nov-2022), reajuste de contratos MOP: https://www.hacienda.cl/noticias-y-eventos/noticias/hacienda-mop-reajuste-contratos
- Diario Financiero (23-mar-2023), reajuste excepcional fuera del MOP: https://www.df.cl/empresas/construccion/hacienda-alista-reajuste-excepcional-para-contratos-de-obras-publicas-no
- INE, Índice de Precios de Productor: https://www.ine.gob.cl/estadisticas/economia/indices-de-precio-e-inflacion/indice-de-precios-de-productor

---

<a id="parte-9"></a>

## 9. Por qué queda corto el presupuesto

*Fuente: `mop-sobreprecio/salida/v2/causas_desfase.md`*


18-dic-2026. Licitaciones de obra MOP tipo O1 («Licitación Pública MOP»), publicadas en 2019 a 2024, adjudicadas o desiertas, con 2 o más ofertas: 2.727. Fuente: descargas de licitaciones de ChileCompra. Código: `scripts/causas_desfase.py` (`python3 -I causas_desfase.py ../salida O1`). Salidas: `causas_*_O1.csv`, `causas_log_O1.txt`. La versión con todos los tipos de licitación está en los archivos sin `_O1`.

### Medida

**Brecha = mediana de las ofertas / presupuesto oficial (`MontoEstimado`).** Es el precio que pide el mercado frente a lo que calculó el MOP. Se usa la mediana y no la oferta más baja, para que una oferta temeraria no la distorsione. Con la oferta más baja, los resultados van en la misma dirección.

- Mediana: **1,069**, es decir, el mercado pide 7% más que el presupuesto.
- En el 64% de las licitaciones la mediana de ofertas supera el presupuesto, y en el 26% lo supera en más de 20%.
- Dispersión: p10 0,84, p25 0,94, p75 1,21, p90 1,39.

Por qué solo O1: en las otras licitaciones (LE, LP y demás), las ofertas parecen ir sin IVA y el presupuesto con IVA. En 373 de 1.264 hay alguna oferta justo en 0,84 del presupuesto, y la brecha mediana queda en 0,80. Mezclarlas fabricaba falsos efectos. En O1 esto pasa en 146 de 2.727.

### Resultado: cuánto pesa cada causa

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

### Lectura: por qué ocurre

1. **El presupuesto no siguió al nuevo nivel de precios.** Entre 2019 y 2021 la brecha extra es de 3% a 5%. Desde 2022 salta a 15-20% y no vuelve, aunque los materiales bajaron 2,9% en 2023: siguen 44% sobre diciembre de 2020. Que en 2024 siga en +14-16% sugiere que las bases de precios con que se calculan los presupuestos no se actualizaron al nivel posterior a 2021. Esto es inferencia y habría que confirmarlo con las bases de cálculo del MOP.
2. **La mayor parte del desfase es error de estimación de cada proyecto.** Las causas sistemáticas explican un cuarto de la variación. El resto, ±21% típico, es propio de cada licitación: cubicaciones, diseño, condiciones del sitio y precios unitarios particulares. Ninguna corrección general (un índice) lo elimina. Hace falta revisar cada presupuesto contra obras parecidas.
3. **Hay unidades que presupuestan sistemáticamente bajo** (correlación 0,50 entre periodos). Es un problema de práctica o de capacidad técnica de la unidad, no de mala suerte.
4. **Las obras especializadas quedan más cortas.** Puentes (+10%) y agua potable rural (+13%) usan más hormigón y acero, y tienen pocas obras comparables.
5. **Parte de la brecha es poca competencia, no mal presupuesto.** Con 6 o más ofertas, el mercado pide 11% menos que con 2. Ojo: la causalidad puede ir al revés, porque un presupuesto bajo espanta oferentes. Esta cifra no separa las dos cosas.

### Límites

- La brecha compara contra ofertas, no contra el costo real de ejecución.
- ChileCompra no publica la fecha ni las bases de precio con que se calculó cada presupuesto. Con eso, H1 se mediría directamente.
- El tipo de obra sale de palabras del nombre (clasificación aproximada); «otro» tiene 440 licitaciones.
- Los intervalos de confianza son de mínimos cuadrados ordinarios, sin ajuste por agrupamiento: son referencia.

---

<a id="parte-10"></a>

## 10. ¿Quién pagó el alza?

*Fuente: `mop-sobreprecio/salida/v2/quien_pago.md`*


18-dic-2026. Cruza las licitaciones de obra MOP tipo O1 en Mercado Público (2019 a 2024) con la información pública sobre los reajustes. Cada fila dice si la cifra está medida, si viene de prensa o de gobierno, o si falta.

### Por caso

| Caso | Quién pagó | Cuánto | Fuente | Calidad del dato |
| --- | --- | --- | --- | --- |
| **1. Contratos adjudicados sobre el presupuesto** | **MOP**, al adjudicar | $726 mil millones sobre el presupuesto en 2019-2024, solo en las licitaciones que lo superan. Por año: 28 (2019), 67, 96, 123, **230 (2023)**, 182 (2024) | Este análisis | Medido |
| **2. Relicitaciones por desierta** (presupuesto bajo) | **MOP**, y la sociedad paga el atraso | 1,245 veces el primer presupuesto (mediana, 29 proyectos), unos $7 mil millones extra, con una mediana de 316 días | Este análisis | Medido, pocos casos |
| **3. Reajuste excepcional retroactivo** (contratos vigentes, estados de pago desde sep-2021) | **MOP** | 430 contratos y más de $83 mil millones a feb-2023. Potencial: 1.423 contratos de 436 empresas, unos US$380 millones previstos en el presupuesto 2022 | Hacienda (15-nov-2022); DF (23-mar-2023) | Oficial o prensa; cifra final no publicada |
| **4. Contratos nuevos con reajuste polinómico** (desde ago-2022, plazo mayor a 6 meses) | **MOP**, durante la ejecución | Sin cifra pública | DF (25-ago-2022) | Falta: pedir al MOP |
| **5. Alza ocurrida antes de sep-2021 en contratos en ejecución** | **Empresa**: el reajuste retroactivo no la cubre | Base expuesta: 882 contratos O1 adjudicados entre jul-2019 y ago-2021, por $1.062 mil millones. La parte absorbida no se puede calcular sin la serie mensual del INE y los estados de pago | Este análisis + Hacienda | Exposición medida; monto no |
| **6. Contratos que no se acogieron al reajuste, o con alzas sobre lo que cubre la fórmula** | **Empresa** | Sin cifra. Fuera del MOP (Salud, Vivienda), el reajuste excepcional tuvo un tope de 20% del monto del proyecto: lo que pasó de ese tope fue de la empresa | DF (23-mar-2023) | Falta |
| **7. Obras abandonadas** | **Los dos.** La empresa pierde garantías y en algunos casos quiebra (no verificado). El MOP paga dos veces | El saldo de obra se adjudicó a 1,07 veces el contrato original completo (mediana, 15 obras), unos 22 meses después | Este análisis | Medido, pocos casos; quiebras sin verificar |

### Lectura

1. **El primer golpe lo absorbieron las empresas.** Los materiales empezaron a subir en enero de 2021. El reajuste retroactivo solo cubrió estados de pago desde septiembre de 2021, y se anunció en noviembre de 2022. Entre medio, los contratos adjudicados con precios de 2019 y 2020 (882 contratos, $1,06 billones) se ejecutaron con costos que subían cerca de 30% al año. Coincide con el momento de los abandonos: 18 de los 27 originales con término detectado se adjudicaron entre 2019 y 2021.
2. **Desde 2022 el costo pasó al MOP.** El MOP paga por tres vías:
   - Adjudica más caro: $230 mil millones sobre el presupuesto solo en 2023.
   - Reajusta los contratos vigentes: más de $83 mil millones a febrero de 2023.
   - Incluye el reajuste polinómico en los contratos nuevos, sin cifra pública.
3. **En los abandonos pierden los dos, y el Estado paga más que si hubiera presupuestado bien desde el inicio.**

**Lo que se sabe en pesos:** el MOP pagó al menos unos $810 mil millones identificables entre 2019 y 2024 (726 al adjudicar más 83 de reajuste retroactivo a feb-2023). Lo que absorbieron las empresas no tiene cifra pública.

### Qué falta para cerrar la cuenta

- Al MOP o a la DGOP, por Transparencia: monto final pagado por el reajuste retroactivo y por el reajuste polinómico, por contrato.
- Estados de pago y modificaciones de contrato por contrato (aumentos de obra). ChileCompra no los publica.
- La serie mensual del INE de materiales para obras civiles, para estimar lo absorbido por las empresas entre la adjudicación y septiembre de 2021.
- La revisión de los RUT de las obras abandonadas en el Boletín Concursal.

### Fuentes

- Ministerio de Hacienda (15-nov-2022): https://www.hacienda.cl/noticias-y-eventos/noticias/hacienda-mop-reajuste-contratos
- Diario Financiero (25-ago-2022): https://www.df.cl/empresas/industria/ministro-garcia-del-mop-y-reajuste-polinomico-de-contratos-es-una
- Diario Financiero (23-mar-2023): https://www.df.cl/empresas/construccion/hacienda-alista-reajuste-excepcional-para-contratos-de-obras-publicas-no
- Licitaciones y ofertas: descargas de ChileCompra; cálculo en `salida/v2/` y `salida/llm/`.

---

<a id="parte-11"></a>

## 11. Cuando el MOP pagó más, ¿las obras se terminaron?

*Fuente: `mop-sobreprecio/salida/v2/termino_cuando_mop_paga_mas.md`*


18-dic-2026. Obras MOP adjudicadas en Mercado Público entre ene-2019 y dic-2023 con razón calculable (3.385). Fuente: descargas de licitaciones de ChileCompra. Término = el MOP publicó una licitación de «terminación» de la misma obra (cruce por nombre con revisión del modelo local, variante consenso).

### Qué se puede observar y qué no

- ChileCompra **no publica si una obra se terminó** (recepción, estados de pago). Lo único observable es el abandono que dejó una licitación de terminación con nombre reconocible.
- Por eso, en este informe «se terminó» significa **«no aparece abandonada»**. Una obra puede estar atrasada, con contrato modificado, o haberse terminado con un trato directo que no aparece en estas descargas.
- Para comparar con el mismo plazo, se cuenta solo el término detectado **dentro de 24 meses** desde la adjudicación. Toda la cohorte tiene al menos 24 meses de seguimiento, hasta dic-2025. Es una cifra parcial: de los 24 términos detectados, 11 llegaron después de 24 meses (mediana de unos 650 días).

### Resultado 1: por cuánto pagó el MOP sobre el presupuesto

Término detectado en 24 meses, todos los períodos:

| Adjudicado / presupuesto | Obras | Con término | Tasa |
| --- | --- | --- | --- |
| Bajo 1 | 2.499 | 6 | 0,24% |
| 1 a 1,2 | 563 | 6 | **1,07%** |
| Sobre 1,2 | 323 | 1 | 0,31% |

El riesgo no crece con lo que pagó el MOP. Las obras adjudicadas entre 1 y 1,2 tienen la tasa más alta. Una lectura posible, no probada: entre 1 y 1,2 el MOP completó solo una parte de lo que pedía el mercado, y sobre 1,2 pagó un precio más cercano al real. Con 13 eventos, la diferencia no es concluyente.

### Resultado 2: antes y después de que el MOP empezara a pagar el alza

| Período de adjudicación | Obras | Término en 24 meses | Tasa |
| --- | --- | --- | --- |
| A. ene-2019 a ago-2021 (antes de cualquier reajuste) | 1.585 | 7 | 0,44% |
| B. sep-2021 a jul-2022 (en pleno alza, sin reajuste en contratos nuevos) | 817 | 5 | **0,61%** |
| C. ago-2022 a dic-2023 (con reajuste polinómico y adjudicación con más plata) | 983 | **1** | **0,10%** |

- Con la tasa del período A, el C habría tenido unos 4,3 términos. Tuvo 1. Hay 7% de probabilidad de que eso pase por azar.
- Odds ratio de C frente a A: 0,23 (IC95% de 0,03 a 1,87). Es referencial.
- Ninguna de las 147 obras del período C adjudicadas más de 20% sobre el presupuesto tiene término detectado en 24 meses.

### Resultado 3: relicitaciones en que el MOP subió el presupuesto

Hay 101 proyectos relicitados que se adjudicaron con un presupuesto mayor al del primer llamado. **Ninguno** tiene término detectado.

### Lectura

- **No hay señal de que pagar más haya llevado a abandonos.** Al contrario: desde que el MOP empezó a pagar el alza (adjudicando sobre el presupuesto y con reajuste polinómico desde ago-2022), el abandono detectado en 24 meses cayó de 0,44-0,61% a 0,10%. Las relicitaciones con presupuesto subido no tienen abandonos.
- Esto apoya la hipótesis de la cadena: cuando el precio del contrato se acerca al costo real, la obra no se cae. El abandono se concentró en contratos adjudicados con precios de antes del alza, o en pleno alza sin reajuste.
- **Advertencias:**
  - Son 13 eventos en 24 meses. La caída es sugerente (p = 0,07), no concluyente.
  - En el período C coinciden varias cosas que no se pueden separar: el reajuste, adjudicar con más plata y que los materiales dejaron de subir en 2023.
  - «No abandonada» no es lo mismo que «terminada a tiempo y en presupuesto».

### Para confirmarlo

- Al MOP o a la DGOP, por Transparencia: estado de cada contrato (en ejecución, recepcionado, terminado anticipadamente), con fecha y monto final. Así se reemplaza el cruce por nombre.
- Base de la Contraloría de término de contratos (solicitud CIC N°17).

---

<a id="parte-12"></a>

## 12. La propuesta: arnés de presupuesto y riesgo

*Fuente: `arnes-presupuesto.md`*


18-dic-2026. Propuesta para el Hack CChC 2026, basada en lo medido en `mop-sobreprecio/salida/v2/impacto_presupuesto.md`.

### El problema que ataca

Un presupuesto oficial desactualizado arrastra una cadena de efectos: desierta, relicitación, adjudicación con más plata, ejecución con precio ajustado y abandono. En obras MOP de 2019 a 2024:
- Una licitación con la oferta más baja más de 20% sobre el presupuesto queda desierta en 28% de los casos, contra 6% cuando el presupuesto alcanza.
- Adjudicar más de 20% sobre el presupuesto toma 4 a 5 meses más.
- Al relicitar, se termina pagando unas 1,25 veces el primer presupuesto.

### Dos usuarios, un mismo motor

| | Ofertante (constructora) | Estado (MOP u otro mandante) |
| --- | --- | --- |
| Pregunta | ¿Vale la pena ofertar? ¿Qué riesgo arrastra esta obra? | ¿Mi presupuesto está al día? ¿Va a quedar desierta? |
| Entrada | Código de la licitación | Presupuesto, fecha de cálculo y partidas principales |
| Salida | Precio esperado de mercado, probabilidad de desierta, competencia esperada, riesgo de ejecución y escenario de alza de costos | Presupuesto actualizado a hoy, brecha frente a obras parecidas y riesgo de desierta y de atraso si se publica así |

### Módulos

1. **Extracción automática**
   - Licitaciones y ofertas de ChileCompra: descargas mensuales, ya automatizadas en `mop-sobreprecio/scripts/`.
   - Bases y presupuesto oficial de cada licitación: los PDF adjuntos se leerían con un modelo local, para obtener partidas, plazo, tipo de contrato y reajuste.
   - Índices de costos: candidatos a verificar son el índice de precios de materiales e insumos de construcción del INE y el índice de costo de edificación de la CChC.

2. **Actualización del presupuesto (Estado)**
   - Llevar el presupuesto de la fecha en que se calculó a hoy con los índices, por partida si hay desglose y global si no.
   - Prueba de estrés: aplicar el alza de materiales en el peor año reciente durante el plazo de ejecución, y medir cuánto se come el margen, sobre todo en suma alzada sin reajuste.

3. **Precio de referencia por obras parecidas**
   - Razón adjudicado / estimado de obras recientes de la misma dirección, región, tipo y tamaño.
   - Da la «brecha esperada», el insumo de los módulos de riesgo.

4. **Predicción de riesgo**
   - Desierta: según la brecha esperada (tabla de 6 tramos, 5.052 licitaciones). **Base sólida.**
   - Días hasta adjudicar: según tamaño y brecha. **Base sólida.**
   - Término anticipado: tamaño, brecha y dirección. **Exploratorio**: unas 20 obras con término detectado. Hoy se puede mostrar como señal, no como probabilidad.
   - Quiebra: **sin base** hasta tener la base de la Contraloría (CIC N°17) y el Boletín Concursal.

5. **Semáforo y explicación:** una página por licitación con los números, de dónde salen y su grado de confianza.

### Qué hay hoy y qué falta

| Pieza | Estado |
| --- | --- |
| Descarga y extracción de ChileCompra (2015 a 2025) | Hecha |
| Tablas de riesgo de desierta y de atraso (MOP) | Hechas |
| Modelo de término anticipado | Exploratorio |
| Lectura automática de bases (PDF) | Por hacer: la API de Mercado Público requiere ticket |
| Índices de costos | Por descargar y verificar |
| Sobrecosto de obras terminadas (aumentos y modificaciones de contrato) | Sin datos públicos: pedir al MOP o a la Contraloría |
| Municipios y otros mandantes | Datos descargados; tablas por hacer |

### Límites que hay que decir en el pitch

- El presupuesto que publica ChileCompra está redondeado en el 30% de las obras, y a veces mezcla valores con y sin IVA.
- El término anticipado y la quiebra no se pueden predecir todavía con confianza. La herramienta se sostiene hoy por desierta, atraso y sobrecosto al relicitar.

---

<a id="parte-13"></a>

## 13. Revisión crítica de los informes previos

*Fuente: `instrucciones-mejora-informe.md`*


Archivo a corregir: `por-que-no-se-ejecutan-obras-publicas.md`

Las instrucciones están ordenadas por prioridad. Las de la Parte A son errores que hay que corregir antes de mostrar el informe a cualquiera. Las de la Parte B cambian la estructura. Las de la Parte C agregan contenido. La Parte D es para conseguir datos.

Regla general para todo el informe: cada cifra debe decir qué cuenta (licitaciones, obras, contratos, ofertas o empresas), de qué periodo y de qué fuente. Si una cifra no dice las tres cosas, se corrige o se saca.

---

### Parte A. Errores que hay que corregir ya

#### A1. Corregir la cifra de desiertas de 2020 y 2021 (sección 1, tabla FNE)

El texto dice: «En 2022 las desiertas subieron a 45,0% (149 de 331) desde 31,6% en 2020 y 2021. La diferencia es de 13,4 puntos (IC95% 7,1 a 19,7)».

Las cuentas no cierran:

- Total 2020 a 2022: 387 desiertas de 1.186 licitaciones.
- 2022: 149 de 331.
- Entonces 2020 y 2021: 387 − 149 = 238 desiertas, de 1.186 − 331 = 855 licitaciones. Eso es 27,8%, no 31,6%.
- La diferencia es 45,0 − 27,8 = 17,2 puntos, no 13,4.

Qué hacer:

1. Volver al PDF de la FNE (NC-482-20) y revisar las cifras por año.
2. Si el PDF confirma 1.186 y 387 en total, reemplazar por: «En 2022 las desiertas subieron a 45,0% (149 de 331) desde 27,8% en 2020 y 2021 (238 de 855), una diferencia de 17,2 puntos».
3. Si el PDF da otra cifra, corregir el total de la tabla para que todo cuadre.
4. Borrar el intervalo de confianza de esa diferencia (ver A2).

#### A2. Sacar los intervalos de confianza de los datos que son censos

Las 1.186 licitaciones son todas las licitaciones LR municipales del periodo, no una muestra. Ponerles un intervalo de confianza no tiene sentido y da una precisión que no existe.

Qué hacer:

1. Borrar la frase «Intervalos de confianza de 95% calculados por nosotros (Wilson)» y los intervalos entre paréntesis de la tabla FNE.
2. Mantener el intervalo solo donde haya una muestra de verdad. En «9 de 93 con más de un llamado» (sección 4) se puede dejar, pero agregando de dónde salen las 93 obras y cómo se eligieron.

#### A3. Resolver el choque entre 2,8 y 3,8 ofertas admisibles

- La Etapa 2 dice: municipios LR, 2,8 ofertas admisibles en promedio (FNE 2023).
- La sección 4 dice: «El 3,8 coincide con el promedio de ofertas admisibles de ChileCompra en municipios LR (2017 a 2022)».

Las dos cifras miden lo mismo y no pueden ser ciertas a la vez. Probablemente una es de ofertas recibidas y la otra de ofertas admisibles.

Qué hacer:

1. Revisar en el PDF de la FNE cuál es cuál.
2. Escribir siempre «ofertas recibidas» u «ofertas admisibles», nunca «ofertas» a secas.
3. En la Etapa 2 también aparece «4,4 ofertas aceptadas en la Región Metropolitana». Cambiar «aceptadas» por el término que use la FNE.

#### A4. Corregir el rango de desiertas del MOP en el resumen

El resumen dice «entre 7% y 14% de las licitaciones quedó desierta cada año», pero la tabla del MOP muestra 5% en 2019.

Qué hacer: escribir «entre 5% y 14% cada año entre 2018 y 2024» o precisar los años del rango.

#### A5. Corregir la conclusión sobre quiebras

El informe dice que las quiebras explican «una parte de los abandonos, no todos» y pone el factor 4 en evidencia «Media». Con sus propias cifras:

- 2022: 6 empresas en liquidación afectaron 47 contratos MOP.
- Primer semestre de 2023: 5 empresas dejaron 36 obras.
- Total: unos 83 contratos, frente a 163 contratos MOP abandonados entre 2021 y julio de 2023.

Eso es cerca de la mitad, aunque los periodos no calzan exacto.

Qué hacer:

1. Agregar ese cálculo como INFERIDO, explicando que los periodos no son idénticos.
2. Cambiar la frase por algo como: «Con las cifras disponibles, las quiebras explicarían cerca de la mitad de los abandonos de contratos MOP entre 2021 y 2023. Lo que pesa es el número de contratos por empresa, no el número de empresas quebradas».
3. Subir la evidencia del factor 4 a «Media-alta» en el MOP.

#### A6. Rehacer el ejemplo de las garantías (Etapa 5)

El ejemplo dice: si falta la mitad de la obra y los costos subieron 35%, terminarla cuesta 17,5 puntos más. Eso mezcla inflación con costo del abandono. Si el contrato tiene reajuste polinómico, el Estado paga el alza de costos aunque nadie abandone la obra.

Qué hacer:

1. Separar el costo del abandono en dos partes:
   - Inflación: la habría pagado igual el reajuste, si el contrato lo tenía.
   - Costo propio del abandono: volver a movilizar la faena, rehacer trabajos mal hechos, el recargo que cobran las constructoras por terminar la obra de otro, el deterioro de lo construido mientras estuvo parado y el costo del tiempo perdido.
2. Decir que la comparación con las garantías solo tiene sentido contra la segunda parte.
3. En el caso Tapusa (+27%), aclarar si incluye o no la inflación desde la adjudicación original.

#### A7. Aclarar unidades mal combinadas

- El 0,49% divide 812 procesos por 166.786 obras. Cambiar a: «812 procesos con término anticipado, frente a 166.786 obras registradas (no son la misma unidad: una obra puede tener más de un proceso)».
- «Recontratadas a más de 50% sobre el original»: aclarar si se compara con el monto del contrato original o con el saldo que faltaba ejecutar.
- «9,2% de contratos MOP modificados en un año» y «66% de contratos modificados en su vida»: decir explícitamente que uno es un flujo de un año y el otro cuenta toda la vida del contrato, y que no se comparan.

#### A8. No atribuirle a la Contraloría lo que no se sabe

En el Hospital de Linares, los 26 meses van del término (30-sep-2024) a la toma de razón (nov-2026). No se sabe cuándo el Servicio de Salud envió el término a la Contraloría ni si fue devuelto y reingresado.

Qué hacer: escribir «pasaron 26 meses entre el término y la toma de razón; no sabemos cuánto de eso fue trámite en la Contraloría y cuánto preparación del Servicio de Salud».

#### A9. Revisar el caso del Puente Bicentenario

El Puente Bicentenario de Concepción se habría habilitado años antes de 2022. Confirmar qué contrato exacto tenía CVV (probablemente obras de conexión o accesos) y corregir la fila de la tabla de casos.

---

### Parte B. Cambios de estructura

#### B1. Definir qué significa «no se ejecuta» al principio

Agregar una sección 0, antes del resumen, que defina los resultados posibles de una obra:

1. Nunca se licita (se queda en diseño o esperando la RS).
2. Se licita y queda desierta o se revoca.
3. Se adjudica, pero no se firma el contrato.
4. Se firma y se abandona o termina anticipadamente.
5. Se termina, pero tarde o sobre el presupuesto.
6. Se termina, pero no entra en operación.

Después, indicar en cada sección a cuál de estos resultados se refiere cada cifra.

#### B2. Separar los dos embudos

El informe mezcla dos fallas que tienen soluciones opuestas:

- **No se contrata:** el presupuesto queda corto o hay pocos oferentes, y la licitación queda desierta. Se arregla subiendo el presupuesto o atrayendo más oferentes.
- **Se contrata mal:** alguien gana con una oferta bajo el costo o sin capacidad financiera, y abandona. Se arregla filtrando mejor al adjudicar.

Qué hacer:

1. Reescribir el resumen en dos bloques, uno por cada embudo.
2. Ubicar cada factor del ranking en uno de los dos embudos (o en ambos, diciendo cómo actúa en cada uno).
3. Quitar del resumen la frase «La falla empieza antes de licitar» como conclusión general. Reemplazarla por: «En el embudo de no contratar, la falla empieza antes de licitar; en el de contratar mal, empieza al adjudicar».

#### B3. Usar el proyecto como unidad, no la licitación

El 32,6% de desiertas cuenta licitaciones. Una obra que queda desierta en el primer llamado y se adjudica en el segundo no es una obra que no se hizo: es una obra atrasada.

Qué hacer:

1. Agregar una advertencia en la sección 1: «Estas cifras cuentan licitaciones, no obras. No dicen cuántas obras dejaron de hacerse».
2. Cuando se tengan los datos de ChileCompra (Parte D), agrupar por código BIP o por nombre de proyecto y calcular: cuántos proyectos se adjudicaron al primer llamado, cuántos al segundo o tercero, y cuántos nunca.

#### B4. Rehacer el ranking con dos columnas separadas

Hoy el ranking ordena por «peso de la evidencia», o sea por cuánto se sabe de cada factor, no por cuánto pesa.

Qué hacer:

1. Reemplazar la columna «Evidencia» por dos columnas:
   - **Certeza del dato:** alta, media o baja, según la calidad de las fuentes.
   - **Peso estimado:** cuántos casos y cuánta plata explica, aunque sea una estimación gruesa.
2. Ordenar por peso estimado, no por certeza.
3. Agregar una nota: «Que un factor tenga poca certeza no significa que pese poco. Los atrasos de pago tienen pocos conteos, pero en el sector son de las causas más citadas de insolvencia de contratistas medianos».

#### B5. Ponderar por monto, no solo por cantidad

De las obras sin recontratar del CIC N°17:

- 3 obras del Servicio de Salud Metropolitano Sur suman cerca del 27% del monto total.
- 67 obras de JUNJI suman cerca del 5%.

Qué hacer:

1. Agregar a la tabla de la Etapa 5 una columna con el porcentaje del monto total.
2. Agregar un párrafo que diga que, contando casos, el problema son los jardines infantiles, y contando plata, los hospitales, y que las soluciones para cada uno son distintas.

#### B6. Agregar un punto de comparación

Sin referencia no se puede decir si las cifras son altas o bajas.

Qué hacer:

1. Buscar tasas de término anticipado o de incumplimiento de contratos de obra en otros países (por ejemplo, Estados Unidos con los datos de performance bonds de la FHWA, España, Colombia).
2. Si no se encuentra nada comparable, decirlo explícitamente: «No encontramos una tasa comparable de otro país, así que no podemos decir si 0,49% es alto o bajo».
3. Agregar al resumen lo que las cifras también muestran: el 99,5% de las obras registradas no terminó anticipadamente y las desiertas del MOP bajaron a 7% en 2024.

#### B7. No presentar coincidencias como causas

El alza de desiertas en 2022 coincide con el alza de costos, pero también con la tasa de política monetaria en 11,25% (más cara la plata para capital de trabajo), con la quiebra de CVV y con el primer año completo de las nuevas alcaldías.

Qué hacer:

1. En la sección 1, listar estas otras explicaciones posibles.
2. En el resumen, cambiar «La falla empieza antes de licitar» por una frase que hable de coincidencia, no de causa.
3. Si se consiguen los datos de ChileCompra, comparar licitaciones con presupuesto actualizado contra licitaciones con presupuesto antiguo dentro del mismo año.

#### B8. Plantear la tensión entre competencia y solvencia

El factor 3 pide más competencia (precio con más peso, menos exigencias de experiencia). El factor 4 culpa a constructoras débiles o mal elegidas. Más peso al precio con menos filtros favorece las ofertas temerarias.

Qué hacer:

1. Agregar una sección nueva, «La tensión entre competencia y solvencia», después del ranking.
2. Explicar el resultado de Decarolis: adjudicar al precio más bajo aumenta las renegociaciones y los incumplimientos. Agregar la referencia completa a la lista de fuentes (Decarolis, 2014, American Economic Journal: Applied Economics, «Awarding Price, Contract Performance, and Bids Screening»). Leer el paper entero antes de citarlo.
3. Proponer una posición. Por ejemplo: más competencia por precio, pero con revisión obligatoria de ofertas anormalmente bajas (el DS 661, art. 61 ya lo permite) y un tope de contratos simultáneos según la capacidad de la empresa.
4. Explicar que subir las garantías para cubrir el costo de terminar la obra deja fuera a las pymes y reduce la competencia en regiones.

---

### Parte C. Contenido que falta

Agregar cada punto en la etapa que corresponde. Si no hay datos, ponerlo igual, marcado SIN DATOS, para que se vea que existe.

#### C1. Tipo de contrato (Etapas 1 y 4)

Explicar la diferencia entre suma alzada y serie de precios unitarios. Con suma alzada, el error de diseño lo paga el contratista; con precios unitarios, lo paga el Estado. Suma alzada con diseño deficiente, común en municipios, lleva casi directo al abandono. Es el puente entre el factor 2 (diseño) y el factor 4 (constructora).

Dato a buscar: qué porcentaje de las licitaciones municipales y de JUNJI usa suma alzada.

#### C2. Terreno y permisos (Etapas 1 y 4)

Agregar como causas de paralización:

- Expropiaciones pendientes.
- Traslado de redes de servicios (agua, luz, gas, telecomunicaciones).
- Hallazgos arqueológicos ante el Consejo de Monumentos Nacionales.
- Mecánica de suelos insuficiente.
- Evaluación ambiental.
- Consulta indígena.
- Permisos de la Dirección de Obras Municipales.

#### C3. Obra terminada no es obra en operación (nueva Etapa 7)

Agregar una etapa al final: recepción de la obra, empalme eléctrico, factibilidad sanitaria, autorización sanitaria, equipamiento y personal. Muchos CESFAM, jardines y hospitales están construidos pero no funcionan. Buscar casos en prensa.

#### C4. Capacidad de la constructora frente a su cartera (Etapa 3)

CVV tenía 18 contratos MOP al quebrar. Preguntas a responder:

- ¿Cómo controla el registro de contratistas del MOP la capacidad económica disponible de cada empresa?
- ¿Por qué no frenó a CVV?
- Los municipios no tienen registro propio: ¿qué revisan al adjudicar?

#### C5. Ofertar bajo a propósito (Etapa 3)

Agregar la práctica de ofertar bajo el costo para ganar y recuperar la diferencia con modificaciones de contrato y reclamos. Buscar evidencia: comparar el descuento de la oferta ganadora con las modificaciones posteriores del mismo contrato.

#### C6. Reglas de cada fondo (Etapas 1 y 6)

El caso Plaza Perú muestra que las reglas de Subdere impiden el trato directo para terminar una obra. Revisar las reglas de FRIL, PMU y FNDR sobre:

- Si se puede subir el presupuesto y con qué trámite.
- Si se puede contratar por trato directo el saldo de una obra terminada anticipadamente.

Esto es estructural, no una anécdota.

#### C7. Capacidad del mandante (Etapa 4)

Agregar: ciclo presupuestario anual y arrastres, rotación de inspectores técnicos (ITO), y cuántos profesionales técnicos tienen las SECPLAN municipales.

#### C8. Definir el alcance

Decir explícitamente qué incluye el informe: ¿concesiones? ¿vivienda SERVIU? ¿obras sanitarias? ¿hospitales del Minsal? Si algo queda fuera, decirlo y explicar por qué.

#### C9. Causas del lado de la constructora

El trabajo es para la CChC. Para que no se lea como sesgado, el informe tiene que tratar con el mismo cuidado las causas del lado del Estado (presupuesto, pagos, trámites) y las del lado del contratista (ofertar bajo, sobreextensión, mala gestión de obra).

---

### Parte D. Fuentes y datos

#### D1. Marcar qué fuente se leyó y cuál no

En la sección 7, agregar a cada fuente una marca:

- **Leída entera.**
- **Leída por prensa:** se conoce lo que dice la prensa, no el documento.
- **No leída:** se cita pero no se pudo abrir.

Por ejemplo, la noticia de contraloria.cl sobre el CIC N°17 no se pudo abrir: hay que marcarla como no leída.

#### D2. Usar Riveros y otros (2022)

«Critical factors influencing early contract termination in public» (Buildings 12(5):614) trata justamente del término anticipado en jardines JUNJI. Está en la lista de fuentes pero no se usa en el texto.

Qué hacer: descargar el PDF, leerlo entero y agregar sus hallazgos a la Etapa 5 y al ranking.

#### D3. Usar o sacar las fuentes que no se usan

El informe del BID (DIA 2018) y Decarolis se citan sin usar su contenido. Leerlos y usarlos, o sacarlos.

#### D4. Bajar el peso de VigIA y de Brasil y Perú

- VigIA (AUC 0,94): agregar que en Chile no existe la variable que el modelo predice (no hay avance físico ni causa de término abiertos), así que no se puede replicar todavía. Agregar que un AUC tan alto suele indicar que se filtró información del resultado al entrenamiento.
- Brasil y Perú: agregar que tienen otras instituciones y que el 47% del TCU viene de una muestra de obras federales brasileñas.

#### D5. Decir que los casos no son una muestra

5 de los 7 casos son del Biobío, probablemente porque la prensa regional los cubrió. Agregar esa advertencia sobre la tabla de casos, o buscar casos de otras regiones.

#### D6. Pedir la base del CIC N°17 por Ley de Transparencia

Es el dato que más cambiaría el informe. Pedirlo hoy: el plazo legal es de 20 días hábiles, prorrogables por 10.

Qué pedir: los 812 procesos con ID de Mercado Público, servicio, región, monto original, fecha de adjudicación, fecha de término, causa del término, RUT de la empresa, porcentaje de avance al término, y si se recontrató (con ID, monto y fecha del nuevo proceso).

#### D7. Descargar los datos de ChileCompra desde otro computador

Desde datos-abiertos.chilecompra.cl o la publicación OCDS en data.open-contracting.org. Con ellos se puede:

- Calcular el embudo propio por organismo, región y tamaño.
- Agrupar por proyecto en vez de por licitación (B3).
- Separar las obras «para terminar» (filtro por término, terminación, saldo de obra, continuación).
- Calcular el descuento de la oferta ganadora sobre el presupuesto.

#### D8. Cruzar con el Boletín Concursal

Cruzar el RUT de cada constructora adjudicada con el Boletín Concursal y con su cartera de contratos vigentes. Mide qué parte de los abandonos viene de quiebras y cuántos contratos tenía cada empresa al quebrar.

---

### Parte E. Los agentes del hackathon

La columna «Dónde actuaría un agente» supone que el problema es falta de información. En la mayoría de los casos el problema es legal, financiero o institucional:

- Una alerta de «presupuesto corto» no sube el presupuesto, que depende de la RS y del fondo.
- Una alerta no acorta 26 meses de toma de razón.
- Una alerta no levanta la suspensión judicial del cobro de garantías en una quiebra.

Qué hacer:

1. Para cada agente, escribir qué decisión cambia y quién la toma. Si nadie puede actuar con la alerta, sacar el agente.
2. Priorizar los agentes que generan el dato que falta:
   - Seguir cada término anticipado hasta su recontratación.
   - Cruzar el RUT de la constructora adjudicada con el Boletín Concursal y su cartera vigente antes de adjudicar.
   - Detectar las obras «para terminar» en Mercado Público y avisar a constructoras habilitadas.
3. Para cualquier agente que prediga riesgo, decir de dónde sale la variable que predice. Si no existe, decirlo.

---

### Lista final de revisión

Antes de dar el informe por terminado, revisar:

- [ ] Todas las cuentas cuadran (sumas, porcentajes, diferencias).
- [ ] Ninguna cifra dice solo «ofertas»: dice recibidas o admisibles.
- [ ] Cada cifra dice qué cuenta, de qué periodo y de qué fuente.
- [ ] No hay intervalos de confianza sobre censos.
- [ ] El resumen no dice nada que el cuerpo no respalde.
- [ ] El ranking está ordenado por peso, con la certeza en otra columna.
- [ ] Cada fuente está marcada como leída, leída por prensa o no leída.
- [ ] La tensión entre competencia y solvencia está planteada y tiene una posición.
- [ ] Cada agente dice qué decisión cambia y quién la toma.
- [ ] La solicitud de Transparencia del CIC N°17 está enviada.
