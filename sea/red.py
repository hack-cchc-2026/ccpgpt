"""Única puerta a la red hacia el SEIA. APAGADA por defecto.

El 19-12-2026 el cortafuegos del SEIA bloqueó las consultas de este extractor, que se identifica como tal
(«Web Page Blocked! … contact the administrator»). No se disfraza de navegador ni se esquiva el bloqueo.
Con autorización del SEA (https://contacto.sea.gob.cl) se enciende con SEIA_EN_LINEA=1. Si vuelve a bloquear,
se detiene y no insiste por 24 horas. Mientras tanto: modo asistido (python -m sea abrir / importar).
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import certifi
import ssl

DOMINIO = "seia.sea.gob.cl"
AGENTE_USUARIO = "extractor-seia/0.1 (solo lectura)"
PAUSA_S = 3.0
ESPERA_TRAS_BLOQUEO_S = 24 * 3600
MAX_BYTES = 5_000_000
_TLS = ssl.create_default_context(cafile=certifi.where())
_ultima = 0.0


class ErrorSeia(Exception):
    """El SEIA no respondió o no se puede consultar; el mensaje dice qué hacer."""


class Bloqueado(ErrorSeia):
    """El SEIA rechaza consultas automáticas, o no están habilitadas."""


def en_linea() -> bool:
    return os.environ.get("SEIA_EN_LINEA") == "1"


def es_bloqueo(texto: str) -> bool:
    inicio = texto[:60_000]
    return "Web Page Blocked" in inicio or "eval(function(p,a,c,k,e,d)" in inicio[:2000]


class _SoloDominio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname != DOMINIO or urlsplit(newurl).scheme != "https":
            raise ErrorSeia("Redirección fuera del SEIA: se descarta.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_abridor = urllib.request.build_opener(_SoloDominio, urllib.request.HTTPSHandler(context=_TLS))


def pedir(ruta: str, datos: dict | None, carpeta: Path) -> str:
    """GET (o POST del buscador) a una ruta del SEIA. Un bloqueo detiene todo por 24 h."""
    global _ultima
    if not en_linea():
        raise Bloqueado("La consulta automática al SEIA está apagada: el sitio la bloquea. Usa el modo asistido.")
    marca = Path(carpeta) / "bloqueo.json"
    if marca.exists():
        falta = json.loads(marca.read_text())["hasta"] - time.time()
        if falta > 0:
            raise Bloqueado(f"El SEIA bloqueó este extractor. No se vuelve a consultar por {falta / 3600:.0f} h más.")
    time.sleep(max(0.0, PAUSA_S - (time.monotonic() - _ultima)))
    req = urllib.request.Request(f"https://{DOMINIO}{ruta}", data=urlencode(datos).encode() if datos else None,
                                 headers={"User-Agent": AGENTE_USUARIO})
    try:
        with _abridor.open(req, timeout=25) as r:
            texto = r.read(MAX_BYTES).decode("latin-1")
    except urllib.error.HTTPError as e:
        texto = e.read(MAX_BYTES).decode("latin-1")
        if not es_bloqueo(texto) and e.code != 403:
            raise ErrorSeia(f"El SEIA respondió HTTP {e.code}. Intenta más tarde.") from e
        texto = "Web Page Blocked"
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ErrorSeia(f"El SEIA no respondió: {getattr(e, 'reason', e)}") from e
    finally:
        _ultima = time.monotonic()
    if es_bloqueo(texto):
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(json.dumps({"hasta": time.time() + ESPERA_TRAS_BLOQUEO_S}))
        raise Bloqueado("El SEIA bloqueó este extractor. Se detiene por 24 h; usa el modo asistido.")
    return texto
