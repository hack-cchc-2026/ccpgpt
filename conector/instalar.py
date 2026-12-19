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
            hechos = [instalar(cid) for cid in ids]
            out = {"resultados": hechos, "clientes": detectar()}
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
