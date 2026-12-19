# Pitch prototipo · Hack CChC 2026

Versión del 19-dic-2026, **solo sector privado**: la plataforma es para constructoras que evalúan licitaciones antes de postular. Ya no hay modo mandante.

Formato: **5 minutos de presentación** y **3 minutos de preguntas**. La presentación tiene dos partes:

1. **Diapositivas animadas en HTML** (3:15), en una pestaña aparte del frontend. Se narran en vivo.
2. **Video de la aplicación** (1:45), grabado de antemano y **sin sonido**. Se proyecta detrás mientras quien presenta lo narra en vivo (voz en off). Usa **datos ficticios**: es para ejemplificar, no una demo. Muestra cómo se conecta, cómo la persona usa su propia IA y qué valor saca de sus datos.

**Regla del pitch:** la historia es inventada; **los números no**. Cada cifra sale de `docs/investigacion-completa.md` y aparece en el banco de cifras (sección 4) con su fuente y la fuerza de la evidencia. El nombre «Plomada» es provisional (ver `docs/branding.md`).

---

## 1. Guion (5:00)

| Bloque | Tiempo | Duración | Formato |
|---|---|---|---|
| Gancho: el caso | 0:00 – 0:50 | 0:50 | Diapositivas |
| El dolor, en números | 0:50 – 1:35 | 0:45 | Diapositivas |
| La causa | 1:35 – 2:00 | 0:25 | Diapositivas |
| La solución | 2:00 – 2:20 | 0:20 | Diapositivas |
| Video: de instalar a decidir | 2:20 – 4:05 | 1:45 | Video detrás, narrado en vivo |
| Por qué confiar | 4:05 – 4:35 | 0:30 | Diapositivas |
| Cierre | 4:35 – 5:00 | 0:25 | Diapositivas |

Todo se dice en vivo: unas 430 palabras sobre las diapositivas y unas 190 sobre el video, cerca de 4:45 a ritmo tranquilo.

### Gancho: el caso (0:00 – 0:50)

> *En pantalla: una escuela a medio construir, con los fierros a la vista. Abajo, en monoespaciada: «Caso hipotético. Cifras reales».*

«Constructora del Sur. Cuarenta trabajadores, quince años en obras públicas.

En 2027 postula a la **reposición de la Escuela Los Aromos**: 2.340 millones. Oferta pegada al presupuesto oficial, como casi todos. Lo que nadie revisó: ese presupuesto se calculó con precios de hace dos años.

La primera vez, **la licitación queda desierta**. Se relicita, y diez meses después **la gana**, sin margen. Firma, moviliza la faena, contrata a su gente.

El hormigón sube. A los dos años **la obra se paraliza**. La empresa **abandona**, **pierde sus garantías** y entra en **liquidación**. Cuarenta trabajadores y sus subcontratistas quedan sin pago.

Y los niños siguen en **containers**.

Esta historia es inventada. Los números no.»

### El dolor, en números (0:45)

> *Una cifra por pantalla, grande y sola.*

«Cada eslabón de esa historia tiene un dato:

- Cuando el presupuesto no alcanza, **la licitación queda desierta 4 a 5 veces más seguido**: 27,8% contra 6,1%. Toda esa preparación de ofertas, perdida.
- En municipios, **en la mitad de las licitaciones desiertas se rechazaron todas las ofertas**. No faltaron empresas: algo en las bases las dejó fuera.
- **882 contratos**, por más de **un billón de pesos**, se ejecutaron con alzas de precios que el reajuste no cubría.
- Y la prensa contó **163 contratos MOP abandonados** en solo dos años y medio.

**Pierde la constructora, pierde su gente y pierde la comunidad. Nadie gana.**»

### La causa (0:25)

«¿Por qué? Porque la constructora decide a ciegas.

Las bases, las especificaciones y el itemizado suman cientos de páginas, y el plazo es corto. El presupuesto puede venir desfasado: el hormigón subió **73,5%** en tres años. Y casi **una de cada cuatro ofertas** municipales queda a menos de medio punto del presupuesto: si el número está mal, tu precio también.»

### La solución (0:20)

> *Tres piezas que se juntan: tu IA, tus datos, los datos públicos.*

«**Plomada** lee la licitación contigo antes de que postules. Usa **la IA que ya tienes**, con tu cuenta, y **los datos de tu empresa**, que no salen de tu computador.

En minutos te dice si cumples los requisitos, si el presupuesto alcanza frente a obras parecidas, qué no cuadra entre los documentos y qué preguntar en el foro. Mírenlo.»

### Video: de instalar a decidir (2:20 – 4:05)

> *El video corre detrás, sin sonido. Quien presenta lo narra en vivo, siguiendo las tomas. Guion completo en la sección 2.*

### Por qué confiar (4:05 – 4:35)

> *Pantalla con tres garantías.*

«A una IA no se le cree por fe. Por eso:

1. **Cita verificada.** Si la cita no está en la página, o cambia una cifra, el hallazgo se rechaza. Lo comprueba código, no el modelo, y vale con cualquier IA.
2. **Tus datos se quedan contigo.** Los documentos se leen en tu computador, sin datos personales, y la IA es la tuya: sin claves de API y sin enviarnos nada.
3. **La IA propone, tú decides.** Nada pasa al foro ni a tu oferta sin tu aprobación, y lo que todavía es de ejemplo aparece marcado.»

### Cierre (4:35 – 5:00)

> *Vuelve la foto de la escuela, ahora terminada.*

«Constructora del Sur no necesitaba más suerte. Necesitaba leer bien las bases antes de firmar.

**Revisar una licitación cuesta minutos. Una mala adjudicación puede costar la empresa.**

Somos ccpgpt, y esto es Plomada.»

---

## 2. El video (1:45)

**Qué es:** una grabación de pantalla de la aplicación, **sin sonido**, que se proyecta detrás de quien presenta. La narración es en vivo: el video acompaña, no habla.

**Datos ficticios.** Todo lo que aparece es de ejemplo: la empresa, las licitaciones, los montos y los hallazgos. Así el video sale igual en cada ensayo y no depende de internet ni de una corrida del agente. Reglas:

- Una marca pequeña y fija en una esquina: «Datos de ejemplo». Un jurado de la CChC lo agradece, y nos protege si alguien reconoce que una obra no existe.
- Nombres de obras, empresas y comunas inventados pero verosímiles. Ningún nombre real de empresa, persona ni funcionario, y ningún RUT.
- Se graba el frontend con los datos ilustrativos del panel y una conversación de Claude Desktop preparada para la toma.

**Ritmo para narrar en vivo.** Cada toma se queda quieta al final 1 a 2 segundos, para que quien narra pueda ir un poco atrasado sin perder la imagen. Ninguna toma depende de leer texto chico en pantalla: lo importante se ve grande o se resalta.

| Tiempo | Toma (en pantalla) | Qué se dice en vivo |
|---|---|---|
| 0:00 – 0:12 | **Portada** → «Entrar a la plataforma». El recorrido guiado aparece y se salta | «Esto es Plomada. Se instala en tu computador y se abre como cualquier página.» |
| 0:12 – 0:30 | **Conecta tu IA**: aparecen las apps detectadas en el equipo → «Conectar» en Claude Desktop → «Conectada» | «Primero conectas la IA que ya usas: Claude, ChatGPT, Copilot o Gemini. Un clic, sin claves de API.» |
| 0:30 – 0:42 | **Mi empresa**: experiencia, registros y capital de la empresa de ejemplo | «Plomada conoce tu empresa: tu experiencia, tus registros, tu capital.» |
| 0:42 – 1:02 | **Claude Desktop**. Se escribe «Busca obras abiertas de pavimentación en Los Lagos» → la IA usa las herramientas de Plomada y lista obras | «Le pides con tus palabras las licitaciones que te sirven, y te trae las abiertas.» |
| 1:02 – 1:20 | «Revisa la [código] como ofertante» → la IA lee las bases página por página y registra hallazgos, cada uno con su cita | «Le pides que revise una. Lee las bases, las especificaciones y el itemizado, y anota cada problema con la página exacta.» |
| 1:20 – 1:35 | **Panel web, Oportunidades**: la obra aparece revisada → un hallazgo con su cita resaltada → «Preguntar en el foro» | «Lo que encontró llega a tu panel. Tú decides: esto va como pregunta al foro.» |
| 1:35 – 1:45 | **Oferta y foro**: qué requisitos cumples y las preguntas listas. Cierra con el nombre | «Y antes de que cierre el plazo, sabes si puedes postular y qué preguntar.» |

**Plan B:** el video va incrustado en la presentación y también como archivo local. Si no se reproduce, quien presenta dice el mismo texto sobre tres capturas fijas (Conecta tu IA, un hallazgo con su cita, Oferta y foro).

---

## 3. Las diapositivas (para la presentación en HTML)

Van en una pestaña aparte del frontend, con la misma estética de la portada: grabado de líneas, tipografía alta y condensada, fondo azul noche. Cada diapositiva entra animada y avanza con el teclado.

| # | Bloque | Diapositiva | Animación |
|---|---|---|---|
| 1 | Antes de empezar | Nombre y frase: «Revisar cuesta minutos» | El grabado del acueducto entra como en la portada |
| 2 | Gancho | Escuela a medio construir, con la leyenda «Caso hipotético. Cifras reales» | Fundido lento |
| 3 | Gancho | **Línea de tiempo del caso:** postula → desierta → relicitación (+316 días) → gana sin margen → hormigón +73,5% → abandono (+674 días) → liquidación | Cada hito aparece al decirlo |
| 4 – 7 | Dolor | Una cifra por pantalla: 27,8% · 51% · 882 contratos · 163 contratos | La cifra cuenta hacia arriba |
| 8 | Causa | Cientos de páginas contra un plazo corto, con +73,5% y «1 de cada 4 ofertas pegada al presupuesto» | Páginas que se apilan |
| 9 | Solución | Tres piezas que se juntan: tu IA · tus datos · datos públicos | Las piezas convergen al centro |
| 10 | Video | El video a pantalla completa, sin sonido, con la marca «Datos de ejemplo» | Se reproduce al llegar; avanzar lo pausa |
| 11 | Confianza | Tres garantías: cita verificada · tus datos se quedan contigo · tú decides | Una a una |
| 12 | Cierre | Escuela terminada, «Revisar una licitación cuesta minutos. Una mala adjudicación puede costar la empresa.» y el nombre | El sol de rayos se abre |

---

## Palabras clave

Se dicen solas, con una pausa antes. Hay que usarlas en el gancho y en los números, no en la solución.

| Dolor (gancho) | Consecuencia (números) | Alivio (solución) |
|---|---|---|
| desierta | oferta perdida | antes de postular |
| sin margen | alzas no cubiertas | tu IA, tus datos |
| paralizada | trabajadores sin pago | cita verificada |
| abandono | garantías perdidas | tú decides |
| liquidación | nadie gana | en minutos |

**Regla de tono:** el culpable es el **sistema**, nunca el funcionario ni la constructora. En el jurado habrá socios de la CChC: deben sentirse reflejados, no acusados.

---

## 4. Banco de cifras

Todas vienen de `docs/investigacion-completa.md`. El **uso** dice cómo decir cada cifra sin exagerar.

| Cifra | Qué mide exactamente | Fuerza | Uso en el pitch |
|---|---|---|---|
| **27,8% vs 6,1%** | Tasa de licitaciones de obra MOP desiertas (2019-2024) cuando la oferta más baja supera el presupuesto en más de 20%, contra cuando el presupuesto alcanza. 5.052 licitaciones (secc. 7) | Fuerte | «4 a 5 veces más seguido». Se puede decir tal cual |
| **36,8%** | Desiertas cuando la oferta más baja supera 1,5 veces el presupuesto (secc. 7) | Fuerte | Refuerzo opcional: «más de una de cada tres» |
| **298 vs 157 días** | Mediana de días de publicación a adjudicación, obras de 100 a 1.000 millones, adjudicadas más de 20% sobre el presupuesto contra bajo él (secc. 7). En obras mayores: 434 vs 280 | Fuerte. La causa del atraso no está en los datos | «Casi el doble de tiempo». No atribuirlo a nadie |
| **1,245×** | Mediana del monto final sobre el primer presupuesto, en proyectos relicitados tras una desierta por presupuesto bajo. 29 proyectos (secc. 7) | Media, pocos casos | «Relicitar no ahorra» |
| **316 días** | Mediana desde el primer llamado hasta la adjudicación en relicitaciones (secc. 7) | Media | Línea de tiempo del caso («diez meses») |
| **1,07×** | Mediana del costo de terminar el saldo de una obra abandonada sobre el contrato original **completo**. 15 obras (secc. 7) | Media. Es un piso: no suma lo ya pagado | «Terminar la mitad cuesta más que la obra entera» |
| **674 días** | Mediana desde la adjudicación original hasta la licitación de terminación (secc. 7) | Media | Línea de tiempo («casi dos años») |
| **$726 mil millones** | Lo que el MOP pagó sobre el presupuesto al adjudicar, solo en licitaciones O1 que lo superan, 2019-2024. $230 mil millones solo en 2023 (secc. 10) | Medido | «El MOP pagó…». No decir «perdió» |
| **163 contratos** | Contratos MOP abandonados entre 2021 y julio de 2023, **según la prensa** (secc. 7 y 13) | Prensa, no medido por nosotros | Siempre «la prensa contó» |
| **47 + 36 contratos** | 6 empresas en liquidación afectaron 47 contratos MOP en 2022, y 5 empresas dejaron 36 obras en el primer semestre de 2023 (secc. 13, A5) | Inferido de prensa | Opcional: «once empresas quebradas dejaron más de 80 obras». No decir que la quiebra se debió al presupuesto |
| **882 contratos / $1,06 billones** | Contratos O1 adjudicados entre jul-2019 y ago-2021 que se ejecutaron con alzas no cubiertas por el reajuste (secc. 10) | Exposición medida; el monto absorbido no | Ángulo de la constructora: «quedaron expuestos» |
| **+73,5% / +48,6%** | Alza del hormigón premezclado y de los materiales de obras civiles, dic-2020 a dic-2023, según el INE (secc. 8) | Oficial | El «hormigón sube» del caso y de la causa |
| **±21%** | Error típico de estimación propio de cada proyecto (secc. 9) | Fuerte (R² 0,245 para las causas sistemáticas) | La causa: el presupuesto no es predecible solo con reglas |
| **23% de ofertas** | Ofertas municipales a menos de 0,5% del presupuesto oficial, ajustado por IVA (secc. 2) | Medido en municipios | «Las constructoras ofertan pegadas al presupuesto» |
| **51%** | Desiertas municipales LR 2020-2022 en que todas las ofertas fueron rechazadas (secc. 2) | Fuerte en municipios; no aplica al MOP | El argumento de la revisión de bases |
| **0,44% → 0,10%** | Abandono detectado a 24 meses: contratos de 2019-2021 contra contratos desde ago-2022, cuando el MOP pagó el alza (secc. 11) | Sugerente, no concluyente (p = 0,07) | Solo en preguntas: «cuando el precio se ajustó, las obras dejaron de caerse» |

### Lo que NO se puede decir

- «Plomada predice quiebras» o «evita abandonos»: la quiebra no está medida y el término anticipado es exploratorio (secc. 12).
- «El presupuesto bajo causa las quiebras»: no hay base.
- «El Estado perdió $726 mil millones»: los pagó para adjudicar, y probablemente era el precio real.
- Cualquier cifra sin su unidad (licitaciones, contratos u obras) y su período.
- Nombres reales de obras, empresas o funcionarios en el caso hipotético.

---

## 5. Cómo se armó el caso hipotético

| Paso del caso | Dato real detrás |
|---|---|
| Escuela Los Aromos, $2.340 MM, contada desde la constructora | Obra ficticia. La empresa del caso tampoco existe: «Constructora del Sur» es un nombre genérico, no una empresa real |
| Presupuesto con precios de hace dos años | Brecha que no volvió desde 2022: el mercado pide 15% a 20% más que en 2019 (secc. 1) |
| Queda desierta | 27,8% con la oferta más baja más de 20% sobre el presupuesto |
| Diez meses y ~$573 MM más | 316 días de mediana; 2.340 × 1,245 = 2.913 |
| El hormigón sube y la empresa abandona | +73,5% del hormigón 2020-2023. El abandono se concentró en contratos adjudicados con precios anteriores al alza (secc. 10) |
| Liquidación, trabajadores y subcontratistas sin pago | Inferido de prensa (47 + 36 contratos). **Es el eslabón más débil**: decirlo como relato, no como estadística |
| Terminar cuesta más que el contrato completo | 1,07×, más lo ya pagado |
| «Casi tres años» | 316 + 674 = 990 días ≈ 2 años y 9 meses, antes de adjudicar la terminación |

**Honestidad del caso:** no todas las obras recorren la cadena completa. Esta, por construcción, sí. Si el jurado pregunta, la respuesta es: «es el peor camino, pero cada paso tiene una probabilidad medida».

---

## 6. Preguntas (3:00)

### Cómo responder

- **Tres minutos alcanzan para 4 a 6 preguntas.** Cada respuesta dura **20 a 30 segundos**: una frase que responde, un dato o una prueba, y se termina.
- **Reparto de roles:** antes de subir, definir quién responde lo técnico (IA, verificación, conector), quién lo de negocio y uso, y quién lo de datos e investigación. Quien narró el pitch modera y reparte.
- **Si no sabemos, se dice:** «No lo medimos todavía; lo que sí sabemos es…». Un jurado de la CChC castiga más un número inventado que un «no sé».
- **Puente a la demo:** dejar la aplicación abierta durante las preguntas, por si hay que mostrar algo en vivo.

### Preguntas probables

| # | Pregunta | Respuesta (20-30 s) | Responde |
|---|---|---|---|
| 1 | ¿Qué pasa si la IA se equivoca o inventa? | «No puede mostrar algo inventado: si la cita no está en la página, el código rechaza el hallazgo, con cualquier IA. Y si se equivoca en el criterio, tú lo descartas y el motivo queda registrado.» | Técnico |
| 2 | ¿Qué es real hoy y qué es de ejemplo? | «El video usa datos de ejemplo para que se entienda el flujo. Detrás hay código que funciona. Real: la búsqueda en Mercado Público, el conector con tu IA, la comparación del presupuesto con obras adjudicadas y la revisión de documentos con citas verificadas. De ejemplo, y marcado así: el perfil de la empresa y la admisibilidad.» | Técnico |
| 3 | ¿Por qué usar mi propia IA y no una de ustedes? | «Porque las empresas ya pagan su IA y no quieren entregar sus datos a otro proveedor. Nosotros ponemos los documentos, las reglas y la verificación; el razonamiento lo hace la IA que ya aprobó tu empresa.» | Técnico |
| 4 | ¿Quién lo paga? ¿Cuál es el modelo? | Pendiente: decidirlo como equipo antes del pitch (duda abierta n.º 4). Opción natural: suscripción por empresa | Negocio |
| 5 | ¿En qué se diferencia de LicitaLAB y otros buscadores? | «Ellos te ayudan a encontrar licitaciones. Nosotros te ayudamos a decidir si postular: leemos las bases completas, cruzamos los documentos y cada hallazgo trae su cita.» | Negocio |
| 6 | ¿Cuánto demora una revisión? | Medirlo en una corrida real antes del pitch (desde el pedido hasta los hallazgos) y llevar la cifra exacta; el video está acelerado y no sirve para esto. El costo lo absorbe el plan de IA de cada empresa | Técnico |
| 7 | ¿Cómo saben que el presupuesto bajo causa todo esto? | «Para la desierta y el atraso es fuerte: miles de licitaciones con un gradiente claro. Para el abandono es un indicio: desde que el MOP pagó el alza, el abandono detectado cayó de 0,44% a 0,10%, pero son pocos casos. No decimos que predecimos quiebras.» | Datos |
| 8 | ¿Y la seguridad de mis datos? | «Los documentos se procesan en tu computador y los datos personales se borran antes de que la IA los vea. El conector solo lee de Mercado Público y nunca recibe una dirección web del modelo.» | Técnico |
| 9 | ¿Sirve para licitaciones privadas, no solo públicas? | «El motor revisa cualquier juego de bases, especificaciones e itemizado. Hoy partimos por Mercado Público porque sus datos son abiertos y nos permiten comparar con obras adjudicadas.» | Negocio |
| 10 | ¿Qué harían con más tiempo? | «Cargar los datos reales de cada empresa, su experiencia y sus ofertas pasadas; los módulos de admisibilidad y riesgo con esos datos; y que la IA aprenda de lo que cada persona aprueba o descarta.» | Técnico |

---

## Dudas abiertas

1. **Nombre:** ¿se usa Plomada en el pitch o «Revisor de licitaciones»?
2. **Cifra de quiebras:** el 47 + 36 viene de prensa citada en un informe previo. Falta la URL original por si la piden. (Ya no está en el guion, pero puede salir en preguntas.)
3. **Los datos del video:** definir la empresa de ejemplo (nombre, experiencia, registros, capital), la licitación que se revisa y los dos o tres hallazgos que se muestran. Tienen que coincidir con lo que dice el guion.
4. **Modelo de negocio:** falta una respuesta del equipo para la pregunta n.º 4.
5. **Mi empresa:** hoy muestra un perfil fijo. Para el video basta con que muestre la empresa de ejemplo; poder editarla es un plus, no un requisito.
6. **Quién presenta:** quién narra las diapositivas y el video, y quién avanza la presentación.
