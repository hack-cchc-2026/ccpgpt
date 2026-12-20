"""Toda la suite corre sin red: cualquier intento de conexión falla."""
import socket

import pytest


class RedBloqueada(RuntimeError):
    pass


def _bloquear(*args, **kwargs):
    raise RedBloqueada("Los tests no pueden usar la red")


_CONNECT = socket.socket.connect
_CONNECT_EX = socket.socket.connect_ex
_LOCALES = {"127.0.0.1", "::1"}


def _es_local(direccion) -> bool:
    # Solo direcciones de loopback literales (sin DNS): en Windows asyncio arma su canal interno
    # con un socketpair que se conecta a 127.0.0.1, y bloquearlo impide crear el event loop.
    return isinstance(direccion, tuple) and bool(direccion) and direccion[0] in _LOCALES


def _connect_local(sock, direccion):
    if _es_local(direccion):
        return _CONNECT(sock, direccion)
    _bloquear()


def _connect_ex_local(sock, direccion):
    if _es_local(direccion):
        return _CONNECT_EX(sock, direccion)
    _bloquear()


@pytest.fixture(autouse=True)
def sin_red(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(socket.socket, "connect", _connect_local)
    monkeypatch.setattr(socket.socket, "connect_ex", _connect_ex_local)
    monkeypatch.setattr(socket, "create_connection", _bloquear)
    monkeypatch.setattr(socket, "getaddrinfo", _bloquear)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CCPGPT_OCR", "0")              # el OCR real es lento y solo corre en macOS
    # La carpeta de licitaciones que eligió la persona (estado/carpeta.json) no entra a los tests.
    # Ni la base masiva que haya bajado (estado/masivo).
    monkeypatch.setenv("CCPGPT_MASIVO", str(tmp_path_factory.mktemp("masivo")))
    # Ni la memoria del panel (estado/memoria.sqlite): cliente_analizar escribe en ella.
    monkeypatch.setenv("CCPGPT_MEMORIA", str(tmp_path_factory.mktemp("memoria") / "memoria.sqlite"))
    monkeypatch.setenv("CCPGPT_CARPETA_CONFIG", str(tmp_path_factory.mktemp("cfg") / "carpeta.json"))
