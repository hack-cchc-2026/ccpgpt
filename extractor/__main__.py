"""CLI del extractor (la única pieza con red).

  python -m extractor extraer 6-36-LP26 5048-94-O126        # una foto por código
  python -m extractor adjuntar 6-36-LP26 ~/Descargas/bases.pdf --tipo bases_administrativas
  python -m extractor adjuntos 6-36-LP26     # abre el listado, tú pasas el CAPTCHA, importa solo

Con varios códigos los consulta de a uno y al final imprime cuántos salieron completos,
la latencia y las fallas por fuente: sirve como benchmark del extractor.
"""
import argparse
import json
import os
import statistics
import sys
from pathlib import Path

from extractor import adjuntos as adj
from extractor import carpeta
from extractor.foto import TIPOS_DOC, ErrorExtraccion, adjuntar, extraer

# Misma carpeta que usa el conector MCP: CCPGPT_FOTOS, la carpeta de licitaciones que eligió la
# persona (herramienta carpeta_licitaciones) o fotos/ del repo.
DIR_FOTOS = carpeta.principal()


def _resumen(foto: dict) -> str:
    estados = ", ".join(f"{f['fuente']}={f['estado']}" for f in foto["fuentes"])
    monto = foto["monto_estimado_clp"]
    return (f"{foto['codigo']}: {foto['nombre']}\n"
            f"  mandante {foto['tipo_mandante']} · {foto['tipo_licitacion']} · estado "
            f"{foto['estado']} · monto {monto if monto is not None else 'no publicado'}\n"
            f"  criterios {len(foto['criterios_evaluacion'])} · garantías "
            f"{len(foto['garantias'])} · discrepancias {len(foto['discrepancias'])} · "
            f"{foto['tiempo_extraccion_ms']} ms\n  fuentes: {estados}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m extractor")
    sub = ap.add_subparsers(dest="orden", required=True)
    ex = sub.add_parser("extraer", help="Baja ficha y OCDS y escribe fotos/<codigo>/")
    ex.add_argument("codigos", nargs="+")
    ex.add_argument("--dir", type=Path, default=DIR_FOTOS)
    ex.add_argument("--json", action="store_true", help="Imprime el resumen del lote en JSON")
    ad = sub.add_parser("adjuntar", help="Registra un adjunto bajado a mano")
    ad.add_argument("codigo")
    ad.add_argument("archivo", type=Path)
    ad.add_argument("--tipo", required=True, choices=sorted(TIPOS_DOC))
    ad.add_argument("--dir", type=Path, default=DIR_FOTOS)
    ah = sub.add_parser("adjuntos", help="Abre el listado de anexos y registra lo que descargues")
    ah.add_argument("codigo")
    ah.add_argument("--descargas", type=Path, default=Path.home() / "Downloads")
    ah.add_argument("--timeout", type=int, default=1800, help="Segundos de espera (30 min)")
    ah.add_argument("--desde", type=float, default=None,
                    help="Epoch: las descargas de Mercado Público llegadas desde entonces cuentan como nuevas "
                         "(para un segundo intento cuando la primera espera ya había terminado)")
    ah.add_argument("--archivos", type=Path, nargs="+",
                    help="Importa estos archivos ya descargados, sin abrir ni esperar")
    ah.add_argument("--dir", type=Path, default=DIR_FOTOS)
    ah.add_argument("--guia", action="store_true",
                    help="Abre una guía con dibujo (para quien no tiene la extensión)")
    mk = sub.add_parser("mercado", help="Trae indicadores macro, INE IPMIC y comparables adjudicados recientes")
    mk.add_argument("--refrescar-ine", action="store_true", help="Descarga último CSV IPMIC desde ine.gob.cl")
    mk.add_argument("--region", help="Región para buscar comparables adjudicados")
    mk.add_argument("--comprador", help="Organismo comprador para comparables (ej. vialidad, serviu)")
    mk.add_argument("--tipo", help="Tipo de licitación (ej. O1, LP, LQ, LR)")
    mk.add_argument("--comparables", type=int, default=5, help="Cantidad de comparables recientes (default 5)")
    mk.add_argument("--sin-comparables", action="store_true", help="Solo macro + INE IPMIC, sin consultar MP")
    mk.add_argument("--meses", type=int, default=12, help="Ventana de meses hacia atrás para comparables")
    a = ap.parse_args(argv)

    if a.orden == "mercado":
        from extractor.mercado import consultar_mercado
        res = consultar_mercado(
            region=a.region,
            comprador=a.comprador,
            tipo=a.tipo,
            refrescar_ine=a.refrescar_ine,
            incluir_comparables=not a.sin_comparables,
            max_comparables=a.comparables,
            meses_atras=a.meses,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if a.orden == "adjuntos":
        codigo = a.codigo.strip().upper()

        def registrar(archivos) -> bool:
            try:
                r = adj.importar(codigo, archivos, a.dir)
            except (FileNotFoundError, ValueError) as e:
                print(f"No se pudo importar: {e}", file=sys.stderr)
                return False
            for d in r["registrados"]:
                print(f"  {d['doc_id']}  {d['tipo']:<22} {d['nombre_original']}")
            for o in r["omitidos"]:
                print(f"  omitido  {o['archivo']}: {o['motivo']}")
            for aviso in r.get("avisos", []):
                print(f"  ojo: {aviso}")
            return True

        if a.archivos:
            return 0 if registrar(a.archivos) else 1
        antes = adj._foto_actual(a.descargas)
        if a.desde:
            antes = adj.sin_recientes(antes, a.desde)
        adj.abrir_listado(a.dir / codigo, guia=a.guia)
        print(adj.INSTRUCCIONES.format(codigo=codigo, descargas=a.descargas, quieto=20, minutos=a.timeout // 60,
                                       timeout=a.timeout), flush=True)
        guia = adj.guia_texto(a.dir / codigo)
        if guia:
            print(guia, flush=True)
        nuevos = adj.esperar_descargas(a.descargas, antes, a.timeout,
                                       avisar=lambda p: print(f"  llegó {p.name}", flush=True))
        if not nuevos:
            print("No llegó ninguna descarga. Si la bajas más tarde, pulsa «Traer las bases» otra vez: "
                  "tomo lo que haya llegado desde este intento.")
            return 1
        # Mercado Público baja hasta ~20 MB por vez: la extensión reparte los documentos en tandas, y
        # cada tanda pide escribir otro código. Se registra cada tanda y se sigue atento a la siguiente.
        while nuevos:
            if not registrar(nuevos):
                return 1
            antes = adj._foto_actual(a.descargas)
            print(f"Si te queda otra tanda, bájala ahora: sigo atento {adj.ESPERA_TANDA_S // 60} minutos.", flush=True)
            nuevos = adj.esperar_descargas(a.descargas, antes, adj.ESPERA_TANDA_S,
                                           avisar=lambda p: print(f"  llegó {p.name}", flush=True))
        print("Listo.")
        return 0

    if a.orden == "adjuntar":
        try:
            doc = adjuntar(a.codigo, a.archivo, a.tipo, a.dir)
        except (FileNotFoundError, ValueError) as e:
            print(f"No se pudo adjuntar: {e}", file=sys.stderr)
            return 1
        print(f"{doc['doc_id']} registrado ({doc['sha256'][:12]}…) en {a.dir / a.codigo.upper()}")
        return 0

    tiempos, fallas, por_fuente = [], [], {}
    for codigo in a.codigos:
        try:
            foto = extraer(codigo, a.dir)
        except (ErrorExtraccion, ValueError) as e:
            fallas.append({"codigo": codigo, "error": str(e)})
            if getattr(e, "sin_conexion", False):
                print(f"{codigo}: error de conexión con Mercado Público (falla de su lado o de la "
                      f"red, no del código). Vuelve a intentar en unos minutos · {e}", file=sys.stderr)
            else:
                print(f"{codigo}: FALLÓ · {e}", file=sys.stderr)
            continue
        tiempos.append(foto["tiempo_extraccion_ms"])
        for f in foto["fuentes"]:
            por_fuente.setdefault(f["fuente"], {}).setdefault(f["estado"], 0)
            por_fuente[f["fuente"]][f["estado"]] += 1
        # Con --json la salida estándar lleva solo el JSON (el resumen va a stderr).
        print(_resumen(foto), file=sys.stderr if a.json else sys.stdout)
    lote = {"pedidos": len(a.codigos), "con_foto": len(tiempos), "fallas": fallas,
            "ms_mediana": statistics.median(tiempos) if tiempos else None,
            "ms_max": max(tiempos) if tiempos else None, "estado_por_fuente": por_fuente}
    if len(a.codigos) > 1 or a.json:
        print(json.dumps(lote, ensure_ascii=False, indent=1) if a.json else
              f"\nLote: {lote['con_foto']}/{lote['pedidos']} con foto · mediana "
              f"{lote['ms_mediana']} ms · fuentes {por_fuente}")
    return 0 if not fallas else 1


if __name__ == "__main__":
    sys.exit(main())
