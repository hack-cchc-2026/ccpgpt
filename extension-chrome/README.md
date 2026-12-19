# Extensión ccpgpt para Chrome

Guía a la persona sobre la página de anexos de Mercado Público para que baje todos los documentos de una licitación con un solo CAPTCHA:

1. Marca sola todos los documentos.
2. Destaca el campo del código y deja el cursor ahí.
3. Hace que Enter pulse «Descargar seleccionados» (sin la extensión, Enter baja solo el primer documento).

Un panel muestra los pasos y su avance. **El código de la imagen lo escribe la persona**: la extensión no lee la imagen ni rellena el campo. Solo corre en `www.mercadopublico.cl` (ficha y anexos) y no pide permisos.

## Instalar (modo desarrollador)

1. Abre `chrome://extensions`.
2. Activa «Modo de desarrollador» (arriba a la derecha).
3. Pulsa «Cargar extensión sin empaquetar» y elige esta carpeta, `extension-chrome/` (en el selector de macOS, ⌘ + Shift + G permite pegar la ruta).

## Uso con el harness

```bash
.venv/bin/python -m extractor adjuntos 6-36-LP26
```

Abre el listado de anexos, la extensión guía a la persona y el extractor registra en la foto lo que llegue a Descargas. Sin la extensión, usa `--guia` para abrir una guía con dibujo.
