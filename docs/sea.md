# Extractor del SEIA (evaluación ambiental)

**La consulta automática está apagada.** El 19-12-2026 el SEIA bloqueó a este extractor («Web Page Blocked! … contact the
administrator»). No se disfraza de navegador ni se esquiva el bloqueo. Mientras el SEA no autorice, una persona abre las
páginas y el código las lee, igual que con los anexos de Mercado Público.

## Uso

```bash
python -m sea abrir                       # abre el buscador: anota el número que aparece en id_expediente=
python -m sea abrir 5157                  # abre la ficha y los documentos; guárdalos con Ctrl+S
python -m sea importar 5157 ficha.html documentos.html --bip CODIGO_BIP
```

Desde ahí sus hitos aparecen en `python -m bip "..."` y en el chat (`proyecto_historial`, `seia_expediente`).

## Qué entrega

Estado, forma (DIA o EIA), inversión, hitos con fecha y resolución, y cada documento con su enlace y tipo (`rca`, `adenda`,
`icsara`, `suspension`…). No guarda el nombre de la persona encargada.

## Unión con el BIP

El SEIA no publica el código BIP. `confirmada`: alguien lo unió con `--bip`. `probable`: calzan nombre y años. `posible`:
calza en parte, y no entra a la línea de tiempo. `sin_consultar` significa que nadie lo ha buscado, **no** que no exista.

## Consulta en línea

Pedir autorización en https://contacto.sea.gob.cl y encender con `SEIA_EN_LINEA=1` (`python -m sea descargar 5157`). Una consulta
cada 3 segundos, y ante un bloqueo se detiene 24 horas.

## Límites

Los hitos se probaron con un expediente de 2002; falta probar la página guardada de uno reciente. Los PDF antiguos son escaneados.
