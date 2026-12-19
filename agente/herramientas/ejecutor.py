"""Ejecuta las herramientas del catálogo para un caso. Sin red: lee el índice local y
escribe en el registro local. Todo resultado va como JSON (contenido no confiable
codificado, §8). Los errores esperados salen como ErrorHerramienta con qué hacer.
"""
import json
from decimal import Decimal

from agente.ciclo import ErrorHerramienta
from agente.herramientas.catalogo import CATALOGO, TIPOS_HALLAZGO
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.ingesta.estructura import principales, secciones
from agente.reglas.temas import TEMAS, ubicar
from agente.reglas.validacion import CAMPOS_VALIDOS, validar_datos
from agente.verificacion.citas import _norm, cita_en_texto, verificar_cita
from agente.verificacion.numeros import huerfanos

MAX_CITAS_ADICIONALES = 3
MODULOS = {"A", "B", "C"}
SEVERIDADES = {"alta", "media", "baja"}
AVISO_OCR = ("Página escaneada: el texto se reconoció por OCR y puede tener errores, sobre todo "
             "en cifras. Cítala tal cual, y si un hallazgo depende de una cifra de esta página, "
             "dilo en la explicación para que la persona revisora la confirme en el PDF.")
AVISO_SIN_TEXTO = ("Página escaneada sin texto: no hay OCR disponible en esta máquina. No se "
                   "puede citar; si es relevante, dilo en el resumen final.")

NOMBRES = [h["name"] for h in CATALOGO]
# Campos con valor por defecto claro: se aceptan ausentes (grabaciones previas a su creación).
CON_DEFECTO = {"citas_adicionales"}
REQUERIDOS = {h["name"]: [c for c in h["input_schema"].get("required", []) if c not in CON_DEFECTO]
              for h in CATALOGO}
MAX_PAGINAS_POR_LLAMADA = 10
MAX_SECCIONES_RESUMEN, MAX_SECCIONES_DETALLE = 80, 150     # docs_mapa: entre todos, o de uno


def _nombre_doc(d: dict) -> str | None:
    """Nombre original del archivo, sin el «7-» que le antepone el zip de Mercado Público y sin datos personales."""
    import re
    from agente.ingesta.pii import TablaPII, borrar_pii
    nombre = d.get("nombre_original")
    if not nombre:
        return None
    return borrar_pii(re.sub(r"^\d{1,3}-", "", nombre).replace("_", " "), TablaPII())


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


class Herramientas:
    def __init__(self, caso_id: str, modo: str, indice: Indice, registro: Registro):
        self.caso_id, self.modo = caso_id, modo
        self.indice, self.registro = indice, registro

    def __call__(self, nombre: str, entrada: dict) -> str:
        metodo = getattr(self, f"_{nombre}", None)
        if nombre not in NOMBRES:
            raise ErrorHerramienta(f"La herramienta {nombre} no existe. Usa una de: "
                                   f"{', '.join(NOMBRES)}.")
        if metodo is None:
            raise ErrorHerramienta(f"{nombre} aún no está disponible en esta versión. "
                                   "Continúa con las demás herramientas.")
        faltan = [c for c in REQUERIDOS[nombre] if c not in entrada]
        if faltan:
            raise ErrorHerramienta(f"Faltan campos en la llamada a {nombre}: {', '.join(faltan)}. "
                                   "Envía todos los campos del esquema (null si no aplica).")
        return metodo(entrada)

    # --- Lectura -------------------------------------------------------------------
    def _doc_valido(self, doc_id: str) -> int:
        n = self.indice.n_paginas(self.caso_id, doc_id)
        if n is None:
            ids = ", ".join(d["doc_id"] for d in self.indice.documentos(self.caso_id))
            raise ErrorHerramienta(f"No existe el documento {doc_id}. Los documentos son: {ids}.")
        return n

    def _docs_buscar(self, e: dict) -> str:
        if not isinstance(e["consulta"], str) or not e["consulta"].strip():
            raise ErrorHerramienta("consulta debe ser un texto con las palabras a buscar.")
        if e["doc_id"] is not None and not isinstance(e["doc_id"], str):
            raise ErrorHerramienta("doc_id debe ser texto o null.")
        if e["doc_id"]:
            self._doc_valido(e["doc_id"])
        limite = e["max_resultados"]
        if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= 20:
            raise ErrorHerramienta("max_resultados debe estar entre 1 y 20.")
        r = self.indice.buscar(self.caso_id, e["consulta"], e["doc_id"], limite)
        if not r:
            return _json({"resultados": [], "nota": "Sin coincidencias. Prueba con menos "
                          "palabras o con sinónimos."})
        salida = {"resultados": r}
        if any(x["coincidencia"] == "ampliada" for x in r):
            salida["nota"] = ("Los resultados «ampliada» calzan por plural o sinónimo, no por la palabra "
                              "exacta: confírmalos leyendo la página.")
        if r[0].get("coincidencia") == "parcial":
            salida["nota"] = ("No aparecieron todas las palabras juntas en la misma página; "
                              "estos resultados son coincidencias parciales (OR).")
        return _json(salida)

    def _docs_leer_pagina(self, e: dict) -> str:
        n = self._doc_valido(e["doc_id"])
        paginas = e["paginas"]
        if not paginas:
            raise ErrorHerramienta("Indica al menos una página.")
        if any(isinstance(p, bool) or not isinstance(p, int) for p in paginas):
            raise ErrorHerramienta("Cada página debe ser un número entero contado desde 1.")
        paginas = list(dict.fromkeys(paginas))      # sin duplicados, conserva orden
        if len(paginas) > MAX_PAGINAS_POR_LLAMADA:
            raise ErrorHerramienta(f"Pide como máximo {MAX_PAGINAS_POR_LLAMADA} páginas por "
                                   "llamada.")
        fuera = [p for p in paginas if not 1 <= p <= n]
        if fuera:
            raise ErrorHerramienta(f"Las páginas {fuera} no existen en {e['doc_id']} (tiene {n}). "
                                   "Usa docs_buscar para ubicar el texto.")
        tipo = next(d["tipo"] for d in self.indice.documentos(self.caso_id)
                    if d["doc_id"] == e["doc_id"])
        datos = self.indice.paginas_lote(self.caso_id, e["doc_id"], paginas)
        self.indice.anotar_lectura(self.caso_id, e["doc_id"],
                                   [p for p, (_, lec) in datos.items() if lec != "sin_texto"])
        salida = []
        for p in paginas:
            texto, lectura = datos.get(p, (None, None))
            pag = {"origen": tipo, "doc_id": e["doc_id"], "pagina": p, "texto": texto}
            if lectura == "ocr":
                pag["lectura"] = "ocr"
                pag["aviso"] = AVISO_OCR
            elif lectura == "sin_texto":
                pag["lectura"] = "sin_texto"
                pag["aviso"] = AVISO_SIN_TEXTO
            salida.append(pag)
        return _json(salida)

    def _docs_mapa(self, e: dict) -> str:
        if e["doc_id"]:
            self._doc_valido(e["doc_id"])
        docs = [d for d in self.indice.documentos(self.caso_id) if e["doc_id"] in (None, "", d["doc_id"])]
        tope = MAX_SECCIONES_DETALLE if e["doc_id"] else max(8, MAX_SECCIONES_RESUMEN // max(1, len(docs)))
        leidas = self.indice.leidas(self.caso_id)
        salida = []
        for d in docs:
            secs = secciones(self.indice.textos(self.caso_id, d["doc_id"])) if d["tipo"] != "itemizado" else []
            visibles, omitidas = principales(secs, tope)
            doc = {**d, "paginas_leidas": sum(x[0] == d["doc_id"] for x in leidas),
                   "secciones": [f"p.{s['pagina']} {s['num'] + ' ' if s['num'] else ''}{s['titulo']}" for s in visibles]}
            if omitidas:
                doc["secciones_omitidas"] = omitidas
            ilegibles = self.indice.paginas_ilegibles(self.caso_id, d["doc_id"])
            if ilegibles:
                doc["paginas_ilegibles"] = ilegibles
            salida.append(doc)
        return _json({"documentos": salida,
                      "nota": "Sigue con docs_temas. El itemizado se ve con itemizado_ver. "
                              "secciones_omitidas cuenta títulos menores: pide el doc_id para ver más."})

    def _temas(self, temas: list[str] | None, n: int) -> dict:
        docs = [{**d, "paginas": self.indice.textos(self.caso_id, d["doc_id"])}
                for d in self.indice.documentos(self.caso_id)]
        return ubicar(docs, temas, n)

    def _docs_temas(self, e: dict) -> str:
        temas, n = list(dict.fromkeys(e["temas"] or [])), e["fragmentos_por_tema"]
        malos = [t for t in temas if t not in TEMAS]
        if malos:
            raise ErrorHerramienta(f"Temas no válidos: {', '.join(map(str, malos))}. Usa: {', '.join(TEMAS)}.")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 8:
            raise ErrorHerramienta("fragmentos_por_tema debe estar entre 1 y 8.")
        if not self.indice.documentos(self.caso_id):
            raise ErrorHerramienta("No hay documentos adjuntos en este caso: solo está la ficha. Usa licitacion_ver.")
        r = self._temas(temas, n)
        ocr = {}
        for t in r.values():
            for p in t["pasajes"]:
                k = (p["doc_id"], p["pagina"])
                ocr.setdefault(k, self.indice.lectura(self.caso_id, *k) == "ocr")
                if ocr[k]:
                    p["lectura"] = "ocr"
        salida = {"temas": {t: v for t, v in r.items() if v["estado"] != "no_encontrado"},
                  "no_encontrados": {t: v["nombre"] for t, v in r.items() if v["estado"] == "no_encontrado"}}
        ilegibles = {d["doc_id"]: x for d in self.indice.documentos(self.caso_id)
                     if (x := self.indice.paginas_ilegibles(self.caso_id, d["doc_id"]))}
        if ilegibles:
            salida["paginas_ilegibles"] = ilegibles
            salida["aviso"] = "Hay páginas escaneadas sin texto: un tema «no encontrado» puede estar ahí."
        if any(ocr.values()):
            salida["aviso_ocr"] = AVISO_OCR
        return _json(salida)

    def cobertura(self) -> dict | None:
        """Qué temas críticos quedaron sin leer. Se muestra al cerrar para que las omisiones se vean."""
        docs = self.indice.documentos(self.caso_id)
        if not any(d["tipo"] not in ("itemizado", "laminas") for d in docs):
            return None
        leidas, r = self.indice.leidas(self.caso_id), self._temas(None, 1)
        # Leído: la página del mejor pasaje. Basta esa, porque ahí está la cláusula.
        sin_leer = {t: {"nombre": v["nombre"], "doc_id": v["pasajes"][0]["doc_id"], "pagina": v["pasajes"][0]["pagina"]}
                    for t, v in r.items() if v["estado"] == "encontrado"
                    and (v["pasajes"][0]["doc_id"], v["pasajes"][0]["pagina"]) not in leidas}
        salida = {"temas_sin_leer": sin_leer,
                  "temas_no_encontrados": [v["nombre"] for v in r.values() if v["estado"] == "no_encontrado"],
                  "paginas_leidas": len(leidas), "paginas_totales": sum(d["paginas"] for d in docs)}
        ilegibles = {d["doc_id"]: x for d in docs if (x := self.indice.paginas_ilegibles(self.caso_id, d["doc_id"]))}
        if ilegibles:
            salida["paginas_ilegibles"] = ilegibles
        return salida

    def _itemizado_ver(self, e: dict) -> str:
        codigo, capitulo = e["codigo"], e["capitulo"]
        if not codigo and not capitulo:
            todas = self.indice.partidas(self.caso_id, None, None)
            subtotales: dict[str, Decimal] = {}
            conteos: dict[str, int] = {}
            total_general = Decimal(0)
            for p in todas:
                if p["es_titulo"]:
                    continue
                cap = p["codigo"].split(".")[0]
                conteos[cap] = conteos.get(cap, 0) + 1
                if p["cantidad"] and p["precio_unitario"]:
                    t = Decimal(p["cantidad"]) * Decimal(p["precio_unitario"])
                    subtotales[cap] = subtotales.get(cap, Decimal(0)) + t
                    total_general += t
            # Capítulos: los títulos explícitos y también los que solo se deducen del prefijo de
            # las partidas (un Excel sin filas título no debe dejar la lista vacía).
            titulos = {p["codigo"]: p["descripcion"] for p in todas if p["es_titulo"]}
            orden = list(dict.fromkeys([*titulos, *conteos]))
            caps = [
                {
                    "codigo": cap,
                    "descripcion": titulos.get(cap),
                    "n_partidas": conteos.get(cap, 0),
                    "subtotal": format(subtotales.get(cap, Decimal(0)).quantize(Decimal(1)), "f"),
                }
                for cap in orden
            ]
            resultado = {
                "capitulos": caps,
                "total_general": format(total_general.quantize(Decimal(1)), "f"),
            }
            cid = self.registro.guardar_calculo(self.caso_id, "itemizado_ver", e, resultado, "it")
            return _json({"calculo_id": cid, **resultado,
                          "nota": "Totales calculados por el sistema. Cita el calculo_id si usas "
                                  "una cifra."})
        filas = self.indice.partidas(self.caso_id, codigo, None if codigo else capitulo)
        if not filas:
            raise ErrorHerramienta(f"No hay partidas con código {codigo or capitulo} en el "
                                   "itemizado. Llama itemizado_ver con ambos filtros en null "
                                   "para ver los capítulos.")
        partidas, subtotal = [], Decimal(0)
        for p in filas:
            fila = {k: p[k] for k in ("doc_id", "codigo", "descripcion", "unidad", "cantidad",
                                      "precio_unitario")}
            if not p["es_titulo"] and p["cantidad"] and p["precio_unitario"]:
                total = Decimal(p["cantidad"]) * Decimal(p["precio_unitario"])
                fila["total"] = format(total.quantize(Decimal(1)), "f")
                subtotal += total
            partidas.append(fila)
        resultado = {"partidas": partidas, "subtotal": format(subtotal.quantize(Decimal(1)), "f")}
        cid = self.registro.guardar_calculo(self.caso_id, "itemizado_ver", e, resultado, "it")
        return _json({"calculo_id": cid, **resultado,
                      "nota": "Totales calculados por el sistema. Cita el calculo_id si usas "
                              "una cifra."})

    def _licitacion_ver(self, e: dict) -> str:
        lic = self.indice.licitacion(self.caso_id)
        if lic is None:
            raise ErrorHerramienta("No hay foto de la licitación para este caso.")
        base = {"codigo": lic.get("codigo", self.caso_id), "fecha_descarga": lic.get("fecha_descarga"),
                "fuente": lic.get("fuente")}
        condiciones = lic.get("condiciones") or {}
        secciones = {
            "resumen": {k: lic.get(k) for k in (
                "nombre", "descripcion", "estado", "mandante", "unidad_compra", "tipo_mandante",
                "tipo_licitacion", "tipo_texto", "region", "comuna", "items")},
            "fechas": {"cronograma": lic.get("fechas"), "otras": lic.get("fechas_otras", [])},
            "montos": {"monto_estimado_clp": lic.get("monto_estimado_clp"),
                       "monto_estimado_original": lic.get("monto_estimado_original"),
                       "monto_publicado": lic.get("monto_publicado",
                                                  lic.get("monto_estimado_clp") is not None),
                       "moneda": lic.get("moneda"),
                       "moneda_codigo": lic.get("moneda_codigo"),
                       "conversion_moneda": lic.get("conversion_moneda"),
                       "estimacion_base": condiciones.get("estimacion_base"),
                       "financiamiento": condiciones.get("financiamiento"),
                       "adjudicacion": lic.get("adjudicacion"),
                       "advertencia": "Monto tal como se publicó: puede estar redondeado o mezclar IVA."},
            "evaluacion": {"criterios": lic.get("criterios_evaluacion", []),
                           "requisitos_oferta": lic.get("requisitos_oferta", {})},
            "condiciones": {"contrato": condiciones, "garantias": lic.get("garantias", []),
                            "clausulas": lic.get("clausulas", []),
                            "reclamos_pago_12m": lic.get("reclamos_pago_12m"),
                            "demandas_tdcp": lic.get("demandas_tdcp")},
            # el nombre con que el mandante subió el archivo dice qué es cada «otro» (sin datos personales)
            "documentos": {"documentos": [{"doc_id": d["doc_id"], "tipo": d["tipo"],
                                           "nombre": _nombre_doc(d)}
                                          for d in lic.get("documentos") or []],
                           "adjuntos": lic.get("adjuntos")},
            "fuentes": {"fuentes": [{k: f.get(k) for k in ("fuente", "url", "estado", "http",
                                                           "ms", "sha256")}
                                    for f in lic.get("fuentes", [])],
                        "discrepancias": lic.get("discrepancias", []),
                        "ficha_tal_cual": lic.get("campos_ficha", [])},
        }
        if e["seccion"] != "todo" and e["seccion"] not in secciones:
            raise ErrorHerramienta(f"Sección «{e['seccion']}» no existe. Usa una de: todo, "
                                   f"{', '.join(secciones)}.")
        pedidas = list(secciones) if e["seccion"] == "todo" else [e["seccion"]]
        salida = {**base, **{s: secciones[s] for s in pedidas}}
        if lic.get("discrepancias"):
            salida["avisos"] = [f"{d['campo']}: ficha {d['ficha']} / OCDS {d['ocds']}"
                                for d in lic["discrepancias"]]
        return _json(salida)

    def _dato_validar(self, e: dict) -> str:
        lic = self.indice.licitacion(self.caso_id)
        if not lic:
            raise ErrorHerramienta("No hay foto de la licitación para este caso.")
        campo = e["campo"]
        if campo not in CAMPOS_VALIDOS:
            raise ErrorHerramienta(f"Campo {campo} no válido. Usa uno de: "
                                   f"{', '.join(CAMPOS_VALIDOS)}.")
        # La suma del itemizado contra el presupuesto también delata una mezcla neto/IVA.
        razones = []
        total = sum((Decimal(p["cantidad"]) * Decimal(p["precio_unitario"])
                     for p in self.indice.partidas(self.caso_id, None, None)
                     if not p["es_titulo"] and p.get("cantidad") and p.get("precio_unitario")),
                    Decimal(0))
        if total > 0 and isinstance(lic.get("monto_estimado_clp"), (int, float)) and lic["monto_estimado_clp"] > 0:
            razones.append(float(total) / lic["monto_estimado_clp"])
        resultado = validar_datos(lic, campo, razones)
        cid = self.registro.guardar_calculo(self.caso_id, "dato_validar", e, resultado, "val")
        return _json({"calculo_id": cid, **resultado,
                      "nota": "Validación determinista. Cita el calculo_id si mencionas una "
                              "bandera o cifra en un hallazgo."})

    # --- Registro --------------------------------------------------------------------
    def _rechazar(self, entrada: dict, motivo: str, mensaje: str):
        self.registro.intento(self.caso_id, "hallazgo_registrar", "rechazado", motivo, entrada)
        raise ErrorHerramienta(mensaje)

    def _entrada_hallazgo_invalida(self, e: dict) -> str | None:
        """Tipos y dominios de los campos, antes de tocar el índice o la base."""
        for campo in ("modulo", "tipo", "severidad", "doc_id", "cita_textual", "explicacion"):
            if not isinstance(e[campo], str):
                return f"{campo} debe ser texto."
        if e["modulo"].upper() not in MODULOS:
            return f"modulo debe ser uno de {', '.join(sorted(MODULOS))}."
        if e["severidad"].lower() not in SEVERIDADES:
            return f"severidad debe ser una de {', '.join(sorted(SEVERIDADES))}."
        if not e["explicacion"].strip():
            return "Falta la explicación: di en 2 o 3 oraciones por qué es un problema."
        if e["candidato_id"] is not None and not isinstance(e["candidato_id"], str):
            return "candidato_id debe ser texto o null."
        if not isinstance(e["calculo_ids"], list) or not all(isinstance(c, str) for c in e["calculo_ids"]):
            return "calculo_ids debe ser una lista de textos (puede ir vacía)."
        adicionales = e.get("citas_adicionales") or []
        if not isinstance(adicionales, list):
            return "citas_adicionales debe ser una lista."
        for i, c in enumerate([e, *adicionales]):
            cual = "Cita principal" if i == 0 else f"Cita adicional {i}"
            if not isinstance(c, dict) or not all(k in c for k in ("doc_id", "pagina", "cita_textual")):
                return f"{cual}: debe traer doc_id, pagina y cita_textual."
            if not isinstance(c["doc_id"], str) or not isinstance(c["cita_textual"], str):
                return f"{cual}: doc_id y cita_textual deben ser texto."
            if isinstance(c["pagina"], bool) or not isinstance(c["pagina"], int) or c["pagina"] < 1:
                return f"{cual}: pagina debe ser un entero desde 1."
        return None

    def _hallazgo_registrar(self, e: dict) -> str:
        if (motivo := self._entrada_hallazgo_invalida(e)) is not None:
            self._rechazar(e, "previo:entrada", motivo)
        h = {**e, "modulo": e["modulo"].upper(), "tipo": e["tipo"].lower(),
             "severidad": e["severidad"].lower()}
        if h["tipo"] not in TIPOS_HALLAZGO:
            self._rechazar(e, "previo:tipo", f"Tipo {e['tipo']} no válido.")
        if h["candidato_id"]:
            c = self.registro.candidato(self.caso_id, h["candidato_id"])
            if c is None:
                self._rechazar(e, "previo:candidato", f"No existe el candidato "
                               f"{h['candidato_id']}. Usa null si el hallazgo es nuevo.")
            if c["estado"] != "abierto":
                self._rechazar(e, "previo:candidato", f"El candidato {h['candidato_id']} ya "
                               f"está cerrado ({c['estado']}).")
        adicionales = h.get("citas_adicionales") or []
        if len(adicionales) > MAX_CITAS_ADICIONALES:
            self._rechazar(e, "previo:citas", f"Máximo {MAX_CITAS_ADICIONALES} citas adicionales; "
                           "deja solo las que respaldan el hallazgo.")
        citas = [{"doc_id": h["doc_id"], "pagina": h["pagina"],
                  "cita_textual": h["cita_textual"]}, *({**c} for c in adicionales)]
        for i, c in enumerate(citas):
            cual = 'Cita principal' if i == 0 else f'Cita adicional {i}'
            try:
                c["_n"] = self._doc_valido(c["doc_id"])
            except ErrorHerramienta as err:
                self._rechazar(e, "previo:documento", f"{cual}: {err}")
            if c["pagina"] > c["_n"]:
                self._rechazar(e, "previo:pagina", f"{cual}: {c['doc_id']} tiene {c['_n']} páginas; "
                               f"no existe la página {c['pagina']}.")
        if len({(c["doc_id"], _norm(c["cita_textual"])) for c in citas}) < len(citas):
            self._rechazar(e, "previo:citas", "Hay citas repetidas: cada cita adicional debe "
                           "aportar otro texto.")

        verificadas = []
        for i, c in enumerate(citas):
            def leer(p, doc=c["doc_id"]):
                return self.indice.pagina(self.caso_id, doc, p)
            pag = verificar_cita(leer, c["_n"], c["pagina"], c["cita_textual"])
            if pag is None:
                cual = "La cita" if i == 0 else f"La cita adicional {i}"
                self._rechazar(e, "cita", f"{cual} no está en {c['doc_id']} p.{c['pagina']} ni en "
                               "las páginas vecinas. Vuelve a leer la página con docs_leer_pagina "
                               "y copia el texto exacto, de al menos 15 caracteres.")
            verificadas.append({"doc_id": c["doc_id"], "pagina": pag,
                                "pagina_indicada": c["pagina"], "cita_textual": c["cita_textual"]})
        pagina = verificadas[0]["pagina"]

        calculos = self.registro.calculos(self.caso_id, h["calculo_ids"])
        faltan = [c for c in h["calculo_ids"] if c not in calculos]
        if faltan:
            self._rechazar(e, "calculo", f"Los calculo_ids {faltan} no existen en este caso. "
                           "Usa solo ids devueltos por las herramientas.")

        sueltos = huerfanos(h["explicacion"], [*(c["cita_textual"] for c in verificadas),
                                               *(str(c["pagina"]) for c in verificadas),
                                               *calculos.values()])
        if sueltos:
            self._rechazar(e, "numeros", f"La explicación tiene números que no están en la cita "
                           f"ni en los cálculos referenciados: {', '.join(sueltos)}. Agrega el "
                           "calculo_id que los respalda (por ejemplo, de itemizado_ver), la "
                           "cita del otro documento en citas_adicionales, o quítalos.")

        for previo in self.registro.hallazgos(self.caso_id):
            if (previo["tipo"] == h["tipo"] and previo["doc_id"] == h["doc_id"]
                    and previo["pagina"] == pagina
                    and (cita_en_texto(previo["cita_textual"], h["cita_textual"])
                         or _norm(previo["cita_textual"]) == _norm(h["cita_textual"]))):
                self._rechazar(e, "duplicado", f"Ya registraste este hallazgo como "
                               f"{previo['hallazgo_id']}.")

        hid = self.registro.registrar_hallazgo(self.caso_id, {**h, "pagina": pagina,
                                                              "pagina_indicada": h["pagina"],
                                                              "citas_adicionales": verificadas[1:]},
                                               entrada=e)
        salida = {"hallazgo_id": hid, "estado": "pendiente"}
        notas = [f"{c['doc_id']}: la cita está en la página {c['pagina']}, no en la "
                 f"{c['pagina_indicada']}; se corrigió."
                 for c in verificadas if c["pagina"] != c["pagina_indicada"]]
        if notas:
            salida["nota"] = " ".join(notas)
        return _json(salida)

    def _candidato_descartar(self, e: dict) -> str:
        if not isinstance(e["candidato_id"], str):
            raise ErrorHerramienta("candidato_id debe ser texto.")
        c = self.registro.candidato(self.caso_id, e["candidato_id"])
        if c is None:
            raise ErrorHerramienta(f"No existe el candidato {e['candidato_id']}.")
        if c["estado"] != "abierto":
            raise ErrorHerramienta(f"El candidato {e['candidato_id']} ya está cerrado "
                                   f"({c['estado']}).")
        if not isinstance(e["motivo"], str) or len(e["motivo"].strip()) < 10:
            raise ErrorHerramienta("Explica el motivo del descarte en una o dos oraciones.")
        self.registro.cerrar_candidato(self.caso_id, e["candidato_id"], "descartado", e["motivo"])
        return _json({"candidato_id": e["candidato_id"], "estado": "descartado"})
