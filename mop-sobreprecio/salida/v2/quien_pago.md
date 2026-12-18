# ¿Quién pagó el alza de materiales en las obras del MOP?

18-dic-2026. Cruza las licitaciones de obra MOP tipo O1 en Mercado Público (2019 a 2024) con la información pública sobre los reajustes. Cada fila dice si la cifra está medida, si viene de prensa o de gobierno, o si falta.

## Por caso

| Caso | Quién pagó | Cuánto | Fuente | Calidad del dato |
| --- | --- | --- | --- | --- |
| **1. Contratos adjudicados sobre el presupuesto** | **MOP**, al adjudicar | $726 mil millones sobre el presupuesto en 2019-2024, solo en las licitaciones que lo superan. Por año: 28 (2019), 67, 96, 123, **230 (2023)**, 182 (2024) | Este análisis | Medido |
| **2. Relicitaciones por desierta** (presupuesto bajo) | **MOP**, y la sociedad paga el atraso | 1,245 veces el primer presupuesto (mediana, 29 proyectos), unos $7 mil millones extra, con una mediana de 316 días | Este análisis | Medido, pocos casos |
| **3. Reajuste excepcional retroactivo** (contratos vigentes, estados de pago desde sep-2021) | **MOP** | 430 contratos y más de $83 mil millones a feb-2023. Potencial: 1.423 contratos de 436 empresas, unos US$380 millones previstos en el presupuesto 2022 | Hacienda (15-nov-2022); DF (23-mar-2023) | Oficial o prensa; cifra final no publicada |
| **4. Contratos nuevos con reajuste polinómico** (desde ago-2022, plazo mayor a 6 meses) | **MOP**, durante la ejecución | Sin cifra pública | DF (25-ago-2022) | Falta: pedir al MOP |
| **5. Alza ocurrida antes de sep-2021 en contratos en ejecución** | **Empresa**: el reajuste retroactivo no la cubre | Base expuesta: 882 contratos O1 adjudicados entre jul-2019 y ago-2021, por $1.062 mil millones. La parte absorbida no se puede calcular sin la serie mensual del INE y los estados de pago | Este análisis + Hacienda | Exposición medida; monto no |
| **6. Contratos que no se acogieron al reajuste, o con alzas sobre lo que cubre la fórmula** | **Empresa** | Sin cifra. Fuera del MOP (Salud, Vivienda), el reajuste excepcional tuvo un tope de 20% del monto del proyecto: lo que pasó de ese tope fue de la empresa | DF (23-mar-2023) | Falta |
| **7. Obras abandonadas** | **Los dos.** La empresa pierde garantías y en algunos casos quiebra (no verificado). El MOP paga dos veces | El saldo de obra se adjudicó a 1,07 veces el contrato original completo (mediana, 15 obras), unos 22 meses después | Este análisis | Medido, pocos casos; quiebras sin verificar |

## Lectura

1. **El primer golpe lo absorbieron las empresas.** Los materiales empezaron a subir en enero de 2021. El reajuste retroactivo solo cubrió estados de pago desde septiembre de 2021, y se anunció en noviembre de 2022. Entre medio, los contratos adjudicados con precios de 2019 y 2020 (882 contratos, $1,06 billones) se ejecutaron con costos que subían cerca de 30% al año. Coincide con el momento de los abandonos: 18 de los 27 originales con término detectado se adjudicaron entre 2019 y 2021.
2. **Desde 2022 el costo pasó al MOP.** El MOP paga por tres vías:
   - Adjudica más caro: $230 mil millones sobre el presupuesto solo en 2023.
   - Reajusta los contratos vigentes: más de $83 mil millones a febrero de 2023.
   - Incluye el reajuste polinómico en los contratos nuevos, sin cifra pública.
3. **En los abandonos pierden los dos, y el Estado paga más que si hubiera presupuestado bien desde el inicio.**

**Lo que se sabe en pesos:** el MOP pagó al menos unos $810 mil millones identificables entre 2019 y 2024 (726 al adjudicar más 83 de reajuste retroactivo a feb-2023). Lo que absorbieron las empresas no tiene cifra pública.

## Qué falta para cerrar la cuenta

- Al MOP o a la DGOP, por Transparencia: monto final pagado por el reajuste retroactivo y por el reajuste polinómico, por contrato.
- Estados de pago y modificaciones de contrato por contrato (aumentos de obra). ChileCompra no los publica.
- La serie mensual del INE de materiales para obras civiles, para estimar lo absorbido por las empresas entre la adjudicación y septiembre de 2021.
- La revisión de los RUT de las obras abandonadas en el Boletín Concursal.

## Fuentes

- Ministerio de Hacienda (15-nov-2022): https://www.hacienda.cl/noticias-y-eventos/noticias/hacienda-mop-reajuste-contratos
- Diario Financiero (25-ago-2022): https://www.df.cl/empresas/industria/ministro-garcia-del-mop-y-reajuste-polinomico-de-contratos-es-una
- Diario Financiero (23-mar-2023): https://www.df.cl/empresas/construccion/hacienda-alista-reajuste-excepcional-para-contratos-de-obras-publicas-no
- Licitaciones y ofertas: descargas de ChileCompra; cálculo en `salida/v2/` y `salida/llm/`.
