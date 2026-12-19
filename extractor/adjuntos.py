"""Adjuntos con una persona en el ciclo: la persona resuelve el CAPTCHA, el código hace el resto.

1. Abre en el navegador de la persona el listado de anexos de la licitación e indica los
   pasos (INSTRUCCIONES).
2. La persona marca «Seleccionar todos», escribe el CAPTCHA y pulsa «Descargar seleccionados»
   (o pulsa «Ver» en cada archivo). El código nunca ve ni resuelve el CAPTCHA.
3. El código vigila la carpeta de descargas, toma los archivos nuevos, descomprime los zip,
   clasifica cada archivo por su nombre y lo registra en la foto con adjuntar (sha256).

Los archivos descargados son dato no confiable: los zip se abren sin rutas, con límite de
tamaño y solo con las extensiones que el harness sabe leer.
"""
import html
import re
import shutil
import tempfile
import time
import webbrowser
import zipfile
from pathlib import Path

from extractor.foto import EXTENSION_POR_DEFECTO, EXTENSIONES, adjuntar
from extractor.normalizar import comparable

BASE_ANEXOS = "https://www.mercadopublico.cl/Procurement/Modules/Attachment/"
PARCIALES = {".crdownload", ".download", ".part", ".tmp"}
MAX_BYTES_ZIP = 200_000_000
REGLAS = [                                     # orden importa: la primera que calza gana
    ("itemizado", r"ITEMIZADO|PRESUPUESTO OFICIAL|CUBICACION|FORMULARIO.*PRECIO"),
    ("laminas", r"LAMINA|PLANO"),
    ("eett", r"ESPECIFICACION|EETT|E E T T|BASES TECNICAS|TERMINOS DE REFERENCIA|\bTDR\b"),
    ("bases_administrativas", r"BASES ADMINISTRATIVAS|BASES ADM|\bBAE\b|\bBAG\b|^BASES\b"),
]


def url_listado(html_ficha: str) -> str | None:
    """Link al listado de anexos que trae la ficha (ícono imgAdjuntos)."""
    m = re.search(r'id="imgAdjuntos"[^>]*onclick="([^"]*)"', html_ficha)
    if not m:
        return None
    destino = re.search(r"'\.\./Attachment/(ViewAttachment\.aspx\?enc=[^']+)'",
                        html.unescape(m.group(1)))
    return BASE_ANEXOS + destino.group(1) if destino else None


def clasificar(nombre: str) -> str:
    plano = comparable(re.sub(r"[_\-.]+", " ", Path(nombre).stem))
    for tipo, patron in REGLAS:
        if re.search(patron, plano):
            return tipo
    return "otro"


INSTRUCCIONES = """\
Abrí en tu navegador los documentos de {codigo}. Con la extensión ccpgpt instalada, la página
te guía sola. Si no la tienes:
  1. Marca «Seleccionar Todos» (abajo a la derecha de la tabla).
  2. Escribe el texto de la imagen en el campo «Ingrese el texto de la imagen».
  3. Pulsa el botón azul «Descargar seleccionados». No pulses Enter: Enter baja solo el primer archivo.
Yo tomo lo que llegue a {descargas} y lo registro. Termino {quieto} s después de la última descarga
(o a los {timeout} s si no llega nada)."""


def _admite(tipo: str, ext: str) -> bool:
    return ext in EXTENSIONES.get(tipo, EXTENSION_POR_DEFECTO)


def _foto_actual(carpeta: Path) -> dict[Path, int]:
    return {p: p.stat().st_size for p in carpeta.iterdir()
            if p.is_file() and not p.name.startswith(".")}


def esperar_descargas(carpeta: Path, antes: dict[Path, int], timeout_s: int = 600,
                      quieto_s: float = 20, cada_s: float = 1, reloj=time,
                      avisar=lambda p: None) -> list[Path]:
    """Espera archivos nuevos en la carpeta hasta que dejen de cambiar por quieto_s segundos.

    avisar(ruta) se llama una vez por cada archivo nuevo terminado, para mostrar avance.
    """
    limite, ultimo_cambio, vistos, avisados = reloj.monotonic() + timeout_s, None, {}, set()
    while reloj.monotonic() < limite:
        ahora = {p: s for p, s in _foto_actual(carpeta).items() if antes.get(p) != s}
        if ahora != vistos:
            vistos, ultimo_cambio = ahora, reloj.monotonic()
        terminados = [p for p in vistos if p.suffix.lower() not in PARCIALES]
        for p in terminados:
            if p not in avisados:
                avisados.add(p)
                avisar(p)
        parciales = [p for p in vistos if p.suffix.lower() in PARCIALES]
        if terminados and not parciales and reloj.monotonic() - ultimo_cambio >= quieto_s:
            return sorted(terminados)
        reloj.sleep(cada_s)
    return sorted(p for p in vistos if p.suffix.lower() not in PARCIALES)


def _desde_zip(zip_ruta: Path, destino: Path) -> tuple[list[Path], list[dict]]:
    try:
        return _extraer_zip(zip_ruta, destino)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, OSError, EOFError) as e:
        # Un zip dañado (o con clave) no aborta la importación de los demás archivos.
        return [], [{"archivo": zip_ruta.name, "motivo": f"zip ilegible ({type(e).__name__})"}]


def _extraer_zip(zip_ruta: Path, destino: Path) -> tuple[list[Path], list[dict]]:
    sacados, omitidos = [], []
    with zipfile.ZipFile(zip_ruta) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_BYTES_ZIP:
            return [], [{"archivo": zip_ruta.name, "motivo": "zip demasiado grande"}]
        for i, info in enumerate(z.infolist()):
            if info.is_dir():
                continue
            nombre = Path(info.filename).name                  # sin rutas: nada de ../
            if not nombre or nombre.startswith("."):
                continue
            salida = destino / f"{i:03d}_{nombre}"
            with z.open(info) as fuente, open(salida, "wb") as f:
                shutil.copyfileobj(fuente, f)
            sacados.append(salida)
    return sacados, omitidos


def importar(codigo: str, archivos: list[Path], dir_fotos: Path) -> dict:
    """Clasifica y registra archivos (o el contenido de zips) en la foto de la licitación."""
    from extractor.normalizar import CODIGO
    if not CODIGO.match(codigo.strip().upper()):
        raise ValueError(f"Código con formato inesperado: {codigo} (ej. 6-36-LP26)")
    registrados, omitidos = [], []
    with tempfile.TemporaryDirectory() as tmp:
        pendientes = []
        for a in map(Path, archivos):
            if a.suffix.lower() == ".zip":
                sacados, om = _desde_zip(a, Path(tmp))
                pendientes += [(s, s.name.split("_", 1)[1]) for s in sacados]
                omitidos += om
            else:
                pendientes.append((a, a.name))
        for ruta, nombre in pendientes:
            tipo, ext = clasificar(nombre), Path(nombre).suffix.lower()
            if ext in (".xlsx", ".csv") and tipo != "itemizado":
                tipo = "itemizado"          # una planilla de la licitación es el itemizado (A08-12)
            if not _admite(tipo, ext):
                motivo = (
                    ".xls antiguo no se puede leer directamente; guárdalo como .xlsx o .csv y "
                    "regístralo con «adjuntar»"
                    if ext == ".xls"
                    else f"{ext or 'sin extensión'} no se puede leer todavía; "
                         "conviértelo y regístralo con «adjuntar»"
                )
                omitidos.append({"archivo": nombre, "tipo": tipo, "motivo": motivo})
                continue
            registrados.append(adjuntar(codigo, ruta, tipo, dir_fotos, nombre_original=nombre,
                                        origen="descarga_humana_captcha"))
    return {"registrados": registrados, "omitidos": omitidos}


def abrir_listado(dir_foto: Path, abrir=webbrowser.open, guia: bool = False) -> str:
    """Abre el listado de anexos (la extensión de Chrome guía ahí) o, con guia, la guía HTML."""
    import json
    from extractor.guia import escribir_guia
    dir_foto = Path(dir_foto)
    ficha = (dir_foto / "crudo" / "ficha.html").read_text(encoding="utf-8", errors="replace")
    url = url_listado(ficha)
    if not url:
        raise ValueError("La ficha no trae el ícono de anexos: la licitación no tiene adjuntos "
                         "públicos o cambió la página.")
    if not guia:
        abrir(url)
        return url
    foto = json.loads((dir_foto / "licitacion.json").read_text(encoding="utf-8"))
    abrir(escribir_guia(dir_foto, foto["codigo"], foto.get("nombre"), url).resolve().as_uri())
    return url
