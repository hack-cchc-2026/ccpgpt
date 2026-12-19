"""Única puerta a la red del proyecto: solo lectura, solo HTTPS y solo a dominios fijos.

GET a los dos dominios de Mercado Público. La única excepción es un POST al buscador
público de licitaciones (URL_BUSCADOR), que recibe los filtros en JSON y no modifica nada.

Una llamada a la vez por dominio, con pausa entre llamadas (la API clásica de Mercado
Público rechaza las peticiones simultáneas) y reintentos cortos ante 429, 5xx o timeout.
El conector MCP la usa para licitaciones_buscar y licitacion_descargar: el modelo elige
filtros o un código, pero URLs, métodos y dominios los fija este módulo.
"""
import hashlib
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import certifi

DOMINIOS = frozenset({
    "api.mercadopublico.cl",
    "www.mercadopublico.cl",
    "mindicador.cl",
    "www.ine.gob.cl",
    "ine.gob.cl",
})
URL_BUSCADOR = "https://www.mercadopublico.cl/BuscarLicitacion/Home/Buscar"
AGENTE_USUARIO = "ccpgpt-extractor/0.1 (Hack CChC 2026; solo lectura)"
TIMEOUT_S = 20
REINTENTOS = 2
PAUSA_ENTRE_LLAMADAS_S = 1.0
MAX_BYTES = 5_000_000
REINTENTABLES = {429, 500, 502, 503, 504}


class ErrorRed(Exception):
    """La fuente no respondió o la URL no está permitida."""


@dataclass
class Respuesta:
    url: str
    url_final: str
    estado: int
    cuerpo: bytes
    ms: int

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.cuerpo).hexdigest()


def _permitida(url: str) -> bool:
    if not isinstance(url, str) or not url:
        return False
    if "\\" in url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    partes = urlsplit(url)
    if partes.scheme != "https":
        return False
    if partes.username is not None or partes.password is not None or "@" in partes.netloc:
        return False
    try:
        puerto = partes.port
    except ValueError:
        return False
    if puerto not in (None, 443):
        return False
    host = partes.hostname
    if host not in DOMINIOS:
        return False
    return partes.netloc.lower() in (host, f"{host}:443")


class _RedireccionSoloDominiosFijos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _permitida(newurl):
            raise ErrorRed(f"Redirección a un dominio no permitido: {urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# La API cuelga de «Certum Trusted Root CA», que falta en algunos almacenes del sistema
# (macOS /etc/ssl/cert.pem). Se usa el bundle de Mozilla de certifi; la verificación TLS
# sigue siempre encendida.
_TLS = ssl.create_default_context(cafile=certifi.where())
_abridor = urllib.request.build_opener(_RedireccionSoloDominiosFijos,
                                       urllib.request.HTTPSHandler(context=_TLS))
_ultima_llamada: dict[str, float] = {}
_turnos = threading.Lock()


def _esperar_turno(dominio: str):
    # El turno se reserva con candado: el hilo de fondo del análisis de cliente y las llamadas
    # de herramienta comparten el ritmo de una consulta por segundo y dominio.
    with _turnos:
        ahora = time.monotonic()
        turno = max(ahora, _ultima_llamada.get(dominio, -1e9) + PAUSA_ENTRE_LLAMADAS_S)
        _ultima_llamada[dominio] = turno
    if turno > ahora:
        time.sleep(turno - ahora)


def _marcar(dominio: str):
    with _turnos:      # sin pisar un turno que otro hilo ya reservó más adelante
        _ultima_llamada[dominio] = max(_ultima_llamada.get(dominio, -1e9), time.monotonic())


def get(url: str) -> Respuesta:
    """GET con dominios fijos. Devuelve la respuesta aunque sea 404: el llamador decide."""
    if not _permitida(url):
        raise ErrorRed(f"URL no permitida (solo https a {', '.join(sorted(DOMINIOS))}): {url}")
    return _pedir(url, "GET", None)


def con_consulta(url: str, valor: str) -> str:
    """url + valor codificado para una URL (el resto del proyecto no importa urllib)."""
    return url + quote(valor)


def post_buscador(filtros: dict) -> Respuesta:
    """POST de solo lectura al buscador público, el único POST permitido."""
    import json
    return _pedir(URL_BUSCADOR, "POST", json.dumps(filtros).encode())


def _pedir(url: str, metodo: str, datos: bytes | None) -> Respuesta:
    dominio = urlsplit(url).hostname
    ultimo_error = ""
    for intento in range(REINTENTOS + 1):
        _esperar_turno(dominio)
        t0 = time.monotonic()
        cabeceras = {"User-Agent": AGENTE_USUARIO, "Accept": "application/json, text/html;q=0.9"}
        if datos is not None:
            cabeceras["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=datos, method=metodo, headers=cabeceras)
        try:
            with _abridor.open(req, timeout=TIMEOUT_S) as r:
                cuerpo, estado, final = r.read(MAX_BYTES + 1), r.status, r.geturl()
        except urllib.error.HTTPError as e:
            cuerpo, estado, final = e.read(MAX_BYTES + 1), e.code, url
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            ultimo_error = str(getattr(e, "reason", e))
            _marcar(dominio)
            if intento < REINTENTOS:
                time.sleep(1.5 * 2 ** intento)
                continue
            raise ErrorRed(f"Sin respuesta de {dominio} tras {REINTENTOS + 1} intentos: "
                           f"{ultimo_error}") from e
        _marcar(dominio)
        if len(cuerpo) > MAX_BYTES:
            raise ErrorRed(f"Respuesta de {dominio} supera {MAX_BYTES} bytes")
        if estado in REINTENTABLES and intento < REINTENTOS:
            time.sleep(1.5 * 2 ** intento)
            continue
        return Respuesta(url, final, estado, cuerpo, int((time.monotonic() - t0) * 1000))
    raise ErrorRed(f"Sin respuesta de {dominio}: {ultimo_error}")    # no se alcanza
