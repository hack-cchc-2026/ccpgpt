"""OCR local para páginas escaneadas (F0). Sin red: el reconocimiento corre en la máquina.

Motores, en orden de preferencia:
- "vision": el OCR de macOS (Vision, vía pyobjc). Reconoce español, no instala nada en el sistema.
- "tesseract": si el binario y los datos de idioma español están instalados (PyMuPDF lo usa).

CCPGPT_OCR elige el motor: "auto" (por defecto), "vision", "tesseract" o "0" para apagarlo.
El texto reconocido es dato no confiable y puede traer errores en cifras: F0 marca esas
páginas con lectura="ocr" para que el agente y la persona revisora lo sepan.

Los resultados se guardan por sha256 del archivo en una caché local (fuera del repositorio:
el texto crudo puede traer datos personales antes del borrado de F0).
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DPI = 200
MIN_CARACTERES = 20               # menos que esto en una página con imágenes: está escaneada
CACHE_POR_DEFECTO = Path(__file__).resolve().parents[2] / ".cache" / "ocr"


def _vision():
    if sys.platform != "darwin":
        return None
    try:
        import Vision
        from Foundation import NSData
    except ImportError:
        return None

    def reconocer(png: bytes) -> str:
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setRecognitionLanguages_(["es-ES", "en-US"])
        req.setUsesLanguageCorrection_(True)
        datos = NSData.dataWithBytes_length_(png, len(png))
        manejador = Vision.VNImageRequestHandler.alloc().initWithData_options_(datos, None)
        ok, _ = manejador.performRequests_error_([req], None)
        if not ok:
            return ""
        # Vision mide y desde abajo: ordenar de arriba a abajo y de izquierda a derecha.
        lineas = sorted(req.results() or [],
                        key=lambda o: (-round(o.boundingBox().origin.y, 2),
                                       o.boundingBox().origin.x))
        return "\n".join(o.topCandidates_(1)[0].string() for o in lineas)

    return lambda pagina: reconocer(pagina.get_pixmap(dpi=DPI).tobytes("png"))


def _tesseract():
    if not shutil.which("tesseract"):
        return None
    try:                                   # sin el paquete de idioma español, cada página falla
        idiomas = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True,
                                 timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    if "spa" not in idiomas:
        return None

    def reconocer(pagina) -> str:
        tp = pagina.get_textpage_ocr(language="spa", dpi=DPI, full=True)
        return pagina.get_text("text", textpage=tp)

    return reconocer


MOTORES = {"vision": _vision, "tesseract": _tesseract}


def motor(nombre: str | None = None):
    """Devuelve (nombre, función página→texto) o (None, None) si no hay OCR disponible."""
    nombre = (nombre or os.environ.get("CCPGPT_OCR", "auto")).lower()
    if nombre in ("0", "no", "off", ""):
        return None, None
    for n in (MOTORES if nombre == "auto" else [nombre]):
        f = MOTORES.get(n, lambda: None)()
        if f:
            return n, f
    return None, None


def necesita_ocr(pagina, texto: str) -> bool:
    return len(texto.strip()) < MIN_CARACTERES and bool(pagina.get_images())


class CacheOCR:
    """Texto reconocido por archivo (sha256) y página, en JSON local."""

    def __init__(self, carpeta: Path | None = CACHE_POR_DEFECTO):
        self.carpeta = Path(carpeta) if carpeta else None

    def _ruta(self, sha: str, motor: str) -> Path:
        return self.carpeta / f"{sha}.{motor}.json"

    def leer(self, sha: str, motor: str) -> dict[int, str]:
        if not self.carpeta or not self._ruta(sha, motor).exists():
            return {}
        try:
            datos = json.loads(self._ruta(sha, motor).read_text(encoding="utf-8"))
            return {int(k): v for k, v in datos.items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):    # caché corrupto: se ignora y se rehace
            return {}

    def guardar(self, sha: str, motor: str, textos: dict[int, str]):
        if not self.carpeta or not textos:
            return
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self._ruta(sha, motor).write_text(json.dumps(textos, ensure_ascii=False), encoding="utf-8")
