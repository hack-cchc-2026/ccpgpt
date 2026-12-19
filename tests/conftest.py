"""Toda la suite corre sin red: cualquier intento de conexión falla."""
import socket

import pytest


class RedBloqueada(RuntimeError):
    pass


def _bloquear(*args, **kwargs):
    raise RedBloqueada("Los tests no pueden usar la red")


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _bloquear)
    monkeypatch.setattr(socket.socket, "connect_ex", _bloquear)
    monkeypatch.setattr(socket, "create_connection", _bloquear)
    monkeypatch.setattr(socket, "getaddrinfo", _bloquear)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CCPGPT_OCR", "0")              # el OCR real es lento y solo corre en macOS
