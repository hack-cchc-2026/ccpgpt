# ccpgpt

Repositorio del equipo **ccpgpt** en el Hack 2026 CChC (18 al 20 de diciembre de 2026).

**Track:** Agentes para la cadena de valor

## El producto en una frase

**Un copiloto para que la constructora decida y prepare su oferta a obra pública, con cada dato
citado a su fuente.** Funciona dentro de la IA que la empresa ya usa (Claude, ChatGPT, Copilot,
Cursor, Gemini) mediante un conector MCP local, sin API key ni proveedor fijo.

Responde tres preguntas sobre una licitación de Mercado Público:

| Pregunta | Herramienta | Qué entrega |
| --- | --- | --- |
| **¿Vale la pena ofertar?** | `presupuesto_actualizar`, `riesgo_hibrido_evaluar`, `proyecto_historial` | Presupuesto oficial traído a hoy con INE IPMIC, historia de la obra (BIP, relicitaciones, SEIA), riesgo de desierta y matriz de riesgo |
| **¿A qué precio?** | `riesgo_hibrido_evaluar` | Curva de valor esperado por precio con el **costo propio** de la empresa; Monte Carlo del margen (P10, probabilidad de pérdida) |
| **¿Mi oferta queda admisible?** | `oferta_revisar_admisibilidad`, revisión de bases (F4) | Checklist de garantías, anexos, causales de rechazo e itemizado, contrastado con la oferta antes de enviarla |

Todas las cifras salen de código determinista con un `calculo_id`. Las afirmaciones sobre las bases
llevan una cita textual que el verificador F4 compara contra la página. Los hallazgos quedan
pendientes hasta que una persona los aprueba.

## Por qué la constructora

Las constructoras pierden ofertas por dos causas que se pueden prevenir:

1. **Quedan fuera por forma.** En 224 actas de deserción de obras (Mercado Público 2020-2025), la
   primera causa fue **ofertas inadmisibles (68)** y la segunda, **el adjudicatario no firmó o no
   entregó la garantía (41)**. El precio sobre el presupuesto explica 24. En JUNJI, 10 de 19 ofertas
   caídas lo fueron por un error formal, 5 de ellas en la garantía de seriedad.
2. **Ofertan a ciegas sobre un presupuesto desfasado.** En obras MOP 2019-2024, si la oferta más baja
   supera el presupuesto en más de 20%, la licitación queda desierta en 27,8% de los casos, contra
   6,1% cuando el presupuesto alcanza. Desde 2022 el mercado pide 15% a 20% más frente al presupuesto
   que en 2019. Entre dic-2020 y dic-2023, el hormigón premezclado subió 73,5% (INE).

La cadena completa (presupuesto desactualizado → desierta → relicitación → abandono) y todas sus
cifras están en la [investigación completa](docs/investigacion-completa.md).

## Tres tasas de desierta, tres universos

Las tres cifras son correctas, pero miden cosas distintas y no se deben comparar entre sí:

| Cifra | Universo | Numerador / denominador | Dónde se usa |
| --- | --- | --- | --- |
| **~1%** (0,99% en prueba) | Licitaciones de obras de todos los mandantes, 2020-2025, **con al menos una oferta** | desiertas / (adjudicadas + desiertas) | Modelo M7 (`modelos/riesgo_desierta/`), semáforo general |
| **6,1% y 27,8%**; 8,4% a 10% de tasa base | Obras **MOP tipo O1**, 2019-2025, con oferta valorada y presupuesto oficial | desiertas / (adjudicadas + desiertas), por tramo de oferta más baja / presupuesto | Investigación y logit P(desierta \| brecha) del motor |
| **18,3% contra 14,1%** | Licitaciones para **terminar obras abandonadas** 2024-2025 contra el resto | desiertas / licitaciones del grupo | Propuesta de obras paralizadas (visión) |

La primera es baja porque las licitaciones sin ninguna oferta no están en los datos abiertos y
porque mezcla compras pequeñas de muchos mandantes. La segunda es la que respalda la tesis de
precio.

## Qué tan bien predicen los modelos (prueba fuera de muestra 2023-2025)

| Modelo | Qué estima | ROC-AUC | Lectura honesta |
| --- | --- | --- | --- |
| P(ganar \| no desierta) | Probabilidad de ganar según oferta / presupuesto, competencia **esperada** y tamaño (MOP O1) | **0,66** | Señal útil y mejor calibrada que una tasa fija (Brier 0,182 contra 0,192). Con el número **real** de oferentes daba 0,77, pero ese dato solo se conoce después de la apertura: no se usa. |
| P(desierta \| brecha) | Probabilidad de desierta según la oferta más baja / presupuesto (MOP O1) | 0,75 | Medido con la oferta más baja **real**. Antes de ofertar se usa la brecha esperada del mercado (comparables o IPMIC) con su error típico de ±21%, así que en la práctica rinde menos. |
| M7 | Semáforo general de desierta, todos los mandantes | 0,64 | Débil; entrenado con montos del CSV contaminados con el monto adjudicado. Se muestra solo como semáforo. |

**Supuestos que se muestran siempre:** si la empresa no entrega su costo, el motor usa un 88% del
presupuesto y el margen resultante es un supuesto, no una medición. Los desvíos de ejecución y
atraso son distribuciones editables hasta tener datos reales de ejecución. El motor no recomienda
un precio único: muestra la curva con el costo de cada empresa, para que cada una decida por su
cuenta (libre competencia).

## Cómo se usa

```bash
pip install -e ".[bip]"          # núcleo + historial BIP
python -m conector               # servidor MCP local (ver docs/conector.md para instalarlo en tu IA)
pytest -q                        # suite completa, sin red
```

Flujo típico en la IA de la constructora (modo `ofertante` por defecto): `pedido_enrutar` →
`licitacion_descargar` → `caso_abrir` → `presupuesto_actualizar` → `riesgo_hibrido_evaluar` →
`oferta_revisar_admisibilidad` → `diagnostico_armar` → `hallazgos_ver`. Los adjuntos de Mercado
Público piden un CAPTCHA humano: se bajan con la extensión de Chrome (`extension-chrome/`) y
`python -m extractor adjuntos`. Garantías, anexos exigidos y fechas vienen en la ficha, sin CAPTCHA.

Documentos clave: [flujo actual](docs/flujo-propuesto.md) · [conector MCP](docs/conector.md) ·
[extractor MP](docs/extractor.md) · [análisis de documentos](docs/analisis-documentos.md) · [BIP](docs/bip.md) · [SEIA](docs/sea.md).

Servidores MCP independientes (cada uno con su propio entorno y README):
[`mop-vigencia/`](mop-vigencia/) revisa la vigencia en el Registro de Contratistas del MOP (DS 75)
y cruza el perfil con las licitaciones activas de Mercado Público;
[`renac-minvu/`](renac-minvu/) revisa el RENAC del MINVU (DS 127) y las licitaciones del MINVU.

## Visión (después de la hackathon)

- **Mandante antes de publicar:** el mismo motor, con el presupuesto y la fecha de cálculo, muestra
  el desfase y el riesgo de desierta antes de que la licitación salga.
- **Obras paralizadas:** el tiempo entre el término de un contrato y la nueva licitación (17 meses en
  promedio según cifras de la CGR, por verificar) está del lado del mandante. La historia de la obra
  (BIP + relicitaciones) ya es la base para una ficha de obra paralizada.

## Límites conocidos

- ChileCompra no publica la fecha de cálculo del presupuesto, los estados de pago ni las
  modificaciones de contrato. La fecha base suele ser un supuesto, y por eso se muestra la
  sensibilidad por rezago.
- La quiebra tiene una asociación medida en el Boletín Concursal (7/19 frente a 3/40), no un modelo.
  El término anticipado se detecta solo por licitaciones de «terminación».
- La revisión de admisibilidad es de forma, no jurídica: lo que no aparece en la ficha ni en las
  bases queda como no verificable y nunca se da por cumplido.
- Datos por pedir: estado, reajustes y montos finales por contrato (Transparencia MOP), base de
  término de contratos (Contraloría, CIC N°17) y actas de licitaciones sin ofertas.
