# Branding: investigación y propuesta

Hack CChC 2026 · equipo ccpgpt · 18-dic-2026. Solo es investigación y propuesta: no cambia código ni estilos.

Cómo leerlo: lo que viene del repo cita el archivo. Lo que viene de afuera cita la URL en el texto o en la sección 8. Las impresiones mías, que no tienen una fuente que las respalde, están marcadas como *(apreciación)*.

---

## 1. Resumen del producto y del público

- **Qué hace:** un agente lee las bases, las EETT y el itemizado de una licitación de obra pública. Señala inconsistencias, requisitos excesivos o ambiguos y riesgos de presupuesto, siempre con su cita verificada en la página del documento. Además, compara el presupuesto con obras parecidas adjudicadas en Mercado Público (`frontend/README.md`, `docs/flujo-propuesto.md`).
- **Quién lo usa:** el **mandante**, la unidad que licita, revisa sus bases antes de publicar. El **ofertante**, la constructora, decide si puede y le conviene postular, y prepara sus preguntas para el foro (`frontend/src/main.tsx`).
- **Qué problema resuelve:** un presupuesto desfasado o unas bases con errores llevan a una licitación desierta, a relicitar, a atrasos y a abandonos. Cuando la oferta más baja supera el presupuesto en más de 20%, el MOP declara desierta la licitación en 27,8% de los casos (`README.md`).
- **Qué lo diferencia:** cada hallazgo trae una cita comprobada por código y cada número sale de un cálculo rastreable. El agente propone y una persona aprueba, edita o descarta. Usa datos reales de Mercado Público (`investigacion-harness.md`, `docs/contrato-puente.md`).
- **Contexto:** Hack CChC 2026, Track 3 «Agentes para la cadena de valor», 18 al 20 de diciembre en la CChC ([tally.so/r/jeZr54](https://tally.so/r/jeZr54)).

---

## 2. Mapa de referentes

La paleta y la tipografía no se pudieron medir: las páginas leídas no traían CSS. Donde no hay fuente, se describe la impresión general *(apreciación)*.

| Referente | Qué es | Tono y promesa | Color y tipografía | Qué funciona | Qué evitar | Fuente |
|---|---|---|---|---|---|---|
| **Mercado Público / ChileCompra** (CL) | Plataforma oficial de compras del Estado, Ley 19.886, más de 850 organismos compradores | Institucional e informativo. La portada no tiene una promesa: es un portal con accesos según el rol | Paleta institucional *(apreciación)*. **No imitarla** | Separa la entrada por rol (proveedor o comprador) y da acceso a la API y a datos abiertos | Carruseles de noticias viejas mezclados con las recientes | [chilecompra.cl/que-es-chilecompra](https://www.chilecompra.cl/que-es-chilecompra/), [chilecompra.gob.cl](https://www.chilecompra.gob.cl/) |
| **SECOP II / Colombia Compra Eficiente** (CO) | Plataforma transaccional de compras públicas, vigente desde 2015 | Servicio público y neutro | No medido. Tiene una barra de accesibilidad con alto contraste, escala de grises y fuente legible | La barra de accesibilidad es un buen ejemplo de sobriedad | Mega-menú anidado y restos de plantilla visibles | [colombiacompra.gov.co](https://www.colombiacompra.gov.co/), [secop-ii/compradores](https://www.colombiacompra.gov.co/secop-ii/compradores) |
| **LicitaLAB** (CL) | SaaS para encontrar y postular a licitaciones de Mercado Público con IA | Comercial y cercano, con tuteo. Promesa: «hace del Estado tu mejor cliente» | Acento naranja según los nombres de sus íconos. Tipografía no medida | Tablas con el monto y el cierre en primer plano | Lenguaje de venta («tu competencia adjudicó…») y cifras de ventas no verificadas | [licitalab.cl](https://www.licitalab.cl/), [df.cl](https://www.df.cl/los-proximos-pasos-de-licitalab-la-startup-que-utiliza-ia-para-agilizar) |
| **Dolfs AI** (CL) | Buscador gratuito de licitaciones con IA para pymes | Cercano, orientado a pymes | No medido | Una promesa simple: buscar | El «con IA» como argumento principal | [ecosistemastartup.com](https://ecosistemastartup.com/dolfs-ai-lanza-buscador-de-licitaciones-para-pymes-gratis/) |
| **iConstruye** (CL) | Plataforma de abastecimiento y gestión para constructoras | Corporativo y comercial, con exclamaciones en los botones | No medido | Ordena la oferta por etapa del proceso: abastecimiento, bodega, finanzas | Cifras grandes en la portada y signos de exclamación | [iconstruye.com](https://www.iconstruye.com/), [df.cl](https://www.df.cl/empresas/construccion/iconstruye-busca-duplicar-sus-clientes-en-chile-y-pone-fichas-en-mexico) |
| **Procore** (EE. UU.) | Gestión de obras desde la preconstrucción hasta el cierre | Aspiracional, de marca grande («Juntos, podemos construir todo») | Hexágono naranja según sus assets | Navegación por rol (contratista, mandante, subcontratista) y vocabulario de obra (RFI, submittals, órdenes de cambio) | Superlativos («n.º 1») y frases vagas como «inteligencia unificada» | [procore.com](https://www.procore.com/), [capterra](https://www.capterra.com/p/56250/Procore/reviews/35299/) |
| **Harvey** (EE. UU.) | IA legal: revisión de documentos, investigación y agentes | Premium y seguro de sí | Sobrio y oscuro *(apreciación)* | Una sección explícita de seguridad: SSO, registros de auditoría, certificaciones. Es lo más trasladable a nuestro caso | Muros de logos y la palabra «frontier» | [harvey.ai](https://www.harvey.ai/), [harvey.ai/platform](https://www.harvey.ai/en-US/platform) |
| **Tussell** (UK) | Datos de contratos y gasto público para proveedores | Directo y comercial («Do more business with government») | No medido | Dice con claridad qué **no** es: no es una herramienta de e-procurement ni redacta ofertas con IA. También cuenta de dónde salen sus datos | Lenguaje agresivo («Displace your competitors») | [tussell.com](https://www.tussell.com/), [tussell.com/faqs](https://www.tussell.com/faqs) |
| **GovSpend** (EE. UU.) | Datos de compras públicas, con búsqueda por IA y servidor MCP | SaaS B2B con mucha jerga («GTM engine») | No medido | Transparencia sobre la cobertura de datos (cuántas fuentes y cuáles) | Jerga de ventas en la portada | [govspend.com](https://govspend.com/), [govspend.com/blog/tag/mcp](https://govspend.com/blog/tag/mcp/) |
| **Gobierto Contratación** (ES) | Explorador de contratos que busca en el texto completo de los pliegos y los resume con IA | Técnico y de servicio | No medido (la página respondió 403) | Busca dentro de los pliegos, algo que los portales oficiales no permiten | Resúmenes de IA sin una cita visible *(apreciación)* | [datos.gob.es](https://datos.gob.es/es/aplicaciones/gobierto-contratacion), [contratos.gobierto.es/ayuda](https://contratos.gobierto.es/ayuda/explorador/pliegos-y-anotaciones) |

**Lectura:** en Chile, las herramientas privadas venden **vender más al Estado** (LicitaLAB, Dolfs) o **gestionar la obra** (iConstruye). Ninguna de las que encontré se presenta como **revisor de bases con cita verificable** para las dos partes. El propio Estado va hacia allá: ChileCompra licitó en 2025 el «Análisis de Documentos mediante Modelos de Inteligencia Artificial» y planea usar LLM sobre bases y anexos durante 2026 ([chilecompra.cl, ago-2025](https://www.chilecompra.cl/2025/08/chilecompra-lanza-licitacion-inedita-para-aplicar-inteligencia-artificial-en-compras-publicas-y-fortalecer-lucha-anticorrupcion/), [Observatorio, oct-2025](https://www.chilecompra.cl/2025/10/hito-en-probidad-observatorio-amplia-al-100-el-monitoreo-automatizado-de-las-licitaciones-publicas-para-detectar-incumplimientos-y-faltas-a-la-normativa/)). Eso valida el problema, pero también obliga a **no parecer la herramienta oficial** (ver sección 7).

### Lenguaje del rubro (para la voz)

| Término | Uso real | Fuente |
|---|---|---|
| Bases administrativas / bases técnicas | Las normas que rigen la licitación y el contrato | [DS 75 MOP, BCN](https://www.bcn.cl/leychile/navegar?idNorma=233103), [glosario ChileCompra](https://www.chilecompra.cl/glosario/bases-de-licitacion/) |
| EETT (especificaciones técnicas) | «El pliego de características técnicas particulares que deberá cumplir la obra» | [DS 75 MOP](https://dgop.mop.gob.cl/uploads/sites/5/2024/08/DTO-75_01-DIC-2004.pdf) |
| Inspector fiscal / inspección fiscal | El funcionario a cargo de fiscalizar el contrato | [DS 75, art. 4](https://modulor.cl/vivienda-y-obras-publicas/ds-75-mop/titulo-01-disposiciones-generales/) |
| Foro de preguntas | El canal oficial de consultas dentro del plazo de las bases. No admite promoción comercial | [ChileCompra](https://www.chilecompra.cl/2015/01/foro-de-preguntas-en-licitaciones-de-www-mercadopublico-cl-solo-debe-ser-utilizado-para-aclaraciones-de-las-bases/) |
| Admisibilidad / inadmisible | Se resuelve contra lo que exigen las bases. El TCP no acepta excluir a un oferente por algo que las bases no exigen | [Diario Constitucional, oct-2026](https://www.diarioconstitucional.cl/2026/10/16/contraloria-confirma-inadmisibilidad-de-oferta-por-incumplir-exigencias-de-las-bases-sobre-acreditacion-de-experiencia/), [sep-2026](https://www.diarioconstitucional.cl/2026/09/07/tribunal-descarta-excluir-oferta-por-giro-tributario-no-exigido-expresamente-en-las-bases/) |
| Registro de Contratistas, categoría | Obras mayores y menores, con categorías según el monto | [DGOP](https://dgop.mop.gob.cl/uploads/sites/5/2024/08/Contratistas_Categorias_y_Especialidades.pdf) |
| Bases tipo | Cláusulas estándar de ChileCompra, obligatorias desde julio de 2023 donde existen | [ChileCompra](https://www.chilecompra.cl/bases-tipo/) |
| Itemizado, partida, adjudicación, desierta | Vocabulario diario del presupuesto y del resultado de la licitación | `README.md`, `ilustrativos.ts` |

**Qué suena confiable:** la página exacta («BA-01 p. 7»), el artículo o la norma, el número con su rango y los verbos del rubro: *acreditar, cumplir, valorizar, aclarar, publicar*. **Qué suena a startup genérica de IA:** «revoluciona», «potenciado por IA», «insights», «10x», «tu copiloto», exclamaciones y anglicismos de ventas. Esto lo muestran por contraste los referentes de arriba *(apreciación)*.

### Señales de confianza que espera este público

- **Trazabilidad:** registros de auditoría explícitos (Harvey). En nuestro caso: cita, página, `calculo_id` y la decisión humana registrada.
- **Normativa nombrada:** DS 75, Ley 19.886 y las bases del llamado. Contraloría y el TCP fallan contra lo que dicen las bases (fuentes de arriba).
- **Supervisión humana:** el proyecto de ley de IA exige supervisión humana para los sistemas de alto riesgo ([camara.cl](https://www.camara.cl/cms/2025/08/04/camara-apoyo-en-general-regulacion-de-inteligencia-artificial-ia/)). El ejecutivo propuso flexibilizarlo en 2026 ([Bloomberg Línea](https://www.bloomberglinea.com/latinoamerica/chile/chile-impulsa-limites-eticos-a-la-ia-y-enfrenta-resistencia-de-amazon-y-google/)). «El agente propone, tú decides» calza con eso en cualquiera de los dos escenarios.
- **Datos verificables y límites dichos:** más del 50% de las empresas del rubro declara no tener datos robustos para decidir ([Diario Estrategia, citando a la CChC](https://www.diarioestrategia.cl/texto-diario/mostrar/4184917/25-empresas-usan-software-controlar-desarrollo-obras)). Tussell y GovSpend ganan confianza diciendo de dónde salen sus datos. El repo ya hace esto con la etiqueta «ficticia» y con la sección «Límites conocidos».

---

## 3. Posicionamiento

**Frase:** *Para mandantes y constructoras de obra pública, [nombre] revisa bases, EETT e itemizado y marca cada inconsistencia con su cita en el documento, para que una persona decida antes de publicar o de ofertar.*

| Público | Mensaje clave |
|---|---|
| **Mandante** | «Revisa tus bases antes de publicarlas. Cada observación trae su página, y tú decides qué corregir. Menos licitaciones desiertas, menos preguntas en el foro.» |
| **Ofertante** | «Sabe en minutos si puedes postular: admisibilidad frente a tu perfil, inconsistencias entre las EETT y el itemizado, y preguntas listas para el foro, cada una con su cita.» |
| **Jurado CChC** | «Un agente que no inventa: cada hallazgo se verifica contra el texto, cada cifra sale de un cálculo rastreable y nada se publica sin aprobación humana. Usa datos reales de Mercado Público y muestra sus límites.» |

---

## 4. Nombre

La búsqueda se hizo en la web el 18-dic-2026. **No se consultó INAPI** (el registro de marcas): es el paso obligatorio antes de adoptar un nombre (duda abierta n.º 4).

| # | Candidato | Por qué | Qué encontré |
|---|---|---|---|
| ★1 | **Plomada** | Es la herramienta de obra que verifica la vertical contra una referencia que no miente. La metáfora es exacta: contrastar contra el documento. Es del oficio, sobria y fácil de decir | Ningún producto de software con ese nombre. Solo aparece la herramienta física en ferreterías ([búsqueda 1](https://www.sodimac.cl/sodimac-cl/lista/CATG10872/Plomadas--niveles-y-trazadores), sin resultados de apps o startups) |
| ★2 | **Foja** | «A fojas» es la manera chilena de citar una página de un expediente. Conecta directo con la cita verificada. Es corta | No encontré una legaltech ni un software con ese nombre ([índice legaltech Stanford, Chile](https://techindex.law.stanford.edu/tags/chile)). Suena más notarial que constructora |
| ★3 | **Cotejo** | Describe la acción central: cotejar bases, EETT e itemizado. Es claro para cualquier funcionario | No hay producto. Pero «lista de cotejo» es una expresión muy común, así que el nombre cuesta encontrarlo en buscadores y protegerlo ([capterra](https://www.capterra.cl/alternatives/205107/adjustify)) |
| 4 | **Testigo** | La probeta testigo es la muestra que verifica el hormigón. La historia es buena | No encontré marca. Choca con el sentido judicial («testigo»), que puede confundir |
| 5 | **Escuadra** | Herramienta de precisión, «poner a escuadra» | No encontré software de licitaciones con ese nombre |
| 6 | **Visado** | El visto bueno técnico antes de publicar | Sin producto. En la búsqueda manda el sentido migratorio (visas), así que tendría poco alcance |
| 7 | **Replanteo** | Trazar en terreno lo que dice el plano | Es el nombre genérico de una función de Trimble, Topcon y Tekla ([Trimble](https://help.fieldsystems.trimble.com/trimble-access/latest/es/stakeout.htm)). Se confunde con topografía |
| 8 | **Pliego** | La palabra hispana para las bases | Es genérico: aparecen pliegos reales y el «pliego electrónico» de Uruguay ([comprasestatales.gub.uy](https://www.comprasestatales.gub.uy/Pliegos/pliego_830200.pdf)). En Chile se dice «bases» |
| 9 | **Partida** | La unidad del itemizado | Es genérico: decenas de apps de presupuesto usan «partida» como concepto ([Odoo](https://apps.odoo.com/apps/modules/19.0/es_presupuestos_obra)). Además se oye como «juego» o «salida» |
| 10 | **Bases Claras** | Dice la promesa en voz alta | No hay marca, pero se acerca a «Bases tipo» de ChileCompra ([ChileCompra](https://www.chilecompra.cl/bases-tipo/)) y podría parecer un programa oficial |
| 11 | **Contraste** | Contrastar documentos entre sí | Sin producto con ese nombre ([búsqueda](https://www.eldiario.es/canariasahora/impulsa-innovacion/contratacion-publica-inteligencia-artificial-detectar-incoherencias-aclarar-requisitos-pliegos_1_13428179.html)). Es muy abstracto y choca con «contraste» de color en la propia interfaz |

**Favoritos:** ★ **Plomada**, ★ **Foja**, ★ **Cotejo**. Para la demo puede acompañarse con un descriptor: «Plomada · revisor de licitaciones».

---

## 5. Voz y tono

| Rasgo | Sí (texto real o propuesto) | No |
|---|---|---|
| **Citado y preciso** | «Cada inconsistencia aparece aquí con su cita, y la abres en el documento a la derecha.» · «✓ verificada en el documento» *(real, Hallazgos)* | «Detectamos problemas en tu licitación.» (no dice dónde) |
| **La persona decide** | «El agente propone. **Tú decides** qué se publica.» *(real, barra lateral)* · Botones «Aprobar», «Editar», «Descartar» *(reales)* | «La IA aprobó tus bases.» · «Corregido automáticamente.» |
| **Habla como el rubro** | «Preguntas para el foro», «¿Puedes postular?», «Admisibilidad», «Mis licitaciones» *(reales)* | «Insights de compliance», «Pipeline de oportunidades», «Smart review» |
| **Honesto con la incertidumbre** | «Si las ofertas se comportan como el mercado, la adjudicación rondaría…» · «Todavía no hay suficientes obras adjudicadas en la muestra para comparar este presupuesto.» *(reales, Presupuesto)* | «Predecimos con 99% de precisión si quedará desierta.» |

Reglas prácticas:

- **Estados vacíos que informan:** «Nada espera tu revisión.» y «El agente no encontró inconsistencias.» *(reales)* funcionan. Evitar «¡Todo perfecto! 🎉».
- **Nombrar el proceso, no la marca del modelo:** el estado «Claude analiza» *(real)* podría ser «Leyendo bases, EETT e itemizado». La transparencia sobre el modelo va en «Ver pasos», no en el estado principal (duda abierta n.º 3).
- **Tuteo** para las dos partes, como hoy («Revisas tus bases antes de publicar»). Sin exclamaciones. Fechas y montos en formato chileno.

---

## 6. Identidad visual

Las dos direcciones mantienen la diferencia por modo que ya existe en `frontend/src/estilo.css`: el mandante en azul y el ofertante en arena. Ese color vive **solo** en el indicador de modo, los acentos y el punto de identidad. **El logotipo es neutro** y no cambia con el modo.

### Dirección A: «Vidrio de plano» (parte de la identidad glass actual)

El vidrio gris y negro de hoy, con menos brillo decorativo y más rigor de plano técnico: retículas finas y cotas en monoespaciada.

| Rol | Hex |
|---|---|
| Fondo | `#0a0a0b` |
| Superficie | `#141416` |
| Tinta | `#ededee` |
| Tinta secundaria | `#9a9ca3` |
| Acento plata | `#d4d7dd` |
| Mandante (tinte / fondo) | `#9dbbe6` / `#3d5f94` |
| Ofertante (tinte / fondo) | `#e2c9a0` / `#6e5432` |
| Severidad alta / media / baja | `#f0806f` / `#e3b866` / `#a4a7ae` |
| Verificado | `#8fd1a8` |
| Resaltado de cita | `rgb(227 184 102 / .5)` (el actual) |

- **Tipografía:** Onest para la interfaz y JetBrains Mono para códigos de licitación, páginas, montos y cotas (las actuales).
- **Isotipo:** una plomada abstracta. Un trazo vertical fino de color plata que cae desde una línea horizontal y termina en un rombo pequeño, dentro de un cuadrado de esquinas suaves. Reemplaza el «R/» actual. En tamaño de favicon queda solo el rombo sobre su eje.
- **Logotipo:** el nombre en Onest de peso 500, en minúsculas, con tracking negativo (como el display actual).
- **Con los modos:** el vidrio toma un velo del color del modo (como `--modo-fondo` hoy). El isotipo sigue en plata.
- **Riesgo:** el glass oscuro puede leerse como «startup de IA» y cuesta imprimirlo. El informe exportado necesita una versión clara.

### Dirección B: «Foja de obra» (clara, documental)

Parte del papel de las bases y del plano impreso. Conviene si el jurado y los usuarios van a pensar en el informe impreso y en la cita.

| Rol | Hex |
|---|---|
| Papel (fondo) | `#f5f3ee` |
| Superficie | `#ffffff` |
| Línea / retícula | `#d9d6ce` |
| Tinta | `#1b1d21` |
| Grafito (secundaria) | `#5b5f66` |
| Resaltado de cita (marcador) | `#f2d675` |
| Mandante (acento / fondo) | `#2f5d9b` / `#e6edf7` |
| Ofertante (acento / fondo) | `#8a6a3a` / `#f3ece0` |
| Severidad alta / media / baja | `#b4412f` / `#a87412` / `#6b6f76` |
| Verificado | `#2e7d55` |

- **Tipografía:** IBM Plex Sans para la interfaz y IBM Plex Mono para referencias («BA-01 p. 7»), montos y códigos. Son de licencia abierta, tienen raíz industrial y se leen bien en tablas densas. Alternativa: mantener Onest y sumar Plex Mono.
- **Isotipo:** una hoja con la esquina superior doblada (la foja) atravesada por una línea de cota vertical con sus dos topes. Es un trazo de un solo grosor, en tinta.
- **Logotipo:** el nombre en Plex Sans de peso 600 y el descriptor en Plex Mono en mayúsculas pequeñas: «REVISOR DE LICITACIONES».
- **Con los modos:** una banda fina de 3 px en el borde superior y el chip de modo llevan el acento. El papel no cambia.
- **Riesgo:** puede verse como un trámite. Se compensa con la retícula de plano y el resaltado amarillo de la cita como único gesto de color.

**Recomendación visual:** quedarse con **A** en la demo, porque ya está construida y la sesión de diseño la eligió. Producir el **informe exportable en la clave de B**, ya que el informe es lo que se imprime y se adjunta.

---

## 7. Riesgos

- **Parecer oficial:** no usar «Chile», «Compra», «Público», «MOP» ni «CChC» en el nombre. Evitar el azul y rojo institucional con estrella, escudos y tipografías de gobierno, como gob.cl o Public Sans. ChileCompra ya prepara su propio análisis de bases con IA (sección 2), así que confundirse con él sería grave. Poner siempre «Proyecto del Hack CChC 2026», sin el logo de la CChC como marca propia.
- **Prometer de más con «IA»:** el agente no «aprueba» ni «predice la quiebra». El repo lo dice: término anticipado exploratorio y quiebra sin base (`docs/investigacion-completa.md`, sección 12). Mostrar siempre los rangos y el grado de confianza.
- **Jerga incomprensible:** ni anglicismos de SaaS («GTM», «insights») ni jerga interna del harness en la interfaz («módulo C», «F4», «calculo_id»). Esos términos van en «Ver pasos» o en el pitch técnico.
- **Tono comercial agresivo:** «gana a tu competencia» choca con el foro como canal neutral y con el principio de igualdad entre oferentes que defiende la Contraloría (sección 2).
- **Datos personales:** mantener la regla actual. El script descarta nombres y RUT de funcionarios y proveedores (`frontend/README.md`). Ningún material de marca debe usar casos reales con nombres.
- **Confundir lo ilustrativo con lo real:** mantener la etiqueta «ficticia» visible en piezas de marca, capturas y video.
- **Nombre sin verificar en INAPI:** riesgo de choque de marca si se usa más allá del hackathon.

---

## 8. Fuentes

**Repo:** `README.md`, `frontend/README.md`, `docs/contrato-puente.md`, `docs/flujo-propuesto.md`, `docs/investigacion-completa.md`, `investigacion-harness.md`, `frontend/index.html`, `frontend/src/estilo.css`, `frontend/src/main.tsx`, `frontend/src/vistas/*.tsx`, `frontend/src/datos/ilustrativos.ts`.

**Web (consultadas el 18-dic-2026):**

- Hack CChC 2026: https://tally.so/r/jeZr54
- ChileCompra: https://www.chilecompra.cl/que-es-chilecompra/ · https://www.chilecompra.gob.cl/ · https://www.chilecompra.cl/mercado-publico/
- ChileCompra, IA y Observatorio: https://www.chilecompra.cl/2025/08/chilecompra-lanza-licitacion-inedita-para-aplicar-inteligencia-artificial-en-compras-publicas-y-fortalecer-lucha-anticorrupcion/ · https://www.chilecompra.cl/2025/10/hito-en-probidad-observatorio-amplia-al-100-el-monitoreo-automatizado-de-las-licitaciones-publicas-para-detectar-incumplimientos-y-faltas-a-la-normativa/ · https://www.chilecompra.cl/2025/06/chilecompra-realizo-su-cuenta-publica-con-enfasis-en-mayor-probidad-en-compras-de-bienes-y-servicios-del-estado/
- Foro de preguntas: https://www.chilecompra.cl/2015/01/foro-de-preguntas-en-licitaciones-de-www-mercadopublico-cl-solo-debe-ser-utilizado-para-aclaraciones-de-las-bases/ · https://www.chilecompra.cl/2025/10/mejora-en-mercado-publico-desde-ahora-se-podra-cargar-masivamente-respuestas-en-el-foro-de-licitaciones/
- Bases y bases tipo: https://www.chilecompra.cl/glosario/bases-de-licitacion/ · https://www.chilecompra.cl/bases-tipo/
- DS 75 MOP: https://www.bcn.cl/leychile/navegar?idNorma=233103 · https://dgop.mop.gob.cl/uploads/sites/5/2024/08/DTO-75_01-DIC-2004.pdf · https://modulor.cl/vivienda-y-obras-publicas/ds-75-mop/titulo-01-disposiciones-generales/
- Registro de Contratistas: https://dgop.mop.gob.cl/uploads/sites/5/2024/08/Contratistas_Categorias_y_Especialidades.pdf · https://www.chileatiende.gob.cl/fichas/1075-certificado-de-inscripcion-vigente-y-de-capacidad-economica-para-contratistas-y-consultores-del-mop
- Admisibilidad: https://www.diarioconstitucional.cl/2026/10/16/contraloria-confirma-inadmisibilidad-de-oferta-por-incumplir-exigencias-de-las-bases-sobre-acreditacion-de-experiencia/ · https://www.diarioconstitucional.cl/2026/09/07/tribunal-descarta-excluir-oferta-por-giro-tributario-no-exigido-expresamente-en-las-bases/ · https://www.diarioconstitucional.cl/2026/09/14/tcp-valida-exclusion-de-oferta-que-declaro-cinco-buses-cuando-bases-exigian-una-flota-minima-de-seis/
- Proyecto de ley de IA: https://www.camara.cl/cms/2025/08/04/camara-apoyo-en-general-regulacion-de-inteligencia-artificial-ia/ · https://www.bloomberglinea.com/latinoamerica/chile/chile-impulsa-limites-eticos-a-la-ia-y-enfrenta-resistencia-de-amazon-y-google/
- Digitalización en la construcción: https://www.diarioestrategia.cl/texto-diario/mostrar/4184917/25-empresas-usan-software-controlar-desarrollo-obras
- SECOP II: https://www.colombiacompra.gov.co/ · https://www.colombiacompra.gov.co/secop-ii/compradores
- LicitaLAB: https://www.licitalab.cl/ · https://www.df.cl/los-proximos-pasos-de-licitalab-la-startup-que-utiliza-ia-para-agilizar
- Dolfs AI: https://ecosistemastartup.com/dolfs-ai-lanza-buscador-de-licitaciones-para-pymes-gratis/
- iConstruye: https://www.iconstruye.com/ · https://www.df.cl/empresas/construccion/iconstruye-busca-duplicar-sus-clientes-en-chile-y-pone-fichas-en-mexico
- Procore: https://www.procore.com/ · https://www.capterra.com/p/56250/Procore/reviews/35299/
- Harvey: https://www.harvey.ai/ · https://www.harvey.ai/en-US/platform
- Tussell: https://www.tussell.com/ · https://www.tussell.com/faqs
- GovSpend: https://govspend.com/ · https://govspend.com/blog/tag/mcp/
- Gobierto Contratación: https://datos.gob.es/es/aplicaciones/gobierto-contratacion · https://contratos.gobierto.es/ayuda/explorador/pliegos-y-anotaciones
- IA en pliegos (España): https://www.eldiario.es/canariasahora/impulsa-innovacion/contratacion-publica-inteligencia-artificial-detectar-incoherencias-aclarar-requisitos-pliegos_1_13428179.html
- Revisión de nombres: https://www.sodimac.cl/sodimac-cl/lista/CATG10872/Plomadas--niveles-y-trazadores · https://techindex.law.stanford.edu/tags/chile · https://www.capterra.cl/alternatives/205107/adjustify · https://help.fieldsystems.trimble.com/trimble-access/latest/es/stakeout.htm · https://www.comprasestatales.gub.uy/Pliegos/pliego_830200.pdf · https://apps.odoo.com/apps/modules/19.0/es_presupuestos_obra

---

## Dudas abiertas

1. **¿Cuál es el producto del pitch?** `README.md` lo presenta como un «arnés de presupuesto y riesgo» (precio esperado, probabilidad de desierta, atraso). El frontend y el harness lo presentan como un «revisor de licitaciones» con hallazgos citados (módulos A, B y C). Esta propuesta toma el revisor como núcleo y el riesgo de presupuesto como un módulo. Falta confirmarlo con el equipo.
2. **Track:** `README.md` dice «Agentes para la cadena de valor» sin número, y `investigacion-harness.md` dice «Track 3». En el repo no hay un documento con las bases ni los criterios del jurado del hackathon.
3. **¿Se muestra «Claude» en la interfaz?** Hoy aparece «Claude analiza». Falta decidir si nombrar el modelo es parte de la marca o un detalle técnico.
4. **Marca registrada:** no se consultó INAPI para ningún candidato.
5. **Colores y tipografías de los referentes:** no se pudieron medir porque las páginas leídas no traían CSS. Las descripciones visuales del mapa son generales.
