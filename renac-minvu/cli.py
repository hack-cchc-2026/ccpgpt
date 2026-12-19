"""Entrada JSON para el frontend (panel «Cruce masivo», opción MINVU).

Lee un objeto JSON por stdin y escribe la respuesta JSON por stdout:
  {"accion": "verificar", "rut": "77544827"}
  {"accion": "evaluar", "rut": "77544827", "palabra_clave": "", "limite": 8}

Usa las mismas funciones (y la misma caché renac_cache.db) que el servidor MCP.
"""

import asyncio
import json
import sys

import server


async def _atender(entrada: dict) -> dict:
    accion = entrada.get("accion")
    rut = str(entrada.get("rut") or "")
    if accion == "verificar":
        if server.validar_rut_sin_dv(rut) is None:
            return {"error": server.MENSAJE_RUT}
        texto = await server.verificar_renac_minvu(rut)
        estado = server._estado_ofertante(texto)
        return {
            "rut": rut.strip(),
            "estado": estado,
            "estado_texto": texto,
            "rubros": server._rubros_ofertante(texto) if estado == "vigente" else {},
        }
    if accion == "evaluar":
        try:
            limite = int(entrada.get("limite") or 5)
        except (TypeError, ValueError):
            limite = 5
        return await server.evaluar_estructurado(rut, str(entrada.get("palabra_clave") or ""), limite)
    return {"error": f"Acción desconocida: {accion!r}"}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        entrada = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if not isinstance(entrada, dict):
            raise ValueError("se esperaba un objeto JSON")
    except ValueError as exc:
        print(json.dumps({"error": f"Entrada inválida: {exc}"}, ensure_ascii=False))
        return
    print(json.dumps(asyncio.run(_atender(entrada)), ensure_ascii=False))


if __name__ == "__main__":
    main()
