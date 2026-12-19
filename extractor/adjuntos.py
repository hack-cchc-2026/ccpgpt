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

from extractor import documentos as docs
from extractor.foto import EXTENSION_POR_DEFECTO, EXTENSIONES, adjuntar

BASE_ANEXOS = "https://www.mercadopublico.cl/Procurement/Modules/Attachment/"
PARCIALES = {".crdownload", ".download", ".part", ".tmp"}
MAX_BYTES_ZIP = 200_000_000
ESPERA_TANDA_S = 180          # entre una tanda y la siguiente: escribir otro código y descargar


def url_listado(html_ficha: str) -> str | None:
    """Link al listado de anexos que trae la ficha (ícono imgAdjuntos)."""
    m = re.search(r'id="imgAdjuntos"[^>]*onclick="([^"]*)"', html_ficha)
    if not m:
        return None
    destino = re.search(r"'\.\./Attachment/(ViewAttachment\.aspx\?enc=[^']+)'",
                        html.unescape(m.group(1)))
    return BASE_ANEXOS + destino.group(1) if destino else None


def clasificar(nombre: str) -> str:
    """Tipo de documento en la foto, con las reglas compartidas con la extensión (extension-chrome/reglas.js)."""
    return docs.clasificar(nombre).tipo_foto


INSTRUCCIONES = """\
Abrí en tu navegador los documentos de {codigo}. Con la extensión ccpgpt instalada, la página
te guía sola. Si no la tienes:
  1. Marca «Seleccionar Todos» (abajo a la derecha de la tabla).
  2. Escribe el texto de la imagen en el campo «Ingrese el texto de la imagen».
  3. Pulsa el botón azul «Descargar seleccionados». No pulses Enter: Enter baja solo el primer archivo.
Mercado Público baja hasta ~20 MB por vez: si la licitación pesa más, la extensión marca solo lo
importante y lo reparte en tandas; repite los pasos 2 y 3 en cada una.
Yo tomo lo que llegue a {descargas} y lo registro. Termino {quieto} s después de la última descarga
(o a los {minutos} minutos si no llega nada)."""


def _admite(tipo: str, ext: str) -> bool:
    return ext in EXTENSIONES.get(tipo, EXTENSION_POR_DEFECTO)


def _convertir_doc(ruta: Path, destino: Path) -> Path | None:
    """Pasa un Word antiguo (.doc) a .docx con textutil (viene con macOS) o LibreOffice si está.
    Mercado Público trae así los formatos de la oferta (declaración jurada, oferta económica)."""
    import subprocess
    salida = Path(tempfile.mkdtemp(dir=destino)) / (ruta.stem + ".docx")
    if shutil.which("textutil"):
        orden = ["textutil", "-convert", "docx", "-output", str(salida), str(ruta)]
    elif shutil.which("soffice"):
        orden = ["soffice", "--headless", "--convert-to", "docx", "--outdir", str(salida.parent), str(ruta)]
    else:
        return None
    try:
        subprocess.run(orden, capture_output=True, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return salida if salida.is_file() and salida.stat().st_size > 0 else None


def _foto_actual(carpeta: Path) -> dict[Path, int]:
    return {p: p.stat().st_size for p in carpeta.iterdir()
            if p.is_file() and not p.name.startswith(".")}


# Nombre del zip que entrega «Descargar seleccionados» en Mercado Público
ZIP_MERCADO_PUBLICO = re.compile(r"Licitaciones_\d{8,}( ?\(\d+\))?\.zip", re.I)


def sin_recientes(antes: dict[Path, int], desde: float) -> dict[Path, int]:
    """Quita de la foto inicial los zips de Mercado Público llegados desde `desde` (epoch), para que cuenten
    como nuevos. Solo esos zips: cualquier otra descarga reciente no es de la licitación."""
    return {p: s for p, s in antes.items()
            if not (ZIP_MERCADO_PUBLICO.fullmatch(p.name) and p.stat().st_mtime >= desde)}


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


# Comprimidos que no son .zip: los abre bsdtar (libarchive), que viene con macOS y con Windows 10+.
OTROS_COMPRIMIDOS = {".rar", ".7z"}
COMPRIMIDOS = {".zip"} | OTROS_COMPRIMIDOS


def _bsdtar() -> str | None:
    return shutil.which("bsdtar") or (shutil.which("tar") if _tar_es_libarchive() else None)


def _tar_es_libarchive() -> bool:
    import subprocess
    tar = shutil.which("tar")
    try:
        return bool(tar) and "libarchive" in subprocess.run([tar, "--version"], capture_output=True,
                                                             text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False


def _desde_bsdtar(ruta: Path, destino: Path) -> tuple[list[Path], list[dict]]:
    """Abre un .rar o .7z con bsdtar, con los mismos cuidados que un zip: tamaño total, sin rutas, sin enlaces."""
    import subprocess
    tar = _bsdtar()
    if not tar:
        return [], [{"archivo": ruta.name, "motivo": f"{ruta.suffix.lower()} no se puede abrir en este "
                     "computador; descomprímelo y registra lo que salga con «adjuntar»"}]
    try:
        lista = subprocess.run([tar, "-tvf", str(ruta)], capture_output=True, text=True, timeout=120)
        if lista.returncode != 0:
            raise ValueError(lista.stderr.strip()[:120])
        total = 0
        for linea in lista.stdout.splitlines():
            campos = linea.split()
            if len(campos) < 5 or not campos[4].isdigit():
                raise ValueError("listado inesperado")
            total += int(campos[4])
        if total > MAX_BYTES_ZIP:
            return [], [{"archivo": ruta.name, "motivo": "comprimido demasiado grande"}]
        caja = Path(tempfile.mkdtemp(dir=destino))
        # bsdtar por defecto rechaza rutas absolutas y «..»; -o no restaura dueños
        r = subprocess.run([tar, "-xof", str(ruta), "-C", str(caja)], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise ValueError(r.stderr.strip()[:120])
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return [], [{"archivo": ruta.name, "motivo": f"{ruta.suffix.lower()} ilegible ({e or type(e).__name__})"}]
    sacados, plana = [], Path(tempfile.mkdtemp(dir=destino))
    for i, f in enumerate(sorted(p for p in caja.rglob("*") if p.is_file() and not p.is_symlink())):
        if f.name.startswith(".") or "__MACOSX" in f.parts:
            continue
        salida = plana / f"{i:03d}_{f.name}"                    # sin rutas, como en un zip
        f.replace(salida)
        sacados.append(salida)
    return sacados, []


def _abrir(ruta: Path, destino: Path, nivel: int = 0) -> tuple[list[tuple[Path, str]], list[dict]]:
    """Saca el contenido de un comprimido; los comprimidos que vienen dentro (el zip de Mercado Público
    suele traer .rar) se abren una vez más. Devuelve (ruta, nombre original) de cada archivo."""
    sacados, omitidos = (_desde_zip if ruta.suffix.lower() == ".zip" else _desde_bsdtar)(ruta, destino)
    salida = []
    for s in sacados:
        nombre = s.name.split("_", 1)[1]
        ficha = docs.clasificar(nombre)
        if nivel == 0 and Path(nombre).suffix.lower() in COMPRIMIDOS and not ficha.descartado and not ficha.partido:
            dentro, om = _abrir(s, destino, nivel + 1)
            salida += dentro
            omitidos += om
        else:
            salida.append((s, nombre))
    return salida, omitidos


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
            salida = Path(tempfile.mkdtemp(dir=destino)) / f"{i:03d}_{nombre}"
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
        # el .zip que cierra un zip partido (Planos.z01 + Planos.zip) no se abre solo: va como una parte más
        partidos = {f.grupo for f in map(docs.clasificar, (Path(x).name for x in archivos)) if f.partido}
        for a in map(Path, archivos):
            ficha = docs.clasificar(a.name)
            if (a.suffix.lower() in COMPRIMIDOS and docs.plano(a.stem) not in partidos
                    and not ficha.partido and not ficha.descartado):
                sacados, om = _abrir(a, Path(tmp))
                pendientes += sacados
                omitidos += om
            else:
                pendientes.append((a, a.name))
        fichas = docs.unir_partidos([docs.clasificar(nombre) for _, nombre in pendientes])
        for (ruta, nombre), ficha in zip(pendientes, fichas):
            if ficha.descartado:
                omitidos.append({"archivo": nombre, "tipo": ficha.categoria, "motivo": ficha.descartado})
                continue
            if ficha.partido:
                omitidos.append({"archivo": nombre, "tipo": ficha.categoria, "motivo":
                                 "parte de un comprimido partido en varios archivos: únelo con tu programa de "
                                 "compresión y registra lo que salga con «adjuntar»"})
                continue
            tipo, ext = ficha.tipo_foto, Path(nombre).suffix.lower()
            if ext in (".xlsx", ".csv") and tipo != "itemizado":
                tipo = "itemizado"          # una planilla de la licitación es el itemizado (A08-12)
            if ext == ".doc" and not _admite(tipo, ext):
                convertido = _convertir_doc(ruta, Path(tmp))
                if convertido:
                    ruta, ext = convertido, ".docx"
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
    # las partes que llegaron en una tanda anterior ya están en la foto
    import json
    try:
        previos = json.loads((Path(dir_fotos) / codigo.strip().upper() / "licitacion.json").read_text(encoding="utf-8"))
        anteriores = [docs.clasificar(d.get("nombre_original") or d["archivo"]) for d in previos.get("documentos", [])]
    except (OSError, ValueError, KeyError):
        anteriores = []
    vistos = {(f.grupo, f.parte) for f in fichas}
    fichas = fichas + [f for f in anteriores if (f.grupo, f.parte) not in vistos]
    avisos = [f"Falta {'la parte' if len(g['faltan']) == 1 else 'las partes'} "
              f"{', '.join(map(str, g['faltan']))} de «{g['documento'].capitalize()}»: llegó "
              f"{', '.join(map(str, g['tiene']))}. Bájala en otra tanda."
              for g in docs.grupos_incompletos(fichas)]
    # lo esencial (bases, EETT, itemizado) que ya está en la foto, contando esta tanda y las anteriores
    esenciales = {f.categoria for f in fichas if f.prioridad == 1 and not f.descartado and not f.partido} - {"aclaraciones"}
    faltan = [c["texto"].lower() for c in sorted(docs.reglas()["categorias"], key=lambda c: c["orden"])
              if c["prioridad"] == 1 and c["id"] != "aclaraciones" and c["id"] not in esenciales]
    if faltan:
        avisos.append(f"Todavía no llega: {', '.join(faltan)}. Lo que se bajó no los trae: en el listado "
                      "marca esos archivos (por su nombre) y descárgalos en otra tanda.")
    return {"registrados": registrados, "omitidos": omitidos, "avisos": avisos}


def guia_texto(dir_foto: Path) -> str:
    """Qué bajar, en pocas líneas, para mostrarlo al abrir el listado (sale en el panel de «Traer las bases»)."""
    import json
    try:
        foto = json.loads((Path(dir_foto) / "licitacion.json").read_text(encoding="utf-8"))
        q = docs.que_bajar(foto, Path(dir_foto))
    except (OSError, ValueError, KeyError):
        return ""
    lineas = ["Qué bajar, en este orden:"]
    lineas += [f"  {i}. {c['documento']}: {c['suele_llamarse']}" for i, c in enumerate(q["bajar_primero"], 1)]
    if q["nombrados_en_el_foro"]:
        lineas.append(f"  El foro de esta licitación nombra: {', '.join(q['nombrados_en_el_foro'])}.")
    if q["formatos_que_pide_la_oferta"]:
        lineas.append(f"  La oferta pide estos formatos: {', '.join(q['formatos_que_pide_la_oferta'])}.")
    lineas.append(f"  Si cabe: {', '.join(c['documento'].lower() for c in q['si_cabe'])}.")
    lineas.append(f"  No bajes: {q['no_bajar'][0].lower()}{q['no_bajar'][1:]}")
    return "\n".join(lineas)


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
