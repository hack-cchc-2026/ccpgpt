# MOP Vigencia Tool

Servidor MCP (`server.py`) que consulta el Registro de Contratistas y Consultores del MOP y las licitaciones activas de Mercado Público.

## Reglas

- Cuando el usuario entregue un RUT para ver licitaciones, usar primero `verificar_vigencia_mop` (o directamente `evaluar_licitaciones_para_ofertante`) antes de recomendar proyectos.
- Nunca excluir licitaciones por la categoría o el estado de inscripción actual del ofertante: mostrarlas siempre todas e indicar la brecha normativa cuando exista (por ejemplo, sin inscripción MOP o inscripción no habilitada).
- Cuando el usuario diga "ver bases" o "consultar bases" de una licitación (o pulse "Consultar bases"), no intentar leer ni descargar el PDF automáticamente (Mercado Público lo protege con CAPTCHA/login): llamar directamente a `consultar_bases_licitacion(codigo)` y mostrar su salida tal cual, es decir, el link directo [Ver bases]({url}) junto con el checklist transversal del DS 75. Mostrar SIEMPRE los 3 bloques completos (Requisitos previos y habilitantes, Sobre Propuesta Técnica, Sobre Propuesta Económica) y la nota final, sin resumirlos, reordenarlos ni omitir ítems.
- SIEMPRE mostrar el link `[Ver bases]({url})` (o `[Ver bases en Mercado Público]({url})`) de cada licitación tal cual lo devuelven `buscar_licitaciones_activas`, `evaluar_licitaciones_para_ofertante` y `consultar_bases_licitacion`: no borrarlo, acortarlo, reescribir la URL ni ocultarlo, aunque se resuma el resto de la respuesta.
- Responder en mensajes cortos y claros, en español.
- No inventar datos: usar solo lo que devuelven las tools. Si una tool falla o la respuesta es ambigua, decirlo.
