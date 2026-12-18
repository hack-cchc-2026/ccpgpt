# MOP: sobreprecio y término anticipado, versión 2 del cruce

18-dic-2026. Fuente: descargas mensuales de licitaciones de ChileCompra (`lic-da`), 84 archivos de 2019-1 a 2025-12. Cuenta licitaciones de obra del MOP: `NombreOrganismo` que empieza con «MINISTERIO DE OBRAS PUBLICAS» y `Obras` = 2 o UNSPSC 72. Código: `scripts/cruce_v2.py`. Reemplaza los pasos 4 a 6 de `salida/resumen.md`; los pasos 1 a 3 no cambian.

## Respuesta corta

Sigue sin poder afirmarse. Con un cruce más limpio, la tasa de término es 0,56% en las adjudicadas sobre 1,2 y 0,31% en las adjudicadas bajo el presupuesto. La odds ratio es 1,8, con IC95% de 0,49 a 6,5. Son 3 y 10 casos. La odds ratio bajó de 3,6 (versión 1) a 1,8 al sacar los pares falsos y sumar casos reales.

## Qué cambió en el cruce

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

## Resultado (paso 5, versión 2)

Originales adjudicadas 2019 a 2024 con razón calculable: 4.557. De los 19 originales con término, 18 tienen razón calculable; Escuela Monte Patria no tiene monto adjudicado.

| Grupo | Licitaciones | Con término | Tasa | Odds |
| --- | --- | --- | --- | --- |
| Bajo 1 | 3.175 | 10 | 0,31% | 0,0032 |
| Entre 1 y 1,2 | 849 | 5 | 0,59% | 0,0059 |
| Sobre 1,2 | 533 | 3 | 0,56% | 0,0057 |

Odds ratio sobre 1,2 frente a bajo 1: **1,79**. IC95% de Woolf, solo como referencia: 0,49 a 6,53.

Sensibilidad, solo con MontoEstimado de 3 o más cifras significativas y razón entre 0,3 y 3 (3.155 licitaciones): 0,46%, 0,53% y 0,69%. Odds ratio 1,50, con IC95% de 0,41 a 5,57.

Por año de publicación del original, los términos encontrados son 3 (2019), 9 (2020), 6 (2021) y 0 en 2022, 2023 y 2024. La ausencia desde 2022 puede deberse a que esos contratos aún no terminaban, o a que su terminación todavía no se licitaba a diciembre de 2025. No indica que hayan dejado de ocurrir términos.

## Por qué no alcanza

- **Cobertura.** El cruce encuentra 19 obras con término en 6 años de originales. La prensa reporta 163 contratos MOP abandonados solo entre 2021 y julio de 2023. El cruce ve una fracción chica de los términos, y no sabemos si esa fracción es pareja entre grupos de sobreprecio.
- **Presupuesto.** En el 30% de las adjudicadas, el MontoEstimado tiene 1 o 2 cifras significativas, y hay casos con IVA mezclado (ver `salida/resumen.md`).
- **Universo.** 2.214 licitaciones O1 están cerradas sin adjudicación en Mercado Público.
- **Tamaño.** Con 3 casos en el grupo sobre 1,2, cualquier odds ratio entre 0,5 y 6,5 es compatible con los datos.

## RUT para revisar en el Boletín Concursal (paso 6, versión 2)

15 RUT en `paso6_v2_rut_contratos_con_termino.csv`. El que más se repite es Santa Fe S.A. (J-85273113b1), con 3 obras con término: Ruta L-11 Linares, Hualapulli-Emulpan y Lacustre III. Le siguen Miguel Ángel (J-50ab710d19), con los 2 mecanos de Aysén, y Claro Vicuña Valenzuela (J-0fd5e31afb), con Mafil T-346. Falta COSAL S.A. (Escuela Monte Patria), que no entra en la tabla porque su original no tiene monto adjudicado.

## Para que la respuesta sea concluyente

La base del CIC N°17 de la Contraloría trae los términos anticipados con su ID de Mercado Público y su causa. Con ella, el dato de término deja de depender del nombre de la licitación siguiente.
