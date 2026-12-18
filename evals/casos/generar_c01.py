"""Genera el caso sintético C01: foto local de una licitación de obra con 3 defectos del
módulo C y 2 casi defectos que el agente NO debe marcar.

Todo es inventado: mandante, código, montos y textos. Sin RUT ni nombres de personas.
Uso: .venv/bin/python evals/casos/generar_c01.py
"""
import csv
import hashlib
import json
from pathlib import Path

import pymupdf

RAIZ = Path(__file__).resolve().parent
FOTO = RAIZ / "C01" / "foto"
VERDAD = RAIZ.parent / "verdad" / "C01.json"

RELLENO = ("El contratista deberá cumplir con las normas de seguridad vigentes y mantener la "
           "faena limpia y ordenada durante toda la ejecución de la obra. ")

BASES = [
    "BASES ADMINISTRATIVAS\nLicitación pública 9999-1-LP26\nMejoramiento de puente "
    "y accesos, ruta sintética S-10\nMandante: Dirección Regional de Obras Sintética\n\n"
    "1. OBJETO\nLa presente licitación tiene por objeto contratar la ejecución de las obras "
    "de mejoramiento del puente Estero Sintético y sus accesos.",
    "2. MODALIDAD DE CONTRATACIÓN\nEl contrato será a serie de precios unitarios. El "
    "presupuesto oficial estimado es de $450.000.000, impuestos incluidos.\n\n"
    "3. PLAZO\nEl plazo de ejecución de la obra es de 180 días corridos contados desde la "
    "entrega de terreno.",
    "4. GARANTÍAS\nGarantía de seriedad de la oferta: 1% del presupuesto oficial.\n"
    "Garantía de fiel cumplimiento: 5% del monto del contrato.\n\n" + RELLENO * 3,
    "5. DOCUMENTOS DE LA LICITACIÓN\nForman parte de la licitación las presentes bases, "
    "las especificaciones técnicas ET-01, el itemizado oficial IT-01 y las láminas LA-01. "
    "En caso de discrepancia prevalecen las especificaciones técnicas sobre el itemizado.\n\n"
    + RELLENO * 2,
]

EETT = [
    "ESPECIFICACIONES TÉCNICAS ET-01\nMejoramiento de puente y accesos, ruta sintética S-10"
    "\n\n1. GENERALIDADES\n1.1 Instalación de faenas. Global, incluye oficina de inspección "
    "y bodega.\n" + RELLENO * 4,
    "2. MOVIMIENTO DE TIERRAS\n2.1 Excavación en terreno común. Se excavará hasta el sello "
    "de fundación indicado en las láminas, estimado en 320 m3.\n"
    "2.4 Relleno estructural compactado. El volumen de relleno estructural para la partida "
    "2.4 es de 85,5 m3, compactado al 95% del Proctor modificado.\n\n" + RELLENO * 2,
    "3. PAVIMENTOS\n3.1 Pavimento de hormigón en accesos. Se ejecutarán 450 m² de pavimento "
    "de hormigón de 18 cm de espesor sobre base granular.\n\n" + RELLENO * 3,
    "4. ESTRUCTURA DEL PUENTE\n4.1 Moldajes. Se usarán moldajes metálicos o de madera "
    "contrachapada, 380 m2.\n\n" + RELLENO * 3,
    "4.2 HORMIGONES\nLa losa del tablero se construirá en hormigón armado. La losa tendrá un "
    "espesor de 20 cm en toda su extensión.\n\n" + RELLENO * 2,
    "4.2.1 Hormigón G25 losa de tablero. El volumen total de hormigón G25 para la partida "
    "4.2.1 es de 150 m3, incluido el hormigón de pasillos.\n4.2.2 Hormigón G30 vigas. "
    "Volumen de 60 m3.\n\n" + RELLENO * 2,
    "5. ACERO Y ELEMENTOS METÁLICOS\n5.1 Acero de refuerzo A630-420H. 18.000 kg.\n"
    "5.3 Malla ACMA C-139 en losa de aproximación. Se colocará malla electrosoldada ACMA "
    "C-139 en 120 m² de losa de aproximación, con traslapo mínimo de dos cuadrículas.\n\n"
    + RELLENO * 2,
    "6. OBRAS FINALES\n6.1 Barandas metálicas. 80 m.\n6.2 Aseo y retiro de faenas. Global."
    "\n\n" + RELLENO * 3,
]

LAMINAS = [
    "LÁMINA LA-01 HOJA 1 DE 2\nPLANTA GENERAL PUENTE ESTERO SINTÉTICO\nEscala 1:200\n"
    "Longitud total del puente: 24 m. Ancho de calzada: 7 m.",
    "LÁMINA LA-01 HOJA 2 DE 2\nCORTE TRANSVERSAL TABLERO\nEscala 1:50\nEspesor de losa: "
    "15 cm. Hormigón G25. Recubrimiento 3 cm.",
]

ITEMIZADO = [
    # codigo, descripcion, unidad, cantidad, precio_unitario
    ("1", "OBRAS PREVIAS", "", "", ""),
    ("1.1", "Instalación de faenas", "gl", "1", "12000000"),
    ("2", "MOVIMIENTO DE TIERRAS", "", "", ""),
    ("2.1", "Excavación en terreno común", "m3", "320", "9500"),
    ("2.4", "Relleno estructural compactado", "m3", "85.50", "28000"),
    ("3", "PAVIMENTOS", "", "", ""),
    ("3.1", "Pavimento de hormigón en accesos", "m2", "450", "52000"),
    ("4", "ESTRUCTURA DEL PUENTE", "", "", ""),
    ("4.1", "Moldajes", "m2", "380", "18500"),
    ("4.2.1", "Hormigón G25 losa de tablero", "m3", "120", "310000"),
    ("4.2.2", "Hormigón G30 vigas", "m3", "60", "345000"),
    ("5", "ACERO", "", "", ""),
    ("5.1", "Acero de refuerzo A630-420H", "kg", "18000", "1650"),
    ("6", "OBRAS FINALES", "", "", ""),
    ("6.1", "Barandas metálicas", "m", "80", "95000"),
    ("6.2", "Aseo y retiro de faenas", "gl", "1", "3500000"),
]

VERDAD_C01 = {
    "caso": "C01",
    "particion": "desarrollo",
    "modo": "mandante",
    "defectos": [
        {"id": "D1", "modulo": "C", "tipo": "inconsistencia_itemizado_eett",
         "ubicaciones": [{"doc_id": "ET-01", "pagina": 6}, {"doc_id": "IT-01", "pagina": 4}],
         "clave": "4.2.1", "dificultad": "media",
         "nota": "Itemizado 120 m3 contra EETT 150 m3, en documentos y páginas lejanas."},
        {"id": "D2", "modulo": "C", "tipo": "inconsistencia_itemizado_eett",
         "ubicaciones": [{"doc_id": "ET-01", "pagina": 7}],
         "clave": "5.3", "dificultad": "media",
         "nota": "La partida 5.3 Malla ACMA está en las EETT y no en el itemizado."},
        {"id": "D3", "modulo": "C", "tipo": "inconsistencia_laminas",
         "ubicaciones": [{"doc_id": "LA-01", "pagina": 2}, {"doc_id": "ET-01", "pagina": 5}],
         "clave": "espesor", "dificultad": "dificil",
         "nota": "Lámina: losa de 15 cm. EETT: losa de 20 cm."},
    ],
    "casi_defectos": [
        {"id": "N1", "clave": "m²", "ubicaciones": [{"doc_id": "ET-01", "pagina": 3}],
         "nota": "Partida 3.1: m2 en el itemizado y m² en las EETT, 450 en ambos."},
        {"id": "N2", "clave": "85,5", "ubicaciones": [{"doc_id": "ET-01", "pagina": 2}],
         "nota": "Partida 2.4: 85,5 contra 85.50 m3, misma cantidad con otro formato."},
        {"id": "N3", "clave": "18.000", "ubicaciones": [{"doc_id": "ET-01", "pagina": 7}],
         "nota": "Partida 5.1: 18.000 contra 18000 kg, misma cantidad."},
    ],
}


def _pdf(paginas: list[str], ruta: Path):
    doc = pymupdf.open()
    for texto in paginas:
        pag = doc.new_page(width=595, height=842)
        pag.insert_textbox(pymupdf.Rect(50, 50, 545, 800), texto, fontsize=10, fontname="helv")
    doc.set_metadata({})                       # sin fechas: el PDF sale igual cada vez
    doc.save(ruta, garbage=4, deflate=True, no_new_id=True)


def main():
    FOTO.mkdir(parents=True, exist_ok=True)
    _pdf(BASES, FOTO / "BA-01.pdf")
    _pdf(EETT, FOTO / "ET-01.pdf")
    _pdf(LAMINAS, FOTO / "LA-01.pdf")
    with open(FOTO / "IT-01.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["codigo", "descripcion", "unidad", "cantidad", "precio_unitario"])
        w.writerows(ITEMIZADO)

    documentos = []
    for nombre, tipo in [("BA-01.pdf", "bases_administrativas"), ("ET-01.pdf", "eett"),
                         ("IT-01.csv", "itemizado"), ("LA-01.pdf", "laminas")]:
        sha = hashlib.sha256((FOTO / nombre).read_bytes()).hexdigest()
        documentos.append({"doc_id": nombre.split(".")[0], "archivo": nombre, "tipo": tipo,
                           "sha256": sha})
    licitacion = {
        "codigo": "9999-1-LP26", "fuente": "sintético", "fecha_descarga": "2026-12-18",
        "nombre": "Mejoramiento de puente y accesos, ruta sintética S-10",
        "mandante": "Dirección Regional de Obras Sintética", "tipo_mandante": "MOP",
        "tipo_licitacion": "LP", "monto_estimado_clp": 450000000,
        "fechas": {"publicacion": "2026-12-01", "cierre_foro": "2026-12-15",
                   "cierre_ofertas": "2027-01-05"},
        "documentos": documentos,
    }
    (FOTO / "licitacion.json").write_text(json.dumps(licitacion, ensure_ascii=False, indent=1))
    VERDAD.parent.mkdir(parents=True, exist_ok=True)
    VERDAD.write_text(json.dumps(VERDAD_C01, ensure_ascii=False, indent=1))
    print(f"Caso C01 en {FOTO}")


if __name__ == "__main__":
    main()
