"""Adjuntos con persona en el ciclo: sin red ni navegador (reloj y navegador falsos)."""
import json
import zipfile
from pathlib import Path

import pytest

from extractor import adjuntos as adj
from tests.test_extractor import FIX, HOY, falso_get
from extractor.foto import extraer


class Reloj:
    """Reloj falso: sleep avanza el tiempo y deja caer archivos según un guion."""
    def __init__(self, carpeta: Path, guion: dict[float, list[tuple[str, bytes]]]):
        self.t, self.carpeta, self.guion = 0.0, carpeta, dict(guion)

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s
        for momento in [m for m in self.guion if m <= self.t]:
            for nombre, datos in self.guion.pop(momento):
                if datos is None:                       # Chrome renombra el parcial al terminar
                    (self.carpeta / nombre).unlink()
                else:
                    (self.carpeta / nombre).write_bytes(datos)


@pytest.fixture
def foto(tmp_path):
    fotos = tmp_path / "fotos"
    extraer("6-36-LP26", fotos, obtener=falso_get, hoy=HOY)
    return fotos


def test_url_listado_sale_del_icono_de_la_ficha():
    url = adj.url_listado((FIX / "6-36-LP26_ficha.html").read_text(encoding="utf-8"))
    assert url.startswith(adj.BASE_ANEXOS + "ViewAttachment.aspx?enc=")
    assert "'" not in url and "&#39;" not in url
    assert adj.url_listado("<html>sin icono</html>") is None


@pytest.mark.parametrize("nombre,tipo", [
    ("BASES_TÉCNICAS_AFTO_CALZADAS_SURv2.pdf", "eett"),
    ("Especificaciones Técnicas.pdf", "eett"),
    ("BASES ADMINISTRATIVAS ESPECIALES.pdf", "bases_administrativas"),
    ("Itemizado oficial.csv", "itemizado"),
    ("Lámina 1 de 3.pdf", "laminas"),
    ("RESOLUCIÓN_EX_N°_319_-_16.12.2026.pdf", "otro"),
])
def test_clasificar_por_nombre(nombre, tipo):
    assert adj.clasificar(nombre) == tipo


def test_esperar_ignora_parciales_y_corta_tras_quietud(tmp_path):
    (tmp_path / "viejo.pdf").write_bytes(b"x")
    antes = adj._foto_actual(tmp_path)
    reloj = Reloj(tmp_path, {3: [("a.pdf.crdownload", b"..")],
                             6: [("a.pdf.crdownload", None), ("a.pdf", b"%PDF-a")], 9: [("b.pdf", b"%PDF-b")]})
    avisos = []
    nuevos = adj.esperar_descargas(tmp_path, antes, timeout_s=600, quieto_s=20, reloj=reloj,
                                   avisar=lambda p: avisos.append(p.name))
    nombres = [p.name for p in nuevos]
    assert "viejo.pdf" not in nombres and "a.pdf" in nombres and "b.pdf" in nombres
    assert not any(n.endswith(".crdownload") for n in avisos)
    assert 29 <= reloj.t < 40                    # 20 s quieto después de la última llegada


def test_esperar_sin_descargas_termina_en_timeout(tmp_path):
    reloj = Reloj(tmp_path, {})
    assert adj.esperar_descargas(tmp_path, {}, timeout_s=30, reloj=reloj) == []
    assert reloj.t >= 30


def test_zip_sin_rutas_y_extensiones_no_leibles_quedan_omitidas(foto, tmp_path):
    """Entra lo que la ingesta sabe leer (.pdf, .docx, itemizado .csv/.xlsx); el resto se omite."""
    z = tmp_path / "descarga.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../../fuera/Bases Técnicas.pdf", b"%PDF-1.4 eett")
        f.writestr("carpeta/ANEXOS.docx", b"docx")
        f.writestr("Itemizado.csv", "partida;cantidad\n1;2\n")
        f.writestr("Presupuesto Itemizado.xlsx", b"xlsx")
        f.writestr("Itemizado antiguo.xls", b"xls")
        f.writestr("Plano general.dwg", b"dwg")
    r = adj.importar("6-36-LP26", [z], foto)
    tipos = sorted(d["tipo"] for d in r["registrados"])
    assert tipos == ["eett", "itemizado", "itemizado", "otro"]
    assert sorted(o["archivo"] for o in r["omitidos"]) == ["Itemizado antiguo.xls",
                                                          "Plano general.dwg"]
    xls_om = next(o for o in r["omitidos"] if o["archivo"] == "Itemizado antiguo.xls")
    assert ".xlsx" in xls_om["motivo"]
    assert not (tmp_path / "fuera").exists()
    doc = json.loads((foto / "6-36-LP26" / "licitacion.json").read_text())
    assert {d["origen"] for d in doc["documentos"]} == {"descarga_humana_captcha"}
    assert doc["adjuntos"]["estado"] == "registrados"


def test_zip_demasiado_grande_no_se_abre(foto, tmp_path, monkeypatch):
    monkeypatch.setattr(adj, "MAX_BYTES_ZIP", 10)
    z = tmp_path / "grande.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Bases Técnicas.pdf", b"%PDF-" + b"0" * 100)
    r = adj.importar("6-36-LP26", [z], foto)
    assert r["registrados"] == [] and r["omitidos"][0]["motivo"] == "zip demasiado grande"


def test_abrir_listado_no_usa_red_y_abre_mercadopublico(foto):
    abiertas = []
    url = adj.abrir_listado(foto / "6-36-LP26", abrir=abiertas.append)
    assert abiertas == [url] and url.startswith("https://www.mercadopublico.cl/")
    adj.abrir_listado(foto / "6-36-LP26", abrir=abiertas.append, guia=True)
    assert abiertas[-1].startswith("file://") and abiertas[-1].endswith("guia_adjuntos.html")


def test_zip_corrupto_no_aborta_la_importacion(tmp_path):
    """A08-13: el zip dañado queda en omitidos y el resto se registra."""
    from extractor.adjuntos import _desde_zip
    malo = tmp_path / "malo.zip"
    malo.write_bytes(b"NO_ZIP")
    sacados, omitidos = _desde_zip(malo, tmp_path)
    assert sacados == [] and "zip ilegible" in omitidos[0]["motivo"]
