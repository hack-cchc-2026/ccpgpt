"""Clientes de IA por línea de comandos, con la cuenta de IA de la empresa y sin clave de API.

Imita la parte de `anthropic.Anthropic().messages.create` que usa `agente.router.enrutar_pedido`,
así el enrutador del equipo funciona igual con Codex (cuenta ChatGPT) o Claude Code (cuenta Claude).
Cada llamada corre en una carpeta temporal vacía, sin herramientas y en modo solo lectura.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

LIMITE_S = 90


def _entorno_limpio() -> dict:
    """Sin claves de API heredadas: así el CLI usa la sesión de la cuenta del usuario.
    Gemini CLI entra con la cuenta de Google (GOOGLE_GENAI_USE_GCA), nunca con GEMINI_API_KEY."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "OPENAI_API"))
           and k not in ("CLAUDECODE", "GEMINI_API_KEY", "GOOGLE_API_KEY")}
    env["GOOGLE_GENAI_USE_GCA"] = "true"
    return env


CLIENTES = {
    "claude-code": {"nombre": "Claude", "cuenta": "Claude de empresa", "bin": "claude",
                    "iniciar": "Abre la Terminal, corre claude, escribe /login y entra con la cuenta de la empresa"},
    "codex": {"nombre": "ChatGPT (Codex)", "cuenta": "ChatGPT de empresa", "bin": "codex",
              "iniciar": "Abre la Terminal, corre codex login y entra con la cuenta de la empresa"},
    "gemini": {"nombre": "Gemini", "cuenta": "Cuenta de Google", "bin": "gemini",
               "iniciar": "En «Conecta tu IA», aprieta Conectar en Gemini CLI y entra con la cuenta de Google de la empresa"},
}

RUTA_GEMINI = Path.home() / ".gemini"


def _sesion(cid: str) -> bool:
    env = _entorno_limpio()
    try:
        if cid == "codex":
            r = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, timeout=20, env=env)
            return r.returncode == 0 and "logged in" in (r.stdout + r.stderr).lower()
        if cid == "gemini":
            return (RUTA_GEMINI / "oauth_creds.json").is_file()
        if cid == "claude-code":
            r = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True, timeout=20, env=env)
            return bool(json.loads(r.stdout or "{}").get("loggedIn"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return False


def listar() -> list[dict]:
    salida = []
    for cid, c in CLIENTES.items():
        instalado = shutil.which(c["bin"]) is not None
        salida.append({"id": cid, "nombre": c["nombre"], "cuenta": c["cuenta"], "instalado": instalado,
                       "sesion": instalado and _sesion(cid), "iniciar": c["iniciar"]})
    return salida


def _texto_de(messages: list[dict]) -> str:
    partes = []
    for m in messages:
        contenido = m.get("content")
        if isinstance(contenido, str):
            partes.append(contenido)
        else:
            partes += [b.get("text", "") for b in contenido or [] if b.get("type") == "text"]
    return "\n\n".join(partes)


class ErrorCliente(RuntimeError):
    pass


def preguntar(cid: str, system: str, prompt: str) -> str:
    if cid not in CLIENTES:
        raise ErrorCliente(f"Cliente desconocido: {cid}")
    env = _entorno_limpio()
    with tempfile.TemporaryDirectory(prefix="ccpgpt-ia-") as tmp:
        try:
            if cid == "codex":
                salida = Path(tmp) / "respuesta.txt"
                r = subprocess.run(
                    ["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral",
                     "-o", str(salida), f"{system}\n\n---\n\n{prompt}"],
                    cwd=tmp, capture_output=True, text=True, timeout=LIMITE_S, env=env, stdin=subprocess.DEVNULL,
                )
                if r.returncode != 0 or not salida.exists():
                    ultima = ((r.stderr or r.stdout).strip().splitlines() or ["Codex no respondió"])[-1]
                    raise ErrorCliente(ultima)
                return salida.read_text(encoding="utf-8")
            if cid == "gemini":
                # sin aprobación automática: en modo no interactivo Gemini no usa herramientas, solo responde
                r = subprocess.run(
                    ["gemini", "--skip-trust", "-o", "json", "-p", f"{system}\n\n---\n\n{prompt}"],
                    cwd=tmp, capture_output=True, text=True, timeout=LIMITE_S, env=env, stdin=subprocess.DEVNULL,
                )
                datos = json.loads(r.stdout or "{}")
                if datos.get("error") or r.returncode != 0:
                    err = datos.get("error") or {}
                    raise ErrorCliente(err.get("message") if isinstance(err, dict) else str(err) or "Gemini no respondió")
                return datos.get("response") or ""
            r = subprocess.run(
                ["claude", "-p", prompt, "--system-prompt", system, "--output-format", "json",
                 "--tools", "", "--strict-mcp-config", "--no-session-persistence"],
                cwd=tmp, capture_output=True, text=True, timeout=LIMITE_S, env=env, stdin=subprocess.DEVNULL,
            )
            datos = json.loads(r.stdout or "{}")
            if datos.get("is_error"):
                raise ErrorCliente(datos.get("result") or "Claude Code devolvió un error")
            return datos.get("result") or ""
        except subprocess.TimeoutExpired as e:
            raise ErrorCliente(f"{CLIENTES[cid]['nombre']} tardó más de {LIMITE_S} s") from e
        except (OSError, ValueError) as e:
            raise ErrorCliente(str(e)) from e


class ClienteCLI:
    """Adaptador con la forma `cliente.messages.create(...)` que espera el enrutador."""

    def __init__(self, cid: str):
        self.cid = cid
        self.messages = self

    def create(self, *, system=None, messages=None, **_):
        sistema = "\n".join(b.get("text", "") for b in system) if isinstance(system, list) else (system or "")
        texto = preguntar(self.cid, sistema, _texto_de(messages or []))
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=texto)])
