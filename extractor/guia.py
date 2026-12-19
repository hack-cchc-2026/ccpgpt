"""Guía visual para que cualquier persona baje los adjuntos: 3 pasos sobre una figura.

Se genera como HTML local (fotos/<codigo>/guia_adjuntos.html) y se abre en el navegador.
La figura es una réplica simplificada del listado de Mercado Público, sin datos reales.
"""
import html
from pathlib import Path

PLANTILLA = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>Bajar los documentos de la licitación {codigo}</title>
<style>
 body {{ font: 17px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif; color:#1d2330;
        max-width: 980px; margin: 32px auto; padding: 0 20px; background:#f6f7f9; }}
 h1 {{ font-size: 26px; margin: 0 0 6px; }}
 .sub {{ color:#5a6272; margin: 0 0 24px; }}
 ol.pasos {{ list-style:none; padding:0; display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }}
 ol.pasos li {{ background:#fff; border-radius:12px; padding:16px; box-shadow:0 1px 3px #0001; }}
 .n {{ display:inline-grid; place-items:center; width:30px; height:30px; border-radius:50%;
       background:#e4572e; color:#fff; font-weight:700; margin-right:8px; }}
 .alerta {{ background:#fff4e5; border-left:5px solid #e4572e; padding:12px 16px; border-radius:8px;
            margin:18px 0; }}
 .figura {{ background:#fff; border-radius:12px; padding:16px; box-shadow:0 1px 3px #0001; }}
 a.boton {{ display:block; text-align:center; background:#0a66c2; color:#fff; text-decoration:none;
            font-size:22px; font-weight:700; padding:18px; border-radius:12px; margin:24px 0 8px; }}
 a.boton:hover {{ background:#0853a0; }}
 .pie {{ color:#5a6272; font-size:15px; text-align:center; }}
</style></head><body>
<h1>Bajar los documentos de la licitación {codigo}</h1>
<p class="sub">{nombre}</p>

<ol class="pasos">
 <li><span class="n">1</span><b>Marca «Seleccionar Todos»</b><br>Está abajo a la derecha de la tabla de documentos.</li>
 <li><span class="n">2</span><b>Escribe las letras de la imagen</b><br>Cópialas tal cual en el cuadro de abajo de la imagen.</li>
 <li><span class="n">3</span><b>Haz clic en el botón azul «Descargar seleccionados»</b><br>Con el mouse.</li>
</ol>

<a class="boton" href="{url}" target="_blank" rel="noopener">Abrir los documentos en Mercado Público →</a>

<div class="alerta"><b>No pulses Enter</b> después de escribir las letras: Enter baja solo el primer
documento. Usa el botón azul.</div>

<div class="figura">{svg}</div>

<p class="pie">Cuando termine la descarga, el sistema toma los archivos solo. Puedes cerrar estas páginas.</p>
</body></html>
"""

FIGURA = """<svg viewBox="0 0 940 430" xmlns="http://www.w3.org/2000/svg" role="img"
 aria-label="Listado de documentos con los pasos 1, 2 y 3 marcados" font-family="Verdana, sans-serif">
 <text x="10" y="24" font-size="17" fill="#1f4e8c" font-weight="bold">Anexos Ingresados:</text>
 <rect x="10" y="40" width="920" height="30" fill="#0b6a9e"/>
 <g fill="#fff" font-size="13" font-weight="bold">
  <text x="20" y="60">Sel.</text><text x="150" y="60">Anexo</text><text x="470" y="60">Descripción</text>
  <text x="790" y="60">Tamaño</text><text x="865" y="60">Ver</text></g>
 {filas}
 <!-- paso 1 -->
 <rect x="742" y="244" width="188" height="30" rx="6" fill="none" stroke="#e4572e" stroke-width="4"/>
 <rect x="752" y="252" width="14" height="14" fill="#fff" stroke="#555"/>
 <path d="M754 259 l4 5 l7 -10" stroke="#1a7f37" stroke-width="3" fill="none"/>
 <text x="774" y="264" font-size="14">Seleccionar Todos</text>
 <circle cx="720" cy="259" r="17" fill="#e4572e"/><text x="714" y="265" fill="#fff" font-size="17" font-weight="bold">1</text>
 <!-- paso 2 -->
 <rect x="20" y="290" width="170" height="58" fill="#fff" stroke="#bbb"/>
 <text x="38" y="328" font-size="26" font-family="Georgia, serif" font-style="italic" fill="#333" letter-spacing="6">aB3xK</text>
 <text x="20" y="370" font-size="13" fill="#1f4e8c" font-weight="bold">*Ingrese el texto de la imagen</text>
 <rect x="20" y="380" width="170" height="28" fill="#fff" stroke="#e4572e" stroke-width="4" rx="4"/>
 <text x="30" y="399" font-size="15" fill="#888">aB3xK</text>
 <circle cx="215" cy="394" r="17" fill="#e4572e"/><text x="209" y="400" fill="#fff" font-size="17" font-weight="bold">2</text>
 <!-- paso 3 -->
 <rect x="736" y="378" width="194" height="32" rx="4" fill="#1e88e5" stroke="#e4572e" stroke-width="4"/>
 <text x="745" y="399" font-size="13" fill="#fff" font-weight="bold">Descargar seleccionados</text>
 <circle cx="712" cy="394" r="17" fill="#e4572e"/><text x="706" y="400" fill="#fff" font-size="17" font-weight="bold">3</text>
</svg>"""

FILA = """<g font-size="12"><rect x="10" y="{y}" width="920" height="40" fill="{fondo}" stroke="#ccc"/>
 <rect x="22" y="{yc}" width="14" height="14" fill="#fff" stroke="#555"/>{marca}
 <text x="60" y="{yt}">{anexo}</text><text x="380" y="{yt}">{desc}</text>
 <text x="795" y="{yt}">{tam}</text><circle cx="878" cy="{yv}" r="10" fill="none" stroke="#0b6a9e" stroke-width="2"/>
 <line x1="885" y1="{yl1}" x2="892" y2="{yl2}" stroke="#0b6a9e" stroke-width="3"/></g>"""

EJEMPLOS = [("Resolución que aprueba bases.pdf", "Aprueba bases administrativas y técnicas", "8602 KB"),
            ("Anexos.docx", "Anexos editables", "167 KB"),
            ("Bases técnicas.pdf", "Bases técnicas", "1025 KB"),
            ("Itemizado.xlsx", "Presupuesto e itemizado", "88 KB")]


def _figura() -> str:
    filas = []
    for i, (anexo, desc, tam) in enumerate(EJEMPLOS):
        y = 74 + i * 42
        marca = f'<path d="M24 {y+20} l4 5 l7 -10" stroke="#1a7f37" stroke-width="3" fill="none"/>'
        filas.append(FILA.format(y=y, yc=y + 13, yt=y + 25, yv=y + 18, yl1=y + 24, yl2=y + 31,
                                 fondo="#fff" if i % 2 else "#f4f8fb", marca=marca,
                                 anexo=anexo, desc=desc, tam=tam))
    return FIGURA.format(filas="\n".join(filas))


def escribir_guia(dir_foto: Path, codigo: str, nombre: str | None, url_listado: str) -> Path:
    ruta = Path(dir_foto) / "guia_adjuntos.html"
    ruta.write_text(PLANTILLA.format(codigo=html.escape(codigo), nombre=html.escape(nombre or ""),
                                     url=html.escape(url_listado, quote=True), svg=_figura()),
                    encoding="utf-8")
    return ruta
