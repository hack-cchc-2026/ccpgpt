"""Historial de cada licitación del universo de un cliente (etapa 4 del análisis de cliente).

Cada licitación pasa por la misma foto que el resto del arnés (`foto.extraer`: ficha pública +
OCDS tender + OCDS award) y de ella se arma un **registro compacto** con lo que piden las
métricas: fechas programadas y reales, resultado, montos, oferentes y reclamos de pago.

De dónde sale cada fecha (verificado con licitaciones reales de la Municipalidad de Castro):
- OCDS tender es la versión **de la publicación** (su `date` es la fecha de publicación): su
  `tenderPeriod.endDate` es el cierre programado y su `awardPeriod.endDate` la adjudicación
  programada (ej. 966131-81-LE22: programada 14-10-2022).
- La ficha pública muestra el cronograma **vigente**: si se prorrogó el cierre muestra el nuevo
  y, ya resuelta la licitación, «Fecha de Adjudicación» es la real (966131-81-LE22: 15-11-2022,
  igual a la fecha del award de OCDS). En una desierta o revocada es la fecha de esa resolución.
- La foto mezcla ambas con la ficha encima, así que lo programado se lee del OCDS crudo.

Velocidad (medido con Castro, ver docs/analisis-cliente.md): en serie, una licitación tardaba
~4,35 s (ficha ~2,05 s; tender y award ~0,78 s cada uno, más la pausa de 1 s entre los dos de
api). Ahora la ficha y OCDS van a la vez (cada dominio tiene su propio turno en red.py), el award
no se pide cuando el estado del buscador ya dice cómo terminó (sin ofertas, revocada, cancelada),
y hay EN_CURSO licitaciones a la vez. Lo baja un hilo de fondo y cada llamada informa el avance;
la caché en disco hace que nada se baje dos veces y que se retome tras reiniciar. Si la persona
ya tiene la foto de una licitación en sus carpetas, el registro se arma desde ella sin red.
"""
import json
import re
import sys
import threading
import unicodedata
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from extractor import foto as foto_mp
from extractor import ocds
from extractor.red import ErrorRed, get

# Estados de la ficha que ya no cambian: su registro no se vuelve a bajar.
FINALES = ("adjudicada", "desierta", "revocada", "cancelada", "suspendida", "inadmisible")
REFRESCO_ABIERTAS_DIAS = 7        # una licitación aún abierta se vuelve a mirar pasada una semana
REINTENTO_ERROR_DIAS = 1          # un código que falló se reintenta al otro día
MAX_FALLAS_SEGUIDAS = 5           # tantas fallas de red seguidas: Mercado Público caído, se para
# Medido en vivo con Castro (19-12-2026): 4,35 s en serie; 3,51 con ficha y OCDS a la vez; 2,84
# además sin award cuando no aporta; 1,56–1,77 con 2 licitaciones en curso. Con 2 ya se está
# cerca del techo del turno de red.py (~1 consulta por segundo y dominio), así que 3 no ayudaría.
SEGUNDOS_POR_LICITACION = 1.7     # con EN_CURSO = 2; solo para estimar cuánto falta
EN_CURSO = 2
ARCHIVO = "historial.json"
# 3: «omitidas», «n_oferentes_origen» y «origen_foto». Un registro de versión anterior se rehace
# desde la foto guardada en la caché, sin red (_rehacer_local).
VERSION = 3

# Estado del buscador (universo) con el que el award de OCDS no aporta: ya se sabe que no hubo
# adjudicación. Tender (adjudicación programada) y ficha (resolución, prórroga) se piden igual.
OMITIR_AWARD = {
    "sin ofertas recibidas": "el buscador dice «Sin ofertas recibidas»: no hubo oferentes ni adjudicación",
    "revocada": "el buscador dice «Revocada»: no hubo adjudicación",
    "cancelada": "el buscador dice «Cancelada por el organismo»: no hubo adjudicación",
}
# Muestra para métricas preliminares (justificación en avance_historial).
MUESTRA_MINIMA = 60
MUESTRA_POR_ANIO = 3


def _plano(t: str | None) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def motivo_omitir_award(estado_buscador: str | None) -> str | None:
    e = _plano(estado_buscador)
    return next((m for k, m in OMITIR_AWARD.items() if e.startswith(k)), None)


def es_final(estado: str | None) -> bool:
    e = (estado or "").lower()
    return any(e.startswith(f) for f in FINALES)


def _fecha(x: str | None) -> date | None:
    try:
        return datetime.fromisoformat(x).date() if x else None
    except ValueError:
        return None


def _dias(desde: str | None, hasta: str | None) -> int | None:
    a, b = _fecha(desde), _fecha(hasta)
    return (b - a).days if a and b else None


def _adjudicada(estado: str | None) -> bool:
    e = (estado or "").lower()
    return e == "active" or "adjudicada" in e


def registro_de_foto(foto: dict, tender_crudo: bytes | None) -> dict:
    """Registro compacto de una licitación: lo que usan las métricas, con su fuente."""
    fuentes = {f["fuente"]: f["estado"] for f in foto.get("fuentes", [])}
    omitidas = {f["fuente"]: f.get("motivo") for f in foto.get("fuentes", []) if f["estado"] == "omitida"}
    award_omitido = next((f for f in foto.get("fuentes", [])
                          if f["fuente"] == "ocds_award" and f["estado"] == "omitida"), None)
    hay_ficha = fuentes.get("ficha_publica") == "ok"
    programado = ((ocds.leer_tender(tender_crudo) or {}).get("fechas", {}) if tender_crudo else {})
    vigente = foto.get("fechas", {}) if hay_ficha else {}
    adj = foto.get("adjudicacion") or {}
    # ocds.leer_award guarda statusDetails («8-Adjudicada») o, si falta, status («active»).
    activas = [a for a in adj.get("adjudicaciones", []) if _adjudicada(a.get("estado"))]
    final = es_final(foto.get("estado"))
    # Fecha real de resolución: la del award si se adjudicó; si no, la de la ficha ya resuelta.
    resolucion = (min((a["fecha"] for a in activas if a.get("fecha")), default=None)
                  or (vigente.get("adjudicacion") if final else None))
    f = {
        "publicacion": vigente.get("publicacion") or programado.get("publicacion"),
        "cierre_programado": programado.get("cierre_ofertas"),
        "cierre_real": vigente.get("cierre_ofertas"),
        "adjudicacion_programada": programado.get("adjudicacion"),
        "resolucion_real": resolucion,
        "firma_contrato_estimada": vigente.get("firma_contrato"),
    }
    return {
        "codigo": foto["codigo"],
        "nombre": foto.get("nombre"),
        "estado": foto.get("estado"),
        "final": final,
        "tipo_licitacion": foto.get("tipo_licitacion"),
        "tipo_texto": foto.get("tipo_texto"),
        "mandante": foto.get("mandante"),
        "region": foto.get("region"),
        "comuna": foto.get("comuna"),
        "monto_estimado_clp": foto.get("monto_estimado_clp"),
        "monto_publicado": foto.get("monto_publicado"),
        "fechas": f,
        "dias": {
            "publicacion_a_cierre": _dias(f["publicacion"], f["cierre_real"] or f["cierre_programado"]),
            "prorroga_cierre": _dias(f["cierre_programado"], f["cierre_real"]),
            "cierre_a_resolucion": _dias(f["cierre_real"] or f["cierre_programado"], f["resolucion_real"]),
            "atraso_resolucion": _dias(f["adjudicacion_programada"], f["resolucion_real"]),
        },
        "adjudicaciones": [{k: a.get(k) for k in ("estado", "fecha", "monto_clp", "n_proveedores")}
                           for a in adj.get("adjudicaciones", [])],
        "monto_adjudicado_clp": (sum(a["monto_clp"] for a in activas if a.get("monto_clp") is not None)
                                 if any(a.get("monto_clp") is not None for a in activas) else None),
        # Award omitido: «Sin ofertas recibidas» es 0 oferentes por definición; en una revocada o
        # cancelada no se sabe (None, y las métricas no la cuentan como 0).
        "n_oferentes": (adj.get("n_oferentes") if not award_omitido else
                        0 if _plano(award_omitido.get("estado_buscador")).startswith("sin ofertas") else None),
        "n_oferentes_origen": ("ocds_award" if adj.get("n_oferentes") is not None and not award_omitido else
                               "estado_buscador" if award_omitido and _plano(
                                   award_omitido.get("estado_buscador")).startswith("sin ofertas") else None),
        "reclamos_pago_12m": foto.get("reclamos_pago_12m"),
        "criterios": [{"nombre": c.get("nombre"), "ponderacion_pct": c.get("ponderacion_pct")}
                      for c in foto.get("criterios_evaluacion", [])],
        "garantias": sorted({g.get("tipo") for g in foto.get("garantias", []) if g.get("tipo")}),
        "fuentes": fuentes,
        "omitidas": omitidas,
        "origen_foto": foto.get("origen_historial", "descarga"),
        "fecha_descarga": foto.get("fecha_descarga"),
        "version": VERSION,
    }


def leer_registro(dir_cache: Path, codigo: str) -> dict | None:
    p = Path(dir_cache) / codigo / ARCHIVO
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def vigente(reg: dict | None, hoy: date) -> bool:
    """¿Sirve el registro guardado o hay que bajarlo de nuevo?"""
    if reg is None:
        return False
    bajado = _fecha(reg.get("fecha_descarga")) or date.min
    if reg.get("error"):
        return hoy - bajado < timedelta(days=REINTENTO_ERROR_DIAS)
    return reg.get("final") or hoy - bajado < timedelta(days=REFRESCO_ABIERTAS_DIAS)


def registro_al_dia(dir_cache: Path, codigo: str, hoy: date) -> dict | None:
    """El registro de la caché si sirve (rehecho en local si es de una versión anterior), o None."""
    reg = leer_registro(dir_cache, codigo)
    if not vigente(reg, hoy):
        return None
    if reg.get("error") or reg.get("version") == VERSION:
        return reg
    return _rehacer_local(dir_cache, codigo)       # None: se vuelve a procesar (sin red si hay foto)


def foto_vigente(foto: dict, hoy: date) -> bool:
    """Una foto de las carpetas del usuario sirve si ya terminó o se bajó hace menos de 7 días."""
    bajada = _fecha(foto.get("fecha_descarga")) or date.min
    return es_final(foto.get("estado")) or hoy - bajada < timedelta(days=REFRESCO_ABIERTAS_DIAS)


def _guardar_copia_publica(dir_cache: Path, foto: dict, tender: bytes | None) -> None:
    """Copia a la caché del historial solo lo público de una foto del usuario: sin sus adjuntos
    (documentos registrados) ni la ficha cruda. Así _rehacer_local funciona sin su carpeta."""
    d = Path(dir_cache) / foto["codigo"]
    (d / "crudo").mkdir(parents=True, exist_ok=True)
    publica = {k: v for k, v in foto.items() if k not in ("documentos", "adjuntos")}
    publica["origen_historial"] = "carpeta_usuario"
    foto_mp._escribir_atomico(d / "licitacion.json", json.dumps(publica, ensure_ascii=False, indent=1).encode("utf-8"))
    if tender is not None:
        foto_mp._escribir_atomico(d / "crudo" / "ocds_tender.json", tender)


def desde_foto_usuario(codigo: str, carpeta: Path, dir_cache: Path, obtener=get,
                       hoy: date | None = None) -> dict | None:
    """Registro armado desde una foto que la persona ya tiene. Sin red, salvo el OCDS tender si
    su carpeta no lo trae (la adjudicación programada sale de ahí). None si la foto no sirve."""
    hoy = hoy or date.today()
    try:
        foto = json.loads((Path(carpeta) / "licitacion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if foto.get("codigo") != codigo or not foto_vigente(foto, hoy):
        return None
    p = Path(carpeta) / "crudo" / "ocds_tender.json"
    tender = p.read_bytes() if p.exists() else None
    if tender is None:
        r = obtener(ocds.url_tender(codigo))          # ErrorRed sube: el Descargador reintenta
        tender = r.cuerpo if r.estado == 200 else None
    foto = {**foto, "origen_historial": "carpeta_usuario"}
    _guardar_copia_publica(dir_cache, foto, tender)
    reg = registro_de_foto(foto, tender)
    _escribir(dir_cache, codigo, reg)
    return reg


def exportar_a(codigo: str, dir_cache: Path, destino: Path, obtener=get, hoy: date | None = None) -> dict | None:
    """Sentido inverso: la persona trabaja una licitación que ya está en la caché del historial.

    La ficha se pide siempre (la caché borra crudo/ficha.html y los adjuntos lo necesitan; si está
    abierta, además debe venir al día). Se reutiliza el OCDS tender, que es la versión de la
    publicación y no cambia, y el award si la licitación ya terminó. Devuelve la foto, o None si
    la caché no la tiene."""
    d = Path(dir_cache) / codigo
    try:
        previa = json.loads((d / "licitacion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    reusar = {}
    for archivo in ("ocds_tender.json",) + (("ocds_award.json",) if es_final(previa.get("estado")) else ()):
        if (d / "crudo" / archivo).exists():
            reusar[archivo] = (d / "crudo" / archivo).read_bytes()
    return foto_mp.extraer(codigo, Path(destino), obtener=obtener, hoy=hoy, paralelo=True, reusar=reusar,
                           reusar_origen="caché del historial del análisis de cliente")


def _escribir(dir_cache: Path, codigo: str, reg: dict) -> None:
    d = Path(dir_cache) / codigo
    d.mkdir(parents=True, exist_ok=True)
    foto_mp._escribir_atomico(d / ARCHIVO, json.dumps(reg, ensure_ascii=False, indent=1).encode("utf-8"))


def historial_de(codigo: str, dir_cache: Path, obtener=get, hoy: date | None = None, *,
                 estado_buscador: str | None = None, foto_usuario: Path | None = None,
                 paralelo: bool = True) -> dict:
    """Baja (o toma de la caché) el registro de una licitación. ErrorRed si no hay conexión.

    estado_buscador: el estado que trae el universo; con «Sin ofertas recibidas», «Revocada» o
    «Cancelada por el organismo» no se pide el award. foto_usuario: carpeta de una foto que la
    persona ya tiene (Sesion.fotos()); si está vigente, el registro sale de ella sin red."""
    hoy = hoy or date.today()
    reg = registro_al_dia(dir_cache, codigo, hoy)
    if reg is not None:
        return reg
    if foto_usuario is not None:
        reg = desde_foto_usuario(codigo, foto_usuario, dir_cache, obtener=obtener, hoy=hoy)
        if reg is not None:
            return reg
    motivo = motivo_omitir_award(estado_buscador)
    omitir = {"ocds_award": {"motivo": motivo, "estado_buscador": estado_buscador}} if motivo else None
    try:
        f = foto_mp.extraer(codigo, Path(dir_cache), obtener=obtener, hoy=hoy, paralelo=paralelo, omitir=omitir)
    except foto_mp.ErrorExtraccion as e:
        if e.sin_conexion:
            raise ErrorRed(str(e)) from e
        reg = {"codigo": codigo, "error": str(e), "fecha_descarga": hoy.isoformat()}
        _escribir(dir_cache, codigo, reg)
        return reg
    crudo = Path(dir_cache) / codigo / "crudo"
    tender = crudo / "ocds_tender.json"
    reg = registro_de_foto(f, tender.read_bytes() if tender.exists() else None)
    # La ficha cruda pesa ~280 KB: con miles de licitaciones (MOP) serían GB. El registro, la
    # foto y los JSON de OCDS quedan; exportar_a vuelve a pedir la ficha si la persona la trabaja.
    (crudo / "ficha.html").unlink(missing_ok=True)
    _escribir(dir_cache, codigo, reg)
    return reg


def _rehacer_local(dir_cache: Path, codigo: str) -> dict | None:
    d = Path(dir_cache) / codigo
    try:
        f = json.loads((d / "licitacion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    tender = d / "crudo" / "ocds_tender.json"
    reg = registro_de_foto(f, tender.read_bytes() if tender.exists() else None)
    _escribir(dir_cache, codigo, reg)
    return reg


def orden_de_descarga(licitaciones: list[dict]) -> list[str]:
    """Códigos intercalando años, de lo más reciente a lo más antiguo: si el historial queda a
    medias, cada año tiene una parte y las métricas parciales no se cargan a un solo período."""
    por_anio: dict[str, list[str]] = {}
    for x in sorted(licitaciones, key=lambda x: x.get("fecha_publicacion") or "", reverse=True):
        por_anio.setdefault((x.get("fecha_publicacion") or "")[:4], []).append(x["codigo"])
    colas = [por_anio[a] for a in sorted(por_anio, reverse=True)]
    salida = []
    while any(colas):
        for c in colas:
            if c:
                salida.append(c.pop(0))
    return salida


def registros_al_dia(codigos: list[str], dir_cache: Path, hoy: date, base=None) -> dict[str, dict | None]:
    """{código: registro o None si falta bajarlo}. Primero la caché (la descarga una por una trae más
    detalle: ponderaciones, garantías, prórrogas) y después la base masiva, si hay."""
    # Con miles de códigos, mirar qué carpetas existen una sola vez evita miles de lecturas fallidas.
    en_cache = {p.name for p in Path(dir_cache).iterdir()} if Path(dir_cache).is_dir() else set()
    r = {c: registro_al_dia(dir_cache, c, hoy) if c in en_cache else None for c in codigos}
    faltan = [c for c, x in r.items() if x is None or x.get("error")]
    if base is None:
        return r
    # «Sin ofertas recibidas» del buscador quiere decir desierta, no 0 ofertas: en Castro, 36 de 80 sí
    # tuvieron oferentes. Donde el registro lo dedujo de ese texto, vale el número de los archivos.
    deducidos = [c for c, x in r.items() if x and x.get("n_oferentes_origen") == "estado_buscador"]
    de_base = base.registros(faltan + deducidos, hoy)
    for c, x in de_base.items():
        if c not in deducidos:
            r[c] = x
        elif x["n_oferentes"] is not None:
            r[c] = {**r[c], "n_oferentes": x["n_oferentes"], "n_oferentes_origen": "base_masiva"}
    return r


def avance_historial(codigos: list[str], dir_cache: Path, hoy: date,
                     anios: dict[str, str] | None = None, de_base: dict[str, dict] | None = None) -> dict:
    """Cuánto va el historial y si ya alcanza la muestra para métricas preliminares.

    de_base: registros que salieron de la base masiva y no de la caché: cuentan como listos.

    muestra_preliminar: al menos min(60, total) registros listos y, en cada año con licitaciones,
    al menos min(3, licitaciones resolubles de ese año). Por qué:
    - 60 registros dejan el margen de una proporción en ±13 puntos como máximo (95%: 1,96·√(0,25/60)):
      alcanza para distinguir «1 de cada 5» de «la mitad», no matices finos. Menos, y una cifra
      cambia de lectura con pocos casos más.
    - 3 por año: con 1 solo caso el desglose por año (por_anio) muestra un caso y no un año; 3 es
      lo mínimo para una mediana que no sea un caso suelto. El orden de descarga intercala años,
      así que en la práctica se cumple mucho antes que los 60 y casi nunca retrasa la muestra.
    - Un año cuyos códigos fallaron todos no bloquea: cuentan solo los resolubles (sin error)."""
    anios, de_base = anios or {}, de_base or {}
    hechos = errores = 0
    por_anio: dict[str, dict] = {}
    for c in codigos:
        a = anios.get(c, "sin fecha")
        pa = por_anio.setdefault(a, {"total": 0, "listas": 0, "con_error": 0})
        pa["total"] += 1
        r = de_base.get(c) or leer_registro(dir_cache, c)
        if c in de_base or vigente(r, hoy):
            hechos += 1
            if r.get("error"):
                errores += 1
                pa["con_error"] += 1
            else:
                pa["listas"] += 1
    pendientes = len(codigos) - hechos
    listas = hechos - errores
    minimo = min(MUESTRA_MINIMA, len(codigos) - errores)
    anios_ok = all(p["listas"] >= min(MUESTRA_POR_ANIO, p["total"] - p["con_error"]) for p in por_anio.values())
    return {"total": len(codigos), "listas": listas, "con_error": errores,
            "pendientes": pendientes, "completo": pendientes == 0,
            "muestra_preliminar": pendientes == 0 or (listas >= minimo and anios_ok and listas > 0),
            "muestra": {"minimo": minimo, "por_anio_minimo": MUESTRA_POR_ANIO,
                        "por_anio": dict(sorted(por_anio.items()))},
            "minutos_restantes": round(pendientes * SEGUNDOS_POR_LICITACION / 60, 1)}


class Descargador:
    """Hilos de fondo (EN_CURSO) que bajan el historial de un trabajo (un cliente) a la vez.

    Pedir otro cliente cambia el trabajo; lo ya bajado del anterior queda en la caché. Sin
    SQLite: solo escribe archivos de la caché, uno por licitación, de forma atómica. Los hilos
    comparten el turno por dominio de red.py (1 s entre consultas a un mismo dominio)."""

    def __init__(self, dir_cache: Path, obtener=get, hoy=date.today, en_curso: int = EN_CURSO):
        self.dir_cache, self.obtener, self.hoy = Path(dir_cache), obtener, hoy
        self.en_curso = max(1, en_curso)
        self._candado = threading.Lock()
        self._clave, self._cola, self._hilos = None, [], []
        self._contexto: dict[str, dict] = {}
        self._fallas = 0
        self.error: str | None = None

    def _vivos(self) -> list[threading.Thread]:
        return [h for h in self._hilos if h.is_alive()]

    def pedir(self, clave: str, pendientes: list[str], contexto: dict[str, dict] | None = None) -> None:
        """Pone a bajar `pendientes` si no se está haciendo ya. contexto: {código: {"estado":
        estado del buscador, "foto": carpeta de una foto del usuario o None}}."""
        with self._candado:
            vivos = self._vivos()
            if clave != self._clave or not vivos:
                self._clave, self._cola, self.error, self._fallas = clave, list(pendientes), None, 0
                self._contexto = dict(contexto or {})
            if not vivos and self._cola:
                self._hilos = [threading.Thread(target=self._trabajar, name=f"historial-cliente-{i}", daemon=True)
                               for i in range(min(self.en_curso, len(self._cola)))]
                for h in self._hilos:
                    h.start()

    def activo(self, clave: str) -> bool:
        return self._clave == clave and bool(self._vivos())

    def esperar(self, segundos: float) -> None:
        fin = time.monotonic() + segundos
        for h in list(self._hilos):
            h.join(max(0.0, fin - time.monotonic()))

    def _trabajar(self) -> None:
        while True:
            with self._candado:
                if not self._cola:
                    return
                codigo = self._cola.pop(0)
                ctx = self._contexto.get(codigo, {})
            try:
                historial_de(codigo, self.dir_cache, obtener=self.obtener, hoy=self.hoy(),
                             estado_buscador=ctx.get("estado"), foto_usuario=ctx.get("foto"))
                with self._candado:
                    self._fallas = 0
            except ErrorRed as e:
                with self._candado:
                    self._fallas += 1
                    fallas = self._fallas
                    if fallas >= MAX_FALLAS_SEGUIDAS:
                        self.error = str(e)
                        self._cola = []
                        return
                time.sleep(min(30, 2 ** fallas))
            except Exception as e:  # noqa: BLE001 — una página rara no para el resto
                if sys.is_finalizing():
                    # El proceso se está cerrando (ej. se cerró el cliente MCP): no es culpa de la
                    # licitación; marcarla con error la dejaría sin reintento hasta el otro día.
                    return
                _escribir(self.dir_cache, codigo, {"codigo": codigo, "error": f"{type(e).__name__}: {e}",
                                                   "fecha_descarga": self.hoy().isoformat()})
