# Tool del BIP

De lo que escriba el usuario a todo el historial del proyecto en el Banco Integrado de Proyectos. Sin LLM.

```bash
pip install -e ".[bip]"
python -m bip --actualizar                                  # opcional: adelanta la descarga del último corte
python -m bip --revisar                                     # solo pregunta si hay corte nuevo (no descarga)
python -m bip "oye, ¿qué pasó con el cesfam de pan de asucar?" --salida resultados/
```

```python
from bip import rastrear
r = rastrear("cesfam pan de azucar")
```

| `estado` | Código de salida | Qué hacer |
| --- | --- | --- |
| `ok` | 0 | `r["proyecto"]` trae el historial |
| `ambiguo` | 2 | Mostrar `r["candidatos"]` y volver a llamar con el código elegido. `r["mensaje"]` dice por qué |
| `no_encontrado` | 3 | El texto no nombra un proyecto, o no existe |
| `error` | 1 | Falla técnica, en `r["error"]` |

`r["interpretacion"]` muestra qué entendió: palabras buscadas, palabras ignoradas, correcciones, región y años.

**Entiende:** pedidos conversacionales, tildes, orden, errores de tipeo y de dictado («asucar», «pip»), palabras pegadas,
códigos con o sin dígito, regiones («IV región», «región del Maule»), años y sinónimos (ruta/carretera, escuela/colegio).

**Una obra, varios códigos:** un mismo proyecto suele tener varios códigos BIP. `bip/unir.py` los junta con reglas y deja
todo en una sola `r["linea_de_tiempo"]`. `r["obra"]["unidos"]` dice por qué se unió cada uno:

| `relacion` | Significa |
| --- | --- |
| `mismo proyecto` | Reemplazo o duplicado declarado, o el mismo nombre con pocos años de diferencia |
| `misma obra, otro intento` | Mismo recinto, años después |
| `misma obra, otra intervención` | Mantención, equipos, vehículos o una parte del recinto |

`confirmada`: lo dice el propio BIP. `probable`: coinciden nombre propio, región, sector y comuna. Si varias obras calzan,
`r["candidatos"]` muestra obras, no códigos sueltos. Límites: un error de comuna en el BIP deja un código fuera, y los nombres
repetidos en muchas comunas («camión tolva») no se unen. Los demás vínculos que declara el BIP quedan en `proyecto["relacionados"]`.

**Mercado Público:** `rastrear()` busca las licitaciones con `extractor/busqueda.py` (`bip/licitaciones.py` es el puente) y arma
`r["linea_de_tiempo"]` con ambas fuentes. Busca por código BIP y por nombre, y cada licitación dice su evidencia:

| `confianza` | Significa |
| --- | --- |
| `confirmada` | Sale al buscar el código BIP del proyecto elegido |
| `probable` | El nombre calza y es una obra o estudio, o cita otro código BIP de la misma obra |
| `posible` | Calza en parte, o es un servicio para el mismo recinto. No entra a la línea de tiempo |

Para bajar el detalle de una: `python -m extractor extraer CODIGO`. Sin red: `--solo-bip` o `rastrear(x, mercado_publico=False)`.
Límite: lee hasta 30 resultados por nombre y región; `consultas[].hay_mas` avisa si quedaron más.

**SEA:** `r["seia"]` trae los expedientes guardados en local. Ver [sea.md](sea.md).

**Chat:** el conector lo ofrece como `proyecto_historial`.

**Red:** la descarga de la base del BIP y el buscador del extractor.

**Pruebas:** `pytest tests/test_bip.py` y `python -m evals.medir_bip 100` (prompts generados con nombres reales).

Fuente: el CKAN del Ministerio de Desarrollo Social y Familia (dataset `proyectos-de-inversion-rdata`, CC-BY),
corte mensual. Ese CKAN no permite consultar estos datos en línea: cada corte es un archivo `.rdata` (~336 MB) con
`datastore_active: false` (solo el diccionario de columnas está en la datastore). Por eso la tool trae el corte
oficial sola y busca sobre él; la copia en `datos/bip/` es solo caché del archivo del CKAN.
Montos en pesos, salvo que `moneda` diga otra cosa. La ficha PDF reajusta el gasto de años anteriores, así que su costo
total puede diferir del de la base (hasta 8% en las fichas comparadas).

**Cuándo actualizar:** el portal publica la foto del mes M entre el día 1 y 5 del mes M+1 (a veces semanas tarde; julio
2026 no salió). `proyecto_historial` pregunta al portal a lo más una vez al día (`datos/bip/revision.json`) y devuelve
`base_bip` con el corte usado, el publicado y un `aviso` si la base tiene más de 70 días. Si no hay corte traído o el
CKAN publicó uno nuevo, la consulta lo baja sola antes de buscar (`asegurar_corte`, con candado para no bajarlo dos
veces) y borra el anterior. Si el CKAN no responde, sigue con el último corte traído y lo avisa; sin ninguno, responde
error de conexión con el BIP (no es un problema del usuario).
