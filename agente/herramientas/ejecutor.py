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
from agente.verificacion.citas import _norm, cita_en_texto, verificar_cita
from agente.verificacion.numeros import huerfanos

NOMBRES = [h["name"] for h in CATALOGO]
MAX_PAGINAS_POR_LLAMADA = 10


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
        return metodo(entrada)

    # --- Lectura -------------------------------------------------------------------
    def _doc_valido(self, doc_id: str) -> int:
        n = self.indice.n_paginas(self.caso_id, doc_id)
        if n is None:
            ids = ", ".join(d["doc_id"] for d in self.indice.documentos(self.caso_id))
            raise ErrorHerramienta(f"No existe el documento {doc_id}. Los documentos son: {ids}.")
        return n

    def _docs_buscar(self, e: dict) -> str:
        if e["doc_id"]:
            self._doc_valido(e["doc_id"])
        limite = e["max_resultados"]
        if not 1 <= limite <= 20:
            raise ErrorHerramienta("max_resultados debe estar entre 1 y 20.")
        r = self.indice.buscar(self.caso_id, e["consulta"], e["doc_id"], limite)
        if not r:
            return _json({"resultados": [], "nota": "Sin coincidencias. Prueba con menos "
                          "palabras o con sinónimos."})
        return _json({"resultados": r})

    def _docs_leer_pagina(self, e: dict) -> str:
        n = self._doc_valido(e["doc_id"])
        paginas = e["paginas"]
        if not paginas:
            raise ErrorHerramienta("Indica al menos una página.")
        if len(paginas) > MAX_PAGINAS_POR_LLAMADA:
            raise ErrorHerramienta(f"Pide como máximo {MAX_PAGINAS_POR_LLAMADA} páginas por "
                                   "llamada.")
        fuera = [p for p in paginas if not 1 <= p <= n]
        if fuera:
            raise ErrorHerramienta(f"Las páginas {fuera} no existen en {e['doc_id']} (tiene {n}). "
                                   "Usa docs_buscar para ubicar el texto.")
        tipo = next(d["tipo"] for d in self.indice.documentos(self.caso_id)
                    if d["doc_id"] == e["doc_id"])
        return _json([{"origen": tipo, "doc_id": e["doc_id"], "pagina": p,
                       "texto": self.indice.pagina(self.caso_id, e["doc_id"], p)}
                      for p in paginas])

    def _itemizado_ver(self, e: dict) -> str:
        codigo, capitulo = e["codigo"], e["capitulo"]
        if not codigo and not capitulo:
            caps = [p for p in self.indice.partidas(self.caso_id, None, None) if p["es_titulo"]]
            return _json({"capitulos": [{"codigo": p["codigo"], "descripcion": p["descripcion"]}
                                        for p in caps]})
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
        base = {"codigo": lic["codigo"], "fecha_descarga": lic["fecha_descarga"],
                "fuente": lic["fuente"]}
        condiciones = lic.get("condiciones") or {}
        secciones = {
            "resumen": {k: lic.get(k) for k in (
                "nombre", "descripcion", "estado", "mandante", "unidad_compra", "tipo_mandante",
                "tipo_licitacion", "tipo_texto", "region", "comuna", "items")},
            "fechas": {"cronograma": lic.get("fechas"), "otras": lic.get("fechas_otras", [])},
            "montos": {"monto_estimado_clp": lic.get("monto_estimado_clp"),
                       "monto_publicado": lic.get("monto_publicado",
                                                  lic.get("monto_estimado_clp") is not None),
                       "moneda": lic.get("moneda"),
                       "estimacion_base": condiciones.get("estimacion_base"),
                       "financiamiento": condiciones.get("financiamiento"),
                       "adjudicacion": lic.get("adjudicacion"),
                       "advertencia": "Monto tal como se publicó; revísalo con dato_validar."},
            "evaluacion": {"criterios": lic.get("criterios_evaluacion", []),
                           "requisitos_oferta": lic.get("requisitos_oferta", {})},
            "condiciones": {"contrato": condiciones, "garantias": lic.get("garantias", []),
                            "clausulas": lic.get("clausulas", []),
                            "reclamos_pago_12m": lic.get("reclamos_pago_12m"),
                            "demandas_tdcp": lic.get("demandas_tdcp")},
            "documentos": {"documentos": [{"doc_id": d["doc_id"], "tipo": d["tipo"]}
                                          for d in lic["documentos"]],
                           "adjuntos": lic.get("adjuntos")},
            "fuentes": {"fuentes": [{k: f.get(k) for k in ("fuente", "url", "estado", "http",
                                                           "ms", "sha256")}
                                    for f in lic.get("fuentes", [])],
                        "discrepancias": lic.get("discrepancias", []),
                        "ficha_tal_cual": lic.get("campos_ficha", [])},
        }
        pedidas = list(secciones) if e["seccion"] == "todo" else [e["seccion"]]
        salida = {**base, **{s: secciones[s] for s in pedidas}}
        if lic.get("discrepancias"):
            salida["avisos"] = [f"{d['campo']}: ficha {d['ficha']} / OCDS {d['ocds']}"
                                for d in lic["discrepancias"]]
        return _json(salida)

    # --- Registro --------------------------------------------------------------------
    def _rechazar(self, entrada: dict, motivo: str, mensaje: str):
        self.registro.intento(self.caso_id, "hallazgo_registrar", "rechazado", motivo, entrada)
        raise ErrorHerramienta(mensaje)

    def _hallazgo_registrar(self, e: dict) -> str:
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
        try:
            n = self._doc_valido(h["doc_id"])
        except ErrorHerramienta as err:
            self._rechazar(e, "previo:documento", str(err))

        def leer(p):
            return self.indice.pagina(self.caso_id, h["doc_id"], p)

        pagina = verificar_cita(leer, n, h["pagina"], h["cita_textual"])
        if pagina is None:
            self._rechazar(e, "cita", f"La cita no está en {h['doc_id']} p.{h['pagina']} ni en "
                           "las páginas vecinas. Vuelve a leer la página con docs_leer_pagina "
                           "y copia el texto exacto, de al menos 15 caracteres.")

        calculos = self.registro.calculos(self.caso_id, h["calculo_ids"])
        faltan = [c for c in h["calculo_ids"] if c not in calculos]
        if faltan:
            self._rechazar(e, "calculo", f"Los calculo_ids {faltan} no existen en este caso. "
                           "Usa solo ids devueltos por las herramientas.")

        sueltos = huerfanos(h["explicacion"], [h["cita_textual"], str(pagina),
                                               *calculos.values()])
        if sueltos:
            self._rechazar(e, "numeros", f"La explicación tiene números que no están en la cita "
                           f"ni en los cálculos referenciados: {', '.join(sueltos)}. Agrega el "
                           "calculo_id que los respalda (por ejemplo, de itemizado_ver) o "
                           "quítalos.")

        for previo in self.registro.hallazgos(self.caso_id):
            if (previo["tipo"] == h["tipo"] and previo["doc_id"] == h["doc_id"]
                    and previo["pagina"] == pagina
                    and (cita_en_texto(previo["cita_textual"], h["cita_textual"])
                         or _norm(previo["cita_textual"]) == _norm(h["cita_textual"]))):
                self._rechazar(e, "duplicado", f"Ya registraste este hallazgo como "
                               f"{previo['hallazgo_id']}.")

        hid = self.registro.nuevo_hallazgo(self.caso_id, {**h, "pagina": pagina,
                                                          "pagina_indicada": h["pagina"]})
        if h["candidato_id"]:
            self.registro.cerrar_candidato(self.caso_id, h["candidato_id"], "hallazgo", hid)
        self.registro.intento(self.caso_id, "hallazgo_registrar", "aceptado", None, e)
        salida = {"hallazgo_id": hid, "estado": "pendiente"}
        if pagina != h["pagina"]:
            salida["nota"] = f"La cita está en la página {pagina}, no en la {h['pagina']}: se corrigió."
        return _json(salida)

    def _candidato_descartar(self, e: dict) -> str:
        c = self.registro.candidato(self.caso_id, e["candidato_id"])
        if c is None:
            raise ErrorHerramienta(f"No existe el candidato {e['candidato_id']}.")
        if c["estado"] != "abierto":
            raise ErrorHerramienta(f"El candidato {e['candidato_id']} ya está cerrado "
                                   f"({c['estado']}).")
        if len(e["motivo"].strip()) < 10:
            raise ErrorHerramienta("Explica el motivo del descarte en una o dos oraciones.")
        self.registro.cerrar_candidato(self.caso_id, e["candidato_id"], "descartado", e["motivo"])
        return _json({"candidato_id": e["candidato_id"], "estado": "descartado"})
