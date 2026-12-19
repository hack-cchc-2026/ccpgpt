"""Mide el análisis de documentos sobre una carpeta con PDF o Word: python -m evals.medir_documentos CARPETA [--detalle]

Por documento: tipo detectado, secciones, temas ubicados, y cuánto texto recibe el modelo con docs_temas
en vez del documento completo. Comprueba además que cada fragmento pase la verificación de citas (F4)."""
import json
import sys
import time
from pathlib import Path

from agente.ingesta.docx import paginas_docx
from agente.ingesta.estructura import principales, secciones, tipo_por_contenido
from agente.ingesta.pdf import paginas_pdf
from agente.reglas.temas import ubicar
from agente.verificacion.citas import cita_en_texto


def medir(ruta: Path) -> dict:
    leer = paginas_docx if ruta.suffix.lower() == ".docx" else lambda r: paginas_pdf(r, (None, None))
    paginas = [(p["pagina"], p["texto"]) for p in leer(ruta)]
    t0 = time.perf_counter()
    tipo = tipo_por_contenido(paginas)
    temas = ubicar([{"doc_id": ruta.stem, "tipo": tipo or "otro", "paginas": paginas}], por_tema=2)
    ms = (time.perf_counter() - t0) * 1000
    texto = dict(paginas)
    citas = [(p["pagina"], p["texto"]) for t in temas.values() for p in t["pasajes"]]
    return {"archivo": ruta.name, "paginas": len(paginas), "caracteres": sum(len(t) for _, t in paginas), "tipo": tipo,
            "secciones": len(principales(secciones(paginas), 150)[0]), "ms": round(ms),
            "caracteres_temas": len(json.dumps(temas, ensure_ascii=False)),
            "citas": len(citas), "citas_ok": sum(cita_en_texto(texto[n], c) for n, c in citas), "temas": temas}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    total = entregado = 0
    for ruta in sorted(Path(sys.argv[1]).iterdir()):
        if ruta.suffix.lower() not in (".pdf", ".docx"):
            continue
        try:
            m = medir(ruta)
        except Exception as e:                          # un archivo roto no corta la medición
            print(f"{ruta.name[:32]:32} no se pudo leer: {e}")
            continue
        estados = [t["estado"] for t in m["temas"].values()]
        total, entregado = total + m["caracteres"], entregado + m["caracteres_temas"]
        print(f"{m['archivo'][:32]:32} {m['paginas']:4} pág  {str(m['tipo']):22} {m['secciones']:3} secc  "
              f"{estados.count('encontrado'):2} encontrados {estados.count('solo_mencion'):2} menciones "
              f"{estados.count('no_encontrado'):2} no  {m['caracteres']:7} → {m['caracteres_temas']:6} car  "
              f"citas {m['citas_ok']}/{m['citas']}  {m['ms']} ms")
        if "--detalle" in sys.argv:
            for t, v in m["temas"].items():
                print(f"    {t:27} {v['estado']:13} {list(v['paginas'].values())}")
    if total:
        print(f"Total: {total} → {entregado} caracteres ({100 * entregado / total:.0f}%)")


if __name__ == "__main__":
    main()
