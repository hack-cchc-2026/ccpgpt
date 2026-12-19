"""Estado del conector: qué licitaciones hay, cuál está abierta y su índice local.

Sin red y sin modelo: la IA de la persona razona, este código pone F0, F2, las
herramientas y F4. Todo queda en una base SQLite local (fuera del repositorio).
"""
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from agente.contexto.armado import SYSTEM_MODO, herramientas_disponibles
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.admisibilidad import revisar_admisibilidad
from agente.reglas.consistencia import candidatos_itemizado_eett
from agente.reglas.presupuesto import (
    actualizar_presupuesto_caso,
    cargar_ipmic,
    actualizar_presupuesto_global,
    prueba_estres_costos,
    tabla_sensibilidad_rezago,
)
from agente.reglas.riesgo_hibrido import (
    evaluar_riesgo_hibrido,
    evaluar_riesgo_hibrido_caso,
)
from agente.router import (
    armar_salida_condicion_1,
    clasificar_rapido,
    enrutar_pedido,
    normalizar_aclaraciones,
    plan_ejecucion,
)

RAIZ = Path(__file__).resolve().parent.parent
MODOS = ("mandante", "ofertante")


def _carpetas_fotos() -> list[Path]:
    """fotos/ del extractor y los casos de ejemplo de evals/ (CCPGPT_FOTOS agrega más)."""
    extra = [Path(p) for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    return extra + [RAIZ / "fotos", RAIZ / "evals" / "casos"]


class ErrorConector(Exception):
    """Error esperado: el mensaje dice qué hacer."""


FUENTES = {"MP": ("Mercado Público", "mercadopublico.cl"),
           "BIP": ("el BIP", "Banco Integrado de Proyectos, Ministerio de Desarrollo Social")}


def mensaje_sin_conexion(fuente: str, detalle: str = "") -> str:
    """Error de la fuente externa, no del usuario: decirlo así y pedir reintentar."""
    corto, largo = FUENTES[fuente]
    return (f"Error de conexión con {corto} ({largo}): el servicio no respondió o falló de su "
            f"lado. No es un problema del usuario ni de la consulta. Dile al usuario que hubo un "
            f"error de conexión con {corto} y que vuelva a intentar en unos minutos; no cambies "
            f"los filtros ni el código por esto." + (f" Detalle: {detalle}" if detalle else ""))


class ErrorConexion(ErrorConector):
    """La fuente externa (MP o BIP) no respondió."""

    def __init__(self, fuente: str, detalle: str = ""):
        self.fuente = fuente
        super().__init__(mensaje_sin_conexion(fuente, detalle))


def _dir_descargas_por_defecto() -> Path:
    """Donde baja licitacion_descargar: la primera de CCPGPT_FOTOS o fotos/ del repo.

    Es la misma regla que usa «python -m extractor», para que los adjuntos que la persona
    registra en la terminal caigan en la carpeta que abre el conector.
    """
    extra = [p for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    return Path(extra[0]) if extra else RAIZ / "fotos"


def _sin_pii(obj):
    """Borra RUT, correos, teléfonos y nombres de personas de los textos, sin tocar códigos ni enlaces."""
    from agente.ingesta.pii import TablaPII, borrar_pii
    tabla = TablaPII()

    def ir(x):
        if isinstance(x, dict):
            return {k: ir(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [ir(v) for v in x]
        return borrar_pii(x, tabla) if isinstance(x, str) and not x.startswith("http") else x
    return ir(obj)


MAX_OBSERVACION = 700


def _resumir_proyecto(r: dict) -> dict:
    """Lo que la IA necesita para responder, sin los registros crudos del BIP."""
    p = {k: v for k, v in r["proyecto"].items() if k not in ("registros_completos", "ejecucion_presupuestaria")}
    p["historial"] = [{**h, "observaciones_rate": (h["observaciones_rate"] or "")[:MAX_OBSERVACION] or None}
                      for h in p["historial"]]
    obra = {**r["obra"], "unidos": [{k: v for k, v in x.items() if k != "historial"} for x in r["obra"]["unidos"]]}
    seia = {**r["seia"], "expedientes": [{k: v for k, v in e.items() if k not in ("documentos", "descripcion")}
                                         for e in r["seia"]["expedientes"]]}
    return _sin_pii({"estado": "ok", "fuente": r["fuente"], "interpretacion": r["interpretacion"], "proyecto": p, "obra": obra,
                     "mercado_publico": r["mercado_publico"], "seia": seia, "linea_de_tiempo": r["linea_de_tiempo"]})


def _fecha_base_supuesta(fecha_destino: str | None, rezago_meses: int) -> str:
    """Mes de precios supuesto cuando el usuario no lo da: rezago meses antes del destino."""
    destino = fecha_destino or cargar_ipmic()["metadata"]["ultimo_mes"]
    anio, mes = int(str(destino)[:4]), int(str(destino)[5:7])
    total = anio * 12 + (mes - 1) - int(rezago_meses)
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _aviso_rezago(fecha_base: str, rezago_meses: int) -> str:
    return (f"SUPUESTO: no se indicó el mes de los precios; se asumió {fecha_base} (rezago de "
            f"{rezago_meses} meses). Pregunta al usuario el mes real y muestra la sensibilidad por rezago.")


class Sesion:
    def __init__(self, db_ruta: Path | str | None = None, ocr=None, get=None, post=None,
                 dir_descargas: Path | None = None):
        ruta = db_ruta or os.environ.get("CCPGPT_DB") or RAIZ / "estado" / "conector.sqlite"
        if str(ruta) != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(ruta), check_same_thread=False)
        self.indice, self.registro = Indice(self.db, ocr=ocr), Registro(self.db)
        from extractor.red import get as get_real, post_buscador
        self._get, self._post = get or get_real, post or post_buscador
        self.dir_descargas = Path(dir_descargas) if dir_descargas else _dir_descargas_por_defecto()
        self.db.execute("CREATE TABLE IF NOT EXISTS conector (clave TEXT PRIMARY KEY, valor TEXT)")
        self.db.commit()

    # --- Licitaciones disponibles -----------------------------------------------------
    def fotos(self) -> dict[str, Path]:
        """código → carpeta de la foto. Una carpeta es foto si trae licitacion.json."""
        salida = {}
        # La primera carpeta que tiene el código gana: las explícitas (CCPGPT_FOTOS y la de
        # descargas) antes que fotos/ del repo y los casos de ejemplo.
        for base in dict.fromkeys([*_carpetas_fotos()[:-2], self.dir_descargas,
                                   *_carpetas_fotos()[-2:]]):
            if not base.is_dir():
                continue
            for lic in sorted(base.glob("*/licitacion.json")) + sorted(base.glob("*/foto/licitacion.json")):
                codigo = lic.parent.name if lic.parent.name != "foto" else lic.parent.parent.name
                salida.setdefault(codigo, lic.parent)
        return salida

    def listar(self) -> list[dict]:
        salida = []
        for codigo, carpeta in self.fotos().items():
            lic = json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8"))
            salida.append({
                "codigo": codigo, "nombre": lic.get("nombre"),
                "documentos": len(lic.get("documentos", [])),
                "adjuntos": (lic.get("adjuntos") or {}).get("estado"),
                "hallazgos_registrados": len(self.registro.hallazgos(codigo)),
            })
        return salida

    # --- Caso abierto -----------------------------------------------------------------
    def _guardar(self, clave: str, valor: str):
        self.db.execute("INSERT OR REPLACE INTO conector VALUES (?,?)", (clave, valor))
        self.db.commit()

    def _leer(self, clave: str) -> str | None:
        f = self.db.execute("SELECT valor FROM conector WHERE clave=?", (clave,)).fetchone()
        return f[0] if f else None

    def abrir(self, codigo: str, modo: str | None = None) -> dict:
        modo = (modo or "ofertante").strip()
        if modo not in MODOS:
            raise ErrorConector(f"modo debe ser ofertante (o mandante por compatibilidad), no {modo}.")
        fotos = self.fotos()
        if codigo not in fotos:
            raise ErrorConector(
                f"No hay foto local de {codigo}. Descárgala primero con licitacion_descargar. "
                f"Licitaciones ya descargadas: {', '.join(fotos) or 'ninguna'}.")
        carpeta = fotos[codigo]
        firma = hashlib.sha256((carpeta / "licitacion.json").read_bytes()).hexdigest()
        resumen_f0 = None
        if self._leer(f"firma:{codigo}") != firma:          # foto nueva o cambiada: F0 y F2
            resumen_f0 = self.indice.ingerir_foto(codigo, carpeta)
            self.registro.guardar_candidatos(codigo, candidatos_itemizado_eett(self.indice, codigo))
            self._guardar(f"firma:{codigo}", firma)
        self._guardar("caso", codigo)
        self._guardar("modo", modo)
        self._guardar(f"modo:{codigo}", modo)
        h = self.herramientas()
        ficha = json.loads(h("licitacion_ver", {"seccion": "resumen"}))
        candidatos = self._candidatos(codigo)
        return {
            "caso": codigo, "modo": modo, "ficha": ficha,
            "documentos": self.indice.documentos(codigo),
            "ingesta": resumen_f0 or "ya indexada",
            "candidatos": candidatos,
            "hallazgos_registrados": len(self.registro.hallazgos(codigo)),
            "instrucciones_del_modo": SYSTEM_MODO[modo],
            "siguiente_paso": (
                "Resuelve cada candidato abierto (hallazgo_registrar o candidato_descartar) y "
                "busca otros problemas con docs_buscar y docs_leer_pagina. Pide en paralelo las "
                "lecturas que no dependen entre sí. Al terminar, usa hallazgos_ver y entrega un "
                "resumen corto: los hallazgos quedan pendientes de aprobación humana."),
        }

    # --- Mercado Público (red, solo lectura, vía extractor/red.py) ---------------------
    def buscar(self, args: dict) -> dict:
        from extractor.busqueda import ErrorBusqueda, buscar
        from extractor.red import ErrorRed
        campos = ("palabras", "texto", "region", "comunas", "zona", "estado", "tipo", "categoria",
                  "rubros", "comprador", "garantias", "presupuesto_publicado", "cierre", "desde",
                  "hasta", "monto_min_clp", "monto_max_clp", "orden", "max_resultados")
        kwargs = {k: args[k] for k in campos if args.get(k) not in (None, "", [])}
        try:
            r = buscar(**kwargs, obtener=self._post, obtener_get=self._get)
        except ErrorRed as e:
            raise ErrorConexion("MP", str(e)) from e
        except ErrorBusqueda as e:
            raise ErrorConector(str(e)) from e
        descargadas = set(self.fotos())
        for x in r["resultados"]:
            x["ya_descargada"] = x["codigo"] in descargadas
        r["siguiente_paso"] = ("Muestra al usuario las candidatas (código, nombre, organismo, monto, "
                               "cierre). Para revisar una: licitacion_descargar y luego caso_abrir.")
        return r

    def descargar(self, codigo: str) -> dict:
        from extractor.foto import ErrorExtraccion, extraer
        from extractor.normalizar import CODIGO
        if not CODIGO.match(codigo or ""):
            raise ErrorConector(f"«{codigo}» no es un código de licitación (ej. 6-36-LP26).")
        try:
            foto = extraer(codigo, self.dir_descargas, obtener=self._get)
        except ErrorExtraccion as e:
            if e.sin_conexion:
                raise ErrorConexion("MP", str(e)) from e
            raise ErrorConector(f"No se pudo descargar {codigo}: {e}") from e
        return {"codigo": codigo, "nombre": foto.get("nombre"), "estado": foto.get("estado"),
                "mandante": foto.get("mandante"), "monto_estimado_clp": foto.get("monto_estimado_clp"),
                "fechas": foto.get("fechas"), "discrepancias": foto.get("discrepancias"),
                "tiempo_ms": foto.get("tiempo_extraccion_ms"),
                "adjuntos": (foto.get("adjuntos") or {}).get("estado"),
                "siguiente_paso": (
                    "Abre la licitación con caso_abrir. Las bases y EETT (adjuntos) no se bajan "
                    "solas: Mercado Público pide un CAPTCHA. Si el usuario las quiere, que corra "
                    f"«python -m extractor adjuntos {codigo}» con la extensión ccpgpt de Chrome.")}

    # --- Proyectos de inversión: BIP + Mercado Público + SEIA ---------------------------
    def proyecto(self, consulta: str) -> dict:
        try:
            import requests
            from bip import bip_tool
        except ImportError as e:
            raise ErrorConector("Falta instalar el tool del BIP: pip install -e \".[bip]\"") from e
        # rastrear trae del CKAN el último corte oficial si falta o si hay uno nuevo (~336 MB la primera vez)
        try:
            r = bip_tool.rastrear(consulta)
        except requests.RequestException as e:
            raise ErrorConexion("BIP", str(e)) from e
        base = bip_tool.revisar_corte()          # ya revisado hoy: no vuelve a preguntar al portal
        if r["estado"] != "ok":
            out = {k: r.get(k) for k in ("estado", "mensaje", "interpretacion", "coincidencias", "obras", "candidatos")}
        else:
            out = _resumir_proyecto(r)
        out["base_bip"] = {**{k: base[k] for k in ("corte_local", "corte_publicado", "al_dia", "edad_dias")},
                           "fuente": bip_tool.FUENTE_CKAN,
                           "actualizado_ahora": (r.get("fuente") or {}).get("actualizado_ahora", False),
                           "aviso": " ".join((r.get("fuente") or {}).get("avisos") or []) or None}
        errores_mp = (r.get("mercado_publico") or {}).get("errores") or []
        if errores_mp:     # el BIP respondió, pero la parte de Mercado Público quedó incompleta
            out["avisos"] = [mensaje_sin_conexion("MP", "; ".join(errores_mp[:3]))]
        return out

    def expediente_seia(self, expediente: str) -> dict:
        from sea import almacen
        from sea.red import ErrorSeia
        try:
            ide = almacen.validar_id(expediente)
            e = almacen.leer(ide)
        except ErrorSeia as err:
            raise ErrorConector(str(err)) from err
        if e is None:
            raise ErrorConector(
                f"El expediente {ide} no está guardado. El SEIA bloquea consultas automáticas, así que lo guarda la "
                f"persona: 1) «python -m sea abrir {ide}» abre sus dos páginas; 2) guardarlas con Ctrl+S; 3) «python -m "
                f"sea importar {ide} ficha.html documentos.html».")
        return _sin_pii(e)

    def _candidatos(self, codigo: str) -> list[dict]:
        filas = self.db.execute("SELECT datos_json, estado FROM candidatos WHERE caso_id=?",
                                (codigo,)).fetchall()
        return [{**json.loads(d), "estado": e} for d, e in filas]

    def caso(self) -> tuple[str, str]:
        codigo, modo = self._leer("caso"), self._leer("modo")
        if not codigo:
            raise ErrorConector("No hay licitación abierta. Usa casos_listar y luego caso_abrir.")
        return codigo, modo

    def herramientas(self) -> Herramientas:
        codigo, modo = self.caso()
        return Herramientas(codigo, modo, self.indice, self.registro)

    def revision(self) -> dict:
        codigo, modo = self.caso()
        cands = self._candidatos(codigo)
        return {"caso": codigo, "modo": modo,
                "hallazgos": self.registro.hallazgos(codigo),
                "candidatos": {e: [c["id"] for c in cands if c["estado"] == e]
                               for e in ("abierto", "hallazgo", "descartado")},
                "nota": "Todos los hallazgos están pendientes: una persona los aprueba o descarta."}

    def enrutar(self, consulta, aclaraciones=None) -> dict:
        if not isinstance(consulta, str) or not consulta.strip():
            raise ErrorConector("Indica en «consulta» el pedido del usuario, como texto y tal cual lo escribió.")
        ruta = enrutar_pedido(consulta, cliente=None, aclaraciones=normalizar_aclaraciones(aclaraciones))
        return plan_ejecucion(ruta)

    def actualizar_presupuesto(self, args: dict) -> dict:
        """Trae al presente el presupuesto del caso abierto o de un monto entregado."""
        monto_clp = args.get("monto_clp")
        fecha_base = args.get("fecha_base")
        fecha_destino = args.get("fecha_destino")
        plazo_meses = 12 if args.get("plazo_meses") is None else int(args["plazo_meses"])
        rezago_meses = 12 if args.get("rezago_meses") is None else int(args["rezago_meses"])
        division = args.get("division") or "42"

        if monto_clp is not None:
            supuesto = None
            if not fecha_base or str(fecha_base).startswith("<"):
                fecha_base = _fecha_base_supuesta(fecha_destino, rezago_meses)
                supuesto = _aviso_rezago(fecha_base, rezago_meses)
            try:
                act = actualizar_presupuesto_global(
                    monto_clp, fecha_base, fecha_destino=fecha_destino, division=division
                )
                estres = prueba_estres_costos(
                    act["monto_actualizado_clp"], division=division, plazo_meses=plazo_meses
                )
                sens = tabla_sensibilidad_rezago(
                    monto_clp, fecha_destino=fecha_destino, division=division
                )
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            return {
                "modo_consulta": "monto_directo",
                "supuesto_fecha_base": supuesto,
                "resumen": act,
                "sensibilidad_rezago": sens,
                "prueba_estres": estres,
            }

        codigo, _ = self.caso()
        try:
            resultado = actualizar_presupuesto_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
            )
        except ValueError as e:
            raise ErrorConector(str(e)) from e

        cid = self.registro.guardar_calculo(
            codigo, "presupuesto_actualizar", args, resultado, "pres"
        )
        return {
            "calculo_id": cid,
            **resultado,
            "nota": (
                "Presupuesto actualizado con índices oficiales INE IPMIC (base 2019=100). "
                "Cita este calculo_id si usas estas cifras en un hallazgo."
            ),
        }

    def revisar_admisibilidad(self, args: dict) -> dict:
        """Checklist de admisibilidad (ficha + bases) y contraste con la oferta, si viene."""
        codigo, _ = self.caso()
        oferta = args.get("oferta")
        if oferta is not None and not isinstance(oferta, dict):
            raise ErrorConector("«oferta» debe ser un objeto (ver el esquema de la herramienta).")
        resultado = revisar_admisibilidad(self.indice, codigo, oferta)
        cid = self.registro.guardar_calculo(codigo, "oferta_revisar_admisibilidad", args, resultado, "adm")
        return {"calculo_id": cid, **resultado}

    def evaluar_riesgo_hibrido(self, args: dict) -> dict:
        """Ejecuta Presupuesto al Presente + M7 (desierta) + Monte Carlo correlacionado + VE."""
        monto_clp = args.get("monto_clp")
        fecha_base = args.get("fecha_base")
        fecha_destino = args.get("fecha_destino")
        rezago_meses = 12 if args.get("rezago_meses") is None else int(args["rezago_meses"])
        plazo_meses = 12 if args.get("plazo_meses") is None else int(args["plazo_meses"])
        oferta_clp = args.get("oferta_clp")
        costo_estimado_clp = args.get("costo_estimado_clp")
        costo_ofertar_clp = args.get("costo_ofertar_clp")
        tipo_contrato = args.get("tipo_contrato") or "suma_alzada"
        reajuste = bool(args.get("reajuste_polinomico", False))
        n_comp = int(args["n_competidores"]) if args.get("n_competidores") is not None else None
        margen_meta = 8.0 if args.get("margen_meta_pct") is None else float(args["margen_meta_pct"])
        division = args.get("division") or "42"
        n_iter = 3000 if args.get("n_iteraciones") is None else int(args["n_iteraciones"])
        usar_mercado_vivo = bool(args.get("usar_mercado_vivo", False))
        refrescar_ine = bool(args.get("refrescar_ine", False))
        max_comp = 5 if args.get("max_comparables") is None else int(args["max_comparables"])

        if monto_clp is not None:
            datos_mercado = None
            if usar_mercado_vivo or refrescar_ine:
                from extractor.mercado import consultar_mercado
                datos_mercado = consultar_mercado(
                    region=args.get("region"),
                    comprador=args.get("comprador"),
                    refrescar_ine=refrescar_ine,
                    incluir_comparables=usar_mercado_vivo,
                    max_comparables=max_comp,
                    obtener=self._get,
                    obtener_post=self._post,
                )
            supuesto = None
            if not fecha_base or str(fecha_base).startswith("<"):
                fecha_base = _fecha_base_supuesta(fecha_destino, rezago_meses)
                supuesto = _aviso_rezago(fecha_base, rezago_meses)
            try:
                act = actualizar_presupuesto_global(
                    monto_clp, fecha_base, fecha_destino=fecha_destino, division=division
                )
                pres_act = act["monto_actualizado_clp"]
                res = evaluar_riesgo_hibrido(
                    presupuesto_actualizado_clp=pres_act,
                    presupuesto_oficial_clp=float(monto_clp),
                    codigo=args.get("codigo") or "SIMULACION",
                    division=division,
                    oferta_clp=oferta_clp,
                    costo_estimado_clp=costo_estimado_clp,
                    costo_ofertar_clp=costo_ofertar_clp,
                    plazo_meses=plazo_meses,
                    tipo_contrato=tipo_contrato,
                    reajuste_polinomico=reajuste,
                    n_competidores=n_comp,
                    margen_meta_pct=margen_meta,
                    tipo_mandante=args.get("institucion"),
                    n_iteraciones=n_iter,
                    datos_mercado=datos_mercado,
                )
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            if supuesto:
                res.setdefault("advertencias", []).insert(0, supuesto)
            return {"modo_consulta": "monto_directo", "supuesto_fecha_base": supuesto,
                    "presupuesto_al_presente": act, **res}

        codigo, _ = self.caso()
        datos_mercado = None
        if usar_mercado_vivo or refrescar_ine:
            lic = self.indice.licitacion(codigo) or {}
            from extractor.mercado import consultar_mercado
            datos_mercado = consultar_mercado(
                region=args.get("region") or lic.get("region"),
                comprador=args.get("comprador") or lic.get("mandante"),
                tipo=lic.get("tipo_licitacion"),
                refrescar_ine=refrescar_ine,
                incluir_comparables=usar_mercado_vivo,
                max_comparables=max_comp,
                obtener=self._get,
                obtener_post=self._post,
            )
        try:
            res = evaluar_riesgo_hibrido_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
                oferta_clp=oferta_clp,
                costo_estimado_clp=costo_estimado_clp,
                costo_ofertar_clp=costo_ofertar_clp,
                tipo_contrato=tipo_contrato,
                reajuste_polinomico=reajuste,
                n_competidores=n_comp,
                margen_meta_pct=margen_meta,
                n_iteraciones=n_iter,
                datos_mercado=datos_mercado,
            )
        except ValueError as e:
            raise ErrorConector(str(e)) from e

        cid = self.registro.guardar_calculo(
            codigo, "riesgo_hibrido_evaluar", args, res, "hib"
        )
        return {
            "calculo_id": cid,
            **res,
            "nota": (
                "Motor híbrido determinista (INE IPMIC + Logit M7 + Monte Carlo correlacionado). "
                "Cita este calculo_id si usas estas cifras en un hallazgo y repite sus advertencias."
            ),
        }

    def mercado(self, args: dict) -> dict:
        """Extrae indicadores macro (mindicador), INE IPMIC y comparables adjudicados recientes."""
        from extractor.mercado import consultar_mercado

        region = args.get("region")
        comprador = args.get("comprador")
        tipo = args.get("tipo")
        palabras = args.get("palabras")
        refrescar_ine = bool(args.get("refrescar_ine", False))
        incluir_comparables = True if args.get("incluir_comparables") is None else bool(args["incluir_comparables"])
        max_comparables = 5 if args.get("max_comparables") is None else int(args["max_comparables"])
        meses_atras = 12 if args.get("meses_atras") is None else int(args["meses_atras"])

        # Si hay caso abierto y el usuario no fijó filtros, inferir región/mandante/tipo del caso
        codigo_abierto = self._leer("caso")
        if codigo_abierto and not any((region, comprador, tipo, palabras)):
            lic = self.indice.licitacion(codigo_abierto) or {}
            region = lic.get("region")
            comprador = lic.get("mandante")
            tipo = lic.get("tipo_licitacion")

        res = consultar_mercado(
            region=region,
            comprador=comprador,
            tipo=tipo,
            palabras=palabras,
            refrescar_ine=refrescar_ine,
            incluir_comparables=incluir_comparables,
            max_comparables=max_comparables,
            meses_atras=meses_atras,
            obtener=self._get,
            obtener_post=self._post,
        )
        if codigo_abierto:
            cid = self.registro.guardar_calculo(
                codigo_abierto, "mercado_consultar", args, res, "mkt"
            )
            return {
                "calculo_id": cid,
                "caso": codigo_abierto,
                **res,
                "nota": "Datos de mercado en vivo. Cita este calculo_id si usas estas cifras en un hallazgo.",
            }
        return res

    def diagnostico_armar(self, args: dict) -> dict:
        """Consolida Output 1 (SalidaCondicion1) para la constructora con supuestos a la vista."""
        from agente.reglas.riesgo_hibrido import evaluar_riesgo_hibrido_caso, puertos_hibridos_para_caso

        codigo, _ = self.caso()
        fecha_base = args.get("fecha_base")
        fecha_destino = args.get("fecha_destino")
        rezago_meses = 12 if args.get("rezago_meses") is None else int(args["rezago_meses"])
        plazo_meses = 12 if args.get("plazo_meses") is None else int(args["plazo_meses"])
        oferta_clp = args.get("oferta_clp")
        costo_estimado_clp = args.get("costo_estimado_clp")
        costo_ofertar_clp = args.get("costo_ofertar_clp")
        tipo_contrato = args.get("tipo_contrato") or "suma_alzada"
        reajuste = bool(args.get("reajuste_polinomico", False))
        n_comp = int(args["n_competidores"]) if args.get("n_competidores") is not None else None
        margen_meta = 8.0 if args.get("margen_meta_pct") is None else float(args["margen_meta_pct"])
        n_iter = 3000 if args.get("n_iteraciones") is None else int(args["n_iteraciones"])
        oferta_adm = args.get("oferta")

        kwargs_hib = dict(
            fecha_base=fecha_base,
            fecha_destino=fecha_destino,
            rezago_meses_defecto=rezago_meses,
            plazo_meses=plazo_meses,
            oferta_clp=oferta_clp,
            costo_estimado_clp=costo_estimado_clp,
            costo_ofertar_clp=costo_ofertar_clp,
            tipo_contrato=tipo_contrato,
            reajuste_polinomico=reajuste,
            n_competidores=n_comp,
            margen_meta_pct=margen_meta,
            n_iteraciones=n_iter,
        )
        try:
            pres = actualizar_presupuesto_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
            )
            hib = evaluar_riesgo_hibrido_caso(self.indice, codigo, **kwargs_hib)
        except ValueError as e:
            raise ErrorConector(str(e)) from e

        adm = revisar_admisibilidad(self.indice, codigo, oferta_adm if isinstance(oferta_adm, dict) else None)
        hallazgos = self.registro.hallazgos(codigo)
        # Ruta fija de Condición 1: el diagnóstico siempre es la decisión de ofertar sobre el caso
        # abierto (el nombre del caso, ej. «C01», no es un código MP que el clasificador reconozca).
        codigo_mp = pres.get("codigo") or codigo
        ruta = clasificar_rapido(f"Diagnóstico integral y decisión de ofertar para la licitación {codigo_mp}")
        ruta = ruta.model_copy(update={
            "condicion": "condicion_1_vida_proyecto", "necesita_aclaracion": False, "pregunta_usuario": None,
            "codigo_mp": ruta.codigo_mp or codigo_mp, "consulta_proyecto": None, "dato_solicitado": None,
            "intenciones": ["vida", "riesgo", "presupuesto", "revision"],
            "motivo": "Diagnóstico integral y decisión de ofertar sobre la licitación abierta."})
        puertos = puertos_hibridos_para_caso(self.indice, codigo, registro=self.registro, **kwargs_hib)

        origen_fb = pres["origen_fecha_base"]
        cuad = pres.get("cuadratura_ficha_itemizado") or {}
        params = hib["parametros_simulacion"]
        supuestos_activos = {
            "fecha_base_es_supuesto": origen_fb.get("tipo") == "supuesto_rezago",
            "fecha_base_detalle": origen_fb.get("detalle") or f"Detectada en {origen_fb.get('tipo')}",
            "costo_base_es_supuesto": costo_estimado_clp is None,
            "costo_base_detalle": (
                "Entregado por la constructora."
                if costo_estimado_clp is not None
                else "Supuesto por defecto: 88% del presupuesto actualizado (pedir costo propio a la constructora)."
            ),
            "competidores_es_supuesto": n_comp is None,
            "competidores_esperados": params["n_competidores_esperados"],
            "modelo_ganar_estado": hib["probabilidad_ganar"]["estado"],
            "modelo_desierta_brecha_confianza": (hib.get("desierta_brecha_o1") or {}).get("confianza"),
            "freno_cuadratura_aplicado": bool(pres["resumen"].get("freno_cuadratura_aplicado")),
        }

        preguntas_foro: list[str] = []
        if cuad.get("freno_aplicado"):
            preguntas_foro.append(
                "Aclarar la discrepancia entre el monto oficial publicado en la ficha y la suma del itemizado."
            )
        if cuad.get("nota_iva"):
            preguntas_foro.append("Confirmar si el presupuesto oficial publicado y el itemizado incluyen IVA.")
        if origen_fb.get("tipo") == "supuesto_rezago":
            preguntas_foro.append("Confirmar el mes y año base de los precios del presupuesto oficial.")

        resumen_txt = (
            f"Diagnóstico constructora ({codigo}): semáforo {hib['semaforo_integrado']}, "
            f"presupuesto {pres['resumen']['monto_original_clp']:,} → "
            f"{pres['resumen']['monto_actualizado_clp']:,} CLP ({pres['resumen']['delta_pct']:+.2f}%), "
            f"VE oferta evaluada {hib['valor_esperado_oferta']['valor_esperado_clp']:,} CLP, "
            f"hallazgos pendientes {len(hallazgos)}."
        )
        salida1 = armar_salida_condicion_1(
            ruta,
            resumen=resumen_txt,
            fuentes_consultadas=["MP"],
            hallazgos_pendientes=len(hallazgos),
            avisos=list(dict.fromkeys([*pres.get("avisos", []), *hib.get("advertencias", [])])),
            puertos=puertos,
        )
        resultado = {
            "caso": codigo,
            "salida_condicion_1": salida1.model_dump(mode="json"),
            "semaforo_integrado": hib["semaforo_integrado"],
            "supuestos_activos": supuestos_activos,
            "sensibilidad_rezago": pres["sensibilidad_rezago"],
            "cuadratura_ficha_itemizado": cuad or None,
            "recomendaciones_precio": hib["recomendaciones_precio"],
            "matriz_riesgo_resumen": hib["matriz_riesgo"]["resumen"],
            "reduccion_incertidumbre_top": hib["reduccion_incertidumbre"]["accion_mayor_reduccion"],
            "admisibilidad_resumen": adm.get("resumen"),
            "preguntas_foro_sugeridas": preguntas_foro,
            "hallazgos_pendientes": len(hallazgos),
        }
        cid = self.registro.guardar_calculo(codigo, "diagnostico_armar", args, resultado, "diag")
        return {
            "calculo_id": cid,
            **resultado,
            "nota": (
                "Output 1 consolidado para la constructora. Presenta explícitamente supuestos_activos "
                "y sensibilidad_rezago junto al resumen, y cita este calculo_id."
            ),
        }


HERRAMIENTAS_CASO = [h["name"] for h in herramientas_disponibles()]
