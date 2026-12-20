# Base de competidores

`agente/datos/competidores_mop.json`: cómo ha ofertado cada empresa en obras públicas. La usan `competidores_analizar`
y `competidores_posibles`.

## Actualizar

```bash
python -m extractor.ofertas                  # baja lo que cambió, lo lee y rehace la base
python -m extractor.ofertas --sin-refrescar  # sin preguntar si cambiaron los meses que ya están
```

La primera vez baja 96 meses (~1,9 GB). Si se corta, se repite el mismo comando: retoma las descargas a medias y no relee
lo guardado. Si falta un mes, no rehace la base. `python -m agente.datos.construir_competidores` la rehace sin red.

Los archivos crudos y `ofertas_obras.sqlite`, con el RUT de cada oferente, quedan en `estado/masivo/` (o en
`CCPGPT_MASIVO`), fuera del repositorio. **Nunca deben subirse.**

## Método

1. **Fuente única:** los CSV mensuales de ChileCompra desde enero de 2019, para todos los organismos. Se usan las
   licitaciones marcadas `Obras = 2`; así quedan fuera las consultorías y las compras de servicios.
2. **Oferta total:** suma de los ítems de cada proveedor. El CSV repite filas, así que se toma una por ítem. Si alguien presentó
   ofertas alternativas, vale la elegida; si no hay, la aceptada, la más completa y la más barata, en ese orden.
3. **Comparación entre rivales:** solo ofertas en la misma moneda y por la misma cantidad de ítems. Se descartan las que están
   bajo 0,3 o sobre 3 veces la mediana (errores de escala).
4. **Presupuesto oficial:** `MontoEstimado` solo si `VisibilidadMonto = 1`. **Excepción: las O1**, que nunca lo marcan
   visible. Se usa, salvo que sea igual a lo adjudicado.
5. **Ganadas:** solo cuentan licitaciones adjudicadas. `MontoLineaAdjudica` ya viene multiplicado por la cantidad.
6. **Empresas:** entran las que tienen 2 ofertas o más.

El suavizado y los perfiles no cambiaron: cada empresa se acerca al promedio según cuántas ofertas tenga (`PRIOR_M = 5`).

`fuente_oficial` dice de dónde sale la razón contra el presupuesto: `mop_o1`, `o1_otros` o `chilecompra_obras`. No se
mezclan, porque fuera de las O1 la razón ronda 0,82 y en las O1, 1: probablemente el presupuesto trae IVA y las ofertas no.

`adjudicadas_recientes` trae hasta 3 licitaciones ganadas en los últimos 2 años. Son **adjudicadas**: el registro no dice si la
obra partió, sigue o terminó.

## Privacidad

Las personas naturales, las EIRL y quienes no muestran una forma societaria en ningún nombre registrado quedan con un código, sin RUT, nombre ni
adjudicaciones: con el código de una licitación se llega al nombre en la ficha pública. Se revisa también la razón social,
porque el nombre suele ser de fantasía y la mitad de las EIRL no se reconoce por él.

## Verificación (19-12-2026)

- **Contra el registro público:** en 56 licitaciones de 2019 a 2026 (MOP, municipalidades, otros organismos y varias con más de un
  ítem), los oferentes y el ganador coinciden con las actas de apertura y adjudicación en las 56. También coinciden los 183 montos
  que publican las actas; las ofertas rechazadas no muestran su monto ahí.
- **Contra la base anterior:** en las 6.391 licitaciones del MOP comunes coinciden los oferentes, los ganadores y todos los
  montos válidos. Las 1.659 que ya no están no están marcadas como obra en ChileCompra.
- **Perfiles de precio** (obras O1 del MOP, mismas fórmulas en ambas columnas):

| | Aprende 2019-2022, prueba 2023-2024 | Aprende 2019-2024, prueba 2025-2026 |
|---|---|---|
| Ofertas de empresas ya conocidas | 83,1% | 88,1% |
| Correlación entre el sesgo pasado y el futuro | 0,60 | 0,63 |
| Acierta quién ofertará más bajo, entre dos empresas | 64,6% | 61,9% |
| Lo mismo, si su historial difiere en 8 puntos o más | 73,7% | 68,8% |
| AUC para anticipar al ganador, solo con el precio | 0,665 | 0,711 |
| AUC sumando el historial de los rivales | 0,705 | 0,765 |

## Límites

- El mes en curso está incompleto, y una licitación aparece cuando ya tiene ofertas.
- Todas las ofertas pesan igual: una de 2019 vale lo mismo que una de 2026.
- A una empresa con obras O1 en el MOP se le informa esa razón contra el presupuesto, también al mirar una municipalidad.
- Fuera del MOP, la propuesta acierta poco: hay muchas más empresas locales con poco historial.
