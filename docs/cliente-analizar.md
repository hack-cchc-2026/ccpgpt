# Herramienta `cliente_analizar`: historial del mandante de una licitación

Hack CChC 2026 · propuesta del 19-dic-2026 · estado: **diseño (sin código todavía)**

## Qué pide el usuario

> «Analízame al cliente de la licitación 1234-56-LR26»
> «¿Cómo licita la Municipalidad de Castro?»

El «cliente» es el **organismo comprador (mandante)**. La herramienta trae todas sus licitaciones
de un periodo, calcula con código cómo se comporta como comprador y le entrega al LLM esas cifras
junto con una **guía de lectura** para que las interprete bien.

## Respuesta corta: ¿el LLM solo necesita contexto?

En parte. Hay dos piezas:

1. **Cifras calculadas con código.** Tasa de desiertas, brecha adjudicado / presupuesto, oferentes
   por licitación, relicitaciones y plazos se calculan en Python con un `calculo_id`, como el
   resto del repo. Si el LLM suma o promedia 100 filas a mano, se equivoca y el verificador F4 no
   puede revisar el número.
2. **Contexto para interpretar.** Qué tasa es normal según el universo, cuándo la muestra es
   chica, qué no se puede concluir y cómo conectar cada señal con la decisión de ofertar. Esto va
   en la respuesta de la herramienta (`guia_lectura`) y en la descripción MCP.

El LLM escribe el análisis. No calcula las cifras.

## Diagrama de flujo

```mermaid
flowchart TD
    U["Usuario: «analiza al cliente de la licitación X»<br/>o «¿cómo licita el organismo Y?»"] --> RT["pedido_enrutar (sin red, por regex)<br/>intención nueva: analizar_cliente"]

    RT --> Q{"¿Qué trae el pedido?"}
    Q -->|"A. código MP<br/>(_RE_CODIGO_MP)"| FOTO{"¿Hay foto local?<br/>fotos/código/licitacion.json"}
    Q -->|"B. sin código, pero hay<br/>licitación abierta («este cliente»)"| LEE
    Q -->|"C. nombre de organismo<br/>(«Municipalidad de Castro»)"| NOM["nombre del organismo<br/>(texto del usuario)"]
    Q -->|"D. nada que buscar"| P0["Una sola pregunta:<br/>¿qué licitación u organismo?"]
    P0 --> RT

    FOTO -->|"sí"| LEE["Leer la foto (sin red):<br/>mandante, unidad_compra,<br/>región, tipo"]
    FOTO -->|"no"| DESC["licitacion_descargar ✅ (~2 s)<br/>ficha + OCDS → guarda la foto"]
    DESC --> LEE
    LEE --> NOM2["nombre oficial del mandante<br/>(ej. «I MUNICIPALIDAD DE CARAHUE»)"]

    NOM2 --> RES["resolver_comprador ✅<br/>autocompletar de organismos MP → id del buscador<br/>⚠️ el id de OCDS (CL-MP-4507) no sirve aquí"]
    NOM --> RES
    RES --> AMB{"¿Calce exacto<br/>con un organismo?"}
    AMB -->|"sí (rama A/B casi siempre)"| MID["organismo_id del buscador + nombre<br/>(+ unidad de compra si vino de una licitación)"]
    AMB -->|"varios o ninguno (rama C)"| PREG["Mostrar candidatos y preguntar<br/>(no elegir por el usuario)"]
    PREG --> MID

    MID --> CL["cliente_analizar 🆕"]

    subgraph RED["Extracción (única zona con red, solo lectura)"]
        CL --> B["buscar ✅ estado=todas, comprador=id,<br/>desde/hasta (ej. 36 meses), categoria=obras<br/>⚠️ hoy filtra por nombre y corta en 100"]
        B --> PAG["Paginar todo el periodo 🆕<br/>(por año si pasa de 100)"]
        PAG --> OCDS["OCDS tender + award por licitación ✅<br/>presupuesto, adjudicado, n_oferentes, fechas<br/>⚠️ hoy solo en mercado_consultar, máx. 15"]
    end

    OCDS --> HIS[("Historial local del cliente<br/>JSON con hash, sin RUT ni nombres de proveedores")]

    subgraph LOCAL["Cálculo determinista (sin red, sin LLM)"]
        HIS --> M1["Volumen y mezcla: licitaciones por año,<br/>tipo (L1…LR, O1), montos"]
        HIS --> M2["Resultados: adjudicada / desierta /<br/>revocada / suspendida (tasas con n)"]
        HIS --> M3["Precio: brecha adjudicado / presupuesto<br/>(mediana, P25-P75)"]
        HIS --> M4["Competencia: oferentes por licitación<br/>(mediana, % con 1 solo oferente)"]
        HIS --> M5["Relicitaciones: mismo nombre de obra<br/>repetido (calce de bip/licitaciones.py ✅)"]
        HIS --> M6["Plazos: publicación→cierre→adjudicación;<br/>compras y reclamos por pago 12 m ✅"]
        M1 & M2 & M3 & M4 & M5 & M6 --> CMP["Comparar con tasas base del repo<br/>(MOP O1 6,1% / 27,8%; M7 ~1%)<br/>y marcar muestras chicas"]
        CMP --> REG["registro.py ✅ → calculo_id"]
    end

    REG --> OUT["Respuesta de la herramienta:<br/>metricas + licitaciones_ejemplo + avisos<br/>+ guia_lectura 🆕"]

    OUT --> LLM["LLM redacta el perfil del cliente<br/>(cada cifra con calculo_id)"]
    LLM --> REL{"¿Viene de una licitación abierta?"}
    REL -->|"sí"| CTX["Conectar con la decisión:<br/>riesgo_hibrido_evaluar (n_competidores, brecha)<br/>y diagnostico_armar"]
    REL -->|"no"| FIN
    CTX --> FIN["Output al usuario: perfil del cliente,<br/>señales a favor / en contra, supuestos visibles"]
    FIN --> HUM["Humano revisa (hallazgos pendientes)"]
```

Leyenda: ✅ ya existe · ⚠️ existe pero hay que ajustarlo · 🆕 hay que construirlo.

## Detalle: cómo se identifica al cliente (primera parte del flujo)

**Primera división: qué trae el pedido.** La hace `pedido_enrutar`, sin red y con las
expresiones que ya tiene `agente/router.py`:

| Caso | Cómo se detecta | Ejemplo |
| --- | --- | --- |
| A. Código de Mercado Público | `_RE_CODIGO_MP` (ya existe) | «analiza al cliente de la 3587-30-LE26» |
| B. Sin código, con licitación abierta | No hay código y la sesión tiene un caso abierto; el texto dice «este cliente», «el mandante», «el organismo» | «¿y cómo es este cliente?» |
| C. Nombre de organismo | Palabras como municipalidad, SERVIU, vialidad, GORE (`_detectar_institucion` y `_COMPRADORES` ya existen; hay que extraer el nombre completo) | «¿cómo licita la Municipalidad de Castro?» |
| D. Nada | Ni código ni organismo | «analiza al cliente» sin caso abierto → una pregunta |

Un código BIP o el nombre de una obra («el cliente del hospital de Ancud») quedan fuera de la
primera versión. Se podrían resolver con `proyecto_historial`, que ya trae las licitaciones de
la obra con su organismo.

**«¿Hay foto local?» (solo caso A).** «Descargada» significa que existe
`fotos/<código>/licitacion.json`. Es lo que revisa `Sesion.fotos()` en `conector/sesion.py:218`.

- **Sí:** se lee la foto sin red. Trae `mandante`, `unidad_compra`, `region` y `tipo_licitacion`.
- **No:** se llama `licitacion_descargar` (~2 s, ficha + OCDS). Guarda la foto, así que la misma
  licitación queda lista para `caso_abrir`, `riesgo_hibrido_evaluar`, etc.

El caso B llega al mismo punto: lee la foto del caso abierto.

**El paso que sigue: pasar del nombre al id del buscador.** De la foto sale el **nombre oficial**
del mandante, no un id que el buscador entienda. Lo medimos en vivo el 19-12-2026:

| Licitación | Mandante | id en OCDS (`mandante_id_mp`) | id en el buscador (`resolver_comprador`) |
| --- | --- | --- | --- |
| 3587-30-LE26 | I MUNICIPALIDAD DE CARAHUE | CL-MP-4507 | 115186 |
| 4483-28-LP26 | I MUNICIPALIDAD DE TIERRA AMARILLA | CL-MP-5399 | 7360 |

Por eso el nombre pasa por `resolver_comprador`, que devuelve `[{id, nombre}]`:

- En los casos A y B el nombre es el oficial y suele calzar exacto con un solo organismo: se toma
  sin preguntar.
- En el caso C el usuario escribe a su manera («castro» trae varios organismos): se muestran los
  candidatos y se pregunta, igual que hace `proyecto_historial` con las obras ambiguas.

**Organismo o unidad de compra.** En OCDS el comprador viene como
«I MUNICIPALIDAD DE CARAHUE | Departamento de Salud Municipal Carahue»: organismo y unidad. El
buscador filtra por **organismo** (toda la municipalidad). La propuesta es analizar el organismo
y separar por unidad cuando se enriquece con OCDS, porque SECPLAN y Salud licitan distinto.

## ¿Están las herramientas de extracción?

Casi todas. Faltan tres ajustes, todos en `extractor/`:

| Necesidad | Qué hay hoy | Brecha |
| --- | --- | --- |
| Identificar al cliente desde la licitación | `licitacion_descargar` guarda `mandante` y `mandante_id_mp` (`extractor/foto.py:179`) | ⚠️ `mandante_id_mp` es el id de OCDS (`CL-MP-4507`) y **no** sirve para el filtro de comprador del buscador (`115186`). Medido el 19-12-2026 con 3587-30-LE26 y 4483-28-LP26. Hay que pasar el **nombre** del mandante por `resolver_comprador`. |
| Identificar al cliente desde un nombre | `resolver_comprador` (`extractor/busqueda.py:279`) | Ninguna; si hay varios, se pregunta |
| Listar todas sus licitaciones | `buscar(comprador=..., estado="todas", desde, hasta)` | ⚠️ Solo acepta el **nombre** y manda todos los ids que calcen («castro» puede traer varios organismos). Hay que aceptar el **id** directo. ⚠️ `max_resultados` corta en 100 (`MAX_PAGINAS` = 30 páginas = 300). Para periodos largos, partir la consulta por año. |
| Presupuesto, adjudicado y n.º de oferentes | `ocds.leer_tender` y `ocds.leer_award`; los usa `extraer_comparables_mercado` | ⚠️ Está metido dentro de comparables y limitado a 15. Hay que sacarlo a una función reutilizable para N licitaciones, con caché y pausa entre llamadas. |
| Relicitaciones | `bip/licitaciones.py` (`calce` por nombre, ponderado por rareza) | Reutilizar para agrupar licitaciones del mismo cliente que repiten obra |
| Comportamiento de pago | `compras_12m` y `reclamos_pago_12m` en cada fila del buscador | Ninguna |
| `calculo_id` | `agente/herramientas/registro.py` | Ninguna |

**Lo que no se puede obtener (y la guía debe decirlo):**

- **Quién gana con este cliente.** El repo no guarda RUT ni nombres de proveedores, por diseño
  (ver `extractor/mercado.py`). La herramienta puede decir «mediana de 3 oferentes», no «siempre
  gana la empresa Z».
- **Licitaciones sin ninguna oferta.** No están en los datos abiertos, así que la tasa de desierta
  sale baja (misma advertencia del README sobre el ~1% de M7).
- **Ejecución de obra.** No hay datos de atrasos, multas ni liquidaciones del contrato. Solo se ven
  los reclamos por pago no oportuno.

## Contenido de `guia_lectura` (el contexto para el LLM)

Esto es lo que hace que el análisis salga bien. Borrador:

1. **Universo y muestra.** Di siempre cuántas licitaciones respaldan cada tasa. Con menos de 10
   adjudicadas o desiertas, no hables de tendencia: di «pocas observaciones».
2. **Compara con el universo correcto.** Para obras MOP O1, la tasa base de desierta es 8% a 10%.
   Para todos los mandantes con al menos una oferta, ~1%. No compares la tasa del cliente con
   la de otro universo.
3. **Brecha adjudicado / presupuesto.** Si la mediana pasa de 1,0, el cliente suele adjudicar
   sobre su presupuesto: su presupuesto oficial está bajo y conviene traerlo a hoy con
   `presupuesto_actualizar`. Si está bajo 0,85, la competencia aprieta precios.
4. **Competencia.** La mediana de oferentes es el mejor dato histórico para `n_competidores`
   en `riesgo_hibrido_evaluar`. Dilo y propónlo como valor.
5. **Relicitaciones.** Una obra licitada dos o más veces indica presupuesto corto o bases con
   problemas. Nombra las obras repetidas con su código.
6. **Pago.** Reclamos por pago no oportuno en 12 meses son riesgo de caja para la constructora.
   Muéstralos junto al número de compras, no solos.
7. **Qué no concluir.** No atribuyas intención al organismo. No digas quién gana. No inventes
   causas de una desierta: si no hay acta, di que no se sabe.
8. **Cierre.** Termina con señales a favor y en contra de ofertarle a este cliente, cada una con
   su `calculo_id`, y con los supuestos que la constructora debe revisar.

## Pasos propuestos para construirla

1. `extractor/busqueda.py`: aceptar `comprador_id` (además del nombre) y partir por año cuando
   el periodo trae más de 100 resultados.
2. `extractor/ocds.py` o un módulo nuevo `extractor/historial_comprador.py`: enriquecer N
   licitaciones con OCDS, con caché en disco y límite de llamadas.
3. `agente/reglas/cliente.py`: métricas deterministas, comparación con tasas base y `calculo_id`.
4. `conector/servidor.py` y `conector/sesion.py`: herramienta MCP `cliente_analizar` con su
   descripción y `guia_lectura`.
5. `agente/router.py`: intención `analizar_cliente` en `pedido_enrutar`.
6. `tests/`: pruebas sin red con HTML y OCDS grabados, más un eval en `evals/` que revise que el
   LLM cita `calculo_id` y no nombra proveedores.
