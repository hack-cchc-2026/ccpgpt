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


# A10-21: agente/ no sube de capa (conector, extractor, sea, bip) ni toca la red, salvo el
# cliente del modelo.
RED = {"httpx", "requests", "urllib", "urllib3", "aiohttp", "socket", "smtplib", "ftplib", "http"}
CAPAS_SUPERIORES = {"conector", "extractor", "sea", "bip"}


def _importes_todos(ruta: Path) -> set[str]:
    """Como _importes, pero también los imports dentro de funciones (ast.walk ya los ve)."""
    return _importes(ruta)


@pytest.mark.parametrize("ruta", sorted((RAIZ / "agente").rglob("*.py")),
                         ids=lambda p: str(p.relative_to(RAIZ)))
def test_agente_no_sube_de_capa_ni_usa_red(ruta):
    importes = _importes_todos(ruta)
    assert not importes & CAPAS_SUPERIORES, ruta
    if ruta.name != "cliente.py":
        assert not importes & RED, ruta


def test_extras_de_pyproject_cubren_imports_de_bip_y_notebooks():
    """A10-22: bip importa numpy y los notebooks de modelos/ usan nbformat, sklearn, scipy y statsmodels."""
    import re
    import tomllib
    raiz = Path(__file__).resolve().parent.parent
    extras = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    nombres = {k: {re.split(r"[<>=\[ ]", d)[0].lower() for d in v} for k, v in extras.items()}
    paquete = {"sklearn": "scikit-learn"}
    def usados(carpeta):
        mods = set()
        for py in (raiz / carpeta).rglob("*.py"):
            mods |= set(re.findall(r"^\s*(?:import|from) (numpy|pandas|sklearn|scipy|statsmodels|nbformat)\b",
                                   py.read_text(encoding="utf-8"), re.M))
        return {paquete.get(m, m) for m in mods}
    assert usados("bip") <= nombres["bip"]
    assert usados("modelos/riesgo_desierta/notebooks") <= nombres["notebooks"]


def test_extras_de_pyproject_cubren_playwright_y_pypdf_de_los_registros():
    """Los registros MOP y MINVU por RUT importan playwright y pypdf: deben instalarse con un extra."""
    import re
    import tomllib
    extras = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    declarados = {re.split(r"[<>=\[ ]", d)[0].lower() for v in extras.values() for d in v}
    usados = set()
    for nombre in ("postulacion_mop.py", "renac_minvu.py"):
        usados |= _importes(RAIZ / "agente" / "reglas" / nombre) & {"playwright", "pypdf"}
    assert usados == {"playwright", "pypdf"} and usados <= declarados
