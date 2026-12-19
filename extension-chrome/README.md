# Extensión ccpgpt para Chrome

Guía a la persona sobre la página de anexos de Mercado Público para que baje los documentos que sirven para estudiar la licitación:

1. Marca solo lo que sirve. Mercado Público baja hasta 20.400 KB por vez, así que reparte los documentos en **tandas** que caben en ese límite, primero lo esencial (bases, EETT, itemizado y aclaraciones), después planos, formularios y estudios. No marca fotos, videos ni archivos CAD/BIM. Las partes de un mismo documento («parte 1», «2 de 3», «Tomo II», `.z01`) van juntas. Un archivo que solo ya pasa el límite se baja con «Ver». Cada tanda pide escribir otro código; el botón «Ya bajó esta tanda» marca la siguiente.
2. Destaca el campo del código y deja el cursor ahí.
3. Hace que Enter pulse «Descargar seleccionados» (sin la extensión, Enter baja solo el primer documento).

Las reglas (categorías, prioridades, descartes, partes y el límite) están en `reglas.js`, la misma fuente que usa el extractor de Python (`extractor/documentos.py`) al registrar los archivos. Un panel muestra los pasos, el avance y qué quedó afuera y por qué. **El código de la imagen lo escribe la persona**: la extensión no lee la imagen ni rellena el campo. Solo corre en `www.mercadopublico.cl` (ficha y anexos) y no pide permisos.

## Instalar (modo desarrollador)

1. Abre `chrome://extensions`.
2. Activa «Modo de desarrollador» (arriba a la derecha).
3. Pulsa «Cargar extensión sin empaquetar» y elige esta carpeta, `extension-chrome/` (en el selector de macOS, ⌘ + Shift + G permite pegar la ruta).

## Uso con el harness

```bash
.venv/bin/python -m extractor adjuntos 6-36-LP26
```

Abre el listado de anexos, la extensión guía a la persona y el extractor registra en la foto lo que llegue a Descargas. Sin la extensión, usa `--guia` para abrir una guía con dibujo.
