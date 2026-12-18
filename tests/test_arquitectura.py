"""Ninguna herramienta toca la red ni envía nada (§8), y no hay claves en el código."""
import ast
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
HERRAMIENTAS = RAIZ / "agente" / "herramientas"
PROHIBIDOS = {"httpx", "httpx2", "requests", "urllib", "urllib3", "aiohttp", "socket",
              "smtplib", "ftplib", "http", "anthropic", "subprocess"}


def _importes(ruta: Path) -> set[str]:
    nombres = set()
    for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


@pytest.mark.parametrize("ruta", sorted(HERRAMIENTAS.rglob("*.py")), ids=lambda p: p.name)
def test_herramientas_sin_red(ruta):
    assert not _importes(ruta) & PROHIBIDOS


def test_solo_cliente_importa_anthropic_en_vivo():
    """El SDK se importa en cliente.py; las herramientas y el ciclo no lo necesitan."""
    for ruta in (RAIZ / "agente").rglob("*.py"):
        if ruta.name in {"cliente.py"}:
            continue
        assert "anthropic" not in _importes(ruta), ruta


# Una clave real: prefijo seguido de al menos 20 caracteres (este archivo no calza).
CLAVE = re.compile("sk" + r"-ant-[A-Za-z0-9_\-]{20,}")


def test_sin_claves_en_el_codigo():
    for ruta in list((RAIZ / "agente").rglob("*")) + list((RAIZ / "tests").rglob("*.py")):
        if ruta.is_file() and ruta.suffix in {".py", ".md", ".json", ".yaml"}:
            assert not CLAVE.search(ruta.read_text(encoding="utf-8")), ruta


def test_env_ignorado():
    reglas = (RAIZ / ".gitignore").read_text().splitlines()
    assert ".env" in reglas
