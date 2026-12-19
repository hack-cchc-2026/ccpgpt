"""Ficha pública de la licitación en mercadopublico.cl (DetailsAcquisition.aspx).

No pide login, ticket ni CAPTCHA, y trae lo que la API OCDS no tiene: criterios de
evaluación con su ponderación, garantías, requisitos de la oferta, cláusulas, todas las
fechas del cronograma y los reclamos por pago atrasado del organismo.

La ficha es HTML de ASP.NET con un id por campo. El lector toma los pares
«lblFichaNTituloX → lblFichaNX» de forma genérica, así los campos nuevos o propios del
MOP entran sin tocar código, y mapea a nombres normalizados los que el harness usa.
Los nombres, correos y teléfonos de funcionarios se descartan aquí, antes de guardar.
"""
import re
from html.parser import HTMLParser

from extractor.normalizar import (EMAIL, codigo_moneda, entero, fecha_iso,
                                  numero_decimal, porcentaje, texto)

URL = "https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idlicitacion={}"
VACIOS = {"br", "img", "input", "meta", "link", "hr", "area", "base", "col", "source", "wbr"}
PERSONAL = re.compile(r"Responsable|Email|Mail|Fono|Telefono|Contacto|RUT$")

# Sufijo del id en la ficha -> campo normalizado (secciones 1, 2 y 7).
CAMPOS = {
    "Nombre": "nombre", "Estado": "estado", "Descripcion": "descripcion",
    "Tipo": "tipo_texto", "Convocatoria": "convocatoria", "Moneda": "moneda",
    "Etapas": "etapas_apertura", "TR": "toma_razon", "Publicidad": "publicidad_ofertas",
    "TipoMOP": "ambito", "NumeroContratoMOP": "codigo_safi",
    "TipoContratacionMOP": "tipo_contratacion", "FuenteFinanciamientoMOP": "financiamiento",
    "TipoGastosMOP": "tipo_gasto", "PresupuestoMOP": "monto_estimado_texto",
    "Razon": "mandante", "Unidad": "unidad_compra",
    "Comuna": "comuna", "Region": "region", "Estimacion": "estimacion_base",
    "Financiamiento": "financiamiento", "MontoEstimado": "monto_estimado_texto",
    "ContratoRenovacion": "contrato_renovacion", "Observacion": "observaciones_monto",
    "Plazos": "plazos_pago", "Opciones": "opciones_pago", "Subcontratacion": "subcontratacion",
}
# Sección 3: etapas y plazos.
FECHAS = {
    "Publicacion": "publicacion", "Inicio": "inicio_preguntas", "Fin": "cierre_foro",
    "PublicacionRespuestas": "respuestas", "Cierre": "cierre_ofertas",
    "ActoAperturaTecnica": "apertura_tecnica", "ActoAperturaEconomica": "apertura_economica",
    "Adjudicacion": "adjudicacion", "FirmaContrato": "firma_contrato",
}


class _TextoPorId(HTMLParser):
    """Junta el texto visible de cada elemento con id (incluye el de sus hijos)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila: list[list] = []
        self.textos: dict[str, str] = {}
        self._oculto = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._oculto += 1
        if tag in VACIOS:
            if tag == "br":
                self.handle_data("\n")
            return
        self.pila.append([tag, dict(attrs).get("id"), []])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._oculto = max(0, self._oculto - 1)
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i][0] == tag:
                for _, id_, buf in self.pila[i:]:
                    if id_ and id_ not in self.textos:
                        self.textos[id_] = "".join(buf)
                del self.pila[i:]
                return

    def handle_data(self, data):
        if self._oculto:
            return
        for _, id_, buf in self.pila:
            if id_:
                buf.append(data)


def _filas(textos: dict, grilla: str, columnas: dict) -> list[dict]:
    """Lee una grilla ASP.NET (grvX_ctl02_lblY, grvX_ctl03_lblY...) como lista de dicts."""
    filas: dict[int, dict] = {}
    patron = re.compile(rf"{grilla}_ctl(\d+)_(\w+)$")
    for id_, valor in textos.items():
        m = patron.search(id_)
        if m and m.group(2) in columnas:
            filas.setdefault(int(m.group(1)), {})[columnas[m.group(2)]] = texto(valor)
    return [filas[k] for k in sorted(filas)]


def leer(html: str, codigo: str) -> dict | None:
    """Devuelve la ficha normalizada, o None si la página no es la ficha de ese código."""
    p = _TextoPorId()
    p.feed(html)
    t = {k: v for k, v in p.textos.items()}
    if texto(t.get("lblNumLicitacion")) != codigo:
        return None

    campos, ficha, fechas = [], {}, {}
    for id_ in t:
        m = re.fullmatch(r"lblFicha(\d+)Titulo(\w+)", id_)
        if not m:
            continue
        seccion, sufijo = int(m.group(1)), m.group(2)
        valor = texto(t.get(f"lblFicha{seccion}{sufijo}") or t.get(f"lnkFicha{seccion}{sufijo}"))
        etiqueta = texto(t[id_])
        if PERSONAL.search(sufijo) or (valor and EMAIL.search(valor)):
            continue                                    # datos de funcionarios: no se guardan
        campos.append({"seccion": seccion, "etiqueta": (etiqueta or "").rstrip(":"),
                       "valor": valor})
        if seccion == 3 and sufijo in FECHAS:
            fecha = fecha_iso(valor)
            destino_fecha = FECHAS[sufijo]
            if destino_fecha not in fechas or (fechas[destino_fecha] is None and fecha is not None):
                fechas[destino_fecha] = fecha
        elif seccion != 3 and sufijo in CAMPOS:
            destino = CAMPOS[sufijo]
            if destino not in ficha or (ficha[destino] is None and valor is not None):
                ficha[destino] = valor

    otras = _filas(t, "grvFechasUsuario", {"lblFicha3TituloFechaUsuario": "nombre",
                                           "lblFicha3FechaUsuario": "fecha"})
    garantias = _filas(t, "grvGarantias", {
        "lblFicha8TituloTipoGarantia": "tipo", "lblFicha8Beneficiario": "beneficiario",
        "lblFicha8FechaVencimiento": "vencimiento", "lblFicha8Monto": "monto",
        "lblFicha8TipoMoneda": "unidad", "lblFicha8Descripcion": "descripcion",
        "lblFicha8Glosa": "glosa", "lblFicha8Restitucion": "restitucion"})
    for g in garantias:
        g["vencimiento"] = fecha_iso(g.get("vencimiento"))
    criterios = _filas(t, "grvCriterios", {"lblNombreCriterio": "nombre",
                                           "lblObservaciones": "observaciones",
                                           "lblPonderacion": "ponderacion"})
    for c in criterios:
        c["ponderacion_pct"] = porcentaje(c.pop("ponderacion", None))

    if not ficha.get("estado"):     # la ficha de una adjudicada muestra el estado solo como ícono
        icono = re.search(r'id="imgEstado"[^>]*iconos_estados/(\w+)\.', html)
        ficha["estado"] = icono.group(1).replace("_", " ").capitalize() if icono else None

    monto_original = numero_decimal(ficha.get("monto_estimado_texto"))
    moneda_cod = codigo_moneda(ficha.get("moneda"))
    monto_clp = (round(monto_original)
                 if monto_original is not None and moneda_cod in (None, "CLP") else None)

    return {
        **{k: v for k, v in ficha.items() if k != "monto_estimado_texto"},
        "codigo": codigo,
        "nombre": texto(t.get("lblNombreLicitacion")) or ficha.get("nombre"),
        "moneda_codigo": moneda_cod,
        "monto_estimado_original": monto_original,
        "monto_estimado_clp": monto_clp,
        "fechas": fechas,
        "fechas_otras": [{"nombre": o.get("nombre"), "fecha": fecha_iso(o.get("fecha"))}
                         for o in otras],
        "items": _filas(t, "grvProducto", {"lblProducto": "producto", "lblCantidad": "cantidad",
                                           "lblUnidad": "unidad", "lblCategoria": "codigo_onu",
                                           "lblDescripcion": "descripcion"}),
        "criterios_evaluacion": criterios,
        "garantias": garantias,
        "requisitos_oferta": {
            nombre: [f["descripcion"] for f in _filas(t, grilla, {"lblDescripcion": "descripcion"})
                     if f.get("descripcion")]
            for nombre, grilla in (("administrativos", "grvAdministrativo"),
                                   ("tecnicos", "grvTecnico"), ("economicos", "grvEconomico"))},
        "clausulas": _filas(t, "grvRequerimientosTecnicos", {"lblTitulo": "titulo",
                                                             "lblDescripcion": "descripcion"}),
        "readjudicacion": texto(t.get("lblFichaReadjudicacion")),
        "reclamos_pago_12m": entero(t.get("lblFicha2Reclamo")),
        "demandas_tdcp": texto(t.get("lblMensajeDemandasGeneral")),
        "campos": campos,
    }
