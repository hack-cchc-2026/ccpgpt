"""Ofertas de obras de todos los organismos, una por una, para rehacer la base de competidores.

    python -m extractor.ofertas                    # baja lo que falta o cambió, lo lee y rehace la base
    python -m extractor.ofertas --sin-refrescar    # no pregunta por los meses que ya están

Se puede cortar y repetir: cada mes queda guardado apenas se lee. Lee los mismos CSV mensuales que
``extractor/masivo.py`` (y comparte su carpeta ``crudos/``), pero en otra base, ``ofertas_obras.sqlite``, porque
esta sí guarda el RUT de cada oferente. Queda en ``estado/masivo/``, fuera del repositorio, y nunca debe subirse:
lo publicable es solo ``agente/datos/competidores_mop.json``, que no identifica a personas naturales.
"""
import argparse
import csv
import io
import os
import sqlite3
import sys
import zipfile
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from datetime import date
from pathlib import Path

from agente.datos.construir_competidores import ARCHIVO_OFERTAS, normalizar_rut
from extractor.masivo import FUENTE_CSV, _dia, _estado_csv, _limpio, _monto, _num, archivos_para, ruta_base
from extractor.red import ErrorRed, descargar_archivo

DESDE = "2019-01"
TIPOS_OBRA = ("O1", "O2")       # licitaciones de obras del DS 75 y del DS 236
COLUMNAS = ("CodigoExterno", "Estado", "Tipo", "Obras", "NombreOrganismo", "NombreUnidad", "RegionUnidad", "CodigoMoneda",
            "FechaPublicacion", "FechaAdjudicacion", "VisibilidadMonto", "MontoEstimado", "Codigoitem", "RutProveedor",
            "NombreProveedor", "RazonSocialProveedor", "Nombre de la Oferta", "Estado Oferta", "Moneda de la Oferta", "Valor Total Ofertado",
            "MontoLineaAdjudica", "Oferta seleccionada", "CodigoProveedor")
_DDL = """
CREATE TABLE IF NOT EXISTS licitacion (
  codigo TEXT PRIMARY KEY, periodo TEXT, tipo TEXT, obras INTEGER, estado TEXT, organismo TEXT, unidad TEXT, region TEXT,
  moneda TEXT, publicacion TEXT, adjudicacion TEXT, monto_visible INTEGER, monto_estimado REAL, n_items INTEGER);
CREATE TABLE IF NOT EXISTS oferta (
  codigo TEXT, rut TEXT, nombre TEXT, razon TEXT, valor REAL, moneda TEXT, n_items INTEGER, aceptada INTEGER, seleccionada INTEGER,
  monto_adjudicado REAL, PRIMARY KEY (codigo, rut));
CREATE TABLE IF NOT EXISTS origen (archivo TEXT PRIMARY KEY, modificado TEXT, licitaciones INTEGER, hasta TEXT);
"""


def elegir_oferta(ofertas: dict[str, dict]) -> dict:
    """La oferta de un proveedor en una licitación, con sus ítems sumados.

    Si presentó varias (otro «Nombre de la Oferta»), son alternativas y no se suman, salvo que cada una cubra
    ítems distintos: ahí son partes de una misma oferta. Entre alternativas manda la elegida, luego la aceptada,
    la más completa y la más barata."""
    partes = list(ofertas.values())
    usados = [i for o in partes for i in o]
    if len(usados) == len(set(usados)):
        items = {i: v for o in partes for i, v in o.items()}
    else:
        items = min(partes, key=lambda o: (not any(x["sel"] for x in o.values()), not all(x["ok"] for x in o.values()),
                                           -len(o), sum(x["valor"] or 0 for x in o.values())))
    valores = [x["valor"] for x in items.values()]
    monedas = {x["moneda"] for x in items.values()}
    return {"valor": sum(valores) if all(v and v > 0 for v in valores) and len(monedas) == 1 else None,
            "moneda": min(monedas) if len(monedas) == 1 else None, "n_items": len(items),
            "aceptada": all(x["ok"] for x in items.values()), "seleccionada": any(x["sel"] for x in items.values()),
            "monto_adjudicado": _monto(sum(x["adj"] for x in items.values()))}


def leer_ofertas(ruta_zip: Path) -> tuple[list[tuple], list[tuple], str | None]:
    """(licitaciones, ofertas, última publicación) de obras de un zip mensual."""
    lics: dict[str, tuple] = {}
    items: dict[str, set] = {}
    crudas: dict[tuple[str, str], dict] = {}
    nombres: dict[tuple[str, str], tuple[str, str]] = {}
    hasta = None
    with zipfile.ZipFile(ruta_zip) as z, io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1", newline="") as f:
        lector = csv.reader((linea.replace("\x00", "") for linea in f), delimiter=";")
        cab = next(lector)
        i = {c: n for n, c in enumerate(cab)}
        if faltan := [c for c in COLUMNAS if c not in i]:
            raise ValueError(f"{ruta_zip.name}: el archivo mensual cambió, faltan {faltan}")
        for fila in lector:
            if len(fila) != len(cab):
                continue                       # fila cortada por un separador dentro de un texto
            x = lambda c: fila[i[c]]           # noqa: E731
            if x("FechaPublicacion") > (hasta or ""):
                hasta = _dia(x("FechaPublicacion")) or hasta
            if x("Obras") != "2" and x("Tipo") not in TIPOS_OBRA:
                continue
            codigo, item = x("CodigoExterno"), x("Codigoitem")
            if codigo not in lics:
                estado = _estado_csv(x("Estado"))
                lics[codigo] = (x("Tipo"), int(x("Obras") == "2"), estado, _limpio(x("NombreOrganismo")),
                                _limpio(x("NombreUnidad")), _limpio(x("RegionUnidad")), _limpio(x("CodigoMoneda")),
                                (_dia(x("FechaPublicacion")) or "")[:10] or None,
                                # Antes de adjudicar, esta columna repite la fecha estimada
                                (_dia(x("FechaAdjudicacion")) or "")[:10] or None if estado == "Adjudicada" else None,
                                int(x("VisibilidadMonto") == "1"), _monto(_num(x("MontoEstimado"))))
            items.setdefault(codigo, set()).add(item)
            rut = normalizar_rut(x("RutProveedor"))
            if not rut:
                continue
            nombres[codigo, rut] = _limpio(x("NombreProveedor")) or "", _limpio(x("RazonSocialProveedor")) or ""
            elegida = x("Oferta seleccionada") == "Seleccionada"
            # El CSV repite filas: la clave deja una por proveedor, oferta e ítem
            crudas.setdefault((codigo, rut), {}).setdefault(x("Nombre de la Oferta"), {})[item] = {
                "valor": _num(x("Valor Total Ofertado")), "moneda": _limpio(x("Moneda de la Oferta")),
                "ok": x("Estado Oferta") == "Aceptada", "sel": elegida,
                "adj": (_num(x("MontoLineaAdjudica")) or 0) if elegida else 0}      # ya viene por la cantidad
    ofertas = []
    for (codigo, rut), o in crudas.items():
        e = elegir_oferta(o)
        ofertas.append((codigo, rut, *nombres[codigo, rut], e["valor"], e["moneda"], e["n_items"], int(e["aceptada"]),
                        int(e["seleccionada"]), e["monto_adjudicado"]))
    return [(c, *v, len(items[c])) for c, v in lics.items()], ofertas, hasta


def _leer(ruta: str):
    """Corre en otro proceso (leer un archivo es puro CPU)."""
    return leer_ofertas(Path(ruta))


def _guardar(db: sqlite3.Connection, periodo: str, archivo: str, modificado: str, leido: tuple) -> None:
    lics, ofertas, hasta = leido
    with db:          # el mes entra entero o no entra; volver a leerlo lo reemplaza, así nada se cuenta dos veces
        db.execute("DELETE FROM oferta WHERE codigo IN (SELECT codigo FROM licitacion WHERE periodo = ?)", (periodo,))
        db.execute("DELETE FROM licitacion WHERE periodo = ?", (periodo,))
        db.executemany("DELETE FROM oferta WHERE codigo = ?", [(x[0],) for x in lics])
        db.executemany("INSERT OR REPLACE INTO licitacion VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [(x[0], periodo, *x[1:]) for x in lics])
        db.executemany("INSERT OR REPLACE INTO oferta VALUES (?,?,?,?,?,?,?,?,?,?)", ofertas)
        db.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (archivo, modificado, len(lics), hasta))


def actualizar(desde: str = DESDE, hoy: date | None = None, dir_base: Path | None = None, descargar=descargar_archivo,
               refrescar: bool = True, procesos: int | None = None, avisar=print) -> dict[str, str]:
    """Baja e importa lo que falta o cambió. -> {archivo: error}. Un mes que falla no bloquea al resto."""
    dir_base = Path(dir_base or ruta_base())
    crudos = dir_base / "crudos"
    crudos.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(dir_base / ARCHIVO_OFERTAS), timeout=60)
    db.executescript(_DDL)
    leidos = dict(db.execute("SELECT archivo, modificado FROM origen"))
    errores: dict[str, str] = {}

    def bajar(x: dict) -> dict:
        destino = crudos / x["archivo"]
        marca = destino.with_name(destino.name + ".modificado")
        fecha = marca.read_text(encoding="utf-8") if destino.exists() and marca.exists() else None
        if fecha is None or refrescar:
            r = descargar(x["url"], destino, modificado_desde=fecha or None)
            if r["estado"] == 200:
                fecha = r.get("modificado") or ""
                marca.write_text(fecha, encoding="utf-8")
            elif r["estado"] == 404:
                raise ErrorRed("aún no publicado (404)")
        return {**x, "modificado": fecha}

    lecturas: dict = {}

    def guardar(fut) -> None:
        r = lecturas.pop(fut)
        try:
            leido = fut.result()
        except (ValueError, KeyError, zipfile.BadZipFile, OSError) as e:
            errores[r["archivo"]] = f"{type(e).__name__}: {e}"
            avisar(f"{r['archivo']}: {errores[r['archivo']]}")
            (crudos / (r["archivo"] + ".modificado")).unlink(missing_ok=True)          # se vuelve a bajar
            return
        _guardar(db, r["periodo"], r["archivo"], r["modificado"], leido)
        avisar(f"{r['archivo']}: {len(leido[0])} licitaciones, {len(leido[1])} ofertas")

    if procesos is None:
        procesos = max(1, min(4, (os.cpu_count() or 2) - 1))
    # procesos=0: se lee en este mismo proceso (los tests, que bloquean todo socket)
    with ThreadPoolExecutor(3) as red, (ProcessPoolExecutor(procesos) if procesos else ThreadPoolExecutor(1)) as cpu:
        csvs = [x for x in archivos_para(desde, hoy or date.today()) if x["fuente"] == FUENTE_CSV]
        csvs.sort(key=lambda x: not (crudos / x["archivo"]).exists())          # primero lo que ya está en disco
        bajadas = {red.submit(bajar, x): x for x in csvs}
        while pendientes := {*bajadas, *lecturas}:
            for fut in wait(pendientes, return_when=FIRST_COMPLETED).done:      # cada mes se guarda apenas se lee
                if fut in lecturas:
                    guardar(fut)
                    continue
                x = bajadas.pop(fut)
                try:
                    r = fut.result()
                except (ErrorRed, OSError) as e:
                    errores[x["archivo"]] = str(e)
                    avisar(f"{x['archivo']}: {e}")
                    continue
                if leidos.get(x["archivo"]) != r["modificado"] or not r["modificado"]:
                    lecturas[cpu.submit(_leer, str(crudos / x["archivo"]))] = r
    db.close()
    return errores


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m extractor.ofertas", description="Pone al día la base de competidores")
    ap.add_argument("--desde", default=DESDE, help=f"AAAA-MM del primer mes (por defecto {DESDE})")
    ap.add_argument("--sin-refrescar", action="store_true", help="no pregunta si cambiaron los meses que ya están")
    ap.add_argument("--solo-datos", action="store_true", help="no rehace agente/datos/competidores_mop.json")
    a = ap.parse_args(argv)
    errores = actualizar(a.desde, refrescar=not a.sin_refrescar, avisar=lambda t: print(t, file=sys.stderr, flush=True))
    if errores:
        print(f"Faltaron {len(errores)} meses: {', '.join(errores)}. Repite el comando: sigue donde quedó.", file=sys.stderr)
        return 1                  # con meses de menos, la base saldría incompleta sin que se note
    if not a.solo_datos:
        from agente.datos.construir_competidores import main as construir
        construir(ruta_base() / ARCHIVO_OFERTAS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
