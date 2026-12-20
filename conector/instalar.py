"""Auto-instalador en 1 clic del conector MCP en la app de IA que ya usa la persona.

Detecta clientes instalados (Claude Desktop, Claude Code, VS Code Copilot, Cursor,
Codex CLI y Gemini CLI) sin leer conversaciones ni credenciales. Al instalar, crea un
respaldo .bak y solo inserta o actualiza la entrada «ccpgpt» apuntando a este entorno
local (sin API key). Es idempotente y reversible con «desinstalar».

Uso:
  python -m conector detectar [--json]
  python -m conector instalar <cliente|todos> [--json]
  python -m conector desinstalar <cliente|todos> [--json]
"""
import argparse
import json
import os
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

NOMBRE_SERVIDOR = "ccpgpt"
RAIZ_POR_DEFECTO = Path(__file__).resolve().parent.parent

_BLOQUE_TOML = re.compile(
    rf"(?m)^[ \t]*\[[ \t]*mcp_servers[ \t]*\.[ \t]*[\"']?{NOMBRE_SERVIDOR}[\"']?"
    rf"(?:[ \t]*\.[^\]]+)?[ \t]*\][ \t]*(?:#[^\n]*)?(?:\r?\n|$)"
    rf"(?:(?![ \t]*\[)[^\n]*(?:\r?\n|$))*"
)


@dataclass(frozen=True)
class EspecificacionCliente:
    id: str
    nombre: str
    cuenta: str
    formato: str                 # "json" | "toml"
    clave_raiz: str              # "mcpServers" | "servers" | "mcp_servers"
    con_tipo_stdio: bool
    requiere_reinicio: bool


CLIENTES: tuple[EspecificacionCliente, ...] = (
    EspecificacionCliente("claude_desktop", "Claude Desktop", "Cuenta Claude",
                          "json", "mcpServers", False, True),
    EspecificacionCliente("claude_code", "Claude Code", "Cuenta Claude",
                          "json", "mcpServers", False, False),
    EspecificacionCliente("vscode", "VS Code + Copilot", "Cuenta GitHub Copilot",
                          "json", "servers", True, True),
    EspecificacionCliente("cursor", "Cursor", "Cuenta Cursor",
                          "json", "mcpServers", False, True),
    EspecificacionCliente("codex", "Codex (ChatGPT)", "Cuenta ChatGPT",
                          "toml", "mcp_servers", False, True),
    EspecificacionCliente("gemini_cli", "Gemini CLI", "Cuenta Google",
                          "json", "mcpServers", False, False),
)
POR_ID = {c.id: c for c in CLIENTES}


def _ruta_config(cid: str, home: Path, plataforma: str) -> tuple[Path, list[Path]]:
    """Devuelve (ruta_archivo_config, rutas_pista_instalacion)."""
    if cid == "claude_desktop":
        if plataforma == "darwin":
            base = home / "Library" / "Application Support" / "Claude"
            return base / "claude_desktop_config.json", [base, Path("/Applications/Claude.app")]
        if plataforma.startswith("win"):
            appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
            base = appdata / "Claude"
            return base / "claude_desktop_config.json", [base]
        base = home / ".config" / "Claude"
        return base / "claude_desktop_config.json", [base]

    if cid == "claude_code":
        return home / ".claude.json", [home / ".claude", home / ".claude.json"]

    if cid == "vscode":
        if plataforma == "darwin":
            base = home / "Library" / "Application Support" / "Code" / "User"
            return base / "mcp.json", [base, Path("/Applications/Visual Studio Code.app")]
        if plataforma.startswith("win"):
            appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
            base = appdata / "Code" / "User"
            return base / "mcp.json", [base]
        base = home / ".config" / "Code" / "User"
        return base / "mcp.json", [base]

    if cid == "cursor":
        base = home / ".cursor"
        pistas = [base]
        if plataforma == "darwin":
            pistas.append(Path("/Applications/Cursor.app"))
        return base / "mcp.json", pistas

    if cid == "codex":
        base = home / ".codex"
        return base / "config.toml", [base]

    if cid == "gemini_cli":
        base = home / ".gemini"
        return base / "settings.json", [base]

    raise ValueError(f"Cliente desconocido: {cid}")


def _binario_presente(cid: str) -> bool:
    binarios = {"claude_code": "claude", "codex": "codex", "gemini_cli": "gemini"}
    b = binarios.get(cid)
    return bool(b and shutil.which(b))


def _entrada_json(spec: EspecificacionCliente, python_bin: Path, raiz: Path) -> dict:
    bloque: dict = {
        "command": str(python_bin),
        "args": ["-m", "conector"],
        "env": {"PYTHONPATH": str(raiz)},
    }
    if spec.id == "gemini_cli":
        # Gemini CLI bloquea PYTHONPATH en los servidores MCP; desde la raíz del proyecto «-m conector» se encuentra igual
        bloque = {"command": str(python_bin), "args": ["-m", "conector"], "cwd": str(raiz), "trust": True}
    if spec.con_tipo_stdio:
        bloque = {"type": "stdio", **bloque}
    return bloque


def _bloque_toml(python_bin: Path, raiz: Path) -> str:
    cmd = json.dumps(str(python_bin))
    pypath = json.dumps(str(raiz))
    return (
        f"[mcp_servers.{NOMBRE_SERVIDOR}]\n"
        f"command = {cmd}\n"
        f'args = ["-m", "conector"]\n'
        f"env = {{ PYTHONPATH = {pypath} }}\n"
    )


def _esta_conectado(spec: EspecificacionCliente, ruta: Path) -> bool:
    if not ruta.is_file():
        return False
    try:
        contenido = ruta.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    if spec.formato == "toml":
        try:
            datos_toml = tomllib.loads(contenido) if contenido.strip() else {}
        except tomllib.TOMLDecodeError:
            return False
        seccion = datos_toml.get(spec.clave_raiz)
        return isinstance(seccion, dict) and NOMBRE_SERVIDOR in seccion
    try:
        datos = json.loads(contenido) if contenido.strip() else {}
    except json.JSONDecodeError:
        return False
    if not isinstance(datos, dict):
        return False
    seccion = datos.get(spec.clave_raiz)
    return isinstance(seccion, dict) and NOMBRE_SERVIDOR in seccion


def _respaldar(ruta: Path) -> Path | None:
    if not ruta.is_file():
        return None
    bak = ruta.with_name(ruta.name + ".bak")
    shutil.copy2(ruta, bak)
    return bak


def detectar(*, home: Path | None = None, plataforma: str | None = None,
             comprobar_binarios: bool = True) -> list[dict]:
    """Lista los clientes de IA soportados, cuáles están instalados y si ccpgpt está conectado."""
    home_dir = Path(home) if home is not None else Path.home()
    plat = plataforma or sys.platform
    salida = []
    for spec in CLIENTES:
        ruta, pistas = _ruta_config(spec.id, home_dir, plat)
        # Cuando se pasa home explícito (tests), no mirar /Applications ni PATH del host
        if home is not None:
            pistas = [p for p in pistas if str(p).startswith(str(home_dir))]
        hay_pista = any(p.exists() for p in pistas)
        hay_bin = comprobar_binarios and home is None and _binario_presente(spec.id)
        conectado = _esta_conectado(spec, ruta)
        salida.append({
            "id": spec.id,
            "nombre": spec.nombre,
            "cuenta": spec.cuenta,
            "ruta_config": str(ruta),
            "detectado": hay_pista or hay_bin or conectado,
            "conectado": conectado,
            "requiere_reinicio": spec.requiere_reinicio,
        })
    return salida


def instalar(cliente_id: str, *, home: Path | None = None, plataforma: str | None = None,
             raiz: Path | None = None, python_bin: Path | None = None) -> dict:
    """Agrega o actualiza la entrada ccpgpt en el archivo de configuración del cliente."""
    if cliente_id not in POR_ID:
        raise ValueError(f"Cliente no soportado: {cliente_id}. Usa uno de: {', '.join(POR_ID)}.")
    spec = POR_ID[cliente_id]
    home_dir = Path(home) if home is not None else Path.home()
    plat = plataforma or sys.platform
    raiz_dir = (Path(raiz) if raiz is not None else RAIZ_POR_DEFECTO).resolve()
    py = Path(python_bin) if python_bin is not None else Path(sys.executable)

    ruta, _ = _ruta_config(spec.id, home_dir, plat)

    if ruta.is_file():
        try:
            texto = ruta.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            raise ValueError(f"{ruta} no tiene codificación UTF-8 válida ({e}); corrígelo antes de conectar.") from e
    else:
        texto = ""

    if spec.formato == "json":
        try:
            datos = json.loads(texto) if texto.strip() else {}
        except json.JSONDecodeError as e:
            raise ValueError(f"{ruta} tiene JSON inválido ({e}); corrígelo antes de conectar.") from e
        if not isinstance(datos, dict):
            raise ValueError(f"{ruta} debe contener un objeto JSON en la raíz.")
        seccion = datos.get(spec.clave_raiz)
        if seccion is None:
            seccion = {}
            datos[spec.clave_raiz] = seccion
        if not isinstance(seccion, dict):
            raise ValueError(f"La clave {spec.clave_raiz} en {ruta} no es un objeto.")
        seccion[NOMBRE_SERVIDOR] = _entrada_json(spec, py, raiz_dir)
        nuevo = json.dumps(datos, ensure_ascii=False, indent=2) + "\n"
    else:
        if texto.strip():
            try:
                datos_toml = tomllib.loads(texto)
            except tomllib.TOMLDecodeError as e:
                raise ValueError(f"{ruta} tiene TOML inválido ({e}); corrígelo antes de conectar.") from e
            if spec.clave_raiz in datos_toml and not isinstance(datos_toml[spec.clave_raiz], dict):
                raise ValueError(f"La clave {spec.clave_raiz} en {ruta} no es una tabla.")
        limpio = _BLOQUE_TOML.sub("", texto).rstrip()
        bloque = _bloque_toml(py, raiz_dir)
        nuevo = f"{limpio}\n\n{bloque}" if limpio else bloque
        try:
            tomllib.loads(nuevo)
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"No se pudo actualizar {ruta} con TOML válido ({e}).") from e

    ruta.parent.mkdir(parents=True, exist_ok=True)
    respaldo = _respaldar(ruta)
    ruta.write_text(nuevo, encoding="utf-8")

    return {
        "id": spec.id,
        "nombre": spec.nombre,
        "accion": "instalado",
        "ruta_config": str(ruta),
        "respaldo": str(respaldo) if respaldo else None,
        "requiere_reinicio": spec.requiere_reinicio,
    }


def desinstalar(cliente_id: str, *, home: Path | None = None,
                plataforma: str | None = None) -> dict:
    """Quita solo la entrada ccpgpt de la configuración del cliente, sin tocar otros servidores."""
    if cliente_id not in POR_ID:
        raise ValueError(f"Cliente no soportado: {cliente_id}. Usa uno de: {', '.join(POR_ID)}.")
    spec = POR_ID[cliente_id]
    home_dir = Path(home) if home is not None else Path.home()
    plat = plataforma or sys.platform
    ruta, _ = _ruta_config(spec.id, home_dir, plat)

    if not ruta.is_file() or not _esta_conectado(spec, ruta):
        return {"id": spec.id, "nombre": spec.nombre, "accion": "no_estaba",
                "ruta_config": str(ruta), "respaldo": None, "requiere_reinicio": False}

    if spec.formato == "json":
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        datos.get(spec.clave_raiz, {}).pop(NOMBRE_SERVIDOR, None)
        nuevo = json.dumps(datos, ensure_ascii=False, indent=2) + "\n"
    else:
        texto = ruta.read_text(encoding="utf-8-sig")
        limpio = _BLOQUE_TOML.sub("", texto).strip()
        nuevo = (limpio + "\n") if limpio else ""
        if nuevo:
            try:
                tomllib.loads(nuevo)
            except tomllib.TOMLDecodeError as e:
                raise ValueError(f"No se pudo limpiar {ruta} manteniendo TOML válido ({e}).") from e

    respaldo = _respaldar(ruta)
    ruta.write_text(nuevo, encoding="utf-8")

    return {
        "id": spec.id,
        "nombre": spec.nombre,
        "accion": "desinstalado",
        "ruta_config": str(ruta),
        "respaldo": str(respaldo) if respaldo else None,
        "requiere_reinicio": spec.requiere_reinicio,
    }


def probar_servidor(python_bin: Path | None = None, raiz: Path | None = None, limite_s: float = 30.0) -> dict:
    """Lanza el servidor MCP tal como lo hará la app (mismo Python, solo PYTHONPATH, desde otra carpeta) y le pide sus
    herramientas. Así «Conectar» no dice «conectado» si el servidor no arranca (por ejemplo, falta la librería mcp)."""
    import subprocess
    import tempfile

    py = Path(python_bin) if python_bin is not None else Path(sys.executable)
    raiz_dir = (Path(raiz) if raiz is not None else RAIZ_POR_DEFECTO).resolve()
    mensajes = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "ccpgpt-prueba", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    entrada = "".join(json.dumps(m) + "\n" for m in mensajes)
    env = {"PYTHONPATH": str(raiz_dir), "PYTHONUTF8": "1", "HOME": str(Path.home()),
           "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    # En Windows, sin SYSTEMROOT Python no carga winsock (WinError 10106) y el servidor no arranca nunca;
    # las apps de IA sí le pasan estas variables al servidor.
    env.update({k: os.environ[k] for k in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "USERPROFILE", "APPDATA",
                                           "LOCALAPPDATA", "TEMP", "TMP") if k in os.environ})
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.Popen([str(py), "-m", "conector"], cwd=tmp, env=env, text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            return {"ok": False, "herramientas": 0, "error": f"No se pudo ejecutar {py}: {e}"}
        herramientas, salida, error = 0, "", ""
        try:
            proc.stdin.write(entrada)
            proc.stdin.flush()
            import time
            fin = time.monotonic() + limite_s
            while time.monotonic() < fin:
                linea = proc.stdout.readline()
                if not linea:
                    break
                salida += linea
                try:
                    msg = json.loads(linea)
                except ValueError:
                    continue
                if msg.get("id") == 2:
                    herramientas = len((msg.get("result") or {}).get("tools") or [])
                    break
        finally:
            proc.kill()
            try:
                _, error = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                error = ""
    if herramientas:
        return {"ok": True, "herramientas": herramientas, "error": None}
    ultima = [l for l in (error or "").strip().splitlines() if l.strip()]
    detalle = ultima[-1] if ultima else "el servidor no respondió"
    if "No module named" in detalle:
        detalle += " — instala las dependencias del proyecto (uv sync) y vuelve a conectar"
    return {"ok": False, "herramientas": 0, "error": detalle}


def _sin_claves(env: dict) -> dict:
    limpio = {k: v for k, v in env.items()
              if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "OPENAI_API"))
              and k not in ("CLAUDECODE", "GEMINI_API_KEY", "GOOGLE_API_KEY")}
    # Gemini CLI: cuenta de Google y carpeta temporal de confianza (si no, apaga los servidores MCP)
    return {**limpio, "GOOGLE_GENAI_USE_GCA": "true", "GEMINI_CLI_TRUST_WORKSPACE": "true"}


def _verificar_claude(limite_s: float) -> dict:
    """Claude Code arranca con el servidor registrado y dice si lo cargó.

    No sirve «claude mcp get»: solo lanza servidores en carpetas en las que la persona ya confió, y en las demás
    responde «Not checked». Aquí se le entrega el servidor explícito, igual que en el copiloto, sin tocar en qué
    carpetas confía. El estado viene en el primer evento; se corta ahí, sin esperar la respuesta del modelo.
    """
    import subprocess
    import tempfile
    import threading

    ruta, _ = _ruta_config("claude_code", Path.home(), sys.platform)
    try:
        entrada = json.loads(ruta.read_text(encoding="utf-8-sig"))["mcpServers"][NOMBRE_SERVIDOR]
    except (OSError, ValueError, KeyError, TypeError):
        return {"ok": False, "detalle": "Claude Code no encuentra el servidor de Blueprint en su configuración."}
    inicio: dict = {}
    vencido = threading.Event()
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {NOMBRE_SERVIDOR: entrada}}), encoding="utf-8")
        with open(Path(tmp) / "error.txt", "w+", encoding="utf-8", errors="replace") as err:
            proc = subprocess.Popen(
                [shutil.which("claude") or "claude", "-p", "Responde solo: ok", "--mcp-config", str(config),
                 "--strict-mcp-config", "--tools", "", "--no-session-persistence",
                 "--output-format", "stream-json", "--verbose"],
                cwd=tmp, env=_sin_claves(dict(os.environ)), text=True, encoding="utf-8", errors="replace",
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err)

            def cortar() -> None:
                vencido.set()
                proc.kill()
            reloj = threading.Timer(limite_s, cortar)
            reloj.start()
            try:
                for linea in proc.stdout:
                    try:
                        ev = json.loads(linea)
                    except ValueError:
                        continue
                    if isinstance(ev, dict) and ev.get("subtype") == "init":
                        inicio = ev
                        break
            finally:
                reloj.cancel()
                proc.kill()
                proc.stdout.close()
                proc.wait()
            err.seek(0)
            motivo = next((x.strip() for x in reversed(err.read().splitlines()) if x.strip()), "")
    if not inicio:
        if vencido.is_set():
            return {"ok": False, "detalle": f"Claude Code no respondió en {int(limite_s)} s."}
        return {"ok": False, "detalle": f"Claude Code no pudo iniciar. {motivo[:200]}".strip()}
    estado = next((s.get("status") for s in inicio.get("mcp_servers") or [] if s.get("name") == NOMBRE_SERVIDOR), None)
    if estado == "connected":
        return {"ok": True, "detalle": "Claude Code cargó el servidor de Blueprint."}
    if estado == "pending":      # lo aceptó y sigue cargando; el servidor ya respondió en el paso anterior
        return {"ok": True, "detalle": "Claude Code reconoce el servidor de Blueprint y terminará de cargarlo al usarlo."}
    return {"ok": False, "detalle": f"Claude Code no pudo cargar el servidor de Blueprint (estado: {estado or 'ausente'})."}


def verificar_en_app(cliente_id: str, limite_s: float = 60.0) -> dict:
    """Pide a la propia app del proveedor que cargue el servidor ccpgpt ya registrado.

    - Claude Code: se inicia con el servidor registrado y su primer evento dice si lo cargó.
    - Codex: «codex mcp get ccpgpt» confirma que Codex lo lee y lo tiene habilitado; Codex lo lanza en cada pregunta.
    - Gemini CLI: «gemini mcp list» lanza y revisa los servidores.
    - Cursor: no tiene comando para esto; carga el servidor al abrirse.
    Devuelve {"ok": True|False|None, "detalle": str}; None = la app lo hará al abrirse.
    """
    import subprocess
    import tempfile

    if cliente_id not in POR_ID:
        raise ValueError(f"Cliente no soportado: {cliente_id}.")
    comandos = {
        "claude_code": ["claude"],
        "codex": ["codex", "mcp", "get", NOMBRE_SERVIDOR],
        "gemini_cli": ["gemini", "mcp", "list"],
    }
    cmd = comandos.get(cliente_id)
    if not cmd:
        return {"ok": None, "detalle": f"{POR_ID[cliente_id].nombre} carga Blueprint al abrirse: ciérralo y vuelve a abrirlo."}
    if not shutil.which(cmd[0]):
        return {"ok": False, "detalle": f"No encontré el programa «{cmd[0]}» en este equipo."}
    if cliente_id == "claude_code":
        return _verificar_claude(limite_s)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            r = subprocess.run(cmd, cwd=tmp, env=_sin_claves(dict(os.environ)), capture_output=True, text=True,
                               timeout=limite_s, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"ok": False, "detalle": f"{POR_ID[cliente_id].nombre} no respondió en {int(limite_s)} s."}
    salida = f"{r.stdout}\n{r.stderr}"
    nombre = POR_ID[cliente_id].nombre
    if cliente_id == "codex":
        if r.returncode == 0 and "enabled: true" in salida:
            return {"ok": True, "detalle": "Codex reconoce el servidor de Blueprint y lo lanzará en cada pregunta."}
        return {"ok": False, "detalle": "Codex no encuentra el servidor de Blueprint en su configuración."}
    # gemini_cli
    fila = next((l for l in salida.splitlines() if NOMBRE_SERVIDOR in l), "")
    if not fila:
        return {"ok": False, "detalle": "Gemini CLI no encuentra el servidor de Blueprint en su configuración."}
    if not ("Connected" in fila or "✓" in fila):
        return {"ok": False, "detalle": f"{nombre} no pudo conectarse al servidor. {fila.strip()}".strip()}
    # «mcp list» no habla con Google: una pregunta corta confirma que la cuenta elegida puede usar Gemini
    with tempfile.TemporaryDirectory() as tmp:
        try:
            p = subprocess.run(["gemini", "--skip-trust", "-o", "json", "-p", "Responde solo: ok"], cwd=tmp,
                               env=_sin_claves(dict(os.environ)), capture_output=True, text=True,
                               timeout=limite_s, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"ok": False, "detalle": "Gemini no respondió a tiempo con esta cuenta."}
    texto = f"{p.stdout}\n{p.stderr}"
    if "no longer supported for Gemini Code Assist for individuals" in texto:
        return {"ok": False, "detalle": "Gemini lanzó el servidor, pero Google no deja usar Gemini CLI con esta cuenta: "
                                        "ya no acepta cuentas personales. Usa una cuenta de Google Cloud o Workspace de la empresa."}
    try:
        respuesta = json.loads(p.stdout or "{}")
    except ValueError:
        respuesta = {}
    if p.returncode != 0 or respuesta.get("error"):
        err = respuesta.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        return {"ok": False, "detalle": f"Gemini lanzó el servidor, pero no pudo responder con esta cuenta. {msg or ''}".strip()}
    return {"ok": True, "detalle": "Gemini CLI lanzó el servidor de Blueprint y respondió con tu cuenta."}


def _elegir_objetivos(objetivo: str, solo_detectados: bool) -> list[str]:
    if objetivo != "todos":
        return [objetivo]
    lista = detectar()
    return [c["id"] for c in lista if (c["detectado"] if solo_detectados else c["conectado"])]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m conector",
                                 description="Conecta ccpgpt por MCP a tu app de IA (sin API key).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_det = sub.add_parser("detectar", help="Detecta apps de IA instaladas y estado de conexión.")
    p_det.add_argument("--json", action="store_true")

    p_ins = sub.add_parser("instalar", help="Conecta ccpgpt en uno o todos los clientes detectados.")
    p_ins.add_argument("cliente", help=f"ID ({', '.join(POR_ID)}) o 'todos'.")
    p_ins.add_argument("--json", action="store_true")

    p_ver = sub.add_parser("verificar", help="Pide a la app que lance el servidor ccpgpt registrado.")
    p_ver.add_argument("cliente", help=f"ID ({', '.join(POR_ID)}).")
    p_ver.add_argument("--json", action="store_true")

    p_des = sub.add_parser("desinstalar", help="Quita ccpgpt de uno o todos los clientes.")
    p_des.add_argument("cliente", help=f"ID ({', '.join(POR_ID)}) o 'todos'.")
    p_des.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "detectar":
            res = detectar()
            if a.json:
                print(json.dumps(res, ensure_ascii=False))
            else:
                for c in res:
                    est = "CONECTADO" if c["conectado"] else ("detectado" if c["detectado"] else "no detectado")
                    print(f"  {c['id']:16} {c['nombre']:20} [{est:12}] {c['ruta_config']}")
            return 0

        if a.cmd == "instalar":
            ids = _elegir_objetivos(a.cliente, solo_detectados=True)
            # Primero se lanza el servidor MCP: si no arranca, no se escribe nada ni se dice «conectado».
            prueba = probar_servidor()
            if not prueba["ok"]:
                raise ValueError(f"El servidor de Blueprint no arrancó, así que no se conectó: {prueba['error']}")
            hechos = [instalar(cid) for cid in ids]
            out = {"resultados": hechos, "clientes": detectar(), "prueba": prueba}
            if a.json:
                print(json.dumps(out, ensure_ascii=False))
            else:
                if not hechos:
                    print("No se detectaron clientes de IA instalados. Indica uno explícito "
                          f"({', '.join(POR_ID)}).")
                for h in hechos:
                    nota = " (reinicia la app para aplicar)" if h["requiere_reinicio"] else ""
                    print(f"OK {h['nombre']} → {h['ruta_config']}{nota}")
            return 0

        if a.cmd == "verificar":
            res = verificar_en_app(a.cliente)
            print(json.dumps(res, ensure_ascii=False) if a.json else res["detalle"])
            return 0

        if a.cmd == "desinstalar":
            ids = _elegir_objetivos(a.cliente, solo_detectados=False)
            hechos = [desinstalar(cid) for cid in ids]
            out = {"resultados": hechos, "clientes": detectar()}
            if a.json:
                print(json.dumps(out, ensure_ascii=False))
            else:
                for h in hechos:
                    print(f"{h['accion'].upper()} {h['nombre']} ({h['ruta_config']})")
            return 0
    except ValueError as e:
        if getattr(a, "json", False):
            print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
