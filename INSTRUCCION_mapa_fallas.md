# Instrucción: por qué no se ejecutan las obras públicas

## Objetivo

Explicar por qué las obras públicas en Chile no se terminan o se demoran: en qué etapa falla el proceso, quién participa en cada etapa y qué factores pesan más. Cada factor tiene que llevar datos y estadísticas.

La respuesta sirve para decidir dónde actúa el agente de la hackathon (Hack CChC 2026, Track 1), cuyo dueño es una constructora.

## Reglas de trabajo

1. **Primero medir, después concluir.** Cada factor queda en uno de tres estados:
   - **Medido:** cifra, n e intervalo de confianza de 90% calculado con bootstrap.
   - **Con evidencia documental:** actas, Contraloría o prensa, con su enlace.
   - **Sin datos:** se dice qué dato faltaría.
2. **Comparar siempre contra un grupo de referencia.** Las obras para terminar (re-licitaciones) se comparan con el resto de las obras del mismo organismo y del mismo tramo de monto (<100 MM, 100-500 MM, 500-2.000 MM, >2.000 MM).
3. **Corregir el IVA antes de comparar precios.**
   - El MOP fija el presupuesto sin IVA (DS MOP 75, definiciones 23 y 24).
   - JUNJI y los municipios lo fijan con IVA.
   - Las ofertas se registran casi siempre netas. Las que dicen «con IVA» se dividen por 1,19.
   - Script: `analisis/scripts/precio_iva.py`.
4. **Leer los datos de ChileCompra sabiendo lo que tienen:**
   - Solo incluyen licitaciones con al menos una oferta, así que las desiertas sin oferentes no aparecen.
   - El estado «Aceptada» significa que la oferta se recibió, no que fuera admisible.
   - `FechaVisitaTerreno` está siempre vacía.
   - `CantidadReclamos` es del organismo, no de la licitación.
5. **Privacidad:** no publicar RUT ni nombres de personas naturales (Ley 19.628). Los archivos con RUT no se suben al repositorio, que es público:
   - `ofertas.csv`
   - `ofertas_detalle.csv`
   - `iva_ofertas.csv`
6. **Fuentes:**
   - Un paper o informe se lee entero antes de citarlo; si no, se marca «no leído».
   - Una nota de prensa vista solo en el buscador se marca así.

## Mapa del proceso

| Etapa | Quién participa | Posibles factores de falla | Datos para medirlo | Lo que ya sabemos |
|---|---|---|---|---|
| **1. Diseño y presupuesto** | Organismo mandante, Ministerio de Desarrollo Social (aprueba la inversión), consultores de diseño | Presupuesto desactualizado por inflación de la construcción; diseño incompleto; años entre la aprobación y la licitación | Banco Integrado de Proyectos (fichas IDI), índice de costos de edificación del INE, montos en ChileCompra | La oferta más baja supera el presupuesto en el 62% de las obras para terminar del MOP (34% en el resto) y en el 22% de las municipales (8% en el resto) |
| **2. Licitación** | Organismo, constructoras, ChileCompra, Registro de Contratistas del MOP | Pocos oferentes; bases muy exigentes; plazo corto para ofertar; visita a terreno obligatoria; zonas aisladas | ChileCompra (ofertas, fechas, estados), actas de deserción | Obras para terminar: 3,1 ofertas contra 3,8 en el resto; JUNJI: 2,3; la mitad de los oferentes tiene menos de 20 ofertas en dos años |
| **3. Evaluación y adjudicación** | Comisión evaluadora, Contraloría (toma de razón), Tribunal de Contratación Pública | Ofertas inadmisibles por errores formales; demoras; impugnaciones; invalidaciones | Actas de deserción y adjudicación, días entre el cierre y la adjudicación, fallos del tribunal | JUNJI: 10 de 19 ofertas cayeron por errores formales (5 por la garantía de seriedad); MOP: 103 días de evaluación (mediana) |
| **4. Contrato y ejecución** | Constructora, inspector fiscal o inspector técnico de obra, organismo que paga | Pagos atrasados del Estado; constructora sin respaldo financiero; aumentos de obra; subcontratos | Reclamos por pago atrasado en Mercado Público, órdenes de compra, modificaciones de contrato | Sin medir. Una señal: JUNJI Los Lagos tiene 27 reclamos por pago atrasado en 12 meses |
| **5. Abandono y término anticipado** | Constructora, organismo, bancos (garantías), tribunales | Quiebra o insolvencia de la constructora; multas; cobro de garantías | Contraloría (Consolidado de Información Circularizada N°17), Boletín Concursal, Registro de Contratistas del MOP | 812 contratos terminados anticipadamente por $1,02 billones (2015-2025); quiebras sin medir |
| **6. Volver a licitar** | Organismo, nueva constructora | Liquidación lenta del contrato; obra deteriorada; nadie sabe en qué estado quedó; precio más alto | ChileCompra, actas, Contraloría | 17 meses en promedio para volver a contratar; 517 de 812 obras nunca se volvieron a contratar; 9 de 93 obras necesitaron más de un llamado (81 días entre llamados) |

## Pasos

1. **Embudo con cifras.** De las obras licitadas en 2024-2025, calcular:
   - cuántas se adjudican;
   - cuántas quedan desiertas o revocadas;
   - cuántas se vuelven a licitar.

   Separarlas por organismo, región y tramo de monto, y mostrarlas en un gráfico de embudo.
2. **Medir cada factor del mapa** con la regla 1. Para cada etapa, una tabla con estas columnas: factor · cifra en obras para terminar · cifra en el resto · intervalo · n · fuente.
3. **Leer las causas en documentos:**
   - Actas de deserción del MOP y de los municipios, igual que se hizo con JUNJI (ver `analisis/salida/junji_actas.md`).
   - Informes de la Contraloría.
   - Quiebras de constructoras con obras públicas en el Boletín Concursal.
4. **Cruzar los datos donde se pueda:**
   - Constructoras que abandonaron obras con sus ofertas posteriores.
   - Obras para terminar con su obra original.
   - Presupuesto con la inflación de la construcción desde la aprobación del proyecto.
5. **Ranking final:** qué factores pesan más, en qué etapa y para qué organismo. Para cada factor, indicar si el agente puede actuar sobre él desde el lado de la constructora.

## Entregables

- `analisis/scripts/` — un script por paso, que se pueda volver a correr.
- `analisis/salida/fallas.json` — todas las cifras del mapa.
- Sección nueva en el documento «Propuesta de valor: obras públicas paralizadas»: el embudo, la tabla por etapa y el ranking.

## Límite conocido

Las etapas 4 y 5 (ejecución y abandono) tienen pocos datos abiertos: ChileCompra muestra la licitación, pero no el avance de la obra. Para esas etapas se depende de la Contraloría, de las quiebras y de los cruces del paso 4. Si un factor no se puede medir, se dice; no se estima de memoria.
