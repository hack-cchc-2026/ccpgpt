# Análisis de cliente (organismo comprador)

La constructora pregunta cómo se comporta un organismo comprador: si aplaza plazos, si paga a
tiempo, si deja licitaciones desiertas, si es confiable. El «cliente» es siempre el **organismo
comprador** (mandante): una municipalidad, un SERVIU, el MOP, un gobierno regional, la JUNJI…

## Flujo acordado

| Etapa | Qué hace | Estado |
|---|---|---|
| 1. Pedido | La persona escribe; puede no alcanzar para saber qué organismo es. | — |
| 2. Identificar | Router con intención `cliente` y bucle de aclaración (máx. 2); `cliente_analizar` resuelve el organismo en Mercado Público y su nombre en el BIP. | **Implementada** |
| 3. Universo | Licitaciones de obras del organismo en los últimos 5 años (Mercado Público por ventanas de fechas + proyectos BIP del organismo), unidas sin duplicados. | **Implementada** |
| 4. Historial | Foto de cada licitación (ficha + OCDS), todas, con caché en `fotos/`; historia BIP del proyecto vinculado. | **Implementada** (sin historia BIP) |
| 5. Métricas | Python: plazos (adjudicación programada vs real, días cierre→adjudicación, relicitaciones), resultado, montos, competencia, pago. Cada cifra con su n y sus códigos. | **Implementada** |
| 6. Patrones | El LLM describe patrones solo con esas cifras, citando código y n. | Pendiente |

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
(`extractor/historial.py`, clase `Descargador`) y espera hasta 15 s antes de responder con el
avance. El hilo sigue mientras el servidor MCP esté abierto; si se cierra, la próxima llamada
retoma desde la caché.

- **Fuente**: la misma foto del resto del arnés (`foto.extraer`: ficha pública + OCDS tender +
  OCDS award). Con ella se arma un registro compacto, `historial.json`, en
  `estado/historial_cliente/<código>/` (o en `CCPGPT_HISTORIAL`).
- **Programado vs real** (verificado con licitaciones de Castro): OCDS tender es la versión de
  la publicación, así que su `awardPeriod.endDate` es la adjudicación **programada** y su
  `tenderPeriod.endDate` el cierre programado. La ficha muestra el cronograma vigente: ya resuelta
  la licitación, su «Fecha de Adjudicación» es la **real** (igual al award) o la de la resolución
  si quedó desierta o revocada. La foto mezcla ambas con la ficha encima, por eso lo programado
  se lee del OCDS crudo. Sin ficha no se pone fecha real.
  Ej. 966131-81-LE22: programada el 14-10-2022, real el 15-11-2022 (32 días de atraso).
- **Registro**: estado, si es final, fechas programadas y reales, días (publicación→cierre,
  prórroga del cierre, cierre→resolución, atraso de la resolución), adjudicaciones, monto
  adjudicado, n.º de oferentes, reclamos por pago (12 meses), criterios y garantías.
- **Caché**: una licitación en estado final (adjudicada, desierta, revocada…) no se vuelve a
  bajar; una abierta se revisa a los 7 días; un código inexistente se reintenta al otro día. La
  ficha cruda (~280 KB) se borra tras leerla; con el MOP serían GB.
- **Orden**: intercala años, de lo más reciente a lo más antiguo, para que un historial a medias
  tenga una parte de cada año.
- **Ritmo**: `red.py` reserva el turno con candado (1 consulta por segundo y dominio, compartida
  entre el hilo y las llamadas de herramienta). Medido: ~4,4 s por licitación, así que Castro
  tarda ~17 min y el MOP horas. Tras 5 fallas de red seguidas el hilo se detiene y lo informa.
- **A la IA**: avance (listas, con error, pendientes y minutos restantes) y `datos_disponibles`:
  cuántas traen la adjudicación programada, la resolución real, ambas, el monto y los oferentes.
  Con Castro en vivo, 23 de 28 tenían ambas fechas.
- **Pendiente**: la historia BIP del proyecto vinculado a cada licitación (el CKAN no responde
  desde la nube).

## Etapa 5: métricas del cliente

`agente/reglas/metricas_cliente.py` (`metricas_cliente(universo, registros)`): cálculo puro, sin
red ni imports de extractor. `cliente_analizar` lo llama apenas hay registros de historial; con
historial parcial las métricas van con `cobertura` y la IA debe decir que son preliminares.

Cada cifra trae `n`, mediana, p25/p75, mínimo, máximo y los códigos de los casos mayores, o
casos/n/% con ejemplos; con menos de 10 casos va `pocos_datos`. No hay juicios: «confiable» o
«aplaza» los dirá el LLM en la etapa 6, solo con estas cifras.

| Grupo | Qué mide |
|---|---|
| `plazos` | Atraso de la resolución (real − programada, tolerancia 1 día), % resueltas tarde y % más de 30 días tarde, cierre→resolución, cierres prorrogados, días para ofertar, abiertas con la resolución ya vencida. |
| `resultados` | Cómo terminan las que tienen historial (adjudicada, desierta, revocada…) y el estado de todo el universo según el buscador. |
| `relicitaciones` | Mismo objeto licitado más de una vez: nombre sin «segundo llamado», «relicitación» ni números de llamado (3 palabras o más), o mismo código BIP. Trae la secuencia de cada grupo. |
| `montos` | Adjudicado/estimado, % sobre el estimado, montos y total adjudicado, sin monto publicado. |
| `competencia` | Oferentes por licitación, % con un solo oferente y % sin oferentes. |
| `pago` | Reclamos por pago no oportuno en 12 meses y compras del organismo (dato de todo el organismo, al día de la consulta). |
| `condiciones` | Peso del precio, criterios y garantías frecuentes. |
| `por_anio` | Licitaciones, cobertura del historial y atraso mediano por año. |

Hallazgos que cambiaron el diseño:

- **IVA**: en Castro, la mitad de las razones adjudicado/estimado daban exactamente 0,84
  (1/1,19): el award de OCDS trae el monto sin IVA y la ficha estima con IVA. Se marca con
  `adjudicado_igual_al_estimado_sin_iva` y una nota para que no se lea como rebaja.
- **Estado del award**: OCDS lo da como «active» o como «8-Adjudicada». Al reconocer solo el
  primero se perdían montos. Los registros llevan `version`; uno de una versión anterior se
  rehace desde la foto guardada, sin volver a bajar nada.

Medido en vivo con Castro, con 40 de 231 historiales (preliminar): atraso mediano 0 días (p75 9,
máximo 45, n = 33), 27% resueltas después de lo programado, 2 abiertas con la resolución
vencida, 44 objetos relicitados (45% del universo). Respuesta completa: ~15 KB.
