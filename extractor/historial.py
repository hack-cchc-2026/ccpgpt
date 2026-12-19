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

Una licitación tarda ~4,6 s (tres consultas, una por segundo y dominio): Castro (231) son ~18
minutos y el MOP (6.135), horas. Por eso lo descarga un hilo de fondo y cada llamada informa el
avance; la caché en disco hace que nada se baje dos veces y que se retome tras reiniciar.
"""
import json
import threading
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
SEGUNDOS_POR_LICITACION = 4.6     # medido; solo para estimar cuánto falta
ARCHIVO = "historial.json"
VERSION = 2                       # sube al cambiar registro_de_foto: se rehace desde la foto local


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
        "n_oferentes": adj.get("n_oferentes"),
        "reclamos_pago_12m": foto.get("reclamos_pago_12m"),
        "criterios": [{"nombre": c.get("nombre"), "ponderacion_pct": c.get("ponderacion_pct")}
                      for c in foto.get("criterios_evaluacion", [])],
        "garantias": sorted({g.get("tipo") for g in foto.get("garantias", []) if g.get("tipo")}),
        "fuentes": fuentes,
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
    return _rehacer_local(dir_cache, codigo) or reg


def _escribir(dir_cache: Path, codigo: str, reg: dict) -> None:
    d = Path(dir_cache) / codigo
    d.mkdir(parents=True, exist_ok=True)
    foto_mp._escribir_atomico(d / ARCHIVO, json.dumps(reg, ensure_ascii=False, indent=1).encode("utf-8"))


def historial_de(codigo: str, dir_cache: Path, obtener=get, hoy: date | None = None) -> dict:
    """Baja (o toma de la caché) el registro de una licitación. ErrorRed si no hay conexión."""
    hoy = hoy or date.today()
    reg = registro_al_dia(dir_cache, codigo, hoy)
    if reg is not None:
        return reg
    try:
        f = foto_mp.extraer(codigo, Path(dir_cache), obtener=obtener, hoy=hoy)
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
    # foto y los JSON de OCDS quedan; la ficha se vuelve a bajar si alguien la necesita.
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


def avance_historial(codigos: list[str], dir_cache: Path, hoy: date) -> dict:
    hechos = errores = 0
    for c in codigos:
        r = leer_registro(dir_cache, c)
        if vigente(r, hoy):
            hechos += 1
            errores += bool(r.get("error"))
    pendientes = len(codigos) - hechos
    return {"total": len(codigos), "listas": hechos - errores, "con_error": errores,
            "pendientes": pendientes, "completo": pendientes == 0,
            "minutos_restantes": round(pendientes * SEGUNDOS_POR_LICITACION / 60, 1)}


class Descargador:
    """Un hilo de fondo que baja el historial de un trabajo (un cliente) a la vez.

    Pedir otro cliente cambia el trabajo; lo ya bajado del anterior queda en la caché. Sin
    SQLite: solo escribe archivos de la caché, uno por licitación, de forma atómica."""

    def __init__(self, dir_cache: Path, obtener=get, hoy=date.today):
        self.dir_cache, self.obtener, self.hoy = Path(dir_cache), obtener, hoy
        self._candado = threading.Lock()
        self._clave, self._cola, self._hilo = None, [], None
        self.error: str | None = None

    def pedir(self, clave: str, pendientes: list[str]) -> None:
        """Pone a bajar `pendientes` (los que no están en la caché) si no se está haciendo ya."""
        with self._candado:
            vivo = self._hilo is not None and self._hilo.is_alive()
            if clave != self._clave or not vivo:
                self._clave, self._cola, self.error = clave, list(pendientes), None
            if not vivo and self._cola:
                self._hilo = threading.Thread(target=self._trabajar, name="historial-cliente", daemon=True)
                self._hilo.start()

    def activo(self, clave: str) -> bool:
        return self._clave == clave and self._hilo is not None and self._hilo.is_alive()

    def esperar(self, segundos: float) -> None:
        if self._hilo is not None:
            self._hilo.join(segundos)

    def _trabajar(self) -> None:
        fallas = 0
        while True:
            with self._candado:
                if not self._cola:
                    return
                codigo = self._cola.pop(0)
            try:
                historial_de(codigo, self.dir_cache, obtener=self.obtener, hoy=self.hoy())
                fallas = 0
            except ErrorRed as e:
                fallas += 1
                if fallas >= MAX_FALLAS_SEGUIDAS:
                    with self._candado:
                        self.error = str(e)
                        self._cola = []
                    return
                time.sleep(min(30, 2 ** fallas))
            except Exception as e:  # noqa: BLE001 — una página rara no para el resto
                _escribir(self.dir_cache, codigo, {"codigo": codigo, "error": f"{type(e).__name__}: {e}",
                                                   "fecha_descarga": self.hoy().isoformat()})
