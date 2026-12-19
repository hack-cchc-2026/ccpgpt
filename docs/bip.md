# Tool del BIP

De lo que escriba el usuario a todo el historial del proyecto en el Banco Integrado de Proyectos. Sin LLM.

```bash
pip install -e ".[bip]"
python -m bip --actualizar                                  # una vez al mes: baja ~335 MB a datos/bip/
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

**Códigos relacionados:** sustitutos declarados, mismo nombre y códigos citados en el nombre o por el analista.

**Mercado Público:** la llamada está comentada en `rastrear()`. Recibirá `r["consulta_mercado_publico"]`.

**Red:** solo la usa la descarga de la base. Aún no está registrado en el catálogo del agente.

**Pruebas:** `pytest tests/test_bip.py` y `python -m evals.medir_bip 100` (prompts generados con nombres reales).

Fuente: base histórica abierta del BIP (Ministerio de Desarrollo Social y Familia, CC-BY), corte mensual.
Montos en pesos, salvo que `moneda` diga otra cosa. La ficha PDF reajusta el gasto de años anteriores, así que su costo
total puede diferir del de la base (hasta 8% en las fichas comparadas).
