"""Lee las páginas de un expediente del SEIA: ficha, hitos y documentos. Solo código, sin red.

Sirve igual para el HTML del servidor y para el que guarda el navegador (Ctrl+S).
No guarda el nombre de la persona encargada ni los datos de contacto.
"""
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin

BASE = "https://seia.sea.gob.cl"


def _limpio(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def _iso(dmy: str) -> str | None:
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", dmy or "")
    if not m:
        return None
    dia, mes, anio = int(m[1]), int(m[2]), int(m[3])
    if not (1 <= mes <= 12 and 1 <= dia <= 31):
        return None
    return f"{anio:04d}-{mes:02d}-{dia:02d}"


class _Tablas(HTMLParser):
    """{id de tabla: [[(texto, enlace), ...] por fila]}. Tolera las etiquetas mal cerradas del sitio."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tablas = {}
        self._pila = []  # [[id_tabla, celda_actual | None, url_actual | None], ...]

    def _cerrar(self):
        if self._pila and self._pila[-1][1] is not None:
            tid, celda, url = self._pila[-1]
            self.tablas[tid][-1].append((_limpio("".join(celda)), url))
            self._pila[-1][1] = None
            self._pila[-1][2] = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            tid = a.get("id") or f"sin_id_{len(self.tablas)}"
            if tid in self.tablas:
                tid = f"{tid}_{len(self.tablas)}"
            self.tablas[tid] = []
            self._pila.append([tid, None, None])
        elif self._pila and tag == "tr":
            self._cerrar()
            self.tablas[self._pila[-1][0]].append([])
        elif self._pila and tag == "td" and self.tablas[self._pila[-1][0]]:
            self._cerrar()
            self._pila[-1][1] = []
            self._pila[-1][2] = None
        elif self._pila and self._pila[-1][1] is not None and not self._pila[-1][2]:
            abre = re.search(r"window\.open\(\s*['\"]([^'\"]+)", a.get("onclick") or "")
            url = abre[1] if abre else a.get("href") if tag == "a" else None
            if url and not url.startswith(("#", "javascript")):
                self._pila[-1][2] = urljoin(BASE, url)

    def handle_endtag(self, tag):
        if not self._pila:
            return
        if tag in ("td", "tr"):
            self._cerrar()
        elif tag == "table":
            self._cerrar()
            tid, _, _ = self._pila.pop()
            if self._pila and self._pila[-1][1] is not None:
                for fila in self.tablas[tid]:
                    for texto, url in fila:
                        if texto:
                            self._pila[-1][1].append(" " + texto + " ")
                        if url and not self._pila[-1][2]:
                            self._pila[-1][2] = url

    def handle_data(self, data):
        if self._pila and self._pila[-1][1] is not None:
            self._pila[-1][1].append(data)


def leer_documentos(html: str) -> dict:
    """{hitos: [...], documentos: [...]} desde la pestaña «Expediente de Evaluación»."""
    p = _Tablas()
    p.feed(html)
    p.close()
    hitos = []
    for f in p.tablas.get("documentos_publicados", []):
        if len(f) >= 4:
            hitos.append({"etapa": f[0][0], "detalle": f[1][0] or None, "fecha": _iso(f[2][0]),
                          "resolucion": f[3][0] or None, "url": next((u for _, u in f if u), None)})
    documentos = []
    for f in p.tablas.get("tbldocumentos", []):
        celda = next((i for i, (t, u) in enumerate(f) if u and t), None)
        if celda is None:
            continue
        fecha = next((_iso(t) for t, _ in f[celda + 1:] if _iso(t)), None)
        documentos.append({"nombre": f[celda][0], "fecha": fecha, "url": f[celda][1], "tipo": clasificar(f[celda][0])})
    return {"hitos": hitos, "documentos": documentos}


# El orden importa: «Oficio envío RCA» no es la RCA.
_TIPOS = [("oficio", r"^(oficio|of\.|ord|carta)"), ("rca", r"calificaci[oó]n ambiental|\brca\b"),
          ("icsara", r"icsara|solicitud de aclaraciones"), ("ice", r"informe consolidado de (la )?evaluaci|\bice\b"),
          ("adenda", r"adenda|addendum"), ("suspension", r"suspensi[oó]n"), ("ampliacion_plazo", r"ampliaci[oó]n de plazo"),
          ("admision", r"acoge a tr[aá]mite|admisi"), ("desistimiento", r"desisti"), ("recurso", r"recurso|reclamaci[oó]n"),
          ("estudio", r"^(estudio|declaraci[oó]n) de impacto ambiental")]


def clasificar(nombre: str) -> str:
    n = nombre.lower().strip()
    return next((t for t, p in _TIPOS if re.search(p, n)), "otro")


def leer_ficha(html: str) -> dict:
    """Nombre, forma de presentación, tipo, inversión, estado y descripción."""
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)

    def texto(h):
        return _limpio(unescape(re.sub(r"<[^>]+>", " ", h)))
    campos = {}
    for m in re.finditer(r'<div class="col-md-3 col-sm-12">(.*?)</div>\s*<div class="col-md-9 col-sm-12">(.*?)</div>', html, re.S):
        campos[texto(m[1]).lower()] = texto(m[2])
    forma = re.search(r"Forma de Presentaci[^:<]{1,20}:\s*([^<]+)", html, re.I)
    descripcion = re.search(r'<div class="sg-description-file[^>]*>(.*?)</div>', html, re.S)
    ide = re.search(r"id_expediente=(\d+)", html)

    def campo(prefijo):
        return next((v for k, v in campos.items() if k.startswith(prefijo) and v), None)
    return {"id_expediente": ide[1] if ide else None, "nombre": campo("proyecto"),
            "forma": _limpio(unescape(forma[1])) if forma else None, "tipologia": campo("tipo de proyecto"),
            "inversion": campo("monto de inver"), "estado": campo("estado actual"),
            "descripcion": texto(descripcion[1])[:3000] if descripcion else None}
