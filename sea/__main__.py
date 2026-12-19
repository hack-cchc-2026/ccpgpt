"""CLI del extractor del SEIA.

  python -m sea abrir 5157                         # abre la ficha y los documentos en tu navegador
  python -m sea importar 5157 ficha.html docs.html # lee lo que guardaste con Ctrl+S
  python -m sea importar 5157 f.html d.html --bip 20090165   # y lo une a un proyecto del BIP
  python -m sea ver 5157
"""
import argparse
import json
import sys
import webbrowser

from sea import almacen
from sea.red import ErrorSeia
from sea.vinculos import vincular


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sea", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="orden", required=True)
    ab = sub.add_parser("abrir", help="Abre el buscador, o la ficha y documentos de un expediente")
    ab.add_argument("expediente", nargs="?")
    im = sub.add_parser("importar", help="Lee las páginas guardadas desde el navegador")
    im.add_argument("expediente")
    im.add_argument("archivos", nargs="+")
    im.add_argument("--bip", help="código BIP del proyecto al que corresponde")
    for n, h in (("ver", "Muestra un expediente guardado"), ("descargar", "Consulta en línea (requiere SEIA_EN_LINEA=1)")):
        sub.add_parser(n, help=h).add_argument("expediente")
    a = ap.parse_args(argv)
    try:
        if a.orden == "abrir":
            if not a.expediente:
                webbrowser.open(almacen.URL_BUSCADOR)
                print("Busca el proyecto, abre su ficha y copia el número que aparece en id_expediente=.")
                return 0
            ide = almacen.validar_id(a.expediente)
            for u in almacen.urls(ide).values():
                webbrowser.open(u)
            print(f"Guarda las dos páginas con Ctrl+S y luego:\n  python -m sea importar {ide} <ficha.html> <documentos.html>")
            return 0
        if a.orden == "importar":
            e = almacen.importar(a.expediente, a.archivos)
            if a.bip:
                vincular(a.bip, e["id_expediente"])
        elif a.orden == "descargar":
            e = almacen.descargar(a.expediente)
        else:
            e = almacen.leer(a.expediente)
            if e is None:
                raise ErrorSeia(f"El expediente {a.expediente} no está guardado. Usa: python -m sea abrir {a.expediente}")
    except (ErrorSeia, OSError, ValueError) as err:
        print(str(err), file=sys.stderr)
        return 1
    print(json.dumps(e, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
