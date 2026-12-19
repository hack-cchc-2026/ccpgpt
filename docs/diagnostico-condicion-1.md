# Diagnóstico del flujo de la Condición 1 (de la entrada al resultado)

**Fecha:** 19-12-2026 · **Código revisado:** `main` en el commit `0176a00` · **Alcance:** desde que entra
el pedido hasta que la persona aprueba, por el camino del conector MCP (el que hoy funciona de
punta a punta) y, para comparar, por el panel web y el ciclo con API.

## Cómo se hizo

1. Se leyó el código de cada etapa: `agente/router.py`, `conector/servidor.py`, `conector/sesion.py`,
   `agente/reglas/presupuesto.py`, `agente/reglas/riesgo_hibrido.py`, `modelos/riesgo_desierta/`,
   `agente/herramientas/` y `frontend/`.
2. Se probó el router con 10 pedidos realistas.
3. Se corrió la Condición 1 sin red, con las mismas funciones que usa el conector, sobre una
   licitación real descargada (`6-36-LP26`, SERVIU Tarapacá) y sobre el caso sintético `C01`.
4. Se intentó registrar hallazgos con cifras del motor de riesgo para probar el verificador F4.
5. Suite completa sobre una copia limpia de `0176a00`: 333 tests pasan y 5 se omiten.

> **Trabajo en curso que toca este diagnóstico.** Mientras se revisaba, alguien estaba cambiando
> `agente/reglas/riesgo_hibrido.py` en la carpeta del repositorio, sin commit: un logit de desierta
> por brecha para O1 (`modelo_desierta_brecha_o1.json`), M7 con el monto oficial y P(ganar)
> calibrada (`modelos/riesgo_ganar/`). Eso apunta justo a D10 y D11. A esa hora dejaba 1 test
> fallando (`test_propiedades_matematicas_cuantiles_monotonicidad_y_plazos_largos`). Todo lo de
> abajo describe el commit `0176a00`, no ese trabajo.

No se probó con red (Mercado Público, BIP en vivo, mindicador) ni con un modelo de IA real: el
diagnóstico es sobre lo que el código hace y le indica a la IA.

---

## 1. El flujo hoy, etapa por etapa

| # | Etapa | Qué existe | Estado real en la Condición 1 |
|---|---|---|---|
| 0 | Entrada y router (`pedido_enrutar`) | Clasificador determinista y plan de herramientas | 🔴 Clasifica mal las preguntas centrales del producto (D1) |
| 1 | Historia del proyecto (`proyecto_historial`: BIP + MP + SEIA) | Tool completo con unión de códigos BIP | 🟠 En esta máquina falla: falta el paquete y la base del BIP (D6) |
| 2 | Licitación (`licitacion_descargar` → `caso_abrir`) | Extractor real, F0 y F2 | 🟢 Funciona; 🟠 sin adjuntos no hay revisión documental (D7) |
| 3 | Calidad de datos (`dato_validar`) | 7 banderas | 🟢 Funciona y detecta problemas reales |
| 4 | Presupuesto al presente (`presupuesto_actualizar`) | INE IPMIC por partida o global, sensibilidad y estrés | 🟠 Funciona, pero el plan de la Condición 1 no lo llama (D2) y la fecha base casi siempre es supuesta (D8) |
| 5 | Modelo predictivo (M7 + Monte Carlo) | `riesgo_hibrido_evaluar` | 🔴 No lo llama el plan (D2); no usa la brecha, que es la tesis (D10); los resultados vienen de supuestos por defecto (D11) |
| 6 | Matriz de riesgo y reducción de incertidumbre | Dentro de `riesgo_hibrido_evaluar` | 🟠 Existe, pero no llega a la salida (D2, D12) |
| 7 | Salida 1 y verificación F4 | `SalidaCondicion1` y `puertos_hibridos_para_caso` | 🔴 Nadie la arma en producción; el resumen final no pasa por F4 (D12) |
| 8 | Aprobación humana (panel) | Bandeja y hallazgos del conector | 🟠 El panel no muestra nada de la Condición 1 (D15) |

**En una frase:** las piezas de la Condición 1 están construidas y probadas por separado, pero el
flujo no las encadena. El router y las instrucciones le dicen a la IA que el presupuesto y el riesgo
están «desconectados», y nadie arma la salida 1.

---

## 2. Puntos débiles

Severidad: **crítica** = rompe la demo o el argumento central; **alta** = da un resultado engañoso
o falla en un caso común; **media** = fricción o riesgo acotado.

### Entrada y router

**D1 · Crítica: el router manda a la ruta rápida las preguntas que el producto promete responder.**
Resultado de `clasificar_rapido` + `plan_ejecucion`:

| Pedido | Ruta | Pasos | Debería |
|---|---|---|---|
| «Como constructora, ¿vale la pena ofertar en 6-36-LP26?» | Condición 2 | descargar, abrir, ver, validar | Condición 1 con riesgo y valor esperado |
| «Dame la matriz de riesgo y Monte Carlo de 1019-86-LE24» | Condición 2 | ídem | Condición 1 |
| «Soy del MOP, voy a publicar una de 800 millones, ¿qué riesgo tiene?» | Condición 1 | historial BIP, buscar en MP, descargar | Simulación con `monto_clp` (no hay licitación todavía) |
| «¿Qué riesgo hay de que 6-36-LP26 quede desierta?» | Condición 1 | historial, descargar, abrir, validar, hallazgos | Igual, más el riesgo (que no está en el plan) |

Causa: la lista `_SEÑALES_VIDA_PROYECTO` (`agente/router.py:42`) no tiene «ofertar», «vale la
pena», «riesgo», «matriz», «Monte Carlo», «margen» ni «antes de publicar», y un código MP sin señal
de «vida» cae en la Condición 2 (`router.py:168`). El caso del mandante antes de publicar no tiene
ruta propia.

**D2 · Crítica: el plan de la Condición 1 nunca llama al presupuesto ni al riesgo, y le prohíbe a la IA usarlos.**
- `plan_ejecucion` (`router.py:390`) devuelve historial → descargar → abrir → validar →
  hallazgos, más `modulos_desconectados: ["presupuesto", "modelo_predictivo", "matriz_riesgo"]` y
  la nota «no inventes proyecciones ni puntajes».
- Las instrucciones del servidor MCP (`conector/servidor.py:30`) y la descripción de
  `pedido_enrutar` (`servidor.py:189`) repiten que están desconectados.
- Pero `presupuesto_actualizar`, `riesgo_hibrido_evaluar` y `mercado_consultar` ya están en el
  mismo servidor, y `puertos_hibridos_para_caso` (`agente/reglas/riesgo_hibrido.py:1255`) ya conecta
  los tres puertos. Solo lo usan los tests.

Una IA obediente no los llamará. Una que los llame recibe instrucciones contradictorias.

**D3 · Alta: el orden del plan pierde el vínculo licitación ↔ proyecto.**
Con código MP, el plan parte por `proyecto_historial`, pero no dice con qué consulta: el historial
necesita nombre o código BIP, y la ficha de `6-36-LP26` trae `codigo_bip: null`. Lo lógico es
descargar primero, sacar nombre y BIP de la ficha y luego pedir el historial. Sin código MP, el
plan termina en `licitacion_descargar` sin `caso_abrir`, así que no llega a revisión ni a riesgo.

**D4 · Media: el SEIA figura como fuente pero no hay paso que lo traiga.** El plan nunca incluye
`seia_expediente`, y el expediente solo existe si la persona lo guardó a mano antes.

**D5 · Media: falta el modo (mandante u ofertante) en la mayoría de los pedidos.** `caso_abrir` lo
exige, pero el plan no dice que hay que preguntarlo. Además «MOP», «SERVIU» y «municipalidad»
están en `_SEÑALES_MANDANTE` pero `_detectar_modo` no los usa (`router.py:97`).

### Extracción

**D6 · Alta (entorno): la primera herramienta de la Condición 1 no corre en esta máquina.**
`proyecto_historial` responde «Falta instalar el tool del BIP» en `.venv` (no están los extras
`[bip]`: falla `import polars`) y tampoco está la base `datos/bip/bip.parquet` (~335 MB, `conector/sesion.py:210`). Si el
computador de la demo está igual, la Condición 1 se cae en el paso 1.

**D7 · Alta: sin adjuntos no hay Condición 1 completa.** Bases, EETT e itemizado piden CAPTCHA
humano. `6-36-LP26` tiene un solo documento y 0 candidatos. Sin itemizado, el presupuesto se
actualiza de forma global y la revisión documental queda vacía.

### Presupuesto al presente

**D8 · Alta: la fecha base del presupuesto casi siempre es un supuesto.** En los dos casos probados
el motor usó `supuesto_rezago` de 12 meses porque ChileCompra no publica la fecha de cálculo. El
«+8,06 %» de `6-36-LP26` es consecuencia directa de ese supuesto. La tabla de sensibilidad
(6/12/18/24 meses) existe, pero nada obliga a mostrarla junto a la cifra.

**D9 · Crítica: si el itemizado no cuadra con la ficha, el motor simula igual sobre el monto equivocado.**
En `C01` el itemizado suma $146.564.000 y la ficha dice $450.000.000 (razón 0,33). El motor lo marca
como riesgo crítico en la matriz (bien), pero toma el itemizado como presupuesto y corre M7, Monte
Carlo y valor esperado sobre $143 millones. La persona recibe un margen y un precio óptimo calculados
sobre un tercio de la obra.

### Modelo predictivo

**D10 · Crítica: el modelo de desierta no mide la cadena que el proyecto dice demostrar.**
- La tesis es «presupuesto desfasado → desierta». M7 usa la tasa histórica y el volumen de la unidad
  de compra, el monto, si es SERVIU, si el monto es de $5 millones o menos y si viene en otra moneda,
  pero **no la brecha** entre presupuesto y mercado.
- La evidencia del propio equipo sí está en el repositorio: `agente/datos/presupuestos_mop_ref.json`
  trae `impacto_desierta_por_tramo` (5,7 % de desiertas bajo 0,9 de brecha, 36,8 % sobre 1,5) e
  `impacto_atraso_por_razon` (mediana de 78 a 329 días). `riesgo_hibrido.py` no las usa.
- A M7 se le pasa el **presupuesto actualizado** (`riesgo_hibrido.py:1007`), pero se entrenó con el
  monto publicado (y contaminado con montos adjudicados, según su propio README). Como el coeficiente
  del monto es negativo, actualizar el presupuesto hacia arriba **baja** el riesgo de desierta: lo
  contrario de la tesis.
- Hay dos definiciones de «desierta» que van a chocar frente al jurado: M7 tiene una tasa base de
  ~1 % (obras de Mercado Público 2020–2023), mientras el README del repositorio dice 6,1 % y
  27,8 % y las tablas MOP O1 van de 5,7 % a 36,8 %.
- *En curso, sin commit:* el trabajo descrito al inicio agrega la brecha y pasa el monto oficial a M7.

**D11 · Alta: el margen, la probabilidad de pérdida y el precio óptimo salen de supuestos por defecto.**
Si la persona no los entrega: costo = 88 % del presupuesto (`riesgo_hibrido.py:916`), 5
competidores, P(ganar) con una curva provisional anclada en 1/n (`riesgo_hibrido.py:194`), y desvío
y atraso con distribuciones triangulares sin calibrar. En `6-36-LP26` el «margen planificado 12 %»
sale directo del costo supuesto de 88 %, y el «margen esperado 6,32 %» es ese 12 % menos el desvío
y el atraso supuestos. El motor lo advierte en `advertencias`, pero el resultado se lee como una
medición. *En curso, sin commit:* P(ganar) calibrada con ofertas MOP O1.

### Salida y verificación

**D12 · Crítica: no existe la salida 1, y lo que lee la persona no pasa por F4.**
`SalidaCondicion1` y `armar_salida_condicion_1` solo se usan en tests. En el camino MCP, la IA de la
persona redacta el resumen final en texto libre. F4 verifica los hallazgos que se registran, pero no
las cifras de presupuesto y riesgo que la IA escribe en el chat. Es justo donde hay más números.

**D13 · Media: F4 verifica que la cita exista, no que respalde lo que se dice.**
Prueba en `C01`: un hallazgo de riesgo con cifras de `riesgo_hibrido_evaluar` se aceptó citando
el título «BASES ADMINISTRATIVAS…» de la página 1. Otras dos fricciones:
- Las cifras redondeadas se rechazan («5,8 %» frente a 5,77 del cálculo).
- Un segundo hallazgo del mismo tipo con la misma cita se bloquea como duplicado
  (`ejecutor.py:285`).

**D14 · Media: un `calculo_id` puede cambiar de contenido.** El id es un hash de caso, herramienta y
argumentos, no del resultado (`registro.py:42`). Con `usar_mercado_vivo` o `refrescar_ine`, la misma
llamada otro día da otras cifras con el mismo id, y `INSERT OR REPLACE` reemplaza las cifras de un
hallazgo ya registrado.

### Panel y ciclo con API

**D15 · Alta: el panel no muestra nada de la Condición 1.** No hay línea de tiempo del BIP, la vista
Presupuesto usa datos fijos de `frontend/src/datos/mercado.ts`, y la matriz y el Monte Carlo no
aparecen. Las decisiones de aprobar o descartar quedan en el navegador.

**D16 · Media: el ciclo con API (`agente/ciclo.py`, `evals`, modo «en vivo» del panel) es otro
producto.** No tiene router ni herramientas de presupuesto y riesgo (siguen las 7 del catálogo), y
corre solo el módulo C. Además `evals/grabaciones/` está vacía, así que no hay plan B sin internet.

---

## 3. Lo que está bien y conviene no tocar

- El extractor de Mercado Público y la frontera entre red y local (`fotos/`).
- `dato_validar`: detectó en `6-36-LP26` monto redondeado, mandante y tipo fuera de entrenamiento, y
  una discrepancia de fechas entre ficha y OCDS.
- El motor de presupuesto es determinista y auditable: cuadratura, impulsores por partida y
  sensibilidad.
- Monte Carlo reproducible: semilla fija, mismo resultado en dos corridas y ~20–50 ms.
- La matriz de riesgo prioriza bien en `C01`: pone la calidad del presupuesto base como riesgo
  principal.
- F4 hace bien lo básico: acepta cifras ligadas a un `calculo_id` y rechaza las que no lo están.

---

## 4. Pasos a seguir

La hackathon cierra el 20-12. Orden: primero lo que rompe la demo, después lo que hace honesto el
resultado.

### Antes de la demo

| # | Qué | Resuelve | Listo cuando |
|---|---|---|---|
| 1 | **Preparar el computador de la demo:** `pip install -e ".[bip]"`, `python -m bip --actualizar`, y bajar adjuntos y guardar el expediente SEIA de 1 o 2 licitaciones elegidas para la demo (con BIP, itemizado y EETT) | D6, D7, D4 | `proyecto_historial` responde para la obra elegida y `caso_abrir` muestra itemizado y candidatos |
| 2 | **Router:** agregar señales de riesgo y oferta a la Condición 1; ruta propia «mandante antes de publicar» con `monto_clp`; detectar modo con MOP, SERVIU y municipalidad | D1, D5 | Los pedidos de la tabla D1 dan la ruta esperada, en un test |
| 3 | **Conectar los puertos:** sacar «desconectados» de `INSTRUCCIONES`, de `pedido_enrutar` y de `plan_ejecucion`; agregar al plan `presupuesto_actualizar` y `riesgo_hibrido_evaluar` después de `caso_abrir`; reordenar a descargar → abrir → historial con nombre o BIP de la ficha | D2, D3 | `pedido_enrutar` de un pedido de la Condición 1 lista las dos herramientas y no menciona módulos desconectados |
| 4 | **Herramienta de salida 1** (por ejemplo, `diagnostico_armar`): arma `SalidaCondicion1` con `puertos_hibridos_para_caso`, con `calculo_id` y la lista de supuestos usados; la IA copia de ahí | D12 | Una corrida MCP termina con un JSON de salida 1 cuyos tres puertos dicen «conectado» |
| 5 | **Freno de cuadratura:** si el itemizado no está entre 0,9 y 1,1 veces la ficha (o 1,19 con IVA), no simular; pedir a la persona cuál monto usar o usar la ficha con aviso | D9 | En `C01` el motor pregunta o usa $450 millones, y lo dice |
| 6 | **Supuestos a la vista:** en la salida 1, un bloque fijo «supuestos» (rezago, costo 88 %, competidores, P(ganar) provisional) y la tabla de sensibilidad por rezago junto al presupuesto actualizado | D8, D11 | El resumen muestra qué cifras son supuestas sin que la IA tenga que deducirlo |
| 7 | **Grabar la demo** con el harness congelado (`--cliente grabar`) | D16 | «Grabado» corre sin red |

### Si alcanza el tiempo, o justo después

| # | Qué | Resuelve |
|---|---|---|
| 8 | **Riesgo por brecha:** calcular la razón entre el presupuesto publicado y el actualizado (o los comparables) y leer P(desierta) y días de atraso desde `impacto_desierta_por_tramo` e `impacto_atraso_por_razon`; mostrarlo junto a M7, con la definición de cada tasa. Pasarle a M7 el monto **publicado**, no el actualizado. *Ya en curso sin commit: terminarlo, dejar verde el test que falla y hacer commit* | D10 |
| 9 | **Panel de la Condición 1:** vista que lea la tabla `calculos` de `estado/conector.sqlite` (presupuesto, matriz, Monte Carlo) y la línea de tiempo del BIP; decisiones humanas a la tabla `correcciones` | D15 |
| 10 | **F4 más estricto:** `calculo_id` con hash del resultado (o no reemplazar); exigir que la cita de un hallazgo de presupuesto contenga una cifra o término del cálculo; tolerancia de redondeo explícita | D13, D14 |
| 11 | Reentrenar M7 con el presupuesto de la API (lo pide su README) y calibrar P(ganar) | D10, D11 |
| 12 | Llevar el router y las herramientas de riesgo al ciclo con API para que el panel «en vivo» haga la Condición 1 | D16 |

---

## 5. Límites de este diagnóstico

- Sin red: no se probó el historial BIP real, la búsqueda en Mercado Público ni el mercado en vivo.
- Sin modelo real: no se vio cómo una IA concreta sigue el plan; las conclusiones sobre la IA salen
  de lo que el código le indica.
- El repositorio cambia rápido (dos commits nuevos y cambios sin commit durante esta revisión):
  los números de línea y las cifras corresponden a `0176a00`, y se volvieron a correr sobre una
  copia limpia de ese commit.
