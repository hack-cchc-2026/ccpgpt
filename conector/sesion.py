"""Estado del conector: qué licitaciones hay, cuál está abierta y su índice local.

Sin red y sin modelo: la IA de la persona razona, este código pone F0, F2, las
herramientas y F4. Todo queda en una base SQLite local (fuera del repositorio).
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

from agente.contexto.armado import SYSTEM_MODO, herramientas_disponibles
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.admisibilidad import revisar_admisibilidad
from agente.reglas.consistencia import candidatos_itemizado_eett
from agente.reglas.estructura_costos import (
    cruzar_con_presupuesto,
    importar_costos_unitarios,
    normalizar_estructura,
)
from agente.reglas.presupuesto import (
    actualizar_presupuesto_caso,
    cargar_ipmic,
    actualizar_presupuesto_global,
    normalizar_anio_mes,
    restar_meses,
    prueba_estres_costos,
    tabla_sensibilidad_rezago,
)
from agente.reglas.riesgo_hibrido import (
    evaluar_riesgo_hibrido,
    evaluar_riesgo_hibrido_caso,
)
from agente.reglas.validacion import validar_datos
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
    """CCPGPT_FOTOS, la carpeta de licitaciones elegida, fotos/ del extractor y los casos de evals/."""
    from extractor import carpeta
    extra = [Path(p) for p in os.environ.get("CCPGPT_FOTOS", "").split(os.pathsep) if p]
    elegida = carpeta.elegida()
    return extra + ([elegida] if elegida else []) + [RAIZ / "fotos", RAIZ / "evals" / "casos"]



def _que_bajar(foto: dict, carpeta: Path) -> dict:
    """Qué anexos bajar y cómo reconocerlos (extractor/documentos.py), para que el agente se lo diga a la persona."""
    from extractor.documentos import que_bajar
    try:
        return que_bajar(foto, carpeta)
    except (OSError, ValueError, KeyError):
        return {}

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


# --- Argumentos MCP: un valor mal tipado es un error de la llamada, no un «error interno» --------
def _entero(args: dict, clave: str, defecto: int | None, minimo: int | None = None,
            maximo: int | None = None) -> int | None:
    v = args.get(clave)
    if v is None:
        return defecto
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ErrorConector(f"«{clave}» debe ser un número entero.")
    try:
        f = float(v)
    except ValueError:
        raise ErrorConector(f"«{clave}» debe ser un número entero, no «{v}».") from None
    if not math.isfinite(f) or f != int(f):
        raise ErrorConector(f"«{clave}» debe ser un número entero, no «{v}».")
    n = int(f)
    if (minimo is not None and n < minimo) or (maximo is not None and n > maximo):
        rango = (f"entre {minimo} y {maximo}" if minimo is not None and maximo is not None
                 else f"al menos {minimo}" if minimo is not None else f"a lo más {maximo}")
        raise ErrorConector(f"«{clave}» debe estar {rango}.")
    return n


# Ningún monto ni porcentaje real se acerca a esto; más arriba las cuentas se desbordan.
_TOPE_NUMERO = 1e15


def _numero(args: dict, clave: str, defecto: float | None, minimo: float | None = None,
            positivo: bool = False) -> float | None:
    v = args.get(clave)
    if v is None:
        return defecto
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ErrorConector(f"«{clave}» debe ser un número.")
    try:
        f = float(v)
    except ValueError:
        raise ErrorConector(f"«{clave}» debe ser un número, no «{v}».") from None
    if not math.isfinite(f):
        raise ErrorConector(f"«{clave}» debe ser un número finito.")
    if abs(f) > _TOPE_NUMERO:
        raise ErrorConector(f"«{clave}» es demasiado grande: revisa la cifra y que esté en pesos.")
    if positivo and f <= 0:
        raise ErrorConector(f"«{clave}» debe ser mayor que cero.")
    if minimo is not None and f < minimo:
        raise ErrorConector(f"«{clave}» debe ser al menos {minimo:g}.")
    return f


def _division(args: dict) -> str:
    d = args.get("division")
    if d is None or d == "":
        return "42"
    if str(d) not in ("41", "42", "43"):
        raise ErrorConector("«division» debe ser 41 (edificación), 42 (obras civiles) o 43 (especialidades).")
    return str(d)


def _texto_opcional(args: dict, clave: str) -> str | None:
    v = args.get(clave)
    if v is not None and not isinstance(v, str):
        raise ErrorConector(f"«{clave}» debe ser texto.")
    return v


def _peso_materiales(estructura: dict | None) -> float:
    comp = (estructura or {}).get("composicion")
    return float(comp["materiales"]) if comp else 0.55


def _cruzar(estructura, monto_actualizado, partidas, fecha_destino, division) -> dict | None:
    if not estructura:
        return None
    try:
        return cruzar_con_presupuesto(estructura, monto_actualizado_clp=monto_actualizado,
                                      partidas_actualizadas=partidas, fecha_destino=fecha_destino,
                                      division=division)
    except ValueError as e:
        raise ErrorConector(f"Cruce con la estructura de costos: {e}") from e


def _cruzar_caso(estructura, pres: dict) -> dict | None:
    """Cruza con el resultado de actualizar_presupuesto_caso (partidas oficiales ya actualizadas)."""
    if not estructura:
        return None
    por_partida = pres.get("actualizacion_por_partida") or {}
    return _cruzar(estructura, pres["resumen"]["monto_actualizado_clp"], por_partida.get("partidas"),
                   pres["resumen"].get("fecha_destino_usada"), pres["division_ipmic"]["codigo"])


def _desde_cruce(cruce, costo_usuario, margen_usuario, margen_por_defecto: bool):
    """Lo que el usuario pasa explícito manda; si no, el costo y la utilidad de la empresa."""
    motores = (cruce or {}).get("para_motores") or {}
    costo, origen = costo_usuario, None
    if costo_usuario is None and motores.get("costo_estimado_clp"):
        costo, origen = float(motores["costo_estimado_clp"]), "estructura_costos_empresa"
    margen = margen_usuario
    if margen_por_defecto and motores.get("margen_meta_pct") is not None:
        margen = float(motores["margen_meta_pct"])
    return costo, margen, origen


def _resumen_estructura(e: dict) -> dict:
    cus = e.get("costos_unitarios") or []
    return {k: e.get(k) for k in ("empresa", "fecha_costos", "composicion", "gastos_generales_pct",
                                   "utilidad_pct", "costo_directo_clp")} | {
        "n_costos_unitarios": len(cus), "muestra_costos_unitarios": cus[:5]}


def _dir_descargas_por_defecto() -> Path:
    """Donde baja licitacion_descargar: la primera de CCPGPT_FOTOS o fotos/ del repo.

    Es la misma regla que usa «python -m extractor», para que los adjuntos que la persona
    registra en la terminal caigan en la carpeta que abre el conector.
    """
    from extractor import carpeta
    return carpeta.principal()


_CLAVES_IDENTIFICADOR = {"codigo_bip", "bip", "codigos_bip", "codigos", "codigos_alternativos",
                         "codigo", "codigo_mp", "codigo_licitacion", "ids", "comprador_id"}


MAX_CODIGOS_BIP_MOSTRADOS = 20
LIMITE_LLAMADA_S = 50            # varias apps de IA cortan la herramienta al minuto
ESPERA_MINIMA_S = 3
ESPERA_BIP_S = 8                # el corte del BIP pesa ~336 MB: si no está listo, sigue en segundo plano
MAX_INTENTOS_BIP = 2            # veces que se reintenta un código BIP cuya búsqueda falló
ESPERA_HISTORIAL_S = 15         # cuánto espera una llamada al hilo del historial antes de responder
PRESUPUESTO_MINIMO_S = 10        # aunque el BIP se haya comido el presupuesto, algo avanza MP
MAX_CODIGOS_BIP_UNIVERSO = 60   # códigos BIP del cliente que se buscan en MP (~3 s cada uno)


def _alias_bip(identidad: dict) -> dict:
    """Nombre del organismo en el BIP y sus proyectos, con el mismo tool que proyecto_historial:
    asegurar_corte trae del CKAN el último corte si falta o hay uno nuevo (~336 MB la primera vez).
    El BIP es un complemento: si falla, se dice y la identificación en Mercado Público sigue."""
    try:
        import requests
        from bip import bip_tool
    except ImportError:
        return {"estado": "sin_tool", "alias": [],
                "nota": "Falta instalar el tool del BIP: pip install -e \".[bip]\"."}
    try:
        fuente = bip_tool.asegurar_corte(aviso=lambda m: None)
        r = bip_tool.cargar().por_institucion(identidad["nombre"], identidad.get("region"))
    except requests.RequestException as e:
        return {"estado": "sin_conexion", "alias": [], "nota": mensaje_sin_conexion("BIP", str(e))}
    except Exception as e:          # base dañada u otra falla: no tumba la identificación
        return {"estado": "error", "alias": [], "nota": f"No se pudo leer la base del BIP ({type(e).__name__}: {e})."}
    for a in r["alias"]:            # la lista completa la usa la etapa de licitaciones
        a["codigos_bip"] = a["codigos_bip"][:MAX_CODIGOS_BIP_MOSTRADOS]
    r["corte"] = fuente.get("corte")
    if fuente.get("avisos"):
        r["avisos"] = fuente["avisos"]
    return r


def _sin_pii(obj):
    """Borra RUT, correos, teléfonos y nombres de personas de los textos, sin tocar códigos ni enlaces."""
    from agente.ingesta.pii import TablaPII, borrar_pii
    tabla = TablaPII()

    def ir(x):
        if isinstance(x, dict):
            # Identificadores de obra (BIP, código MP) se dejan tal cual: aislados no tienen el
            # prefijo "BIP" que los distingue de un RUT.
            return {k: (v if k in _CLAVES_IDENTIFICADOR else ir(v)) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [ir(v) for v in x]
        return borrar_pii(x, tabla) if isinstance(x, str) and not x.startswith("http") else x
    return ir(obj)


def _nombre_sin_pii(x: dict | None) -> dict | None:
    """Solo el nombre de la licitación es texto libre en la extracción del cliente; lo demás es estructurado."""
    return x and {**x, "nombre": _sin_pii(x.get("nombre"))}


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
    """Mes de precios supuesto cuando el usuario no lo da: rezago meses antes del destino.

    El destino se normaliza («marzo 2026», 15-03-2026) y se acota al último mes del INE: con un
    destino futuro, la base supuesta también sería futura y el delta quedaría en 0%."""
    ultimo = cargar_ipmic()["metadata"]["ultimo_mes"]
    try:
        destino = normalizar_anio_mes(fecha_destino)[0] if fecha_destino else ultimo
    except ValueError as e:
        raise ErrorConector(str(e)) from e
    return restar_meses(min(destino, ultimo), int(rezago_meses))


def _aviso_rezago(fecha_base: str, rezago_meses: int) -> str:
    return (f"SUPUESTO: no se indicó el mes de los precios; se asumió {fecha_base} (rezago de "
            f"{rezago_meses} meses). Pregunta al usuario el mes real y muestra la sensibilidad por rezago.")


def _memoria():
    """La memoria del panel (estado/memoria.sqlite): Seguimiento, conversaciones y análisis de clientes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ccpgpt_memoria", RAIZ / "frontend" / "servidor" / "memoria.py")
    memoria = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(memoria)
    return memoria


def _de_base(al_dia: dict[str, dict | None]) -> dict[str, dict]:
    return {c: x for c, x in al_dia.items() if x and x.get("origen_foto") == "base_masiva"}


class Sesion:
    def __init__(self, db_ruta: Path | str | None = None, ocr=None, get=None, post=None,
                 dir_descargas: Path | None = None, dir_historial: Path | None = None, base_masiva=None):
        ruta = db_ruta or os.environ.get("CCPGPT_DB") or RAIZ / "estado" / "conector.sqlite"
        if str(ruta) != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(ruta), check_same_thread=False)
        # Una sola conexión compartida por los hilos de asyncio.to_thread: toda llamada de
        # herramienta pasa por este candado (ver servidor.ejecutar). Sin él, llamadas MCP en
        # paralelo cruzan cursores y SQLite responde "bad parameter or other API misuse".
        self.candado = threading.RLock()
        self.indice, self.registro = Indice(self.db, ocr=ocr), Registro(self.db)
        from extractor.red import get as get_real, post_buscador
        self._get, self._post = get or get_real, post or post_buscador
        self._descargas_fijas = dir_descargas is not None
        self.dir_descargas = Path(dir_descargas) if dir_descargas else _dir_descargas_por_defecto()
        self.db.execute("CREATE TABLE IF NOT EXISTS conector (clave TEXT PRIMARY KEY, valor TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cliente_universo (clave TEXT PRIMARY KEY, valor TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cliente_patrones (clave TEXT PRIMARY KEY, valor TEXT)")
        # Caché del historial del análisis de cliente: una carpeta por licitación, fuera de las
        # descargas del usuario (son cientos o miles).
        self.dir_historial = Path(dir_historial or os.environ.get("CCPGPT_HISTORIAL")
                                  or RAIZ / "estado" / "historial_cliente")
        # Base local de licitaciones de todo el país (python -m extractor.masivo actualizar). Si no
        # está, el análisis de cliente baja todo en vivo, como siempre.
        from extractor.masivo import BaseMasiva
        self.base_masiva = base_masiva or BaseMasiva()
        self._descargador = None
        self._alias_en_curso: dict[str, tuple[threading.Thread, dict]] = {}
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

    def carpeta(self, args: dict) -> dict:
        """Ve o define la carpeta del computador donde se guardan los archivos de cada licitación."""
        from extractor import carpeta
        accion = (args.get("accion") or "ver").strip()
        if accion not in ("ver", "definir"):
            raise ErrorConector("«accion» debe ser ver o definir.")
        if accion == "definir":
            try:
                ruta = carpeta.definir(_texto_opcional(args, "ruta") or "")
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            if not self._descargas_fijas:
                self.dir_descargas = _dir_descargas_por_defecto()
        elegida = carpeta.elegida()
        en_uso = self.dir_descargas
        r = {"carpeta": str(en_uso), "elegida_por_la_persona": elegida is not None and elegida == en_uso,
             "licitaciones": carpeta.contenido(en_uso),
             "tambien_se_leen": [str(p) for p in _carpetas_fotos() if p != en_uso and p.is_dir()]}
        if accion == "definir":
            r["siguiente_paso"] = (f"Listo: cada licitación tendrá su subcarpeta en {en_uso}/<código>/. "
                                   "licitacion_descargar y «Traer las bases» guardan ahí desde ahora.")
        elif elegida is None and not os.environ.get("CCPGPT_FOTOS"):
            r["siguiente_paso"] = ("Aún no hay carpeta elegida (se usa fotos/ del proyecto). Antes de descargar, "
                                   "pregunta a la persona en qué carpeta de su computador guardar los archivos "
                                   "(ej. ~/Documentos/Licitaciones) y llama carpeta_licitaciones con accion=definir.")
        return r

    # --- Caso abierto -----------------------------------------------------------------
    def _guardar(self, clave: str, valor: str):
        self.db.execute("INSERT OR REPLACE INTO conector VALUES (?,?)", (clave, valor))
        self.db.commit()

    def _leer(self, clave: str) -> str | None:
        f = self.db.execute("SELECT valor FROM conector WHERE clave=?", (clave,)).fetchone()
        return f[0] if f else None

    def _que_bajar_si_faltan(self, carpeta: Path) -> dict:
        lic = json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8"))
        return {} if lic.get("documentos") else {"que_bajar": _que_bajar(lic, carpeta)}

    def oportunidad(self, codigo: str | None, decision: str | None = "en_estudio", motivo: str | None = None) -> dict:
        """Deja la licitación en el Seguimiento de la empresa (vista Seguimiento, Panel de control y expediente),
        con la etapa de esa decisión. Lo guarda en la misma memoria que usa el panel (estado/memoria.sqlite)."""
        codigo = (codigo or self._leer("caso") or "").strip().upper()
        decision = (decision or "en_estudio").strip()
        memoria = _memoria()
        base = {}
        carpeta = self.fotos().get(codigo)
        if carpeta:
            try:
                lic = json.loads((carpeta / "licitacion.json").read_text(encoding="utf-8"))
                f = lic.get("fechas") or {}
                base = {"casoId": codigo, "nombre": lic.get("nombre"), "organismo": lic.get("mandante"),
                        "comuna": lic.get("comuna"), "region": lic.get("region"), "monto": lic.get("monto_estimado_clp"),
                        "fechas": {k: f.get(k) for k in ("publicacion", "cierre_foro", "cierre_ofertas") if f.get(k)},
                        "origen": "copiloto"}
            except (OSError, ValueError):
                pass
        try:
            memoria.seguir(codigo, decision, motivo, base)
        except ValueError as e:
            raise ErrorConector(str(e)) from None
        textos = {"en_estudio": "En estudio", "postular": "Preparando oferta", "no_postular": "Descartada (no postular)",
                  "postulada": "Oferta presentada"}
        return {"codigo": codigo, "decision": decision, "motivo": motivo, "etapa": textos[decision],
                "donde_se_ve": "Seguimiento (con su etapa), el Panel de control y el expediente de la licitación",
                "mensaje": f"{codigo} quedó en tu Seguimiento, en la etapa «{textos[decision]}». La puedes cambiar ahí mismo."}

    def foro(self, codigo: str | None = None, buscar: str | None = None) -> dict:
        """Preguntas y respuestas del foro de la licitación (vienen en los datos OCDS ya descargados)."""
        from extractor.documentos import _enquiries, plano
        codigo = (codigo or self._leer("caso") or "").strip().upper()
        fotos = self.fotos()
        if codigo not in fotos:
            raise ErrorConector(f"No hay foto local de {codigo or 'ninguna licitación'}. Descárgala con "
                                "licitacion_descargar.")
        todas = sorted(_enquiries(fotos[codigo]), key=lambda q: q.get("date") or "")
        filas = [{"n": i, "fecha_pregunta": (q.get("date") or "")[:10] or None,
                  "pregunta": q.get("description") or q.get("title"),
                  "respuesta": q.get("answer"),
                  "fecha_respuesta": (q.get("dateAnswered") or "")[:10] or None}
                 for i, q in enumerate(todas, 1)]
        if buscar:
            palabras = plano(buscar).split()
            filas = [f for f in filas
                     if all(w in plano(f"{f['pregunta'] or ''} {f['respuesta'] or ''}") for w in palabras)]
        return _sin_pii({
            "codigo": codigo,
            "total_preguntas": len(todas),
            "respondidas": sum(1 for q in todas if q.get("answer")),
            "mostradas": len(filas),
            "preguntas": filas,
            "nota": ("Las respuestas del foro aclaran o cambian las bases: contrasta cada hallazgo con ellas y "
                     "cita la fuente como «foro, pregunta N». Estos son todos los documentos del foro; no "
                     "están entre los adjuntos." if todas else
                     "Esta licitación no tiene preguntas en el foro, o los datos OCDS no las traen."),
        })

    def abrir(self, codigo: str, modo: str | None = None) -> dict:
        if not isinstance(codigo, str):
            raise ErrorConector("«codigo» debe ser el código de la licitación, como texto.")
        if modo is not None and not isinstance(modo, str):
            raise ErrorConector("«modo» debe ser texto: ofertante.")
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
        previo = {k: self._leer(k) for k in ("caso", "modo", f"modo:{codigo}")}
        self._guardar("caso", codigo)
        self._guardar("modo", modo)
        self._guardar(f"modo:{codigo}", modo)
        try:
            ficha = json.loads(self.herramientas()("licitacion_ver", {"seccion": "resumen"}))
        except Exception:
            # No dejar el caso abierto a medias si la ficha no se puede leer.
            for k, v in previo.items():
                if v is None:
                    self.db.execute("DELETE FROM conector WHERE clave=?", (k,))
                else:
                    self._guardar(k, v)
            self.db.commit()
            raise
        candidatos = self._candidatos(codigo)
        return {
            "caso": codigo, "modo": modo, "ficha": ficha,
            "documentos": self.indice.documentos(codigo),
            "ingesta": resumen_f0 or "ya indexada",
            "candidatos": candidatos,
            "hallazgos_registrados": len(self.registro.hallazgos(codigo)),
            **self._que_bajar_si_faltan(carpeta),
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
        return _sin_pii(r)

    def descargar(self, codigo: str) -> dict:
        from extractor.foto import ErrorExtraccion, extraer
        from extractor.normalizar import CODIGO
        if not CODIGO.match(codigo or ""):
            raise ErrorConector(f"«{codigo}» no es un código de licitación (ej. 6-36-LP26).")
        try:
            # Si ya está en la caché del historial del análisis de cliente, se reutiliza su OCDS
            # (y el award si terminó); la ficha se pide igual, al día y con su crudo para los adjuntos.
            from extractor.historial import exportar_a
            foto = (exportar_a(codigo, self.dir_historial, self.dir_descargas, obtener=self._get)
                    if codigo not in self.fotos() else None)
            if foto is None:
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
                "carpeta": str(self.dir_descargas / codigo),
                **({} if foto.get("documentos") else {"que_bajar": _que_bajar(foto, self.dir_descargas / codigo)}),
                "siguiente_paso": (
                    "Abre la licitación con caso_abrir. Las bases y EETT (adjuntos) no se bajan "
                    "solas: Mercado Público pide un CAPTCHA que resuelve la persona con el botón "
                    "«Traer las bases». Dile qué documentos bajar con lo que trae que_bajar.")}

    # --- Proyectos de inversión: BIP + Mercado Público + SEIA ---------------------------
    def _consulta_de_licitacion_abierta(self) -> str:
        codigo = self._leer("caso")
        lic = (self.indice.licitacion(codigo) or {}) if codigo else {}
        # La ficha no trae un campo BIP: se busca «BIP 40077951-0» en nombre y descripción.
        texto = f"{lic.get('nombre') or ''} {lic.get('descripcion') or ''}"
        m = re.search(r"\bbip\D{0,15}(\d{7,8}(?:-[\dkK])?)", texto, re.I)
        consulta = (m.group(1) if m else None) or lic.get("nombre")
        if not consulta:
            raise ErrorConector("Indica en «consulta» el código BIP o el nombre de la obra (no hay "
                                "una licitación abierta de donde tomarlo).")
        return str(consulta)

    # --- Análisis de cliente (organismo comprador) -------------------------------------
    def _alias_bip_sin_bloquear(self, identidad: dict, espera_s: float | None = None) -> dict:
        """_alias_bip en un hilo: la primera vez baja ~336 MB y no cabe en una llamada. Si no alcanza,
        devuelve «descargando» y una llamada posterior recoge el resultado."""
        clave = ",".join(sorted(identidad["ids"]))
        if clave not in self._alias_en_curso:
            caja: dict = {}
            hilo = threading.Thread(target=lambda: caja.update(r=_alias_bip(identidad)),
                                    name="alias-bip", daemon=True)
            self._alias_en_curso[clave] = (hilo, caja)
            hilo.start()
        hilo, caja = self._alias_en_curso[clave]
        hilo.join(ESPERA_BIP_S if espera_s is None else espera_s)
        if hilo.is_alive():
            return {"estado": "descargando", "alias": [],
                    "nota": "La base del BIP se está preparando en segundo plano (~336 MB la primera vez)."}
        del self._alias_en_curso[clave]
        return caja.get("r") or {"estado": "error", "alias": [], "nota": "No se pudo leer la base del BIP."}

    def cliente_analizar(self, args: dict) -> dict:
        """Etapa implementada: identificar al organismo comprador (Mercado Público + alias BIP)."""
        from extractor.cliente import ErrorCliente, identificar_cliente
        from extractor.red import ErrorRed
        inicio = time.monotonic()
        nombre = _texto_opcional(args, "nombre")
        codigo_mp = _texto_opcional(args, "codigo_mp")
        region = args.get("region")
        if region is not None and not isinstance(region, (str, int)):
            raise ErrorConector("«region» debe ser texto (Los Lagos, X) o un número del 1 al 16.")
        comprador_id = args.get("comprador_id")
        if comprador_id is not None and not isinstance(comprador_id, (str, int)):
            raise ErrorConector("«comprador_id» debe ser el id que trae un candidato (texto o número).")
        try:
            r = identificar_cliente(nombre=nombre, codigo_mp=codigo_mp, region=region,
                                    comprador_id=None if comprador_id is None else str(comprador_id),
                                    obtener_get=self._get)
        except ErrorRed as e:
            raise ErrorConexion("MP", str(e)) from e
        except ErrorCliente as e:
            raise ErrorConector(str(e)) from e
        salida = {"etapa": "identificacion", **r}
        if r["estado"] == "identificado":
            salida["etapa"] = "universo"
            salida["universo"], salida["bip"] = self._universo_cliente(r["identidad"])
            av = salida["universo"]["avance"]
            if av["completo"]:
                salida["etapa"] = "historial"
                salida["historial"], regs = self._historial_cliente(
                    r["identidad"]["ids"],
                    espera_s=min(ESPERA_HISTORIAL_S,
                                 max(ESPERA_MINIMA_S, LIMITE_LLAMADA_S - (time.monotonic() - inicio))))
                h = salida["historial"]["avance"]
                con_cifras = bool(regs) and (h["completo"] or h["muestra_preliminar"])
                if con_cifras:
                    from agente.reglas.metricas_cliente import metricas_cliente
                    u = self._universo_guardado(r["identidad"]["ids"])
                    salida["etapa"] = "metricas"
                    salida["metricas"] = metricas_cliente(list(u["licitaciones"].values()), regs,
                                                          historial_completo=h["completo"])
                    from agente.reglas.patrones_cliente import metricas_id, senales
                    salida["metricas_id"] = metricas_id(salida["metricas"])
                    salida["senales"] = senales(salida["metricas"])
                cifras = ("Con las métricas y las señales (lecturas sugeridas con umbrales fijos), redacta los "
                          "patrones del cliente (máximo 8: si resuelve tarde, si deja desiertas, si relicita, la "
                          "competencia, los reclamos por pago…) y regístralos con cliente_patrones_registrar "
                          f"(ids = {r['identidad']['ids']}): cada patrón con su tema, la afirmación con cifras "
                          "exactas (n incluido), las rutas de las cifras y 1–2 códigos de su evidencia; un juicio "
                          "global (confiable, riesgoso…) solo en la síntesis y con al menos dos temas. Presenta "
                          "al usuario SOLO lo que la herramienta acepte; si rechaza, corrige lo que indica. "
                          "Respeta las notas (IVA, relicitación, award omitido, pago de todo el organismo).")
                preliminar = ("Son métricas PRELIMINARES de una muestra: dilo al principio con la cobertura "
                              "(metricas.cobertura: n de N y por año) y no saques conclusiones definitivas hasta "
                              "que el historial esté completo; pueden cambiar. ")
                if h["completo"] and not regs:
                    salida["siguiente_paso"] = (
                        "No se pudo leer el historial de ninguna licitación del universo (ver historial.avance."
                        "con_error). Resume al usuario el universo y dile que no hay métricas: no las inventes.")
                elif h["completo"]:
                    salida["siguiente_paso"] = (
                        "Confirma al usuario el organismo (nombre y región) y resume su universo de obras en 5 "
                        "años. " + cifras)
                elif salida["historial"].get("error"):
                    salida["siguiente_paso"] = (
                        "La descarga del historial se detuvo por un error de conexión con Mercado Público "
                        f"({h['listas']} de {h['total']} listas). Díselo al usuario y que lo intente más tarde. "
                        + (preliminar + cifras if con_cifras else
                           "Aún no hay muestra suficiente para métricas: no las inventes."))
                elif con_cifras:
                    salida["siguiente_paso"] = (
                        f"El historial sigue en segundo plano: {h['listas']} de {h['total']} licitaciones "
                        f"(faltan ~{h['minutos_restantes']} min). " + preliminar + cifras +
                        " Cuando el usuario lo pida, vuelve a llamar cliente_analizar con los mismos argumentos "
                        "para actualizar las cifras.")
                else:
                    salida["siguiente_paso"] = (
                        f"El historial se descarga en segundo plano: {h['listas']} de {h['total']} licitaciones "
                        f"(faltan ~{h['minutos_restantes']} min). Las métricas preliminares salen al llegar a "
                        f"{h['muestra']['minimo']} licitaciones con al menos {h['muestra']['por_anio_minimo']} por "
                        "año. Resume al usuario el universo y dile cuánto falta; cuando lo pida, vuelve a llamar "
                        "cliente_analizar con los mismos argumentos. Aún no hay métricas: no las inventes.")
                salida["guardado"] = self._guardar_analisis(salida, regs)
            else:
                salida["siguiente_paso"] = (
                    f"El universo va en {av['paginas_leidas']} de ~{av['paginas_estimadas']} páginas "
                    f"({av['licitaciones']} licitaciones). Dile al usuario en una línea que sigue la lectura y "
                    "vuelve a llamar cliente_analizar con los MISMOS argumentos (incluido comprador_id si lo "
                    "usaste) hasta que avance.completo sea true. No concluyas nada con el universo parcial.")
        elif r["estado"] == "ambiguo":
            salida["siguiente_paso"] = (
                "Muestra al usuario los candidatos (nombre y región) y pregúntale cuál es. Con su respuesta, "
                "vuelve a llamar cliente_analizar con el mismo nombre y comprador_id = el primer id del "
                "candidato elegido. No elijas por él.")
        else:
            salida["siguiente_paso"] = (
                "Dile al usuario que no se encontró el organismo en Mercado Público y pídele el nombre "
                "oficial (ej. «Municipalidad de …») o el código de una de sus licitaciones.")
        return _sin_pii(salida)

    def _guardar_analisis(self, salida: dict, regs: list[dict]) -> dict:
        """Deja el análisis y su extracción cruda en la memoria del panel: aparece en todos los proyectos de
        Seguimiento con este organismo detrás y cliente_datos lo lee sin red. Si falla, el análisis sigue."""
        identidad = salida["identidad"]
        u = self._universo_guardado(identidad["ids"])
        historial = {x["codigo"]: x for x in regs}
        datos = {"universo": {k: v for k, v in salida["universo"].items() if k != "muestra_recientes"},
                 "avance": salida["historial"]["avance"], "datos_disponibles": salida["historial"].get("datos_disponibles"),
                 **{k: salida.get(k) for k in ("metricas", "metricas_id", "senales")}}
        try:
            r = _memoria().cliente_guardar(identidad, _sin_pii(datos), [
                {"universo": _nombre_sin_pii(f), "historial": _nombre_sin_pii(historial.get(c))}
                for c, f in u["licitaciones"].items()])
        except (sqlite3.Error, OSError) as e:
            return {"estado": "error", "aviso": f"El análisis no se pudo guardar en Seguimiento ({type(e).__name__})."}
        return {"estado": "ok", "licitaciones": r["licitaciones"], "proyectos_en_seguimiento": r["en_seguimiento"],
                "otras_licitaciones_consultadas": r["otras_consultadas"][:20],
                "nota": "Guardado en los proyectos de Seguimiento que tienen a este organismo detrás (y en los que se "
                        "agreguen después). Para volver a leer cifras o licitaciones usa cliente_datos, sin repetir el "
                        "análisis. Dile al usuario en una línea en qué proyectos quedó; si no hay ninguno, que quedó "
                        "guardado y aparecerá al seguir uno de este organismo."}

    def cliente_datos(self, args: dict) -> dict:
        """Lee la extracción guardada de un organismo ya analizado (sin red)."""
        cliente, codigo_mp = _texto_opcional(args, "cliente"), _texto_opcional(args, "codigo_mp")
        codigos = args.get("codigos")
        if codigos is not None and (not isinstance(codigos, list) or not all(isinstance(x, str) for x in codigos)):
            raise ErrorConector("«codigos» debe ser una lista de códigos de licitación.")
        for k in ("limite", "desde", "anio"):
            if args.get(k) is not None and (isinstance(args[k], bool) or not str(args[k]).isdigit()):
                raise ErrorConector(f"«{k}» debe ser un número entero.")
        try:
            r = _memoria().cliente_consultar(
                cliente, codigo_mp, _texto_opcional(args, "ruta"), codigos, _texto_opcional(args, "estado"),
                args.get("anio"), _texto_opcional(args, "texto"), _texto_opcional(args, "orden"),
                args.get("limite") or 30, args.get("desde") or 0)
        except ValueError as e:
            raise ErrorConector(str(e)) from None
        if r["estado"] == "sin_analisis":
            r["siguiente_paso"] = ("Ese organismo no tiene un análisis guardado: si el usuario lo quiere, llama "
                                   "cliente_analizar. «clientes» trae los que sí están guardados.")
        elif r["estado"] == "ambiguo":
            r["siguiente_paso"] = "Pregunta cuál es y vuelve a llamar con cliente = uno de sus ids."
        return r

    def _metricas_guardadas(self, ids: list[str], hoy: date | None = None) -> tuple[dict, set[str], dict]:
        """Métricas desde lo ya guardado (universo + caché del historial), sin red ni descargas."""
        from agente.reglas.metricas_cliente import metricas_cliente
        from extractor import historial as h
        hoy = hoy or date.today()
        u = self._universo_guardado(ids)
        if u is None:
            raise ErrorConector("No hay universo guardado para esos ids: llama primero cliente_analizar.")
        lic = u["licitaciones"]
        al_dia = h.registros_al_dia(list(lic), self.dir_historial, hoy, self.base_masiva)
        regs = [x for x in al_dia.values() if x and not x.get("error")]
        anios = {c: (x.get("fecha_publicacion") or "")[:4] or "sin fecha" for c, x in lic.items()}
        av = h.avance_historial(list(lic), self.dir_historial, hoy, anios, _de_base(al_dia))
        if not regs or not (av["completo"] or av["muestra_preliminar"]):
            raise ErrorConector(f"Aún no hay métricas: el historial va en {av['listas']} de {av['total']} y la "
                                f"muestra pide {av['muestra']['minimo']} con al menos {av['muestra']['por_anio_minimo']} "
                                "por año. Informa el avance y vuelve a llamar cliente_analizar más tarde.")
        return metricas_cliente(list(lic.values()), regs, hoy, historial_completo=av["completo"]), set(lic), av

    # --- Estructura de costos de la empresa ---------------------------------------------
    def _estructura_guardada(self) -> dict | None:
        texto = self._leer("estructura_costos")
        return json.loads(texto) if texto else None

    def _estructura_costos(self, args: dict) -> dict | None:
        """La que viene en la llamada; si no, la guardada con empresa_costos (salvo que se pida no usarla)."""
        raw = args.get("estructura_costos")
        if raw is not None:
            try:
                return normalizar_estructura(raw)
            except ValueError as e:
                raise ErrorConector(f"estructura_costos: {e}") from e
        if args.get("usar_estructura_guardada") is False:
            return None
        return self._estructura_guardada()

    def empresa_costos(self, args: dict) -> dict:
        """Ve, define, importa desde planilla o borra la estructura de costos de la empresa."""
        accion = (args.get("accion") or "ver").strip()
        if accion not in ("ver", "definir", "importar", "borrar"):
            raise ErrorConector("«accion» debe ser ver, definir, importar o borrar.")
        actual = self._estructura_guardada()
        if accion == "borrar":
            self.db.execute("DELETE FROM conector WHERE clave='estructura_costos'")
            self.db.commit()
            return {"estructura_costos": None, "borrada": actual is not None}
        if accion == "ver":
            if not actual:
                return {"estructura_costos": None, "siguiente_paso": (
                    "No hay estructura de costos guardada. Pide a la persona su composición de costo "
                    "directo (materiales, mano de obra, equipos, subcontratos), gastos generales y "
                    "utilidad, y su planilla de APU (código de partida + costo unitario) para importarla.")}
            r = {"estructura_costos": _resumen_estructura(actual)}
            if args.get("completa"):
                r["completa"] = actual
            return r

        base = dict(actual or {}) if args.get("reemplazar") is not True else {}
        importacion = None
        if accion == "definir":
            nueva = args.get("estructura")
            if not isinstance(nueva, dict):
                raise ErrorConector("Con accion=definir, «estructura» debe ser un objeto (ver el esquema).")
            base.update({k: v for k, v in nueva.items() if v is not None})
        else:
            archivo = _texto_opcional(args, "archivo")
            if not archivo:
                raise ErrorConector("Con accion=importar, indica en «archivo» la ruta de la planilla de APU.")
            try:
                importacion = importar_costos_unitarios(archivo)
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            previos = {c["codigo"]: c for c in base.get("costos_unitarios") or []}
            previos.update({c["codigo"]: c for c in importacion["costos_unitarios"]})
            base["costos_unitarios"] = list(previos.values())
            if args.get("fecha_costos"):
                base["fecha_costos"] = args["fecha_costos"]
        try:
            normal = normalizar_estructura(base)
        except ValueError as e:
            raise ErrorConector(str(e)) from e
        self._guardar("estructura_costos", json.dumps(normal, ensure_ascii=False))
        r = {"estructura_costos": _resumen_estructura(normal), "guardada": True, "completa": normal,
             "nota": ("presupuesto_actualizar, riesgo_hibrido_evaluar y diagnostico_armar usarán esta "
                      "estructura desde ahora (usar_estructura_guardada=false para no usarla).")}
        if importacion:
            r["importacion"] = {k: importacion[k] for k in
                                ("archivo", "fila_cabecera", "n_filas_leidas", "filas_omitidas")}
        return r

    def cliente_patrones_registrar(self, args: dict) -> dict:
        """Etapa 6: verifica y guarda los patrones que redactó la IA. Solo pasa lo que tiene respaldo."""
        from agente.reglas.patrones_cliente import metricas_id, verificar_patrones
        ids = args.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(x, (str, int)) for x in ids):
            raise ErrorConector("«ids» debe ser la lista de ids del organismo que devolvió cliente_analizar "
                                "(identidad.ids).")
        ids = sorted(str(x) for x in ids)
        patrones = args.get("patrones")
        if not isinstance(patrones, list) or not all(isinstance(p, dict) for p in patrones):
            raise ErrorConector("«patrones» debe ser una lista de objetos {tema, afirmacion, cifras, codigos}.")
        sintesis = args.get("sintesis")
        if sintesis is not None and not isinstance(sintesis, str):
            raise ErrorConector("«sintesis» debe ser texto.")
        m, codigos, av = self._metricas_guardadas(ids)
        mid = metricas_id(m)
        v = verificar_patrones(m, codigos, patrones, sintesis)
        aviso = None
        if args.get("metricas_id") and args["metricas_id"] != mid:
            aviso = ("Las métricas cambiaron desde que las leíste (el historial siguió bajando): se verificó "
                     "contra las actuales.")
        if not v["aceptado"]:
            raise ErrorConector("No se registraron los patrones. Corrige y vuelve a llamar:\n- "
                                + "\n- ".join(v["problemas"]) + (f"\n{aviso}" if aviso else ""))
        informe = {"ids": ids, "metricas_id": mid, "preliminar": v["preliminar"],
                   "cobertura": {k: m["cobertura"][k] for k in ("con_historial", "universo", "pct", "por_anio")},
                   "patrones": v["patrones"], "sintesis": v["sintesis"], "fecha": date.today().isoformat()}
        self.db.execute("INSERT OR REPLACE INTO cliente_patrones (clave, valor) VALUES (?, ?)",
                        (",".join(ids), json.dumps(informe, ensure_ascii=False)))
        self.db.commit()
        try:                                   # también en el análisis que se ve en Seguimiento
            _memoria().cliente_guardar_patrones(ids, _sin_pii(informe))
        except (sqlite3.Error, OSError):
            aviso = " ".join(filter(None, [aviso, "Los patrones no se pudieron guardar en Seguimiento."]))
        salida = {"estado": "registrado", "informe": informe,
                  "siguiente_paso": (
                      ("Presenta al usuario estos patrones como PRELIMINARES (cobertura n de N, por año): pueden "
                       "cambiar cuando termine el historial. " if v["preliminar"] else
                       "Presenta al usuario estos patrones. ")
                      + "Usa las afirmaciones tal como quedaron registradas, con sus cifras y códigos; no "
                        "agregues cifras ni juicios que no estén aquí.")}
        if aviso:
            salida["aviso"] = aviso
        return _sin_pii(salida)

    def cliente_patrones_ver(self, args: dict) -> dict:
        ids = args.get("ids")
        if not isinstance(ids, list) or not ids:
            raise ErrorConector("«ids» debe ser la lista de ids del organismo (identidad.ids).")
        fila = self.db.execute("SELECT valor FROM cliente_patrones WHERE clave = ?",
                               (",".join(sorted(str(x) for x in ids)),)).fetchone()
        if not fila:
            return {"estado": "sin_patrones", "siguiente_paso": "No hay patrones registrados para ese organismo."}
        return {"estado": "ok", "informe": json.loads(fila[0])}

    # Universo del cliente: se guarda entre llamadas porque un organismo grande (MOP: ~600 páginas)
    # no cabe en una sola llamada de herramienta.
    def _universo_guardado(self, ids: list[str]) -> dict | None:
        fila = self.db.execute("SELECT valor FROM cliente_universo WHERE clave = ?",
                               (",".join(sorted(ids)),)).fetchone()
        return json.loads(fila[0]) if fila else None

    def _guardar_universo(self, u: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO cliente_universo (clave, valor) VALUES (?, ?)",
                        (",".join(u["ids"]), json.dumps(u, ensure_ascii=False)))
        self.db.commit()

    def _universo_cliente(self, identidad: dict, hoy: date | None = None,
                          presupuesto_s: float | None = None) -> tuple[dict, dict]:
        """Avanza el universo lo que quepa en el presupuesto y devuelve (resumen, alias BIP).

        El alias BIP se pide una vez al día y se guarda con el universo: si el CKAN no responde,
        cada llamada pagaría su timeout."""
        from extractor import cliente as c
        hoy = hoy or date.today()
        inicio = time.monotonic()
        presupuesto = c.PRESUPUESTO_S if presupuesto_s is None else presupuesto_s
        u = self._universo_guardado(identidad["ids"]) or c.universo_nuevo(identidad["ids"], hoy)
        if u.get("alias_bip_dia") != hoy.isoformat():
            bip = self._alias_bip_sin_bloquear(identidad)
            if bip["estado"] != "descargando":        # listo: no se vuelve a pedir hasta mañana
                u["alias_bip"], u["alias_bip_dia"] = bip, hoy.isoformat()
        else:
            bip = u["alias_bip"]
        try:
            resto = max(PRESUPUESTO_MINIMO_S, presupuesto - (time.monotonic() - inicio))
            c.avanzar_universo(u, hoy, presupuesto_s=resto, obtener=self._post, base=self.base_masiva)
        finally:
            self._guardar_universo(u)
        avisos = []
        if u.get("error"):
            avisos.append(mensaje_sin_conexion("MP", u["error"]))
        if all(v["completa"] for v in u["ventanas"]):
            resto = max(0.0, presupuesto - (time.monotonic() - inicio))
            avisos += self._enlazar_bip(u, identidad, bip, hoy, resto)
            self._guardar_universo(u)
        r = c.resumen_universo(u)
        r["bip"] = {k: v for k, v in u.get("bip", {"estado": bip.get("estado")}).items() if k not in ("hechos", "intentos")}
        if r["bip"].get("pendientes") is None:
            r["bip"].pop("pendientes", None)
        elif r["bip"]["pendientes"]:
            r["avance"]["completo"] = False
            r["bip"]["pendientes"] = len(r["bip"]["pendientes"])
        r["avisos"] = avisos
        return r, bip

    def _historial_cliente(self, ids: list[str], hoy: date | None = None,
                           espera_s: float = ESPERA_HISTORIAL_S) -> tuple[dict, list[dict]]:
        """Pone a bajar en segundo plano el historial de las licitaciones del universo y dice cuánto va."""
        from extractor import historial as h
        hoy = hoy or date.today()
        u = self._universo_guardado(ids)
        codigos = h.orden_de_descarga(list(u["licitaciones"].values()))
        if self._descargador is None:
            self._descargador = h.Descargador(self.dir_historial, obtener=self._get)
        clave = ",".join(u["ids"])
        al_dia = h.registros_al_dia(codigos, self.dir_historial, hoy, self.base_masiva)
        de_base = _de_base(al_dia)
        pendientes = [c for c in codigos if al_dia[c] is None]
        if pendientes:
            # Estado del buscador (para no pedir el award cuando no aporta) y fotos que la persona
            # ya tiene en sus carpetas (para armar el registro sin red).
            fotos = self.fotos()
            contexto = {c: {"estado": u["licitaciones"][c].get("estado"), "foto": fotos.get(c)}
                        for c in pendientes}
            self._descargador.pedir(clave, pendientes, contexto)
            self._descargador.esperar(espera_s)
        anios = {c: (u["licitaciones"][c].get("fecha_publicacion") or "")[:4] or "sin fecha" for c in codigos}
        r = {"avance": h.avance_historial(codigos, self.dir_historial, hoy, anios, de_base),
             "cache": str(self.dir_historial)}
        if self._descargador.error and not self._descargador.activo(clave):
            r["error"] = mensaje_sin_conexion("MP", self._descargador.error)
        if pendientes:                         # lo que el hilo bajó mientras se esperaba
            al_dia.update({c: h.leer_registro(self.dir_historial, c) for c in pendientes})
        regs = [x for x in al_dia.values() if x and not x.get("error")]
        f = [x["fechas"] for x in regs]
        r["datos_disponibles"] = {
            "registros": len(regs),
            "con_adjudicacion_programada": sum(bool(x["adjudicacion_programada"]) for x in f),
            "con_resolucion_real": sum(bool(x["resolucion_real"]) for x in f),
            "con_ambas": sum(bool(x["adjudicacion_programada"] and x["resolucion_real"]) for x in f),
            "con_monto_adjudicado": sum(x["monto_adjudicado_clp"] is not None for x in regs),
            "con_n_oferentes": sum(x["n_oferentes"] is not None for x in regs),
            "award_omitido_por_estado": sum("ocds_award" in (x.get("omitidas") or {}) for x in regs),
            "desde_fotos_del_usuario": sum(x.get("origen_foto") == "carpeta_usuario" for x in regs),
            "desde_base_masiva": len(de_base),
        }
        if de_base:
            r["nota_base_masiva"] = (
                f"{len(de_base)} de {len(codigos)} licitaciones salen de los archivos masivos de ChileCompra y OCDS. "
                "Esos archivos no traen prórrogas del cierre, ponderación de los criterios ni garantías: esas "
                "cifras se calculan solo con las demás (mira su n).")
        return r, regs

    def _enlazar_bip(self, u: dict, identidad: dict, bip: dict, hoy: date, presupuesto_s: float) -> list[str]:
        """Suma las licitaciones que citan los códigos BIP de los proyectos del cliente (de ahí salen
        las que licitó otro organismo, ej. una Dirección del MOP mandatada por el municipio)."""
        estado = u.setdefault("bip", {"estado": bip.get("estado"), "pendientes": None, "hechos": [],
                                      "codigos_omitidos": 0})
        if bip.get("estado") != "ok":
            estado["estado"] = bip.get("estado")
            if bip.get("estado") == "descargando":
                return ["La base del BIP se está bajando en segundo plano: por ahora el universo es solo de Mercado "
                        "Público; las licitaciones ligadas al BIP se suman en una próxima llamada."]
            return [f"BIP no disponible ({bip.get('estado')}): el universo es solo de Mercado Público."]
        if estado["pendientes"] is None:
            try:
                from bip import bip_tool
                alias = bip_tool.cargar().por_institucion(identidad["nombre"], identidad.get("region"))
            except Exception as e:  # noqa: BLE001 — el BIP es complemento
                estado["estado"] = "error"
                return [f"No se pudo leer el BIP para enlazar licitaciones ({type(e).__name__})."]
            codigos = sorted({k for a in alias["alias"] for k in a["codigos_bip"]}, reverse=True)
            estado["pendientes"] = codigos[:MAX_CODIGOS_BIP_UNIVERSO]
            estado["codigos_omitidos"] = max(0, len(codigos) - MAX_CODIGOS_BIP_UNIVERSO)
        from functools import partial

        from bip.licitaciones import buscar_licitaciones
        from extractor.busqueda import buscar
        anio = hoy.year - 5
        t0, enlaces = time.monotonic(), {}
        while estado["pendientes"] and time.monotonic() - t0 < presupuesto_s:
            cod = estado["pendientes"].pop(0)
            r = buscar_licitaciones(cod, desde=anio, buscar=partial(buscar, obtener=self._post,
                                                                    obtener_get=self._get))
            if r["estado"] == "error":       # sin conexión: se reintenta, no se da por revisado
                intentos = estado.setdefault("intentos", {})
                intentos[cod] = intentos.get(cod, 0) + 1
                if intentos[cod] < MAX_INTENTOS_BIP:
                    estado["pendientes"].append(cod)
                else:
                    estado.setdefault("fallidos", []).append(cod)
                continue
            enlaces[cod] = [x for x in r["licitaciones"] if x["confianza"] == "confirmada"
                            and (x.get("fecha_publicacion") or "") >= u["ventanas"][0]["desde"]]
            estado["hechos"].append(cod)
        from extractor.cliente import sumar_bip
        sumar_bip(u, enlaces)
        estado["completo"] = not estado["pendientes"]
        estado["estado"] = "ok"
        avisos = []
        if estado.get("fallidos"):
            avisos.append(f"No se pudieron buscar las licitaciones de {len(estado['fallidos'])} proyectos BIP "
                          "por error de conexión: puede faltar alguna.")
        if estado["codigos_omitidos"]:
            avisos.append(f"Se enlazaron los {MAX_CODIGOS_BIP_UNIVERSO} proyectos BIP más recientes del cliente; "
                          f"quedaron {estado['codigos_omitidos']} sin revisar.")
        return avisos

    def proyecto(self, consulta: str | None) -> dict:
        if consulta is not None and not isinstance(consulta, str):
            raise ErrorConector("«consulta» debe ser texto (o null para usar la licitación abierta).")
        if not (consulta or "").strip():
            consulta = self._consulta_de_licitacion_abierta()
        try:
            import requests
            from bip import bip_tool
        except ImportError as e:
            raise ErrorConector("Falta instalar el tool del BIP: pip install -e \".[bip]\"") from e
        # rastrear trae del CKAN el último corte oficial si falta o si hay uno nuevo (~336 MB la primera vez)
        from functools import partial

        from extractor.busqueda import buscar
        try:
            r = bip_tool.rastrear(consulta, buscar_mp=partial(buscar, obtener=self._post, obtener_get=self._get))
        except requests.RequestException as e:
            raise ErrorConexion("BIP", str(e)) from e
        try:
            base = bip_tool.revisar_corte()      # ya revisado hoy: no vuelve a preguntar al portal
        except Exception as e:                   # el aviso del corte nunca tumba la consulta ya resuelta
            base = {"corte_local": None, "corte_publicado": None, "al_dia": None, "edad_dias": None,
                    "aviso": f"No se pudo revisar el corte de la base BIP ({type(e).__name__})."}
        if r["estado"] != "ok":
            out = {k: r.get(k) for k in ("estado", "mensaje", "interpretacion", "coincidencias", "obras", "candidatos")}
        else:
            out = _resumir_proyecto(r)
        out["base_bip"] = {**{k: base[k] for k in ("corte_local", "corte_publicado", "al_dia", "edad_dias")},
                           "fuente": bip_tool.FUENTE_CKAN,
                           "actualizado_ahora": (r.get("fuente") or {}).get("actualizado_ahora", False),
                           "aviso": " ".join([*((r.get("fuente") or {}).get("avisos") or []),
                                              *([base["aviso"]] if base.get("aviso") else [])]) or None}
        errores_mp = (r.get("mercado_publico") or {}).get("errores") or []
        if errores_mp:     # el BIP respondió, pero la parte de Mercado Público quedó incompleta
            out["avisos"] = [mensaje_sin_conexion("MP", "; ".join(errores_mp[:3]))]
        self._guardar_antecedente("proyecto_historial", {"consulta": consulta}, out, "bip")
        return out

    def _guardar_antecedente(self, herramienta: str, entrada: dict, resultado: dict, prefijo: str):
        """Con un caso abierto, deja el antecedente (BIP, SEIA) para que diagnostico_armar lo use."""
        codigo = self._leer("caso")
        if codigo:
            self.registro.guardar_calculo(codigo, herramienta, entrada, resultado, prefijo)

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
        salida = _sin_pii(e)
        self._guardar_antecedente("seia_expediente", {"expediente": ide}, salida, "seia")
        return salida

    def _antecedentes_bip_seia(self, codigo: str) -> dict:
        """Antecedentes BIP y SEIA ya consultados en el caso, con avisos para el Output 1."""
        fuentes, avisos, preguntas, bloque = ["MP"], [], [], {}
        bip = self.registro.ultimo_resultado(codigo, "proyecto_historial")
        if bip:
            cid, r = bip
            fuentes.append("BIP")
            lics = ((r.get("mercado_publico") or {}).get("licitaciones")) or []
            estados = [str(x.get("estado") or "").lower() for x in lics]
            fallidas = [e for e in estados if "desiert" in e or "revocad" in e or "suspend" in e]
            terminacion = [x for x in lics if "termin" in str(x.get("nombre") or "").lower()]
            bloque["bip"] = {"calculo_id": cid, "codigo_bip": (r.get("proyecto") or {}).get("codigo_bip"),
                             "licitaciones": len(lics), "desiertas_o_revocadas": len(fallidas),
                             "terminacion_de_obra": len(terminacion), "base_bip": r.get("base_bip")}
            if fallidas or terminacion:
                avisos.append(f"BIP: la obra tiene {len(fallidas)} licitación(es) desierta(s) o revocada(s) "
                              f"y {len(terminacion)} de terminación: riesgo de que vuelva a fallar.")
                preguntas.append("Consultar qué cambió respecto de los procesos anteriores de la misma obra "
                                 "(desiertas o término anticipado).")
            aviso_corte = (r.get("base_bip") or {}).get("aviso")
            if aviso_corte:
                avisos.append(f"BIP: {aviso_corte}")
        seia = self.registro.ultimo_resultado(codigo, "seia_expediente")
        if seia:
            cid, e = seia
            fuentes.append("SEIA")
            estado = str((e.get("ficha") or e).get("estado") or "")
            bloque["seia"] = {"calculo_id": cid, "expediente": e.get("id") or e.get("expediente"),
                              "estado": estado or None}
            if re.search(r"rechaz|calificaci[oó]n|desist|caduc", estado, re.I):
                avisos.append(f"SEIA: el expediente está «{estado}»; sin RCA favorable la obra no puede ejecutarse.")
                preguntas.append("Confirmar el estado de la Resolución de Calificación Ambiental antes de ofertar.")
        return {"fuentes": fuentes, "avisos": avisos, "preguntas": preguntas, "bloque": bloque}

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
        monto_clp = _numero(args, "monto_clp", None, positivo=True)
        fecha_base = _texto_opcional(args, "fecha_base")
        fecha_destino = _texto_opcional(args, "fecha_destino")
        plazo_meses = _entero(args, "plazo_meses", 12, 1, 120)
        rezago_meses = _entero(args, "rezago_meses", 12, 0, 120)
        division = _division(args)
        estructura = self._estructura_costos(args)
        peso_mat = _peso_materiales(estructura)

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
                    act["monto_actualizado_clp"], division=division, plazo_meses=plazo_meses,
                    peso_materiales_en_costo=peso_mat,
                )
                sens = tabla_sensibilidad_rezago(
                    monto_clp, fecha_destino=fecha_destino, division=division
                )
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            salida = {
                "modo_consulta": "monto_directo",
                "supuesto_fecha_base": supuesto,
                "resumen": act,
                "sensibilidad_rezago": sens,
                "prueba_estres": estres,
            }
            cruce = _cruzar(estructura, act["monto_actualizado_clp"], None,
                            act.get("fecha_destino_usada"), division)
            if cruce:
                salida["cruce_estructura_costos"] = cruce
            return self._con_calculo_id("presupuesto_actualizar", args, salida, "pres")

        codigo, _ = self.caso()
        try:
            resultado = actualizar_presupuesto_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
                peso_materiales_en_costo=peso_mat,
            )
        except ValueError as e:
            raise ErrorConector(str(e)) from e
        cruce = _cruzar_caso(estructura, resultado)
        if cruce:
            resultado["cruce_estructura_costos"] = cruce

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

    def _con_calculo_id(self, herramienta: str, args: dict, salida: dict, prefijo: str) -> dict:
        """Con una licitación abierta, el cálculo con monto directo también queda citable (F4)."""
        codigo = self._leer("caso")
        if not codigo:
            return salida
        cid = self.registro.guardar_calculo(codigo, herramienta, args, salida, prefijo)
        return {"calculo_id": cid, **salida}

    def revisar_admisibilidad(self, args: dict) -> dict:
        """Checklist de admisibilidad (ficha + bases) y contraste con la oferta, si viene."""
        codigo, _ = self.caso()
        oferta = args.get("oferta")
        if oferta is not None and not isinstance(oferta, dict):
            raise ErrorConector("«oferta» debe ser un objeto (ver el esquema de la herramienta).")
        if oferta:
            if oferta.get("garantia_seriedad") is not None and not isinstance(oferta["garantia_seriedad"], dict):
                raise ErrorConector("«oferta.garantia_seriedad» debe ser un objeto con monto_clp, vencimiento, etc.")
            if oferta.get("anexos_incluidos") is not None and not isinstance(oferta["anexos_incluidos"], list):
                raise ErrorConector("«oferta.anexos_incluidos» debe ser una lista.")
        resultado = revisar_admisibilidad(self.indice, codigo, oferta)
        cid = self.registro.guardar_calculo(codigo, "oferta_revisar_admisibilidad", args, resultado, "adm")
        return {"calculo_id": cid, **resultado}

    def evaluar_riesgo_hibrido(self, args: dict) -> dict:
        """Ejecuta Presupuesto al Presente + M7 (desierta) + Monte Carlo correlacionado + VE."""
        monto_clp = _numero(args, "monto_clp", None, positivo=True)
        fecha_base = _texto_opcional(args, "fecha_base")
        fecha_destino = _texto_opcional(args, "fecha_destino")
        rezago_meses = _entero(args, "rezago_meses", 12, 0, 120)
        plazo_meses = _entero(args, "plazo_meses", 12, 1, 120)
        oferta_clp = _numero(args, "oferta_clp", None, positivo=True)
        costo_estimado_clp = _numero(args, "costo_estimado_clp", None, positivo=True)
        costo_ofertar_clp = _numero(args, "costo_ofertar_clp", None, minimo=0)
        tipo_contrato = _texto_opcional(args, "tipo_contrato") or "suma_alzada"
        reajuste = bool(args.get("reajuste_polinomico", False))
        n_comp = _entero(args, "n_competidores", None, 1, 200)
        margen_meta = _numero(args, "margen_meta_pct", 8.0)
        division = _division(args)
        n_iter = _entero(args, "n_iteraciones", 3000, 100, 20_000)
        tasa_exig = _numero(args, "tasa_exigencia_anual_pct", 15.0, minimo=0.0)
        desfase_pago = _entero(args, "desfase_pago_meses", 1, 0, 6)
        retencion = _numero(args, "retencion_pct", 0.05, minimo=0.0)
        usar_mercado_vivo = bool(args.get("usar_mercado_vivo", False))
        refrescar_ine = bool(args.get("refrescar_ine", False))
        max_comp = _entero(args, "max_comparables", 5, 1, 50)
        estructura = self._estructura_costos(args)
        peso_mat = _peso_materiales(estructura)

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
                cruce = _cruzar(estructura, pres_act, None, act.get("fecha_destino_usada"), division)
                costo_u, margen_u, origen_costo = _desde_cruce(
                    cruce, costo_estimado_clp, margen_meta, args.get("margen_meta_pct") is None)
                res = evaluar_riesgo_hibrido(
                    presupuesto_actualizado_clp=pres_act,
                    presupuesto_oficial_clp=float(monto_clp),
                    codigo=args.get("codigo") or "SIMULACION",
                    division=division,
                    oferta_clp=oferta_clp,
                    costo_estimado_clp=costo_u,
                    peso_materiales=peso_mat,
                    origen_costo_base=origen_costo,
                    costo_ofertar_clp=costo_ofertar_clp,
                    plazo_meses=plazo_meses,
                    tipo_contrato=tipo_contrato,
                    reajuste_polinomico=reajuste,
                    n_competidores=n_comp,
                    margen_meta_pct=margen_u,
                    tipo_mandante=args.get("institucion"),
                    n_iteraciones=n_iter,
                    datos_mercado=datos_mercado,
                    tasa_exigencia_anual_pct=tasa_exig,
                    desfase_pago_meses=desfase_pago,
                    retencion_pct=retencion,
                )
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            if supuesto:
                res.setdefault("advertencias", []).insert(0, supuesto)
            salida = {"modo_consulta": "monto_directo", "supuesto_fecha_base": supuesto,
                      "presupuesto_al_presente": act, **res}
            if cruce:
                salida["cruce_estructura_costos"] = cruce
            return self._con_calculo_id("riesgo_hibrido_evaluar", args, salida, "hib")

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
            pres = actualizar_presupuesto_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
                peso_materiales_en_costo=peso_mat,
            )
            cruce = _cruzar_caso(estructura, pres)
            costo_u, margen_u, origen_costo = _desde_cruce(
                cruce, costo_estimado_clp, margen_meta, args.get("margen_meta_pct") is None)
            res = evaluar_riesgo_hibrido_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
                oferta_clp=oferta_clp,
                costo_estimado_clp=costo_u,
                costo_ofertar_clp=costo_ofertar_clp,
                tipo_contrato=tipo_contrato,
                reajuste_polinomico=reajuste,
                peso_materiales=peso_mat,
                origen_costo_base=origen_costo,
                presupuesto=pres,
                n_competidores=n_comp,
                margen_meta_pct=margen_u,
                n_iteraciones=n_iter,
                datos_mercado=datos_mercado,
                tasa_exigencia_anual_pct=tasa_exig,
                desfase_pago_meses=desfase_pago,
                retencion_pct=retencion,
            )
        except ValueError as e:
            raise ErrorConector(str(e)) from e
        if cruce:
            res["cruce_estructura_costos"] = cruce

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

    def generar_informe_riesgo(self, args: dict) -> dict:
        """Genera al instante un informe HTML imprimible a PDF del motor híbrido (sin LLM)."""
        from agente.reglas.informe_riesgo import guardar_informe_html

        res = self.evaluar_riesgo_hibrido(args)
        carpeta = RAIZ / "estado" / "informes"
        info = guardar_informe_html(
            res,
            carpeta,
            nombre=_texto_opcional(args, "nombre") or res.get("nombre"),
            mandante=_texto_opcional(args, "comprador") or res.get("mandante"),
            calculo_id=res.get("calculo_id"),
        )
        return {
            "calculo_id": res.get("calculo_id"),
            **info,
            "nota": (
                "Informe HTML determinista generado y guardado localmente (listo para abrir "
                "en navegador e imprimir/guardar como PDF)."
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
        fecha_base = _texto_opcional(args, "fecha_base")
        fecha_destino = _texto_opcional(args, "fecha_destino")
        rezago_meses = _entero(args, "rezago_meses", 12, 0, 120)
        plazo_meses = _entero(args, "plazo_meses", 12, 1, 120)
        oferta_clp = _numero(args, "oferta_clp", None, positivo=True)
        costo_estimado_clp = _numero(args, "costo_estimado_clp", None, positivo=True)
        costo_ofertar_clp = _numero(args, "costo_ofertar_clp", None, minimo=0)
        tipo_contrato = _texto_opcional(args, "tipo_contrato") or "suma_alzada"
        reajuste = bool(args.get("reajuste_polinomico", False))
        n_comp = _entero(args, "n_competidores", None, 1, 200)
        margen_meta = _numero(args, "margen_meta_pct", 8.0)
        n_iter = _entero(args, "n_iteraciones", 3000, 100, 20_000)
        estructura = self._estructura_costos(args)
        peso_mat = _peso_materiales(estructura)
        oferta_adm = args.get("oferta")
        if oferta_adm is not None and not isinstance(oferta_adm, dict):
            raise ErrorConector("«oferta» debe ser un objeto (ver el esquema de la herramienta).")
        if oferta_adm is None:
            # Reutiliza la última oferta revisada con oferta_revisar_admisibilidad en este caso.
            previa = self.registro.ultima_entrada(codigo, "oferta_revisar_admisibilidad") or {}
            oferta_adm = previa.get("oferta") if isinstance(previa.get("oferta"), dict) else None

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
            peso_materiales=peso_mat,
        )
        cruce = None
        try:
            pres = actualizar_presupuesto_caso(
                self.indice,
                codigo,
                fecha_base=fecha_base,
                fecha_destino=fecha_destino,
                rezago_meses_defecto=rezago_meses,
                plazo_meses=plazo_meses,
                peso_materiales_en_costo=peso_mat,
            )
            cruce = _cruzar_caso(estructura, pres)
            costo_u, margen_u, origen_costo = _desde_cruce(
                cruce, costo_estimado_clp, margen_meta, args.get("margen_meta_pct") is None)
            kwargs_hib.update(costo_estimado_clp=costo_u, margen_meta_pct=margen_u,
                              origen_costo_base=origen_costo)
            costo_estimado_clp = costo_u
            hib = evaluar_riesgo_hibrido_caso(self.indice, codigo, presupuesto=pres, **kwargs_hib)
        except ValueError as e:
            raise ErrorConector(str(e)) from e

        adm = revisar_admisibilidad(self.indice, codigo, oferta_adm)
        validacion = validar_datos(self.indice.licitacion(codigo) or {}, "todo")
        banderas_datos = [b for b in validacion["banderas"] if b.get("severidad") in ("alta", "critica")]
        fallas_adm = [c for c in adm["chequeos_oferta"] if c["estado"] == "falla"]
        avisos_adm = [f"ADMISIBILIDAD: {c['detalle']}" for c in fallas_adm]
        avisos_adm += [f"DATOS ({b['campo']}): {b['mensaje']}" for b in banderas_datos]
        semaforo = hib["semaforo_integrado"]
        motivos_semaforo = list(hib.get("motivos_semaforo") or [])
        if fallas_adm:
            # Una oferta inadmisible no se adjudica: el VE del Monte Carlo no aplica.
            semaforo = "alto_riesgo"
            motivos_semaforo.insert(0, f"oferta inadmisible: {len(fallas_adm)} chequeo(s) de "
                                       "admisibilidad con falla")
        hallazgos = self.registro.hallazgos(codigo)
        # Ruta fija de Condición 1: el diagnóstico siempre es la decisión de ofertar sobre el caso
        # abierto (el nombre del caso, ej. «C01», no es un código MP que el clasificador reconozca).
        codigo_mp = pres.get("codigo") or (self.indice.licitacion(codigo) or {}).get("codigo") or codigo
        ruta = clasificar_rapido(f"Diagnóstico integral y decisión de ofertar para la licitación {codigo_mp}")
        ruta = ruta.model_copy(update={
            "condicion": "condicion_1_vida_proyecto", "necesita_aclaracion": False, "pregunta_usuario": None,
            "codigo_mp": ruta.codigo_mp or codigo_mp, "consulta_proyecto": None, "dato_solicitado": None,
            "intenciones": ["vida", "riesgo", "presupuesto", "revision"],
            "motivo": "Diagnóstico integral y decisión de ofertar sobre la licitación abierta."})
        # El híbrido ya corrió: se registra con la entrada de la herramienta y los puertos lo
        # reutilizan (antes se recalculaba el Monte Carlo con otro calculo_id, A01-08).
        entrada_hib = {k: v for k, v in args.items() if k != "oferta"}
        cid_hib = self.registro.guardar_calculo(codigo, "riesgo_hibrido_evaluar", entrada_hib, hib, "hib")
        puertos = puertos_hibridos_para_caso(self.indice, codigo, registro=self.registro,
                                             resultado=hib, calculo_id=cid_hib, **kwargs_hib)

        origen_fb = pres["origen_fecha_base"]
        cuad = pres.get("cuadratura_ficha_itemizado") or {}
        params = hib["parametros_simulacion"]
        supuestos_activos = {
            "fecha_base_es_supuesto": origen_fb.get("tipo") == "supuesto_rezago",
            "fecha_base_detalle": origen_fb.get("detalle") or f"Detectada en {origen_fb.get('tipo')}",
            "costo_base_es_supuesto": costo_estimado_clp is None,
            "costo_base_detalle": (
                ("Calculado con la estructura de costos de la empresa "
                 f"({(cruce or {}).get('resumen', {}).get('origen_costo')})."
                 if params.get("origen_costo_base") == "estructura_costos_empresa"
                 else "Entregado por la constructora.")
                if costo_estimado_clp is not None
                else "Supuesto por defecto: 88% del presupuesto actualizado (pedir costo propio a la constructora)."
            ),
            "competidores_es_supuesto": n_comp is None,
            "competidores_esperados": params["n_competidores_esperados"],
            "modelo_ganar_estado": hib["probabilidad_ganar"]["estado"],
            "modelo_desierta_brecha_confianza": (hib.get("desierta_brecha_o1") or {}).get("confianza"),
            "freno_cuadratura_aplicado": bool(pres["resumen"].get("freno_cuadratura_aplicado")),
            "peso_materiales_es_supuesto": not (estructura or {}).get("composicion"),
            "peso_materiales": peso_mat,
        }

        antecedentes = self._antecedentes_bip_seia(codigo)
        preguntas_foro: list[str] = list(antecedentes["preguntas"])
        if cuad.get("freno_aplicado"):
            preguntas_foro.append(
                "Aclarar la discrepancia entre el monto oficial publicado en la ficha y la suma del itemizado."
            )
        if cuad.get("nota_iva"):
            preguntas_foro.append("Confirmar si el presupuesto oficial publicado y el itemizado incluyen IVA.")
        if origen_fb.get("tipo") == "supuesto_rezago":
            preguntas_foro.append("Confirmar el mes y año base de los precios del presupuesto oficial.")

        resumen_txt = (
            f"Diagnóstico constructora ({codigo}): semáforo {semaforo}, "
            f"presupuesto {pres['resumen']['monto_original_clp']:,} → "
            f"{pres['resumen']['monto_actualizado_clp']:,} CLP ({pres['resumen']['delta_pct']:+.2f}%), "
            f"VE oferta evaluada {hib['valor_esperado_oferta']['valor_esperado_clp']:,} CLP, "
            f"hallazgos pendientes {len(hallazgos)}."
            + (f" Admisibilidad: {len(fallas_adm)} falla(s); corregir antes de ofertar." if fallas_adm else "")
        )
        salida1 = armar_salida_condicion_1(
            ruta,
            resumen=resumen_txt,
            fuentes_consultadas=antecedentes["fuentes"],
            hallazgos_pendientes=len(hallazgos),
            avisos=list(dict.fromkeys([*avisos_adm, *antecedentes["avisos"], *pres.get("avisos", []),
                                       *hib.get("advertencias", [])])),
            puertos=puertos,
        )
        resultado = {
            "caso": codigo,
            "salida_condicion_1": salida1.model_dump(mode="json"),
            "semaforo_integrado": semaforo,
            "motivos_semaforo": motivos_semaforo,
            "supuestos_activos": supuestos_activos,
            "sensibilidad_rezago": pres["sensibilidad_rezago"],
            "definiciones_desierta": hib.get("definiciones_desierta"),
            "cuadratura_ficha_itemizado": cuad or None,
            "cruce_estructura_costos": cruce,
            "recomendaciones_precio": hib["recomendaciones_precio"],
            "matriz_riesgo_resumen": hib["matriz_riesgo"]["resumen"],
            "reduccion_incertidumbre_top": hib["reduccion_incertidumbre"]["accion_mayor_reduccion"],
            "admisibilidad_resumen": adm.get("resumen"),
            "chequeos_oferta": adm["chequeos_oferta"],
            "validacion_datos": {"ok": validacion["ok"], "banderas": validacion["banderas"]},
            "preguntas_foro_sugeridas": preguntas_foro,
            "antecedentes_bip_seia": antecedentes["bloque"] or None,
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

    # --- Postulación automatizada: vigencia MOP + cruce DS 75 + paquete de postulación ---
    def verificar_vigencia_mop(self, rut: str, forzar_recarga: bool = False) -> dict:
        """Consulta el Registro de Contratistas y Consultores del MOP y lee el certificado PDF."""
        from agente.reglas.postulacion_mop import verificar_vigencia_mop

        if not isinstance(rut, str) or not rut.strip():
            raise ErrorConector("Indica el RUT de la empresa (ej. 76.123.456-K).")
        try:
            res = verificar_vigencia_mop(rut, forzar_recarga=bool(forzar_recarga))
        except ValueError as e:
            raise ErrorConector(str(e)) from e
        self._guardar_antecedente("mop_vigencia_verificar", {"rut": res.get("rut")}, res, "mop")
        return res

    def verificar_renac(self, rut: str, forzar_recarga: bool = False) -> dict:
        """Consulta el RENAC (Registro Nacional de Contratistas MINVU, DS 127) por RUT."""
        from agente.reglas.renac_minvu import verificar_renac

        if not isinstance(rut, str) or not rut.strip():
            raise ErrorConector("Indica el RUT de la empresa (ej. 76.123.456-K).")
        try:
            res = verificar_renac(rut, forzar_recarga=bool(forzar_recarga))
        except ValueError as e:
            raise ErrorConector(str(e)) from e
        self._guardar_antecedente("renac_verificar", {"rut": res.get("rut")}, res, "renac")
        return res

    def evaluar_postulacion_ofertante(self, args: dict) -> dict:
        """Cruza el perfil MOP de un RUT con licitaciones activas en Mercado Público (DS 75)."""
        from conector.postulacion import evaluar_licitaciones_para_ofertante

        rut = _texto_opcional(args, "rut") or ""
        if not rut.strip():
            raise ErrorConector("Indica el RUT de la empresa para cruzar su perfil MOP contra las licitaciones.")
        palabra_clave = _texto_opcional(args, "palabra_clave") or "obra"
        region = _texto_opcional(args, "region")
        limite = _entero(args, "limite", 8, 1, 20) or 8
        forzar = bool(args.get("forzar_recarga_mop", False))
        try:
            return evaluar_licitaciones_para_ofertante(
                rut=rut,
                palabra_clave=palabra_clave,
                region=region,
                limite=limite,
                forzar_recarga_mop=forzar,
                obtener_post=self._post,
                obtener_get=self._get,
                minvu=args.get("minvu"),
            )
        except ValueError as e:
            raise ErrorConector(str(e)) from e

    def preparar_postulacion(self, codigo: str, rut: str | None = None, minvu: dict | None = None) -> dict:
        """Prepara el paquete de postulación: ficha, admisibilidad, cruce DS 75 (MOP) y DS 127 (SERVIU/MINVU)."""
        from agente.reglas.postulacion_minvu import aplica_ds127, evaluar_ds127, monto_en_uf, parse_ds127_from_text
        from agente.reglas.postulacion_mop import evaluar_ds75, parse_ds75_from_text, verificar_vigencia_mop
        from extractor.moneda import obtener_uf

        if not isinstance(codigo, str) or not codigo.strip():
            raise ErrorConector("Indica el código de la licitación en Mercado Público (ej. 5048-20-O126).")
        codigo = codigo.strip()

        if codigo not in self.fotos():
            self.descargar(codigo)
        apertura = self.abrir(codigo, "ofertante")
        adm = self.revisar_admisibilidad({})
        ficha = apertura.get("ficha") or {}

        perfil_mop = None
        elegibilidad_ds75 = None
        if rut and isinstance(rut, str) and rut.strip():
            try:
                perfil_mop = verificar_vigencia_mop(rut.strip())
            except ValueError as e:
                raise ErrorConector(str(e)) from e
            texto_ficha = json.dumps(ficha, ensure_ascii=False)
            req = parse_ds75_from_text(texto_ficha)
            elegibilidad_ds75 = evaluar_ds75(perfil_mop, req)

        # Obras SERVIU/MINVU: exigen el Registro Nacional de Contratistas MINVU (DS 127), no el DS 75.
        elegibilidad_ds127 = None
        texto_ds127 = json.dumps(ficha, ensure_ascii=False)
        res_ficha = dict(ficha.get("resumen") if isinstance(ficha.get("resumen"), dict) else ficha)
        # El resumen no trae el monto: se toma de la foto descargada (licitacion.json).
        try:
            foto_lic = json.loads((self.fotos()[codigo] / "licitacion.json").read_text(encoding="utf-8"))
        except (KeyError, OSError, ValueError):
            foto_lic = {}
        for clave in ("mandante", "monto_estimado_clp", "monto_estimado_original", "moneda_codigo", "moneda"):
            if res_ficha.get(clave) is None and isinstance(foto_lic, dict) and foto_lic.get(clave) is not None:
                res_ficha[clave] = foto_lic[clave]
        mandante = str(res_ficha.get("mandante") or res_ficha.get("unidad_compra") or res_ficha.get("tipo_mandante") or "")
        if aplica_ds127(mandante, texto_ds127):
            monto_original = res_ficha.get("monto_estimado_original")
            monto_uf = monto_en_uf(
                res_ficha.get("monto_estimado_clp"),
                res_ficha.get("moneda_codigo") or res_ficha.get("moneda"),
                monto_original if isinstance(monto_original, (int, float)) else None,
                lambda: obtener_uf(obtener=self._get),
            )
            perfil_renac = None
            if minvu is None and rut and isinstance(rut, str) and rut.strip():
                # Sin registro MINVU declarado: se consulta el RENAC en vivo (caché diaria).
                from agente.reglas.renac_minvu import verificar_renac

                try:
                    perfil_renac = verificar_renac(rut.strip())
                    minvu = perfil_renac.get("declaracion")
                except ValueError:
                    perfil_renac = None
            elegibilidad_ds127 = evaluar_ds127(minvu, parse_ds127_from_text(texto_ds127), monto_uf)
            if perfil_renac is not None:
                elegibilidad_ds127["perfil_renac"] = perfil_renac

        salida = {
            "codigo": codigo,
            "ficha": ficha,
            "documentos": apertura.get("documentos") or [],
            "admisibilidad": adm,
            "perfil_mop": perfil_mop,
            "elegibilidad_ds75": elegibilidad_ds75,
            "elegibilidad_ds127": elegibilidad_ds127,
            "nota": (
                "Paquete de postulación armado desde la ficha pública, checklist de admisibilidad y "
                "(si se entregó RUT) cruce DS 75 contra el certificado MOP. Confirmar requisitos en las bases."
            ),
        }
        cid = self.registro.guardar_calculo(codigo, "postulacion_preparar", {"codigo": codigo, "rut": rut}, salida, "post")
        return {"calculo_id": cid, **salida}

    def competidores_posibles(self, args: dict) -> dict:
        """Propone competidores para una licitación, o dice dónde suele ofertar una empresa puntual."""
        from agente.reglas.candidatos_competencia import interes
        from conector.candidatos import lugar, posibles

        codigo = _texto_opcional(args, "codigo")
        codigo = codigo.upper() if codigo else None
        organismo, region = _texto_opcional(args, "organismo"), _texto_opcional(args, "region")
        empresa = _texto_opcional(args, "empresa")
        if empresa:
            organismos, region = lugar(self, codigo, organismo, region)
            return {"licitacion": {"codigo": codigo, "organismos": organismos, "region": region},
                    **interes(empresa, organismos, region)}
        if not (codigo or organismo or region):
            raise ErrorConector("Indica el «codigo» de la licitación, su «organismo» o su «region»; o una «empresa».")
        r = posibles(self, codigo, organismo, region, excluir_rut=_texto_opcional(args, "excluir_rut"))
        if not r["organismos"] and not r["region"]:
            raise ErrorConector(f"No sé de qué organismo es {codigo}: pasa «organismo» y «region», o usa licitacion_descargar.")
        return r

    def analizar_competidores(self, args: dict) -> dict:
        """Perfil histórico de competidores interesados y piso esperado de precio rival."""
        from agente.reglas.competidores import analizar_competidores, analizar_competidores_caso

        competidores = args.get("competidores")
        if competidores is not None:
            if not isinstance(competidores, list) or any(not isinstance(x, str) for x in competidores):
                raise ErrorConector("«competidores» debe ser una lista de nombres o RUTs de empresas.")
        texto_acta = _texto_opcional(args, "texto_acta")
        presupuesto = _numero(args, "presupuesto_oficial_clp", None, positivo=True)
        oferta = _numero(args, "oferta_propia_clp", None, positivo=True)
        costo = _numero(args, "costo_estimado_clp", None, positivo=True)
        region = _texto_opcional(args, "region")
        excluir_rut = _texto_opcional(args, "excluir_rut")
        prob_oferte = _numero(args, "prob_asistente_oferte", None, minimo=0.05)
        if prob_oferte is not None and prob_oferte > 1.0:
            raise ErrorConector("«prob_asistente_oferte» debe estar entre 0,05 y 1,0.")

        codigo_abierto = self._leer("caso")
        try:
            if codigo_abierto:
                res = analizar_competidores_caso(
                    self.indice,
                    codigo_abierto,
                    competidores=competidores,
                    texto_acta=texto_acta,
                    presupuesto_oficial_clp=presupuesto,
                    oferta_propia_clp=oferta,
                    costo_estimado_clp=costo,
                    prob_asistente_oferte=prob_oferte,
                    excluir_rut=excluir_rut,
                )
                cid = self.registro.guardar_calculo(codigo_abierto, "competidores_analizar", args, res, "comp")
                return {"calculo_id": cid, **res}
            if not competidores and not texto_acta:
                raise ErrorConector(
                    "Indica al menos una lista de «competidores» (nombres o RUTs), un «texto_acta» "
                    "de visita a terreno, o abre antes una licitación con caso_abrir."
                )
            return analizar_competidores(
                competidores=competidores,
                texto_acta=texto_acta,
                presupuesto_oficial_clp=presupuesto,
                oferta_propia_clp=oferta,
                costo_estimado_clp=costo,
                region=region,
                prob_asistente_oferte=prob_oferte,
                excluir_rut=excluir_rut,
            )
        except (ValueError, FileNotFoundError) as e:
            raise ErrorConector(str(e)) from e


HERRAMIENTAS_CASO = [h["name"] for h in herramientas_disponibles()]
