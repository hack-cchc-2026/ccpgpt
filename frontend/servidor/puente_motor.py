"""Puente entre el panel web y los motores en Python (enrutador y riesgo M7 + Monte Carlo).

Lee un JSON por stdin y escribe otro por stdout. No modifica los motores: solo los llama.

    {"accion": "enrutar", "prompt": "...", "aclaraciones": ["..."]}
    {"accion": "bip", "consulta": "nombre de la obra o código BIP"}
    {"accion": "semaforo", "items": [{codigo, monto, moneda, organismo}, ...]}
    {"accion": "evaluar", codigo, monto, moneda, organismo, publicacion, nombre, ...supuestos}
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

from agente.reglas.presupuesto import actualizar_presupuesto_global
from agente.reglas.riesgo_hibrido import evaluar_desierta_m7, evaluar_riesgo_hibrido

EDIFICACION = re.compile(
    r"ESCUELA|LICEO|COLEGIO|JARD[IÍ]N|SALA CUNA|CESFAM|CECOSF|HOSPITAL|CONSULTORIO|EDIFICIO|"
    r"VIVIENDA|GIMNASIO|SEDE|CUARTEL|COMISAR[IÍ]A|BIBLIOTECA|CENTRO COMUNITARIO|MUSEO",
    re.I,
)


def _semaforo(items: list[dict]) -> list[dict]:
    salida = []
    for it in items:
        try:
            r = evaluar_desierta_m7(it["codigo"], it.get("monto"), it.get("moneda") or "CLP", None, it.get("organismo"))
            salida.append({"codigo": it["codigo"], "probabilidad": r["probabilidad"],
                           "veces": r["veces_tasa_base"], "nivel": r["nivel"]})
        except Exception as e:  # una ficha mala no tumba la lista
            salida.append({"codigo": it.get("codigo"), "error": str(e)})
    return salida


def _mes_menos(mes: str, n: int) -> str:
    a, m = int(mes[:4]), int(mes[5:7])
    total = a * 12 + (m - 1) - n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _evaluar(e: dict) -> dict:
    monto = e.get("monto")
    if not monto or monto <= 0:
        raise ValueError("El mandante no publicó el monto: sin presupuesto no se puede simular.")
    if (e.get("moneda") or "CLP").upper() != "CLP":
        raise ValueError("El monto no está en pesos; conviértelo antes de simular.")

    division = e.get("division") or ("41" if EDIFICACION.search(e.get("nombre") or "") else "42")
    rezago = int(e["rezago_meses"]) if e.get("rezago_meses") is not None else 12
    publicacion = (e.get("publicacion") or "")[:7] or date.today().strftime("%Y-%m")  # sin fecha: se publica hoy
    presente = None
    if re.fullmatch(r"\d{4}-\d{2}", publicacion):
        try:
            presente = actualizar_presupuesto_global(monto, _mes_menos(publicacion, rezago), None, division=division)
        except ValueError:
            presente = None
    base = presente["monto_actualizado_clp"] if presente else monto

    oferta_pct = e.get("oferta_pct")
    res = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=base,
        codigo=e["codigo"],
        division=division,
        oferta_clp=base * oferta_pct if oferta_pct else None,
        costo_sobre_presupuesto_ratio=float(e.get("costo_pct") or 0.88),
        plazo_meses=int(e.get("plazo_meses") or 12),
        tipo_contrato=e.get("tipo_contrato") or "suma_alzada",
        reajuste_polinomico=bool(e.get("reajuste")),
        n_competidores=int(e["competidores"]) if e.get("competidores") else None,
        margen_meta_pct=float(e.get("margen_meta") or 8.0),
        mandante=e.get("organismo"),
        n_iteraciones=2000,
    )
    res.pop("mercado_vivo", None)
    return {
        "monto_publicado_clp": monto,
        "division": division,
        "rezago_meses": rezago,
        "presupuesto_al_presente": presente,
        **res,
    }


# Tipos de obra y palabras de infraestructura: un pedido sin código debe nombrar al menos una,
# o calzar con una obra conocida, para que el agente lo dé por entendido.
TIPOS_OBRA = {
    "escuela", "liceo", "colegio", "jardin", "sala", "cuna", "cesfam", "cecosf", "consultorio", "hospital", "posta",
    "sapu", "salud", "pavimentacion", "pavimento", "calzada", "calle", "avenida", "pasaje", "vereda", "ciclovia",
    "camino", "ruta", "carretera", "autopista", "puente", "pasarela", "tunel", "costanera", "muelle", "caleta",
    "puerto", "embalse", "canal", "riego", "agua", "potable", "alcantarillado", "colector", "aguas", "lluvias",
    "defensa", "fluvial", "plaza", "parque", "estadio", "gimnasio", "piscina", "cancha", "multicancha", "sede",
    "social", "centro", "comunitario", "cultural", "biblioteca", "museo", "teatro", "edificio", "vivienda",
    "viviendas", "condominio", "cuartel", "comisaria", "bomberos", "carcel", "aerodromo", "aeropuerto",
    "cementerio", "mercado", "terminal", "estacionamiento", "alumbrado", "iluminacion", "electrificacion",
    "muro", "contencion", "relleno", "sanitario", "planta", "tratamiento", "reposicion", "construccion",
    "mejoramiento", "conservacion", "ampliacion", "habilitacion", "normalizacion", "restauracion", "obra", "obras",
}
_VACIAS = {"hola", "buenas", "ayuda", "ayudame", "revisa", "revisar", "quiero", "saber", "sobre", "esto", "favor",
           "gracias", "cuentame", "toda", "vida", "proyecto", "completo", "diagnostico", "historia", "licitacion"}


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _nombres_locales() -> list[str]:
    from pathlib import Path
    ruta = Path(__file__).resolve().parent.parent / "src" / "datos" / "mercado.json"
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [_norm(f"{x.get('nombre') or ''} {x.get('organismo') or ''}") for x in datos.get("abiertas", [])]


def _tiene_sentido(texto: str) -> bool:
    palabras = [w for w in re.findall(r"[a-z]+", _norm(texto)) if len(w) >= 4 and w not in _VACIAS]
    if any(w in TIPOS_OBRA for w in palabras):
        return True
    locales = _nombres_locales()
    return any(re.search(rf"\b{re.escape(w)}\b", n) for w in palabras for n in locales)


SISTEMA_RESPUESTA = (
    "Eres el agente de licitaciones de una constructora chilena (sector privado) y le hablas a alguien del equipo, "
    "de tú, en español de Chile, directo y cercano. Responde su pregunta usando SOLO los datos que encontraste, que "
    "vienen abajo. Nunca menciones JSON, campos, contexto ni 'los datos entregados': di 'lo que encontré' o 'según el "
    "BIP / Mercado Público / el análisis de riesgo'. Escribe 2 o 3 párrafos cortos separados por una línea en blanco: "
    "primero la respuesta directa, después el respaldo con cifras y fechas tal como vienen (montos en pesos con puntos "
    "de miles, porcentajes con un decimal), y al final qué falta revisar. Si hay análisis de riesgo, úsalo: veredicto, "
    "riesgo de quedar desierta, margen esperado y su rango, probabilidad de pérdida y precio recomendado, y aclara que "
    "salen de supuestos por defecto que se pueden ajustar abajo. Si un dato no está, dilo y sugiere dónde buscarlo. "
    "No inventes montos, fechas ni probabilidades. Si la pregunta es si conviene postular, da una opinión prudente y "
    "recuerda que la decisión es de la empresa. Máximo 170 palabras en total y 3 frases por párrafo: elige solo "
    "las cifras que responden la pregunta. Las limitaciones del modelo van en una sola frase; nunca le pidas al "
    "usuario recalibrar ni ajustar el modelo. Sin markdown, sin títulos ni viñetas."
)


def _enrutar(e: dict) -> dict:
    """Interpretación del input: Condición 1 (vida del proyecto) o 2 (dato puntual). Sin LLM.

    Hasta 3 intentos (pedido + 2 aclaraciones). Sin código MP/BIP, el pedido debe nombrar un tipo
    de obra o calzar con una obra conocida; si no, se vuelve a preguntar, y al tercer intento se
    detiene en vez de buscar algo que no tiene sentido.
    """
    from agente.router import MAX_ACLARACIONES, clasificar_rapido, enrutar_pedido, plan_ejecucion

    prompt = (e.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Escribe qué necesitas saber.")
    aclaraciones = [a for a in (e.get("aclaraciones") or []) if isinstance(a, str) and a.strip()]
    intento = len(aclaraciones) + 1
    cliente = e.get("cliente")
    interpretado_por, aviso_ia = None, None
    if cliente:
        import clientes_cli
        try:
            ruta = enrutar_pedido(prompt, cliente=clientes_cli.ClienteCLI(cliente), aclaraciones=aclaraciones)
            interpretado_por = clientes_cli.CLIENTES[cliente]["nombre"]
        except clientes_cli.ErrorCliente as err:
            ruta = clasificar_rapido(prompt, aclaraciones)
            aviso_ia = f"{clientes_cli.CLIENTES.get(cliente, {}).get('nombre', cliente)} no respondió ({err}); se usaron las reglas."
    else:
        ruta = clasificar_rapido(prompt, aclaraciones)
    extra = {"interpretado_por": interpretado_por, "aviso_ia": aviso_ia}

    sin_codigo = not ruta.codigo_mp and not ruta.codigo_bip
    # Una búsqueda por filtros o una simulación con monto no necesitan nombre de obra.
    con_ancla = bool(ruta.buscar_licitacion) or ruta.monto_clp is not None or ruta.monto_uf is not None
    sin_obra = sin_codigo and not con_ancla and not (ruta.consulta_proyecto or "").strip()
    if interpretado_por and intento > MAX_ACLARACIONES and (sin_obra or ruta.necesita_aclaracion):
        return {"plan": {"ruta": ruta.model_dump(mode="json"), "accion": "sin_entender", "pasos": [],
                         "nota": "Tras 3 intentos el pedido sigue sin nombrar una obra o un código."},
                "max_aclaraciones": MAX_ACLARACIONES, "intento": intento, **extra}
    if sin_codigo and not con_ancla and not interpretado_por and not _tiene_sentido(" ".join([prompt, *aclaraciones])):
        ultimo = (aclaraciones[-1] if aclaraciones else prompt)[:60]
        if intento <= MAX_ACLARACIONES:
            ruta = ruta.model_copy(update={
                "necesita_aclaracion": True,
                "pregunta_usuario": (
                    f"No reconozco «{ultimo}» como una obra o una licitación. Escribe el código de Mercado Público "
                    "(ej. 1048-93-LR26), el código BIP, o el tipo de obra y el lugar (ej. «CESFAM de Pan de Azúcar»)."
                ),
                "motivo": "El pedido no nombra una obra, un código ni un tipo de obra reconocible.",
            })
        else:
            return {"plan": {"ruta": ruta.model_dump(mode="json"), "accion": "sin_entender", "pasos": [],
                             "nota": "Tras 3 intentos el pedido sigue sin nombrar una obra o un código."},
                    "max_aclaraciones": MAX_ACLARACIONES, "intento": intento, **extra}
    return {"plan": plan_ejecucion(ruta), "max_aclaraciones": MAX_ACLARACIONES, "intento": intento, **extra}


def _bip(e: dict) -> dict:
    """Vida completa del proyecto (BIP + Mercado Público + SEIA) con la tool del equipo."""
    consulta = (e.get("consulta") or "").strip()
    if not consulta:
        raise ValueError("Falta el nombre de la obra o el código BIP.")
    try:
        import requests
        from bip.bip_tool import rastrear
    except ImportError as err:
        raise ValueError(f"La herramienta del BIP no está instalada ({err}).") from err

    # rastrear trae del CKAN el último corte oficial si falta o si hay uno nuevo.
    try:
        r = rastrear(consulta, mercado_publico=bool(e.get("mercado_publico", True)))
    except requests.RequestException as err:
        raise ValueError("Error de conexión con el BIP (CKAN del Ministerio de Desarrollo Social): el servicio no "
                         "respondió o falló de su lado, no es un problema de tu consulta. Vuelve a intentar en "
                         f"unos minutos. Detalle: {err}") from err
    salida = {k: r.get(k) for k in ("estado", "mensaje", "fuente", "coincidencias", "obras")}
    salida["candidatos"] = [
        {k: c.get(k) for k in ("codigo_bip", "nombre", "desde", "hasta", "region", "comuna", "codigos")}
        for c in (r.get("candidatos") or [])
    ]
    if r.get("estado") != "ok":
        return salida
    p = r["proyecto"]
    salida["proyecto"] = {k: p.get(k) for k in (
        "codigo_bip", "nombre", "otros_nombres", "tipologia", "region", "localizacion", "etapa_actual",
        "desde", "hasta", "descripcion", "beneficiarios", "magnitud", "instituciones", "contrato_vigente_clp",
        "historial", "cambios")}
    salida["obra"] = {
        "codigos": r["obra"]["codigos"], "desde": r["obra"]["desde"], "hasta": r["obra"]["hasta"],
        "unidos": [{k: x.get(k) for k in ("codigo_bip", "nombre", "relacion", "confianza", "motivo", "desde", "hasta")}
                   for x in r["obra"]["unidos"]],
    }
    mp = r.get("mercado_publico") or {}
    salida["licitaciones"] = [
        {k: x.get(k) for k in ("codigo", "nombre", "estado", "fecha_publicacion", "monto", "moneda", "confianza", "evidencia")}
        for x in (mp.get("licitaciones") or [])
    ]
    salida["errores_mercado_publico"] = mp.get("errores") or []
    salida["seia_declarado"] = (r.get("seia") or {}).get("declarado_en_bip")
    salida["linea_de_tiempo"] = r.get("linea_de_tiempo") or []
    return salida


def main() -> None:
    e = json.load(sys.stdin)
    try:
        if e.get("accion") == "responder":
            import clientes_cli
            pregunta = (e.get("pregunta") or "").strip()
            if not pregunta:
                raise ValueError("Falta la pregunta.")
            try:
                texto = clientes_cli.preguntar(str(e.get("cliente") or ""), SISTEMA_RESPUESTA,
                                               f"Pregunta de la constructora:\n{pregunta}\n\nDatos encontrados (JSON):\n{str(e.get('contexto') or '')[:30000]}")
            except clientes_cli.ErrorCliente as err:
                raise ValueError(f"La IA no respondió: {err}") from err
            out = {"respuesta": texto.strip(), "cliente": clientes_cli.CLIENTES.get(e.get("cliente"), {}).get("nombre")}
        elif e.get("accion") == "clis":
            import clientes_cli
            out = clientes_cli.listar()
        elif e.get("accion") == "enrutar":
            out = _enrutar(e)
        elif e.get("accion") == "bip":
            out = _bip(e)
        elif e.get("accion") == "mop_vigencia":
            from agente.reglas.postulacion_mop import verificar_vigencia_mop
            out = verificar_vigencia_mop(str(e.get("rut") or ""), forzar_recarga=bool(e.get("forzar_recarga", False)))
        elif e.get("accion") == "postulacion_evaluar":
            from agente.reglas.postulacion_mop import evaluar_licitaciones_para_ofertante
            out = evaluar_licitaciones_para_ofertante(
                rut=str(e.get("rut") or ""),
                palabra_clave=str(e.get("palabra_clave") or "obra"),
                region=e.get("region") or None,
                limite=int(e.get("limite") or 8),
                forzar_recarga_mop=bool(e.get("forzar_recarga_mop", False)),
            )
        elif e.get("accion") == "postulacion_preparar":
            from conector.sesion import ErrorConector, Sesion
            try:
                out = Sesion().preparar_postulacion(str(e.get("codigo") or ""), e.get("rut") or None)
            except ErrorConector as err:
                raise ValueError(str(err)) from err
        elif e.get("accion") == "semaforo":
            out = _semaforo(e.get("items") or [])
        else:
            out = _evaluar(e)
        print(json.dumps(out, ensure_ascii=False))
    except ValueError as err:
        print(json.dumps({"error": str(err)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
