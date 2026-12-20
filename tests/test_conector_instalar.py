"""Pruebas exhaustivas del auto-instalador MCP (siempre sobre tmp_path, nunca toca el host)."""
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from conector.instalar import CLIENTES, POR_ID, desinstalar, detectar, instalar

RAIZ = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("cid", list(POR_ID))
@pytest.mark.parametrize("plat", ["darwin", "linux", "win32"])
def test_ciclo_completo_todos_los_clientes_y_plataformas(tmp_path, monkeypatch, cid, plat):
    """Instalar → detectar → reinstalar (idempotente) → desinstalar en los 6 clientes × 3 SO."""
    if plat == "win32":
        monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    raiz_con_acentos = Path("/Users/matías/Códigos/hackathon CCHC")
    py_con_espacios = raiz_con_acentos / ".venv" / "bin" / "python"

    r1 = instalar(cid, home=tmp_path, plataforma=plat, raiz=raiz_con_acentos, python_bin=py_con_espacios)
    assert r1["accion"] == "instalado"
    assert r1["respaldo"] is None  # no existía archivo previo
    cfg = Path(r1["ruta_config"])
    assert cfg.is_file()

    # Detectado como conectado
    estado = {c["id"]: c for c in detectar(home=tmp_path, plataforma=plat)}
    assert estado[cid]["conectado"] is True
    assert estado[cid]["detectado"] is True

    # Formato válido (JSON o TOML parseable con tomllib)
    if POR_ID[cid].formato == "toml":
        parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
        srv = parsed["mcp_servers"]["ccpgpt"]
    else:
        parsed = json.loads(cfg.read_text(encoding="utf-8"))
        srv = parsed[POR_ID[cid].clave_raiz]["ccpgpt"]
    assert srv["command"] == str(py_con_espacios)
    assert srv["args"] == ["-m", "conector"]
    if cid == "gemini_cli":
        # Gemini CLI bloquea PYTHONPATH: el servidor corre desde la raíz del proyecto
        assert srv["cwd"] == str(raiz_con_acentos.resolve()) and "env" not in srv
    else:
        assert srv["env"]["PYTHONPATH"] == str(raiz_con_acentos.resolve())  # en Windows lleva C:
    if cid == "vscode":
        assert srv["type"] == "stdio"

    # Segunda instalación es idempotente y crea respaldo .bak
    r2 = instalar(cid, home=tmp_path, plataforma=plat, raiz=raiz_con_acentos, python_bin=py_con_espacios)
    assert r2["respaldo"] is not None and Path(r2["respaldo"]).is_file()
    if POR_ID[cid].formato == "toml":
        assert cfg.read_text(encoding="utf-8").count("[mcp_servers.ccpgpt]") == 1

    # Desinstalar limpia y vuelve a conectado=False
    d = desinstalar(cid, home=tmp_path, plataforma=plat)
    assert d["accion"] == "desinstalado"
    estado2 = {c["id"]: c for c in detectar(home=tmp_path, plataforma=plat)}
    assert estado2[cid]["conectado"] is False

    # Desinstalar de nuevo no falla
    d2 = desinstalar(cid, home=tmp_path, plataforma=plat)
    assert d2["accion"] == "no_estaba"


def test_detecta_clientes_instalados_en_macos(tmp_path):
    (tmp_path / "Library" / "Application Support" / "Claude").mkdir(parents=True)
    (tmp_path / ".cursor").mkdir()
    lista = {c["id"]: c for c in detectar(home=tmp_path, plataforma="darwin")}
    assert lista["claude_desktop"]["detectado"] is True
    assert lista["claude_desktop"]["conectado"] is False
    assert lista["cursor"]["detectado"] is True
    assert lista["codex"]["detectado"] is False
    assert len(lista) == len(CLIENTES)


def test_json_con_bom_vacio_null_y_otros_servidores(tmp_path):
    # 1. JSON con BOM UTF-8 y otro servidor
    cfg = tmp_path / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(
        "\ufeff" + json.dumps({"mcpServers": {"otro": {"command": "x"}}, "tema": "oscuro"}),
        encoding="utf-8",
    )
    instalar("claude_desktop", home=tmp_path, plataforma="darwin",
             raiz=Path("/repo"), python_bin=Path("/repo/py"))
    datos = json.loads(cfg.read_text(encoding="utf-8"))
    assert datos["tema"] == "oscuro" and "otro" in datos["mcpServers"] and "ccpgpt" in datos["mcpServers"]

    # 2. JSON con archivo vacío (solo espacios)
    cursor_cfg = tmp_path / ".cursor" / "mcp.json"
    cursor_cfg.parent.mkdir(parents=True)
    cursor_cfg.write_text("   \n\t ", encoding="utf-8")
    instalar("cursor", home=tmp_path, plataforma="darwin",
             raiz=Path("/repo"), python_bin=Path("/repo/py"))
    assert "ccpgpt" in json.loads(cursor_cfg.read_text(encoding="utf-8"))["mcpServers"]

    # 3. JSON con mcpServers: null
    gem_cfg = tmp_path / ".gemini" / "settings.json"
    gem_cfg.parent.mkdir(parents=True)
    gem_cfg.write_text('{"mcpServers": null, "idioma": "es"}', encoding="utf-8")
    instalar("gemini_cli", home=tmp_path, plataforma="darwin",
             raiz=Path("/repo"), python_bin=Path("/repo/py"))
    g = json.loads(gem_cfg.read_text(encoding="utf-8"))
    assert g["idioma"] == "es" and "ccpgpt" in g["mcpServers"]


def test_toml_en_medio_subtabla_env_y_nombre_similar_ccpgpt2(tmp_path):
    cfg = tmp_path / ".codex" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(
        'model = "gpt-5"\n\n'
        '[mcp_servers.a]\ncommand = "a"\n\n'
        '[mcp_servers.ccpgpt]\ncommand = "viejo"\n'
        '[mcp_servers.ccpgpt.env]\nFOO = "1"\n\n'
        '[mcp_servers.ccpgpt2]\ncommand = "no-tocar"\n\n'
        '[mcp_servers.b]\ncommand = "b"\n',
        encoding="utf-8",
    )

    instalar("codex", home=tmp_path, plataforma="darwin",
             raiz=Path("C:\\Users\\Juan Perez\\ccpgpt"),
             python_bin=Path("C:\\Users\\Juan Perez\\ccpgpt\\.venv\\python.exe"))
    parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed["model"] == "gpt-5"
    assert parsed["mcp_servers"]["a"]["command"] == "a"
    assert parsed["mcp_servers"]["b"]["command"] == "b"
    assert parsed["mcp_servers"]["ccpgpt2"]["command"] == "no-tocar"
    assert parsed["mcp_servers"]["ccpgpt"]["command"].endswith("python.exe")
    assert "FOO" not in parsed["mcp_servers"]["ccpgpt"]["env"]

    desinstalar("codex", home=tmp_path, plataforma="darwin")
    parsed2 = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert "ccpgpt" not in parsed2["mcp_servers"]
    assert parsed2["mcp_servers"]["ccpgpt2"]["command"] == "no-tocar"
    assert parsed2["mcp_servers"]["a"]["command"] == "a"
    assert parsed2["mcp_servers"]["b"]["command"] == "b"


@pytest.mark.parametrize("contenido,patron", [
    ("{ roto", "JSON inválido"),
    ("[1, 2, 3]", "objeto JSON"),
    ('{"mcpServers": []}', "no es un objeto"),
])
def test_errores_json_malformado_no_corrompen_archivo(tmp_path, contenido, patron):
    cfg = tmp_path / ".cursor" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(contenido, encoding="utf-8")
    with pytest.raises(ValueError, match=patron):
        instalar("cursor", home=tmp_path, plataforma="darwin")
    assert cfg.read_text(encoding="utf-8") == contenido


def test_errores_cliente_desconocido_y_desinstalar_inexistente(tmp_path):
    with pytest.raises(ValueError, match="no soportado"):
        instalar("no_existe", home=tmp_path, plataforma="darwin")
    with pytest.raises(ValueError, match="no soportado"):
        desinstalar("no_existe", home=tmp_path, plataforma="darwin")
    r = desinstalar("cursor", home=tmp_path, plataforma="darwin")
    assert r["accion"] == "no_estaba"
    assert not (tmp_path / ".cursor" / "mcp.json").exists()


def test_cli_subproceso_detectar_instalar_todos_y_desinstalar_todos(tmp_path):
    """Prueba real del CLI `python -m conector ...` con HOME aislado."""
    (tmp_path / ".cursor").mkdir()
    (tmp_path / ".codex").mkdir()
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
        "APPDATA": str(tmp_path / "AppData" / "Roaming"),
        "PYTHONPATH": str(RAIZ),
        # evita detectar binarios claude/codex/gemini del host; en Windows deja System32, sin el cual
        # Python no carga winsock (WinError 10106)
        "PATH": os.path.join(os.environ.get("SYSTEMROOT", ""), "System32") if sys.platform == "win32" else "",
    }

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "conector", *args],
            cwd=str(RAIZ), env=env, capture_output=True, text=True, check=False,
        )

    # 1. detectar --json
    p = run("detectar", "--json")
    assert p.returncode == 0
    det = {c["id"]: c for c in json.loads(p.stdout)}
    assert det["cursor"]["detectado"] is True and det["codex"]["detectado"] is True
    assert det["gemini_cli"]["detectado"] is False

    # 2. instalar todos --json (instala solo los detectados; NO crea gemini_cli)
    p = run("instalar", "todos", "--json")
    assert p.returncode == 0
    ins = json.loads(p.stdout)
    instalados = {x["id"] for x in ins["resultados"]}
    assert {"cursor", "codex"} <= instalados
    assert "gemini_cli" not in instalados
    assert not (tmp_path / ".gemini" / "settings.json").exists()

    # 3. desinstalar todos --json
    p = run("desinstalar", "todos", "--json")
    assert p.returncode == 0
    des = json.loads(p.stdout)
    assert {"cursor", "codex"} <= {x["id"] for x in des["resultados"]}
    assert all(not c["conectado"] for c in des["clientes"])

    # 4. cliente inválido devuelve exit 1 y JSON de error
    p = run("instalar", "invalido", "--json")
    assert p.returncode == 1
    assert "no soportado" in json.loads(p.stderr)["error"]


# --- Regresiones de la auditoría 10×10 (A10-05, A10-06) ------------------------------------------
@pytest.mark.parametrize("contenido", [b"[]", b"null", b"\xff\xfe\x00basura"])
def test_detectar_tolera_configs_no_objeto_o_binarias(tmp_path, contenido):
    from conector.instalar import detectar
    (tmp_path / ".cursor").mkdir()
    (tmp_path / ".cursor" / "mcp.json").write_bytes(contenido)
    detectar(home=tmp_path, plataforma="darwin", comprobar_binarios=False)


def test_codex_no_duplica_bloque_con_comentario_y_rechaza_toml_invalido(tmp_path):
    import tomllib

    from conector.instalar import instalar
    p = tmp_path / ".codex" / "config.toml"
    p.parent.mkdir()
    p.write_text('[mcp_servers.ccpgpt] # mio\ncommand = "python"\n')
    instalar("codex", home=tmp_path, plataforma="darwin", raiz=Path("/tmp/r"), python_bin=Path("/tmp/p"))
    assert tomllib.loads(p.read_text())["mcp_servers"]["ccpgpt"]["command"] == str(Path("/tmp/p"))
    p.write_text("[roto\n")
    with pytest.raises(ValueError):
        instalar("codex", home=tmp_path, plataforma="darwin", raiz=Path("/tmp/r"), python_bin=Path("/tmp/p"))
    assert p.read_text() == "[roto\n"


def test_configuracion_danada_no_pisa_el_respaldo(tmp_path):
    """A10-07: si el archivo no se puede leer, el .bak bueno queda intacto."""
    cfg = tmp_path / ".claude.json"
    cfg.write_text('{"mcpServers": {}}', encoding="utf-8")
    instalar("claude_code", home=tmp_path, plataforma="darwin", raiz=Path("/tmp/r"), python_bin=Path("/tmp/p"))
    instalar("claude_code", home=tmp_path, plataforma="darwin", raiz=Path("/tmp/r"), python_bin=Path("/tmp/p"))
    bak = tmp_path / ".claude.json.bak"
    bueno = bak.read_text(encoding="utf-8")
    cfg.write_text("{roto", encoding="utf-8")
    with pytest.raises(ValueError):
        instalar("claude_code", home=tmp_path, plataforma="darwin", raiz=Path("/tmp/r"), python_bin=Path("/tmp/p"))
    assert bak.read_text(encoding="utf-8") == bueno


# --- Verificar que Claude Code carga el servidor, sin exigir una carpeta de confianza ---

def _claude_falso(tmp_path, monkeypatch, cuerpo: str, registrar: bool = True):
    """Un «claude» de mentira en el PATH y una carpeta personal aparte."""
    casa, bin_ = tmp_path / "casa", tmp_path / "bin"
    casa.mkdir()
    bin_.mkdir()
    prog = bin_ / "claude"
    prog.write_text(f"#!{sys.executable}\nimport json, sys, time\n{cuerpo}\n", encoding="utf-8")
    prog.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(casa))
    if registrar:
        instalar("claude_code", home=casa, raiz=RAIZ, python_bin=Path(sys.executable))
    return casa


_INIT = ("a = sys.argv\ncfg = json.load(open(a[a.index('--mcp-config') + 1]))\n"
         "assert '--strict-mcp-config' in a and cfg['mcpServers']['ccpgpt']['args'] == ['-m', 'conector']\n"
         "print('aviso suelto', flush=True)\n"
         "print(json.dumps({'type': 'system', 'subtype': 'init', 'mcp_servers': [{'name': 'ccpgpt', 'status': '%s'}]}), flush=True)\n"
         "time.sleep(30)")


@pytest.mark.skipif(sys.platform == "win32", reason="usa un programa falso con shebang")
@pytest.mark.parametrize("estado, ok", [("connected", True), ("pending", True), ("failed", False)])
def test_verificar_claude_lee_el_arranque_y_corta(tmp_path, monkeypatch, estado, ok):
    import time
    from conector.instalar import verificar_en_app
    casa = _claude_falso(tmp_path, monkeypatch, _INIT % estado)
    antes = (casa / ".claude.json").read_text(encoding="utf-8")
    t = time.monotonic()
    r = verificar_en_app("claude_code")
    assert r["ok"] is ok and time.monotonic() - t < 10          # no espera la respuesta del modelo
    assert (casa / ".claude.json").read_text(encoding="utf-8") == antes     # ni marca carpetas de confianza


@pytest.mark.skipif(sys.platform == "win32", reason="usa un programa falso con shebang")
def test_verificar_claude_explica_por_que_no(tmp_path, monkeypatch):
    from conector.instalar import verificar_en_app
    casa = _claude_falso(tmp_path, monkeypatch, "sys.exit('opción desconocida')")
    assert "opción desconocida" in verificar_en_app("claude_code")["detalle"]
    (tmp_path / "bin" / "claude").write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n", encoding="utf-8")
    r = verificar_en_app("claude_code", limite_s=1)
    assert r["ok"] is False and "no respondió" in r["detalle"]
    desinstalar("claude_code", home=casa)
    assert "no encuentra" in verificar_en_app("claude_code")["detalle"]


def test_probar_servidor_arranca_el_servidor_real():
    # En Windows el entorno mínimo sin SYSTEMROOT hacía caer al servidor (WinError 10106) y
    # «Conecta tu IA» nunca conectaba.
    pytest.importorskip("mcp")
    from conector.instalar import probar_servidor
    r = probar_servidor()
    assert r["ok"], r
    assert r["herramientas"] > 0
