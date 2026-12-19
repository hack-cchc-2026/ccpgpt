"""Configuración fija del harness. Sin secretos: la clave vive en .env."""
from pathlib import Path

MODELO = "claude-opus-5-5"

# Esfuerzo por fase (§7). Se fija al inicio de cada fase y no cambia dentro del ciclo.
ESFUERZO = {"F1": "low", "F3_A": "medium", "F3_B": "medium", "F3_C": "medium", "F5": "low"}
MAX_TOKENS = {"F1": 8000, "F3": 16000, "F5": 8000}
MAX_TOKENS_REINTENTO = 32000          # un solo reintento si max_tokens corta un tool_use
MAX_ITER = {"F1": 5, "F3": 25}
MAX_REINTENTOS_HERRAMIENTA = 3        # errores seguidos por herramienta antes de bloquearla
TOPE_COSTO_CASO_USD = 3.0

# API: el SDK reintenta 429, 5xx, 529 (sobrecarga) y cortes de conexión con espera exponencial.
REINTENTOS_API = 4
TIMEOUT_API_S = 300                   # por llamada; una vuelta normal tarda segundos

# Betas apagadas por defecto (§7). Si se encienden, se registra resp.model.
USAR_FALLBACK = False
TASK_BUDGET = None

# Precios Opus 5.5, USD por millón de tokens (§10).
PRECIO_ENTRADA = 4.0
PRECIO_ESCRITURA_CACHE_5M = 5.0
PRECIO_LECTURA_CACHE = 0.20
PRECIO_SALIDA = 20.0

RAIZ = Path(__file__).resolve().parent.parent
DIR_GRABACIONES = RAIZ / "evals" / "grabaciones"
