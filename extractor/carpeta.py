"""Carpeta de licitaciones que elige la persona: ahí quedan los PDF y datos de cada licitación.

Todo vive en el computador de la empresa (sin nube ni base externa): una subcarpeta por código
con las bases, la ficha y licitacion.json. La ruta elegida se guarda en estado/carpeta.json
(fuera del repositorio) y la leen el extractor, el conector MCP y el panel.

Orden de prioridad: CCPGPT_FOTOS (si se definió a mano) > la carpeta elegida > fotos/ del repo.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _config() -> Path:
    return Path(os.environ.get("CCPGPT_CARPETA_CONFIG") or RAIZ / "estado" / "carpeta.json")


def elegida() -> Path | None:
    """La carpeta que definió la persona, o None si aún no hay."""
    try:
        ruta = json.loads(_config().read_text(encoding="utf-8")).get("carpeta")
    except (OSError, ValueError):
        return None
    return Path(ruta) if ruta else None


def principal() -> Path:
    """Donde se guardan las descargas nuevas."""
    extra = [p for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    if extra:
        return Path(extra[0])
    return elegida() or RAIZ / "fotos"


def definir(ruta: str) -> Path:
    """Crea (si falta) y guarda la carpeta de licitaciones. Devuelve la ruta absoluta."""
    if not isinstance(ruta, str) or not ruta.strip():
        raise ValueError("Indica la ruta de la carpeta, ej. ~/Documentos/Licitaciones.")
    p = Path(os.path.expandvars(ruta.strip())).expanduser()
    if not p.is_absolute():
        raise ValueError(f"«{ruta}» no es una ruta completa: usa algo como ~/Documentos/Licitaciones.")
    p = p.resolve()
    if p == Path(p.anchor) or p == Path.home().resolve():
        raise ValueError("Elige una carpeta propia para las licitaciones, no la raíz del disco ni tu carpeta personal.")
    if p.exists() and not p.is_dir():
        raise ValueError(f"{p} es un archivo, no una carpeta.")
    if (RAIZ / ".git").resolve() in (p, *p.parents):
        raise ValueError("Esa ruta está dentro de la carpeta interna de git del proyecto.")
    try:
        p.mkdir(parents=True, exist_ok=True)
        prueba = p / ".ccpgpt-escritura"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
    except OSError as e:
        raise ValueError(f"No puedo crear ni escribir en {p}: {e.strerror or e}.") from e
    cfg = _config()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.with_name(cfg.name + ".tmp")
    tmp.write_text(json.dumps({"carpeta": str(p), "definida_en": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, cfg)
    return p


def contenido(carpeta: Path) -> list[dict]:
    """Licitaciones guardadas en la carpeta, con sus archivos."""
    if not carpeta.is_dir():
        return []
    salida = []
    for lic in sorted(carpeta.glob("*/licitacion.json")):
        archivos = sorted(a.name for a in lic.parent.iterdir()
                          if a.is_file() and a.name != "licitacion.json" and not a.name.startswith("."))
        salida.append({"codigo": lic.parent.name, "carpeta": str(lic.parent), "archivos": archivos})
    return salida
