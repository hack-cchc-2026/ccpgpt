"""Puente entre el panel web y los motores en Python (enrutador y riesgo M7 + Monte Carlo).

Lee un JSON por stdin y escribe otro por stdout. No modifica los motores: solo los llama.

    {"accion": "enrutar", "prompt": "...", "aclaraciones": ["..."]}
    {"accion": "bip", "consulta": "nombre de la obra o código BIP"}
    {"accion": "semaforo", "items": [{codigo, monto, moneda, organismo}, ...]}
    {"accion": "evaluar", codigo, monto, moneda, organismo, publicacion, nombre, ...supuestos}

Lo que produce (consultas, respuestas, riesgo, preguntas del foro, historia del BIP) queda en la memoria del
agente (memoria.py → estado/memoria.sqlite).
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

import memoria
from agente.reglas.informe_riesgo import construir_informe_html
from agente.reglas.presupuesto import actualizar_presupuesto_global, cargar_ipmic, detectar_division
from agente.reglas.riesgo_hibrido import (
    _normalizar_institucion_m7,
    evaluar_desierta_m7,
    evaluar_riesgo_hibrido,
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


def _descripcion(codigo: str) -> str:
    """Descripción de la ficha si la licitación ya se descargó; ayuda a reconocer el tipo de obra."""
    from extractor.carpeta import principal
    try:
        ficha = json.loads((principal() / codigo / "licitacion.json").read_text(encoding="utf-8"))
        return str(ficha.get("descripcion") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _sesion():
    from conector.sesion import Sesion
    return Sesion(ocr=(None, None))


def _costos(e: dict) -> dict:
    """Estructura de costos de la empresa: la misma que guarda la herramienta empresa_costos del chat."""
    import base64
    import tempfile
    from pathlib import Path
    from conector.sesion import ErrorConector
    op = e.get("op") or "ver"
    sesion = _sesion()
    try:
        if op == "ver":
            return sesion.empresa_costos({"accion": "ver", "completa": True})
        if op == "borrar":
            return sesion.empresa_costos({"accion": "borrar"})
        if op == "definir":
            return sesion.empresa_costos({"accion": "definir", "estructura": e.get("estructura"),
                                          "reemplazar": bool(e.get("reemplazar", True))})
        if op == "importar":
            nombre = Path(str(e.get("nombre") or "apu.csv")).name
            try:
                contenido = base64.b64decode(str(e.get("base64") or ""), validate=True)
            except ValueError as err:
                raise ValueError("El archivo no llegó bien; vuelve a elegirlo.") from err
            if not contenido:
                raise ValueError("El archivo está vacío.")
            if len(contenido) > 10 * 1024 * 1024:
                raise ValueError("El archivo pesa más de 10 MB.")
            with tempfile.TemporaryDirectory() as carpeta:
                ruta = Path(carpeta) / nombre
                ruta.write_bytes(contenido)
                return sesion.empresa_costos({"accion": "importar", "archivo": str(ruta),
                                              "fecha_costos": e.get("fecha_costos") or None})
        raise ValueError("Operación de costos desconocida.")
    except ErrorConector as err:
        raise ValueError(str(err)) from err


def _estructura_guardada() -> dict | None:
    try:
        return _sesion()._estructura_guardada()
    except Exception:  # sin estructura legible, el panel sigue con sus supuestos
        return None


def _cruce_apu(est: dict, codigo: str, base_ym: str | None, monto_actualizado: float,
               division: str, plazo: int) -> tuple[dict | None, str | None]:
    """Cruza los APU de la empresa con el itemizado de la licitación, si está descargada.

    Nunca rompe la evaluación: ante cualquier problema devuelve (None, motivo) y el panel
    sigue con el deslizador de costo, como antes.
    """
    if not est or not est.get("costos_unitarios"):
        return None, None
    try:
        import sqlite3
        from agente.ingesta.indice import Indice
        from agente.reglas.estructura_costos import cruzar_con_presupuesto
        from agente.reglas.presupuesto import actualizar_presupuesto_caso
        fotos = _sesion().fotos()
        caso = codigo if codigo in fotos else None
        if caso is None:  # la carpeta puede llamarse distinto del código de Mercado Público (ej. C01)
            for nombre, carpeta in fotos.items():
                try:
                    if json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8")).get("codigo") == codigo:
                        caso = nombre
                        break
                except (OSError, ValueError):
                    continue
        if caso is None:
            return None, "La licitación no está descargada: tus APU se cruzan cuando bajes sus bases."
        indice = Indice(sqlite3.connect(":memory:"), ocr=(None, None))
        indice.ingerir_foto(caso, fotos[caso])
        pres = actualizar_presupuesto_caso(indice, caso, fecha_base=base_ym, plazo_meses=plazo)
        partidas = (pres.get("actualizacion_por_partida") or {}).get("partidas")
        if not partidas:
            return None, "La licitación no trae itemizado valorizado: no hay partidas para cruzar tus APU."
        cruce = cruzar_con_presupuesto(est, monto_actualizado_clp=monto_actualizado, partidas_actualizadas=partidas,
                                       fecha_destino=pres["resumen"].get("fecha_destino_usada"), division=division)
        if not cruce["partidas_cruzadas"]:
            return None, "Ningún código de tus APU calza con las partidas del itemizado de esta licitación."
        cruce["detalle_partidas"] = cruce["detalle_partidas"][:60]
        return cruce, None
    except Exception as err:  # el cruce es un extra: nunca tumba la evaluación
        return None, f"No se pudo cruzar tus APU con el itemizado ({str(err)[:160]})."


def _evaluar(e: dict) -> dict:
    monto = e.get("monto")
    if not monto or monto <= 0:
        raise ValueError("El mandante no publicó el monto: sin presupuesto no se puede simular.")
    if (e.get("moneda") or "CLP").upper() != "CLP":
        raise ValueError("El monto no está en pesos; conviértelo antes de simular.")

    # misma división y mismo mes base que el conector (actualizar_presupuesto_caso): panel y chat dan la misma cifra
    division = e.get("division") or detectar_division(e.get("nombre") or "", e.get("organismo") or "",
                                                      _descripcion(e["codigo"]))[0]
    rezago = int(e["rezago_meses"]) if e.get("rezago_meses") is not None else 12
    publicacion = (e.get("publicacion") or "")[:7] or date.today().strftime("%Y-%m")  # sin fecha: se publica hoy
    publicacion = min(publicacion, cargar_ipmic()["metadata"]["ultimo_mes"])
    presente = None
    if re.fullmatch(r"\d{4}-\d{2}", publicacion):
        try:
            presente = actualizar_presupuesto_global(monto, _mes_menos(publicacion, rezago), None, division=division)
        except ValueError:
            presente = None
    base = presente["monto_actualizado_clp"] if presente else monto
    base_ym = _mes_menos(publicacion, rezago) if presente else None

    oferta_pct = e.get("oferta_pct")
    inst = _normalizar_institucion_m7(None, e.get("organismo"))
    tipo_mandante = inst if inst != "Otra" else None
    tasa_exig = float(e["exigencia_pct"]) if e.get("exigencia_pct") is not None else 15.0
    desfase_pago = int(e["desfase_pago_meses"]) if e.get("desfase_pago_meses") is not None else 1
    retencion = float(e["retencion_pct"]) if e.get("retencion_pct") is not None else 0.05

    # Estructura de costos de la empresa (pantalla «Costos de mi empresa» o empresa_costos del chat):
    # el deslizador es costo DIRECTO, así que se le suman los gastos generales; materiales y utilidad
    # reemplazan el 55 % y el margen meta de 8 % por defecto.
    est = _estructura_guardada()
    costo_directo_pct = float(e.get("costo_pct") or 0.88)
    costo_ratio, peso_mat, margen_meta = costo_directo_pct, 0.55, float(e.get("margen_meta") or 8.0)
    aplicada = None
    if est:
        gg = float(est.get("gastos_generales_pct") or 0.0)
        comp = est.get("composicion") or {}
        costo_ratio = costo_directo_pct * (1 + gg)
        if comp:
            peso_mat = float(comp.get("materiales") or 0.0)
        if e.get("margen_meta") is None and est.get("utilidad_pct") is not None:
            margen_meta = float(est["utilidad_pct"]) * 100
        aplicada = {"empresa": est.get("empresa"), "gastos_generales_pct": gg * 100,
                    "costo_directo_pct": costo_directo_pct, "costo_total_pct": costo_ratio,
                    "peso_materiales": peso_mat if comp else None,
                    "utilidad_pct": (float(est["utilidad_pct"]) * 100 if est.get("utilidad_pct") is not None else None),
                    "n_costos_unitarios": len(est.get("costos_unitarios") or [])}

    cruce_apu, motivo_sin_apu = _cruce_apu(est, e["codigo"], base_ym, base, division, int(e.get("plazo_meses") or 12))
    costo_apu = ((cruce_apu or {}).get("para_motores") or {}).get("costo_estimado_clp")
    usar_apu = bool(costo_apu) and e.get("usar_apu") is not False
    if aplicada is not None:
        aplicada["usa_apu"] = usar_apu
        aplicada["motivo_sin_apu"] = motivo_sin_apu
        if costo_apu:
            aplicada["costo_apu_pct"] = costo_apu / base
    res = evaluar_riesgo_hibrido(
        presupuesto_actualizado_clp=base,
        presupuesto_oficial_clp=float(monto),
        codigo=e["codigo"],
        division=division,
        oferta_clp=base * oferta_pct if oferta_pct else None,
        costo_sobre_presupuesto_ratio=costo_ratio,
        costo_estimado_clp=float(costo_apu) if usar_apu else None,
        origen_costo_base="apu_empresa" if usar_apu else None,
        peso_materiales=peso_mat,
        plazo_meses=int(e.get("plazo_meses") or 12),
        tipo_contrato=e.get("tipo_contrato") or "suma_alzada",
        reajuste_polinomico=bool(e.get("reajuste")),
        n_competidores=int(e["competidores"]) if e.get("competidores") else None,
        margen_meta_pct=margen_meta,
        tipo_mandante=tipo_mandante,
        mandante=e.get("organismo"),
        n_iteraciones=3000,
        tasa_exigencia_anual_pct=tasa_exig,
        desfase_pago_meses=desfase_pago,
        retencion_pct=retencion,
    )
    res.pop("mercado_vivo", None)
    salida = {
        "monto_publicado_clp": monto,
        "division": division,
        "rezago_meses": rezago,
        "presupuesto_al_presente": presente,
        **res,
        "estructura_costos_aplicada": aplicada,
        "cruce_apu": cruce_apu,
    }
    supuestos = {k: e.get(k) for k in ("monto", "oferta_pct", "costo_pct", "plazo_meses", "tipo_contrato", "reajuste",
                                       "competidores", "margen_meta", "rezago_meses", "division",
                                       "exigencia_pct", "desfase_pago_meses", "retencion_pct", "usar_apu")}
    memoria.guardar_riesgo(e["codigo"], supuestos, salida)
    return salida


def _informe(e: dict) -> dict:
    """Genera al instante el informe HTML imprimible a PDF sin pasar por un LLM."""
    resultado = e.get("resultado")
    if not isinstance(resultado, dict) or "monte_carlo_oferta" not in resultado:
        resultado = _evaluar(e)
    return construir_informe_html(
        resultado,
        nombre=e.get("nombre") or resultado.get("nombre"),
        mandante=e.get("organismo") or resultado.get("mandante"),
    )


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


def _preparar_revision(codigo: str) -> dict:
    """Baja (o reutiliza) la ficha pública con el conector y dice si ya están las bases."""
    from conector.sesion import ErrorConector, Sesion

    s = Sesion()
    try:
        if codigo not in s.fotos():
            s.descargar(codigo)
    except ErrorConector as err:
        raise ValueError(str(err)) from err
    carpeta = s.fotos().get(codigo)
    if not carpeta:
        raise ValueError(f"No encontré la ficha de {codigo} después de descargarla.")
    d = json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8"))
    docs = d.get("documentos") or []
    return {
        "codigo": codigo, "nombre": d.get("nombre"), "mandante": d.get("mandante"), "estado": d.get("estado"),
        "cierre": (d.get("fechas") or {}).get("cierre_ofertas"),
        "adjuntos": (d.get("adjuntos") or {}).get("estado"),
        "documentos": [{"tipo": x.get("tipo"), "nombre": x.get("nombre_original") or x.get("archivo") or x.get("doc_id")} for x in docs],
        "url_ficha": d.get("url_ficha"),
        # para responder preguntas de cualquier licitación, esté o no en la lista del panel
        "monto_clp": d.get("monto_estimado_clp"), "moneda": d.get("moneda"),
        "publicacion": (d.get("fechas") or {}).get("publicacion"),
        "cierre_foro": (d.get("fechas") or {}).get("cierre_foro"),
        "ficha": {k: d.get(k) for k in ("descripcion", "tipo_licitacion", "region", "comuna", "unidad_compra", "fechas",
                                         "garantias", "criterios_evaluacion", "requisitos_oferta", "clausulas",
                                         "reclamos_pago_12m", "discrepancias") if d.get(k)},
    }


SISTEMA_INTENCION = (
    "Clasificas el pedido de una constructora sobre licitaciones de obras. Responde SOLO un JSON: "
    "{\"intencion\": \"revisar\"} si quiere que se revise, analice o evalúe a fondo una licitación "
    "(sus bases, riesgos, requisitos, si le conviene o puede postular, qué problemas tiene), o "
    "{\"intencion\": \"consultar\"} si pide un dato puntual (fecha, monto, estado, mandante) o la "
    "historia de un proyecto. Ante la duda entre ambas, \"revisar\"."
)

# Sin IA: las mismas señales en palabras (respaldo cuando la IA no responde).
_REVISAR = re.compile(
    r"\b(revis\w*|analiz\w*|audit\w*|evalu\w*|estudi\w*|chequea\w*|riesgos?|conviene|postul\w*|bases|anexos|eett|itemizado|hallazgos?)\b",
    re.I,
)


def _intencion(prompt: str, aclaraciones: list[str], cliente: str | None) -> tuple[str, str]:
    """«revisar» o «consultar», y quién lo decidió («ia» o «reglas»)."""
    texto = " ".join([prompt, *aclaraciones])
    if cliente:
        import clientes_cli
        try:
            r = clientes_cli.preguntar(cliente, SISTEMA_INTENCION, texto)
            ini, fin = r.find("{"), r.rfind("}")
            valor = json.loads(r[ini:fin + 1]).get("intencion") if ini >= 0 else None
            if valor in ("revisar", "consultar"):
                return valor, "ia"
        except (clientes_cli.ErrorCliente, json.JSONDecodeError, AttributeError):
            pass
    return ("revisar" if _REVISAR.search(texto) else "consultar"), "reglas"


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
    # ¿Revisar la licitación a fondo o responder un dato? Lo decide la IA de la empresa, no una lista de palabras.
    if ruta.codigo_mp or ruta.codigo_bip or (ruta.consulta_proyecto or "").strip():
        extra["intencion"], extra["intencion_por"] = _intencion(prompt, aclaraciones, cliente if interpretado_por else None)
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

    # Memoria: si ya se consultó con el corte vigente, se devuelve guardada. Con un corte nuevo del CKAN, se
    # vuelve a consultar (revisar_corte pregunta al CKAN a lo más una vez al día y nunca descarga).
    if not e.get("forzar"):
        try:
            from bip.bip_tool import revisar_corte
            corte = revisar_corte() or {}
            vigente = corte.get("corte_publicado") or corte.get("corte_local")
        except Exception:  # sin red o sin base: se consulta normalmente
            vigente = None
        guardada = memoria.historia_guardada(consulta, str(vigente)) if vigente else None
        if guardada:
            return guardada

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
    memoria.guardar_historia(consulta, salida)
    return salida


SISTEMA_FORO = (
    "Eres un abogado de licitaciones de obras en Chile. Redactas preguntas para el foro de una "
    "licitación en Mercado Público, que lee y responde el mandante. Reglas: cada pregunta va dirigida "
    "al mandante, en tono formal e impersonal (\"Se solicita aclarar…\", \"¿Podría la entidad "
    "indicar…?\"); es neutra: nunca revela la estrategia, los riesgos ni los intereses de quien pregunta, "
    "ni dice que algo es caro, riesgoso o conviene; parte citando el documento y la página (\"Respecto de "
    "lo indicado en BA-01, página 20, …\"); pide aclarar una sola cosa concreta (una contradicción, un "
    "monto, una base de cálculo, un plazo); máximo 60 palabras; en español de Chile. "
    "Responde SOLO un arreglo JSON, sin texto alrededor: [{\"id\": \"…\", \"pregunta\": \"…\"}], "
    "uno por cada hallazgo recibido, con el mismo id."
)


def _preguntas_foro(e: dict) -> dict:
    import clientes_cli
    hallazgos = [h for h in (e.get("hallazgos") or []) if isinstance(h, dict) and h.get("id")][:20]
    if not hallazgos:
        raise ValueError("No hay hallazgos que convertir en preguntas.")
    caso = str(e.get("caso") or "")
    # Memoria: las preguntas ya redactadas para esta licitación no se le vuelven a pedir a la IA.
    guardadas = memoria.preguntas_foro(caso) if caso else {}
    if guardadas and not e.get("forzar") and all(str(h["id"]) in guardadas for h in hallazgos):
        return {"preguntas": {str(h["id"]): guardadas[str(h["id"])] for h in hallazgos}, "cliente": None, "guardadas": True}
    datos = json.dumps(hallazgos, ensure_ascii=False)[:20000]
    try:
        texto = clientes_cli.preguntar(str(e.get("cliente") or ""), SISTEMA_FORO, f"Hallazgos (JSON):\n{datos}")
    except clientes_cli.ErrorCliente as err:
        raise ValueError(f"La IA no respondió: {err}") from err
    ini, fin = texto.find("["), texto.rfind("]")
    try:
        lista = json.loads(texto[ini:fin + 1]) if ini >= 0 and fin > ini else []
    except json.JSONDecodeError:
        lista = []
    validos = {str(h["id"]) for h in hallazgos}
    preguntas = {str(x["id"]): str(x["pregunta"]).strip() for x in lista
                 if isinstance(x, dict) and str(x.get("id")) in validos and str(x.get("pregunta") or "").strip()}
    if not preguntas:
        raise ValueError("La IA no devolvió preguntas que se puedan usar.")
    nombre = clientes_cli.CLIENTES.get(e.get("cliente"), {}).get("nombre")
    if caso:
        memoria.guardar_preguntas_foro(caso, preguntas, nombre or "ia")
    return {"preguntas": preguntas, "cliente": nombre}


def _responder(e: dict) -> dict:
    """La IA de la empresa responde con los datos encontrados y con lo que el agente ya sabe de la licitación."""
    import clientes_cli
    pregunta = (e.get("pregunta") or "").strip()
    if not pregunta:
        raise ValueError("Falta la pregunta.")
    cliente = str(e.get("cliente") or "")
    contexto = str(e.get("contexto") or "")
    nombre = clientes_cli.CLIENTES.get(cliente, {}).get("nombre")
    if not e.get("forzar"):
        guardada = memoria.respuesta_guardada(cliente, pregunta, contexto)
        if guardada:
            return {"respuesta": guardada["texto"], "cliente": nombre, "guardada_en": guardada["creada_en"]}
    recuerdo = memoria.para_la_ia(e.get("codigo_mp"))
    datos = contexto[:30000]
    if recuerdo:
        datos += ("\n\nLo que ya trabajó el agente en esta licitación (memoria; úsalo si sirve y di que es de una "
                  "revisión anterior, con su fecha):\n" + json.dumps(recuerdo, ensure_ascii=False, default=str)[:12000])
    try:
        texto = clientes_cli.preguntar(cliente, SISTEMA_RESPUESTA,
                                       f"Pregunta de la constructora:\n{pregunta}\n\nDatos encontrados (JSON):\n{datos}")
    except clientes_cli.ErrorCliente as err:
        raise ValueError(f"La IA no respondió: {err}") from err
    texto = texto.strip()
    memoria.guardar_respuesta(cliente, pregunta, contexto, texto, e.get("consulta_id"), e.get("codigo_mp"))
    return {"respuesta": texto, "cliente": nombre, "con_memoria": bool(recuerdo)}


def main() -> None:
    e = json.load(sys.stdin)
    try:
        if e.get("accion") == "preparar_revision":
            out = _preparar_revision(str(e.get("codigo") or "").strip().upper())
        elif e.get("accion") == "responder":
            out = _responder(e)
        elif e.get("accion") == "preguntas_foro":
            out = _preguntas_foro(e)
        elif e.get("accion") == "clis":
            import clientes_cli
            out = clientes_cli.listar()
        elif e.get("accion") == "enrutar":
            out = _enrutar(e)
            if (out.get("plan") or {}).get("ruta") and not (out["plan"]["ruta"].get("necesita_aclaracion")):
                out["consulta_id"] = memoria.guardar_consulta((e.get("prompt") or "").strip(),
                                                              [str(a) for a in (e.get("aclaraciones") or [])], out,
                                                              e.get("cliente"))
        elif e.get("accion") == "bip":
            out = _bip(e)
        elif e.get("accion") == "panel":
            import panel_control
            out = panel_control.armar()
        elif e.get("accion") == "mop_vigencia":
            from agente.reglas.postulacion_mop import verificar_vigencia_mop
            out = verificar_vigencia_mop(str(e.get("rut") or ""), forzar_recarga=bool(e.get("forzar_recarga", False)))
        elif e.get("accion") == "renac_vigencia":
            from agente.reglas.renac_minvu import verificar_renac
            out = verificar_renac(str(e.get("rut") or ""), forzar_recarga=bool(e.get("forzar_recarga", False)))
        elif e.get("accion") == "postulacion_evaluar":
            from conector.postulacion import evaluar_licitaciones_para_ofertante
            out = evaluar_licitaciones_para_ofertante(
                rut=str(e.get("rut") or ""),
                palabra_clave=str(e.get("palabra_clave") or "obra"),
                region=e.get("region") or None,
                limite=int(e.get("limite") or 8),
                forzar_recarga_mop=bool(e.get("forzar_recarga_mop", False)),
                minvu=e.get("minvu"),
            )
        elif e.get("accion") == "postulacion_preparar":
            from conector.sesion import ErrorConector, Sesion
            try:
                out = Sesion().preparar_postulacion(str(e.get("codigo") or ""), e.get("rut") or None, e.get("minvu"))
            except ErrorConector as err:
                raise ValueError(str(err)) from err
        elif e.get("accion") == "costos":
            out = _costos(e)
        elif e.get("accion") == "semaforo":
            out = _semaforo(e.get("items") or [])
        elif e.get("accion") == "informe":
            out = _informe(e)
        else:
            out = _evaluar(e)
        print(json.dumps(out, ensure_ascii=False))
    except ValueError as err:
        print(json.dumps({"error": str(err)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
