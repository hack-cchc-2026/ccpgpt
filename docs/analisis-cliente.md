# Análisis de cliente (organismo comprador)

La constructora pregunta cómo se comporta un organismo comprador: si aplaza plazos, si paga a
tiempo, si deja licitaciones desiertas, si es confiable. El «cliente» es siempre el **organismo
comprador** (mandante): una municipalidad, un SERVIU, el MOP, un gobierno regional, la JUNJI…

## Flujo acordado

| Etapa | Qué hace | Estado |
|---|---|---|
| 1. Pedido | La persona escribe; puede no alcanzar para saber qué organismo es. | — |
| 2. Identificar | Router con intención `cliente` y bucle de aclaración (máx. 2); `cliente_analizar` resuelve el organismo en Mercado Público y su nombre en el BIP. | **Implementada** |
| 3. Universo | Licitaciones de obras del organismo en los últimos 5 años (Mercado Público por ventanas de fechas + proyectos BIP del organismo), unidas sin duplicados. | Pendiente |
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
