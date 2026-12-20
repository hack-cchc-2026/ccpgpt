# Base masiva de licitaciones de obras

Reemplaza, para lo ya publicado, la descarga una por una del análisis de cliente. Código: `extractor/masivo.py`.

```bash
python -m extractor.masivo actualizar     # últimos 5 años; retoma donde quedó
python -m extractor.masivo estado
```

La primera vez baja ~3 GB (~1 hora: ChileCompra entrega lento y el barrido del buscador va a 1 consulta por
segundo). Después solo baja los archivos que cambiaron. Todo queda en `estado/masivo/` (o en `CCPGPT_MASIVO`),
fuera del repo. Sin la base, el análisis sigue en vivo como antes. La base guarda cuántos proveedores hubo, nunca
sus nombres ni RUT; los archivos crudos sí los traen y no deben salir de esa carpeta.

## Resultado (medido el 19-12-2026)

73.001 licitaciones de obras de 957 organismos, completas del 01-12-2021 al 30-11-2026.

| Organismo | Antes | Con la base |
|---|---|---|
| Municipalidad de Castro (231) | ~7 min | ~90 s en 3 llamadas, casi todo enlace con el BIP |
| MOP DCyF (6.106) | ~3 h (proyección) | **24 s** hasta las métricas, con el 90% del historial; el resto (~600 abiertas o recientes) sigue en segundo plano |

## Tres fuentes

| Fuente | Aporta | Le falta |
|---|---|---|
| CSV mensual de ChileCompra | Organismo, fechas, adjudicación programada, oferentes, monto adjudicado | Las sin ofertas |
| OCDS por año (Open Contracting) | Las sin ofertas, hasta junio de 2025; presupuesto publicado | Agosto y septiembre de 2025 casi vacíos; **desde julio de 2025 no trae las sin ofertas** |
| Barrido del buscador público | Las sin ofertas en los 22 meses que OCDS no cubre | Fechas de resolución |

`cobertura` decide mes a mes si la base está completa: hay CSV y, además, barrido del buscador u OCDS con al menos
el 95% de las del CSV y suficientes sin ofertas. Lo que no cubre se lee en vivo.

## Lo que el plan dejó por confirmar

- **Adjudicación programada**: sí viene, en `FechaEstimadaAdjudicacion`. Pero es la **última** reprogramación, no
  la original.
- **Resolución real**: `FechaAdjudicacion`, solo si el estado es final; antes repite la estimada.
- **Prórrogas del cierre**: no se pueden reconstruir; los archivos solo traen el cierre vigente.
- **Presupuesto**: si `VisibilidadMonto = 1`, `MontoEstimado` es el presupuesto publicado (igual a la ficha en las
  221 de Castro). Si es 0, no se usa.
- `CodigoOrganismo` es el mismo id del buscador.

| Campo de `historial.json` | Columna del CSV |
|---|---|
| `fechas.publicacion`, `cierre_real` | `FechaPublicacion`, `FechaCierre` |
| `fechas.adjudicacion_programada` | `FechaEstimadaAdjudicacion` |
| `fechas.resolucion_real` | `FechaAdjudicacion` |
| `monto_estimado_clp` | `MontoEstimado` con `VisibilidadMonto = 1` |
| `monto_adjudicado_clp` | award de OCDS; si falta, la suma de `MontoLineaAdjudica` (que ya viene multiplicado por la cantidad) |
| `n_oferentes` | `NumeroOferentes` |
| `criterios` (solo nombres) | `CriteriosEvaluacion` |
| ponderaciones, garantías, prórroga, reclamos | no vienen |

## Validación contra Castro, una por una

Universo idéntico. En las 221 comparables, estado, publicación, cierre y presupuesto calzan en el 100%, y el monto
adjudicado también donde ambas lo traen. Diferencias:

- **El atraso es un mínimo.** 37 de 221 tienen una adjudicación programada distinta, por las reprogramaciones. En
  las mismas 164 licitaciones, resueltas tarde: 47,6% en vivo, 38,4% con la base. Las métricas lo advierten
  (`plazos.nota_fecha_reprogramada`).
- **Las desiertas sin ofertas no traen fecha de resolución** y no entran en el atraso.
- **El método en vivo contaba mal los oferentes.** «Sin ofertas recibidas» del buscador quiere decir desierta: 36
  licitaciones de Castro que figuraban con 0 oferentes sí tuvieron. Sin oferentes: ~20%, no ~40%. Con la base se
  corrige; sin ella, `historial.py` todavía lo deduce así.
- **El MOP deja casi 2.000 obras O1 «Cerrada»** sin registrar cómo terminaron. Si el CSV lo dice y llevan más de
  180 días, se aceptan (35 de 36 seguían igual en vivo).

## Modelo de desiertas

`modelos/riesgo_desierta/entrenar.py` entrena M8 con esta base. Ver «M7 y M8» en su README.
