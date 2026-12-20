# Análisis de cliente (organismo comprador)

La constructora pregunta cómo se comporta un organismo comprador: si aplaza plazos, si paga a
tiempo, si deja licitaciones desiertas, si es confiable. El «cliente» es siempre el **organismo
comprador** (mandante): una municipalidad, un SERVIU, el MOP, un gobierno regional, la JUNJI…

> Con la base local ([datos-masivos.md](datos-masivos.md)) las etapas 3 y 4 salen en segundos; lo que sigue describe
> la lectura en vivo, que queda para lo reciente y para quien no tenga la base.

## Dónde queda guardado

Cada `cliente_analizar` con el universo completo se guarda en la memoria del panel (`estado/memoria.sqlite`), una vez
por organismo:

- `analisis_cliente`: identidad, avance, métricas, señales y los patrones aceptados.
- `analisis_cliente_licitacion`: la extracción cruda de Python, licitación por licitación (fila del buscador e
  historial). El MOP (6.106) ocupa ~14 MB; al repetir el análisis solo se reescriben las filas que cambiaron.

Aparece en **todos los proyectos de Seguimiento** con ese organismo detrás, también en los que se agreguen después: el
vínculo se calcula al leer. Calza si el organismo publicó la licitación, si el mandante tiene el mismo nombre, si es la
misma unidad de compra o si la obra es de un proyecto BIP suyo.

La IA lo lee con **`cliente_datos`**, sin red: métricas completas o por ruta, licitaciones filtradas (estado, año,
texto, orden) con las cifras del total, o el registro crudo de hasta 10 códigos. Además, el chat recibe un resumen
cuando se nombra una licitación de un organismo ya analizado.

## Flujo acordado

| Etapa | Qué hace | Estado |
|---|---|---|
| 1. Pedido | La persona escribe; puede no alcanzar para saber qué organismo es. | — |
| 2. Identificar | Router con intención `cliente` y bucle de aclaración (máx. 2); `cliente_analizar` resuelve el organismo en Mercado Público y su nombre en el BIP. | **Implementada** |
| 3. Universo | Licitaciones de obras del organismo en los últimos 5 años (Mercado Público por ventanas de fechas + proyectos BIP del organismo), unidas sin duplicados. | **Implementada** |
| 4. Historial | Foto de cada licitación (ficha + OCDS), todas, con caché en `fotos/`; historia BIP del proyecto vinculado. | **Implementada** (sin historia BIP) |
| 5. Métricas | Python: plazos (adjudicación programada vs real, días cierre→adjudicación, relicitaciones), resultado, montos, competencia, pago. Cada cifra con su n y sus códigos. | **Implementada** |
| 6. Patrones | El LLM describe patrones solo con esas cifras, citando código y n; `cliente_patrones_registrar` los verifica. | **Implementada** |

## Etapa 2: identificar

```
pedido_enrutar  →  accion «analisis_cliente»  →  cliente_analizar(nombre | codigo_mp, region, comprador_id)
     │                                                  │
     └─ sin organismo: «preguntar_usuario» (máx. 2)     ├─ identificado → identidad {nombre, ids, region} + alias BIP
                                                        ├─ ambiguo      → la IA muestra candidatos y vuelve con comprador_id
                                                        └─ no_encontrado
```

- **Router** (`agente/router.py`, `_CLIENTE` y `_ruta_cliente`): señales como «analiza al
  cliente», «¿es confiable…?», «¿suele aplazar…?», «¿paga a tiempo?», «como cliente».
  «Como mandante» no cuenta: es el rol de quien escribe. Con un LLM configurado, el análisis de
  cliente lo sigue decidiendo la regla (el esquema del LLM solo conoce las dos condiciones).
- **Mercado Público** (`extractor/cliente.py`): autocompletar público de organismos
  (`BuscarComprador`), con consultas alternativas (SERVIU, GORE, MOP, «muni de X» →
  «municipalidad de X») y filtro de región en local. Con un código de licitación se usa el
  mandante que declara OCDS.
- **BIP**: mismo tool y mismo corte del CKAN que `proyecto_historial` (`bip_tool.asegurar_corte`
  + `cargar()`). Lo nuevo es la búsqueda **por institución**, que el tool no tenía:
  `Bip.instituciones` (responsable, técnica y financiera, con sus códigos) y
  `Bip.por_institucion(nombre, region)`, que compara nombres en `bip/instituciones.py`. La
  primera consulta en un equipo sin base baja ~336 MB. Si el CKAN no responde, el BIP queda
  como aviso y la identificación en Mercado Público sigue.

### Lo medido el 19-12-2026

- El autocompletar no pagina: «municipalidad» trae las 413 de una vez.
- Busca por subcadena del nombre oficial: «serviu los lagos» no trae nada; el SERVIU de Los
  Lagos se llama «SERVICIO DE VIVIENDA Y URBANIZACION X REGION».
- Un organismo puede tener varios ids con el mismo nombre: el MOP compra con 11–12 unidades
  «MINISTERIO DE OBRAS PUBLICAS DIREC CION GRAL DE OO PP DCYF». Por eso la identidad es un
  nombre con una lista de ids (el buscador de licitaciones acepta varios compradores).
- El id de OCDS (`CL-MP-5961`) no es el id del autocompletar (`7248`): desde un código de
  licitación se resuelve por el nombre del mandante.

## Etapa 3: universo de licitaciones

Ya identificado el organismo, la misma llamada a `cliente_analizar` sigue con su universo.

```
cliente_analizar  →  identificado  →  universo (por tandas de ~45 s, guardado en SQLite)
                                        ├─ Mercado Público: buscador por comprador (ids), obras, 6 ventanas anuales
                                        └─ BIP: licitaciones que citan los códigos de sus proyectos (solo «confirmada»)
                     avance.completo = false  →  la IA vuelve a llamar con los mismos argumentos
```

- **Mercado Público** (`extractor/cliente.py`, `avanzar_universo`): buscador público (POST)
  con estado «todas», los 12 rubros de obras y `compradores` = todos los ids del organismo. Lee
  por año calendario, de hoy menos 5 años a hoy, porque sin fechas el buscador trae solo lo
  reciente, y el filtro de fechas es por **fecha de publicación**. Una ventana se da por completa
  cuando una página trae menos de 10 o ya se leyó el total declarado.
- **Por tandas**: cada llamada avanza lo que cabe en `PRESUPUESTO_S` (45 s) y el estado se guarda
  en la tabla `cliente_universo` de la base del conector, con clave = ids ordenados. Un error de
  red no pierde lo avanzado. Al otro día se releen las ventanas de los últimos 30 días, porque
  las licitaciones recientes cambian de estado.
- **BIP** (`Sesion._enlazar_bip`): terminado Mercado Público, por cada proyecto BIP del
  organismo (hasta 60, los códigos más altos primero) se usa el `bip.licitaciones.buscar_licitaciones`
  existente y se suman solo las licitaciones «confirmada» publicadas dentro de la ventana. Una que
  el buscador del comprador no trajo entra con origen `BIP` y `otro_comprador`; por ejemplo, una
  Dirección del MOP mandatada por el municipio. El alias BIP se pide una vez al día y se guarda
  con el universo, para no pagar en cada tanda el timeout del CKAN cuando no responde.
- **A la IA** va un resumen (`resumen_universo`): avance, conteos por año, estado y origen, y
  una muestra de las 10 más recientes. La lista completa queda guardada para las etapas 4 y 5.

Medido el 19-12-2026 (en vivo, sin BIP porque el CKAN no responde desde la nube):

| Organismo | Licitaciones de obras en 5 años | Llamadas |
|---|---|---|
| I Municipalidad de Castro (1 id) | 231 (27 páginas) | 2 (50 s + 37 s) |
| SERVIU X Región (1 id) | 153 | ~2 |
| MOP DCyF (11 ids) | 6.135 (~614 páginas) | ~20 |

Castro: 125 adjudicadas, 80 sin ofertas recibidas, 17 canceladas por el organismo.

## Etapa 4: historial de cada licitación

Con el universo completo, `cliente_analizar` pone a bajar el historial **en segundo plano**
(`extractor/historial.py`, clase `Descargador`, `EN_CURSO = 2` hilos) y espera hasta 15 s antes
de responder con el avance. Los hilos siguen mientras el servidor MCP esté abierto; si se
cierra, la próxima llamada retoma desde la caché.

- **Fuente**: la misma foto del resto del arnés (`foto.extraer`: ficha pública + OCDS tender +
  OCDS award), con tres opciones nuevas que vienen apagadas, así que `descargar`, proyecto,
  postulación y los demás usos no cambian: `paralelo`, `omitir` y `reusar`. Con la foto se arma
  un registro compacto, `historial.json`, en `estado/historial_cliente/<código>/` (o en
  `CCPGPT_HISTORIAL`).
- **Programado vs real** (verificado con licitaciones de Castro): OCDS tender es la versión de
  la publicación, así que su `awardPeriod.endDate` es la adjudicación **programada** y su
  `tenderPeriod.endDate` el cierre programado. La ficha muestra el cronograma vigente: ya resuelta
  la licitación, su «Fecha de Adjudicación» es la **real** (igual al award) o la de la resolución
  si quedó desierta o revocada. La foto mezcla ambas con la ficha encima, por eso lo programado
  se lee del OCDS crudo. Sin ficha no se pone fecha real.
  Ej. 966131-81-LE22: programada el 14-10-2022, real el 15-11-2022 (32 días de atraso).
- **Registro** (`VERSION = 3`): estado, si es final, fechas programadas y reales, días
  (publicación→cierre, prórroga del cierre, cierre→resolución, atraso de la resolución),
  adjudicaciones, monto adjudicado, n.º de oferentes y su origen (`n_oferentes_origen`), reclamos
  por pago (12 meses), criterios, garantías, `fuentes` (estado de cada consulta), `omitidas`
  (consulta → motivo) y `origen_foto` (`descarga` o `carpeta_usuario`). Un registro de versión
  anterior se rehace desde la foto guardada en la caché, sin red (`_rehacer_local`); si la
  caché no tiene la foto, se vuelve a procesar.

### Velocidad: paralelo entre dominios y consultas omitidas

Cada licitación son tres consultas: la ficha en `www.mercadopublico.cl`, y tender y award en
`api.mercadopublico.cl`. El turno de `red.py` (1 s por dominio, sin cambios) corre desde que
**termina** la consulta anterior, así que en serie cada licitación pagaba ficha + tender + 1 s +
award, y en `api` además 1 s desde la licitación anterior.

1. **Ficha y OCDS a la vez** (`paralelo=True`): la ficha va en otro hilo mientras se piden las de
   OCDS. Es un `threading.Thread` simple, no `ThreadPoolExecutor`, que rechaza tareas mientras el
   intérprete se cierra (ver «Hallazgo» abajo).
2. **Award omitido según el estado del universo**: con «Sin ofertas recibidas», «Revocada» o
   «Cancelada por el organismo» ya se sabe que no hubo adjudicación. No se pide el award; la
   fuente queda con estado `omitida`, el motivo y el estado del buscador. «Sin ofertas» registra
   0 oferentes (`n_oferentes_origen = "estado_buscador"`); revocada y cancelada dejan
   `n_oferentes = None`, porque no se sabe cuántos ofertaron. El monto adjudicado queda en `None`.
   Tender (programada) y ficha (resolución y prórroga) se piden siempre.
3. **2 licitaciones en curso**: los hilos comparten el turno por dominio de `red.py`. Con 2 ya se
   está cerca del techo que impone el turno (~1 consulta por segundo y dominio, y 1–2 de `api`
   más 1 de `www` por licitación), así que 3 no ayudaría.

Medido en vivo con la Municipalidad de Castro (comprador 100127), el 19-12-2026, con licitaciones
distintas en cada fila (ninguna en caché):

| Variante | s por licitación | n | con award omitible |
|---|---|---|---|
| Antes: en serie | 4,35 (mediana 4,48) | 20 | — |
| Ficha y OCDS a la vez | 3,51 | 20 | (sin omitir) |
| + award omitido por estado | 2,84 | 20 | 7 |
| Igual, con el `Descargador` y 1 en curso | 2,84 | 30 | 17 |
| Igual, con 2 en curso | 1,59 · 1,77 · 1,56 | 30 · 30 · 16 | 16 · 8 · 9 |
| **Castro completo, 2 en curso** | **1,73** (159 en 275 s) | 231 | 97 (42%) |

Antes, cada consulta tardaba en mediana 2,05 s (ficha), 0,78 s (tender) y 0,79 s (award). El
universo completo de Castro pasó de ~17 min a **~6,7 min**. Para el MOP (~6.100 licitaciones), a
1,73 s serían ~3 h (antes ~7,4 h); esto es una proyección, no se midió. La caché de Castro pesa
10 MB (~43 KB por licitación, sin la ficha cruda).

**Turno verificado en vivo** con 2 en curso: los pedidos iniciales a cada dominio quedaron
separados ≥ 1,0 s (0,995 s medido desde afuera, por los milisegundos entre la reserva y la
llamada). La ficha responde con una redirección 302 a `…?qs=…` que urllib sigue dentro de la
misma consulta: cada ficha son 2 pedidos HTTP, ya en serie y antes de este cambio, y el salto no
pasa por el turno. No se cambió `red.py` por eso.

**Hallazgo**: en la primera prueba en vivo, al terminar el script los hilos de fondo siguieron
hasta el cierre del intérprete. `ThreadPoolExecutor` falló con `RuntimeError` y el descargador lo
anotó como error de 166 licitaciones, que no se habrían reintentado hasta el otro día. Lo mismo
pasaría al cerrarse el cliente MCP. Se cambió a un hilo simple, y con `sys.is_finalizing()` el
descargador no escribe errores.

### Cachés unificadas en la instalación

- **De las carpetas del usuario al historial**: antes de bajar, `Sesion._historial_cliente` pasa
  al descargador las fotos de `Sesion.fotos()` (descargas, `fotos/`, `CCPGPT_FOTOS`). Si una foto
  está vigente (estado final, o abierta bajada hace menos de 7 días), el registro sale de ella
  sin red. Si no trae `crudo/ocds_tender.json`, se pide solo esa consulta. A la caché del
  historial pasa una copia sin `documentos` ni `adjuntos` (los anexos y su registro son de la
  persona) y sin la ficha cruda.
- **Del historial a una licitación puntual**: `Sesion.descargar` usa `historial.exportar_a` si el
  código está en la caché del historial y no en las carpetas del usuario. La ficha se pide
  siempre: la caché borra `crudo/ficha.html`, que `extractor/adjuntos.py` necesita para el listado
  de anexos, y una licitación abierta debe tener la ficha al día para postular. Se reutiliza el
  tender (versión de la publicación, no cambia) y, si la licitación terminó, el award. Medido en
  vivo: final 1,63 s (solo la ficha) contra 5,05 s de una descarga normal; abierta, 3,05 s (ficha
  y award, tender reutilizado).
- No se midió en vivo el armado desde una foto del usuario, porque en este entorno no hay fotos
  previas de Castro; está cubierto por tests sin red.

### Resto

- **Caché**: una licitación en estado final no se vuelve a bajar; una abierta se revisa a los 7
  días; un código inexistente se reintenta al otro día. La ficha cruda (~280 KB) se borra tras
  leerla.
- **Orden**: intercala años, de lo más reciente a lo más antiguo, para que un historial a medias
  tenga una parte de cada año. Tras 5 fallas de red seguidas los hilos se detienen y lo informan.
- **A la IA**: el avance (listas, con error, pendientes, minutos restantes, `muestra_preliminar`
  y la muestra por año) y `datos_disponibles`: fechas programada y real, monto, oferentes, award
  omitido y registros armados desde fotos del usuario.
- **Pendiente**: la historia BIP del proyecto vinculado a cada licitación (el CKAN no responde
  desde la nube).

## Etapa 5: métricas del cliente

`agente/reglas/metricas_cliente.py` (`metricas_cliente(universo, registros, historial_completo=)`):
cálculo puro, sin red ni imports de extractor.

### Cuándo salen: muestra preliminar

`historial.avance_historial` marca `muestra_preliminar` cuando hay al menos **min(60, total)**
registros listos y, en cada año con licitaciones, al menos **min(3, licitaciones resolubles de ese
año)**. Por qué:

- Con 60, el margen de una proporción es como máximo ±13 puntos (95%: 1,96·√(0,25/60)). Alcanza
  para distinguir «1 de cada 5» de «la mitad», no matices finos.
- 3 por año: con un caso el desglose por año muestra un caso y no un año; 3 es lo mínimo para una
  mediana que no sea un caso suelto. Como el orden intercala años, se cumple antes que los 60.
- Los códigos con error no cuentan como pendientes ni bloquean un año.

Antes de la muestra, `cliente_analizar` solo informa el avance y cuánto falta. Alcanzada, entrega
las métricas con `cobertura.preliminar = true`, n de N total y por año, mientras el resto sigue en
segundo plano. El `siguiente_paso` pide presentarlas como preliminares, citar n y códigos y no
sacar conclusiones definitivas hasta que el historial esté completo.

Medido en vivo con Castro desde una caché vacía: la muestra llegó a los **110 s** (63 listas, 12–13
por año). Comparación entre la muestra y el historial completo (231):

| Cifra | Muestra (63) | Completo (231) |
|---|---|---|
| Atraso mediano de la resolución | 0 días (n 55) | 0 días (n 222) |
| p75 del atraso | 3 días | 7 días |
| Resueltas después de lo programado | 30,9% | 38,3% |
| Sin oferentes | 27% (n 55) | 39,4% (n 203) |
| Más de 30 días tarde | — | 5,9% |

Las diferencias caben en el margen esperado para 60 casos, y muestran por qué las cifras
preliminares no deben leerse como definitivas.

### Qué calcula

Cada cifra trae `n`, mediana, p25/p75, mínimo, máximo y los códigos de los casos mayores, o
casos/n/% con ejemplos; con menos de 10 casos va `pocos_datos`. No hay juicios: «confiable» o
«aplaza» los dirá el LLM en la etapa 6, solo con estas cifras.

| Grupo | Qué mide |
|---|---|
| `cobertura` | n de N total y por año, `preliminar`, consultas omitidas. |
| `plazos` | Atraso de la resolución (real − programada, tolerancia 1 día), % resueltas tarde y % más de 30 días tarde, cierre→resolución, cierres prorrogados, días para ofertar, abiertas con la resolución ya vencida. |
| `resultados` | Cómo terminan las que tienen historial (adjudicada, desierta, revocada…) y el estado de todo el universo según el buscador. |
| `relicitaciones` | Mismo objeto vuelto a licitar sin haberse adjudicado (una adjudicación cierra la serie): nombre sin «segundo llamado», «relicitación» ni números de llamado (3 palabras o más), o mismo código BIP. Trae la secuencia de cada grupo. |
| `montos` | Adjudicado/estimado, % sobre el estimado, montos y total adjudicado, sin monto publicado, adjudicadas sin monto adjudicado. |
| `competencia` | Oferentes por licitación, % con un solo oferente y % sin oferentes. |
| `pago` | Reclamos por pago no oportuno en 12 meses y compras del organismo (dato de todo el organismo, al día de la consulta). |
| `condiciones` | Peso del precio, criterios y garantías frecuentes. |
| `por_anio` | Licitaciones, cobertura del historial y atraso mediano por año. |

**Consultas omitidas** (award por estado): no se cuentan como «sin dato» ni como 0 donde no
corresponde.
- `competencia`: «Sin ofertas recibidas» entra como 0 oferentes (`ceros_por_estado_sin_ofertas`).
  Revocadas y canceladas quedan fuera (`fuera_por_award_omitido`), no como 0. Antes, con el award
  pedido, OCDS daba 0 oferentes en esas también, sin que se supiera si fue así.
- `montos`: `adjudicadas_sin_monto_adjudicado` mide solo adjudicadas cuyo award no trae monto
  (Castro: 8 de 125); las de award omitido no se adjudicaron y se informan aparte
  (`sin_adjudicacion_award_omitido`).

Hallazgos que cambiaron el diseño:

- **IVA**: en Castro, cerca de la mitad de las razones adjudicado/estimado dan exactamente 0,84
  (1/1,19), 46% de 63 en el historial completo: el award de OCDS trae el monto sin IVA y la ficha
  estima con IVA. Se marca con `adjudicado_igual_al_estimado_sin_iva` y una nota para que no se lea
  como rebaja.
- **Estado del award**: OCDS lo da como «active» o como «8-Adjudicada». Al reconocer solo el
  primero se perdían montos. Los registros llevan `version` y se rehacen en local.

Castro con el historial completo (231 de 231, no preliminar): atraso mediano 0 días (p75 7, máximo
445, n 222), 38,3% resueltas después de lo programado, 5,9% más de 30 días tarde, 4 abiertas con la
resolución vencida; 125 adjudicadas, 80 desiertas, 17 revocadas; oferentes mediana 1 (n 203), 15,3%
con uno solo y 39,4% sin oferentes; 44 objetos relicitados (45% del universo) con el criterio anterior,
que también contaba compras repetidas ya adjudicadas.

## Correcciones tras probar con otros organismos

- **Comunas con nombre de otra región**: «Municipalidad de Los Lagos» (Los Ríos) y «de O'Higgins» (Aysén)
  no se encontraban. En una municipalidad la región solo se toma si el texto dice «región».
- **Ventanas al día**: las ventanas del universo se extienden hasta hoy y agregan los años nuevos. Antes
  quedaban fijas en el día de la primera consulta y lo publicado después no entraba.
- **Vínculo BIP**: releer una licitación ya no borra sus `codigos_bip`, y un código BIP cuya búsqueda falla
  por red se reintenta (2 veces) y se avisa.
- **Base del BIP en segundo plano**: la primera bajada (~336 MB) ya no bloquea la llamada; el universo sale
  con Mercado Público y el BIP se suma en una llamada posterior. Una llamada apunta a 50 s.
- **Relicitaciones**: «N° 1» y «N° 2», o «etapa 1» y «etapa 2», son obras distintas.
- **Porcentajes**: una cantidad de las métricas (n = 222) ya no respalda un «222%».

El verificador revisa cifras, códigos y resguardos, no el sentido de la frase: «casi siempre se atrasa»
sin cifra todavía pasa.

## Etapa 6: patrones del cliente

Quien redacta es el LLM que usa el servidor MCP; Python no escribe el informe, pero tampoco deja
pasar lo que no tiene respaldo. Es el mismo modelo que `hallazgo_registrar` con las citas.

```
cliente_analizar ──► metricas + metricas_id + senales
        │
        └─ el LLM redacta ≤ 8 patrones {tema, afirmacion, cifras: [rutas], codigos} + sintesis
                 │
                 ▼
cliente_patrones_registrar ──► rechazado: lista de problemas → el LLM corrige y vuelve a llamar
                           └─► registrado: informe guardado (cliente_patrones_ver) → se presenta tal cual
```

**Señales** (`agente/reglas/patrones_cliente.py`, `senales`): lecturas sugeridas con umbrales
fijos (`UMBRALES`), por ejemplo resolver tarde en ≥ 50% («suele»), ≥ 25% («con frecuencia»),
desiertas ≥ 30%, relicitadas ≥ 25% del universo, ≥ 5 reclamos por pago cada 100 compras. Cada
una trae el texto con sus cifras exactas, las rutas, códigos de su evidencia, el nivel y la
fuerza: «fuerte» con n ≥ 30 y métricas no preliminares, «moderada» con n ≥ 10, «débil» con menos.
Los umbrales son criterios de lectura, no normas: por eso la señal muestra la cifra. Toda señal
pasa su propio verificador (test).

**Verificación** (`verificar_patrones`), punto por punto:

- las rutas citadas deben existir en las métricas;
- los números de la afirmación deben estar en esas cifras o en la cobertura (`numeros.huerfanos`,
  §8). Constantes como «30 días» o «12 meses» valen solo para la cifra cuya definición las trae;
- los códigos deben ser del universo y aparecer en la evidencia de las cifras citadas;
- una cifra con `pocos_datos` obliga a decirlo («con pocos casos»…);
- los juicios globales («confiable», «riesgoso», «buen pagador»…) van solo en la síntesis y con
  patrones de al menos dos temas distintos;
- con métricas preliminares, la síntesis (o cada patrón) debe decir «preliminar»;
- como máximo 8 patrones y 900 caracteres de síntesis.

`cliente_patrones_registrar` recalcula las métricas desde lo guardado (universo + caché del
historial), sin red ni descargas, y no registra nada antes de la muestra preliminar. Si el
`metricas_id` que trae el LLM ya no coincide (el historial siguió bajando), verifica contra las
actuales y lo avisa. El informe aceptado queda en la tabla `cliente_patrones` de la base del
conector.

**Probado en vivo** con Castro por el servidor MCP (identificación real en Mercado Público;
universo e historial de la caché). Los patrones los redacté yo haciendo de LLM del cliente: no
hubo llamada a un modelo externo. Un borrador con «atrasa en promedio 12 días» y «poco cumplidor»
dentro de un patrón fue rechazado con los dos motivos; el corregido (plazos, desiertas,
relicitaciones, competencia y pago, más una síntesis) quedó registrado.

Esa prueba destapó dos fallas, corregidas y con test:
- el verificador traía constantes fijas (30, 100, 5, 12) válidas para cualquier patrón, así que
  el «12» inventado pasaba por los «12 meses» del pago;
- las métricas dependían del orden de llegada de los registros: con empates, los ejemplos y el
  `metricas_id` cambiaban entre una llamada y otra, y un código correcto se rechazaba. Ahora
  `metricas_cliente` ordena registros y universo por código.

`tests/fixtures/cliente/castro_metricas.json` guarda las métricas reales de Castro completo (datos
públicos de Mercado Público) para probar señales y verificación con datos verdaderos.

## Paso 4 del expediente: «Análisis del cliente»

Está entre «Bases y hallazgos» y «Precio y riesgo». Usa lo guardado; no vuelve a consultar la red al abrirlo.

- **Sin análisis:** invita a hacerlo. El botón corre `cliente_analizar` en Python, sin IA
  (`frontend/servidor/cliente_panel.py`), y muestra el avance. Si hay varios organismos con ese nombre, pregunta cuál es.
- **Con análisis:** muestra las cifras principales (con los reclamos por pago), adjudicadas y desiertas por año, y una
  tarjeta con un carrusel para elegir el resto de los gráficos: uno por cada dato del documento. La lista la arma
  `_graficos` en `agente/reglas/panel_cliente.py`; para sumar uno basta agregarlo ahí.
- **Documento:** el resumen completo en Markdown se abre ahí mismo y se descarga, igual que la planilla con todas las
  licitaciones. Se arma al pedirlo, desde la extracción guardada, así que siempre está al día.
- **Chat:** la IA recibe ese mismo documento en el primer mensaje (y otra vez si cambia el análisis) y usa `cliente_datos`
  para lo que pida el detalle de una licitación.

Límites de los datos:

- Las ampliaciones del plazo no vienen en los archivos masivos. Al analizar desde el expediente se revisan una por una
  hasta juntar 60 licitaciones terminadas, repartidas entre los años; el gráfico dice cuántas se revisaron.
- De los pagos solo se publica el número de reclamos en 12 meses de todo el organismo, no los días de atraso.

| Ruta | Qué hace |
|---|---|
| `GET /api/clientes/:codigo/panel` | Datos de los gráficos |
| `GET /api/clientes/:codigo/documento` · `/planilla` | Descarga en Markdown · CSV |
| `POST /api/clientes/:codigo/analizar` | Inicia el análisis; `GET` entrega el avance |

## Posibles competidores

Debajo del análisis, el paso 4 propone hasta 8 empresas (`agente/reglas/candidatos_competencia.py`). Una empresa es
candidata si el organismo está entre los tres donde más ha ofertado, o si lo está la región y además trabaja con ese tipo
de organismo. Sus precios salen de `competidores_analizar`, que no cambió. No usa red ni IA. En el chat, la herramienta
`competidores_posibles` hace lo mismo y revisa una empresa puntual.

- **Precisión medida**, aprendiendo con 2019-2024 y probando con 2025-2026. Se recalcula cada vez que se rehace la base:

  | | Licitaciones de prueba | Propuestas que ofertaron | Con al menos un acierto |
  |---|---|---|---|
  | Obras O1 del MOP | 1.280 | 17,7% | 72,3% |
  | Municipalidades | 6.521 | 5,5% | 34,3% |

- **Antigüedad:** los datos van de 2019 a diciembre de 2026 en todos los organismos. Método, actualización y límites:
  `docs/base-competidores.md`.
- **Privacidad:** la base reemplaza por un código a toda persona natural, EIRL o nombre sin forma societaria que traiga un
  nombre de pila (`seudonimizar_personas`), mirando también la razón social. Conserva sus estadísticas, pero ya no se las puede buscar ni proponer.
