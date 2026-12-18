# Datos de mop-sobreprecio

## Qué está en el repositorio

- `scripts/`: todos los scripts del análisis MOP (2019-2025).
- `salida/v2/` y `salida/llm/`: salidas del análisis, **con los RUT seudonimizados**.

## Seudonimización

El repositorio es público. Antes de subir, `scripts/seudonimizar_salidas.py` cambió cada RUT por un código:

- `J-xxxxxxxxxx`: persona jurídica (RUT de 50.000.000 o más).
- `N-xxxxxxxxxx`: persona natural.

El código es HMAC-SHA256 con una clave que solo tiene Matías, así que el mismo RUT da siempre el mismo código en todos los archivos (sirve para contar la cartera de una empresa o cruzar tablas), y sin la clave no se puede revertir.

Nombres:
- Persona natural: `[persona natural]`.
- Persona jurídica sin forma societaria en el nombre (S.A., SpA, Ltda.…): `[nombre omitido]`, porque suele ser una EIRL con el nombre de una persona.

Para volver a un RUT real (por ejemplo, para el Boletín Concursal), pídelo a Matías: la tabla código → RUT está solo en su computador.

## Datos crudos (no están en el repositorio)

Descargas mensuales de licitaciones de ChileCompra, un zip por mes (1,6 GB en total para 2019-2025):

    https://transparenciachc.blob.core.windows.net/lic-da/AAAA-M.zip

Ejemplo: `https://transparenciachc.blob.core.windows.net/lic-da/2021-3.zip`. Guardarlos en `mop-sobreprecio/datos/`. Los scripts los leen sin descomprimir.
