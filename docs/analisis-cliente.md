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
| 4. Historial | Foto de cada licitación (ficha + OCDS), todas, con caché en `fotos/`; historia BIP del proyecto vinculado. | Pendiente |
| 5. Métricas | Python: plazos (adjudicación programada vs real, días cierre→adjudicación, relicitaciones), resultado, montos, competencia, pago. Cada cifra con su n y sus códigos. | Pendiente |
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
