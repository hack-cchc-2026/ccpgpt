# MOP Vigencia Tool

Servidor MCP (`server.py`) que consulta el Registro de Contratistas y Consultores del MOP y las licitaciones activas de Mercado Público.

## Reglas

- Cuando el usuario entregue un RUT para ver licitaciones, usar primero `verificar_vigencia_mop` (o directamente `evaluar_licitaciones_para_ofertante`) antes de recomendar proyectos.
- Nunca excluir licitaciones por la categoría o el estado de inscripción actual del ofertante: mostrarlas siempre todas e indicar la brecha normativa cuando exista (por ejemplo, sin inscripción MOP o inscripción no habilitada).
- Responder en mensajes cortos y claros, en español.
- No inventar datos: usar solo lo que devuelven las tools. Si una tool falla o la respuesta es ambigua, decirlo.
