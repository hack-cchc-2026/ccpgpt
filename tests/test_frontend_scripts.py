"""Regresiones del frontend y la extensión (A10-12, A10-13, A10-15, A10-19, A10-20).

No hay node_modules ni tsc en el repo: las pruebas son scripts de Node sin dependencias que
importan los módulos TypeScript con --experimental-strip-types."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


def _soporta_ts() -> bool:
    if not NODE:
        return False
    r = subprocess.run([NODE, "--experimental-strip-types", "-e", "1"], capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not _soporta_ts(), reason="requiere Node con --experimental-strip-types")
@pytest.mark.parametrize("script", ["prueba_formato.ts", "prueba_puente.ts", "prueba_tabla.ts", "prueba_cola.ts", "prueba_servidor.ts", "prueba_panel.ts", "prueba_extension.mjs"])
def test_script_de_frontend(script):
    env = {**os.environ, "TZ": "America/Santiago"}
    r = subprocess.run([NODE, "--experimental-strip-types", str(RAIZ / "frontend" / "scripts" / script)],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_oferta_no_muestra_admisibilidad_de_ejemplo_en_casos_reales():
    """A10-18: sin tsc no se renderiza; se fija que el checklist de ejemplo queda tras !esReal."""
    fuente = (RAIZ / "frontend" / "src" / "vistas" / "Oferta.tsx").read_text(encoding="utf-8")
    i_real = fuente.index("{esReal ? (")
    assert i_real < fuente.index("admisibilidadIlustrativa.map")
    assert "oferta_revisar_admisibilidad" in fuente[i_real:fuente.index("admisibilidadIlustrativa.map")]
