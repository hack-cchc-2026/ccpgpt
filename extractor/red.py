"""Única puerta a la red del proyecto: solo lectura, solo HTTPS y solo a dominios fijos.

GET a los dos dominios de Mercado Público. La única excepción es un POST al buscador
público de licitaciones (URL_BUSCADOR), que recibe los filtros en JSON y no modifica nada.

Una llamada a la vez por dominio, con pausa entre llamadas (la API clásica de Mercado
Público rechaza las peticiones simultáneas) y reintentos cortos ante 429, 5xx o timeout.
El conector MCP la usa para licitaciones_buscar y licitacion_descargar: el modelo elige
filtros o un código, pero URLs, métodos y dominios los fija este módulo.
"""
import hashlib
import http.client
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
# Archivos masivos públicos (extractor/masivo.py): solo se bajan a disco con descargar_archivo.
DOMINIOS_MASIVOS = frozenset({
    "transparenciachc.blob.core.windows.net",      # descargas mensuales de ChileCompra
    "data.open-contracting.org",                   # OCDS por año (redirige a fastly)
    "fastly.data.open-contracting.org",
})
URL_BUSCADOR = "https://www.mercadopublico.cl/BuscarLicitacion/Home/Buscar"
AGENTE_USUARIO = "ccpgpt-extractor/0.1 (Hack CChC 2026; solo lectura)"
TIMEOUT_S = 20
REINTENTOS = 2
PAUSA_ENTRE_LLAMADAS_S = 1.0
MAX_BYTES = 5_000_000
TIMEOUT_MASIVO_S = 60
REINTENTOS_MASIVOS = 5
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


def _permitida(url: str, dominios: frozenset = DOMINIOS) -> bool:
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
    if host not in dominios:
        return False
    return partes.netloc.lower() in (host, f"{host}:443")


class _RedireccionSoloDominiosFijos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _permitida(newurl):
            raise ErrorRed(f"Redirección a un dominio no permitido: {urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _RedireccionMasiva(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _permitida(newurl, DOMINIOS_MASIVOS):
            raise ErrorRed(f"Redirección a un dominio no permitido: {urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# La API cuelga de «Certum Trusted Root CA», que falta en algunos almacenes del sistema
# (macOS /etc/ssl/cert.pem). Se usa el bundle de Mozilla de certifi; la verificación TLS
# sigue siempre encendida.
_TLS = ssl.create_default_context(cafile=certifi.where())
_abridor = urllib.request.build_opener(_RedireccionSoloDominiosFijos,
                                       urllib.request.HTTPSHandler(context=_TLS))
_abridor_masivo = urllib.request.build_opener(_RedireccionMasiva,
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
            try:
                cuerpo = e.read(MAX_BYTES + 1)
            except (OSError, http.client.HTTPException):
                cuerpo = b""                         # basta con el código de error
            estado, final = e.code, url
        except (OSError, http.client.HTTPException) as e:     # incluye respuestas cortadas a la mitad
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


def descargar_archivo(url: str, destino, modificado_desde: str | None = None) -> dict:
    """Baja un archivo masivo a disco por trozos. -> {estado, modificado, bytes}.

    estado: 200 (bajado), 304 (no cambió desde `modificado_desde`, la fecha Last-Modified que
    devolvió la bajada anterior) o 404. Escribe en «<destino>.part» y recién al terminar lo
    renombra: un archivo a medias nunca pasa por completo. Si el corte fue de red, el reintento
    sigue desde lo ya bajado (If-Range: si el archivo cambió en el servidor, parte de cero)."""
    import os
    from pathlib import Path
    if not _permitida(url, DOMINIOS_MASIVOS):
        raise ErrorRed(f"URL no permitida (solo https a {', '.join(sorted(DOMINIOS_MASIVOS))}): {url}")
    destino = Path(destino)
    parte, marca = destino.with_name(destino.name + ".part"), destino.with_name(destino.name + ".etag")
    ultimo_error = ""
    for intento in range(REINTENTOS_MASIVOS + 1):
        if intento:
            time.sleep(1.5 * 2 ** intento)
        etiqueta = marca.read_text(encoding="utf-8") if marca.exists() else ""
        llevado = parte.stat().st_size if parte.exists() and etiqueta else 0
        cabeceras = {"User-Agent": AGENTE_USUARIO}
        if llevado:
            cabeceras.update({"Range": f"bytes={llevado}-", "If-Range": etiqueta})
        elif modificado_desde:
            cabeceras["If-Modified-Since"] = modificado_desde
        try:
            with _abridor_masivo.open(urllib.request.Request(url, headers=cabeceras), timeout=TIMEOUT_MASIVO_S) as r:
                sigue = r.status == 206
                esperado = int(r.headers.get("Content-Length") or 0) + (llevado if sigue else 0)
                marca.write_text(r.headers.get("ETag") or "", encoding="utf-8")
                with open(parte, "ab" if sigue else "wb") as f:
                    while trozo := r.read(1 << 20):
                        f.write(trozo)
                modificado = r.headers.get("Last-Modified")
            escrito = parte.stat().st_size
            if esperado and escrito != esperado:
                ultimo_error = f"llegaron {escrito} de {esperado} bytes"
                continue
        except urllib.error.HTTPError as e:
            if e.code in (304, 404):
                return {"estado": e.code, "modificado": modificado_desde, "bytes": 0}
            if e.code == 416:                      # rango inválido: lo bajado no sirve
                parte.unlink(missing_ok=True)
            elif e.code not in REINTENTABLES:
                raise ErrorRed(f"{urlsplit(url).hostname} respondió HTTP {e.code}") from e
            ultimo_error = f"HTTP {e.code}"
            continue
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            ultimo_error = str(getattr(e, "reason", e))
            continue
        os.replace(parte, destino)
        marca.unlink(missing_ok=True)
        return {"estado": 200, "modificado": modificado, "bytes": escrito}
    raise ErrorRed(f"No se pudo bajar {url}: {ultimo_error}")
