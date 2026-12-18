# ccpgpt

Repositorio del equipo **ccpgpt** en el Hack 2026 CChC (18 al 20 de diciembre de 2026).

**Track:** Agentes para la cadena de valor

## El problema: el presupuesto del Estado llega desfasado a la obra pública

Cuando el MOP licita una obra, publica un presupuesto oficial. Si ese presupuesto queda bajo el precio real, arrastra una cadena de efectos:

**presupuesto desactualizado → licitación desierta → relicitación o más plata para adjudicar → ejecución con precio ajustado → abandono → licitación de terminación**

Cada eslabón suma costo y tiempo. La investigación, con datos públicos de Mercado Público (ChileCompra) para obras del MOP 2019-2024, muestra:

| Efecto | Dato |
| --- | --- |
| **Desierta** | Si la oferta más baja supera el presupuesto en más de 20%, la licitación queda desierta en 27,8% de los casos, contra 6,1% cuando el presupuesto alcanza |
| **Atraso** | Adjudicar más de 20% sobre el presupuesto toma una mediana de 298 días, contra 157, en obras de 100 a 1.000 millones |
| **Relicitar no ahorra** | Tras una desierta por presupuesto bajo, el proyecto se adjudica a 1,245 veces el primer presupuesto (mediana) |
| **Abandono** | El saldo de una obra abandonada se adjudicó a 1,07 veces el contrato original completo (mediana) |
| **Alza de materiales** | Entre dic-2020 y dic-2023 el hormigón premezclado subió 73,5% y los materiales de obras civiles 48,6% (INE) |
| **Brecha persistente** | Desde 2022 el mercado pide 15% a 20% más frente al presupuesto que en 2019, y no ha vuelto |
| **Quién pagó** | El MOP pagó $726 mil millones sobre los presupuestos al adjudicar (2019-2024). Las empresas absorbieron el alza anterior a sep-2021, en un monto que no es público |

**Por qué ocurre:** las causas sistemáticas (precios viejos, tipo de obra, región, competencia, unidad que presupuesta) explican un cuarto de la variación. El resto es **error de estimación propio de cada proyecto, de ±21% típico**. Hay unidades del MOP que presupuestan bajo de forma persistente.

**Cuando el precio se ajustó, las obras no se cayeron:** desde ago-2022 (reajuste polinómico y adjudicación con más plata), el abandono detectado a 24 meses bajó de 0,44% a 0,10%. Es un indicio, no una prueba.

## La propuesta

Un **arnés de presupuesto y riesgo** con dos usuarios y un mismo motor:

- **Ofertante (constructora):** a partir del código de una licitación ve el precio esperado de mercado, la probabilidad de que quede desierta, el atraso esperado, el riesgo de ejecución y un escenario de alza de costos durante el plazo de la obra.
- **Estado (MOP u otro mandante):** actualiza su presupuesto a hoy con índices de costos, lo compara con obras parecidas y ve el riesgo de desierta y de atraso **antes de publicar**.

Base: extracción automática de ChileCompra, índices de precios del INE y lectura de bases técnicas.

## Documentos

- [Investigación completa](docs/investigacion-completa.md): todos los análisis, cifras, fuentes y límites.

## Límites conocidos

- La quiebra de empresas y el término real de contratos no están en datos públicos. El término anticipado se detecta por licitaciones de «terminación»: 24 obras, contra 163 contratos MOP abandonados informados por prensa entre 2021 y julio de 2023.
- ChileCompra no publica la fecha de cálculo del presupuesto, los estados de pago ni las modificaciones de contrato.
- Datos por pedir: estado y reajustes por contrato (Transparencia MOP), base de término de contratos (Contraloría, CIC N°17), Boletín Concursal..s
