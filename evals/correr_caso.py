"""Corre un caso de punta a punta para un módulo y mide contra verdad.json.

Uso:
  .venv/bin/python -m evals.correr_caso --caso C01 --modulo C --cliente repetir
  .venv/bin/python -m evals.correr_caso --caso C01 --modulo C --cliente grabar   # gasta tokens
"""
import argparse
import json
import sqlite3
from pathlib import Path

from agente import config
from agente.ciclo import ciclo
from agente.cliente import crear_cliente
from agente.contexto.armado import armar_request
from agente.herramientas.ejecutor import Herramientas
from agente.herramientas.registro import Registro
from agente.ingesta.indice import Indice
from agente.reglas.consistencia import candidatos_itemizado_eett
from agente.tipos import Tarea
from agente.trazas import Ctx, Trazas
from evals.metricas import evaluar

EVALS = Path(__file__).resolve().parent
DESCRIPCION = {
    "C": ("Módulo C, consistencia. Revisa que el itemizado, las EETT y las láminas digan lo "
          "mismo en partidas, cantidades, unidades y dimensiones. Resuelve cada candidato "
          "(hallazgo o descarte) y busca otras inconsistencias que las reglas no detectan, "
          "por ejemplo entre láminas y EETT."),
}


def correr(caso: str, modulo: str, cliente, db_ruta: str = ":memory:",
           cliente_nombre: str = "") -> dict:
    verdad = json.loads((EVALS / "verdad" / f"{caso}.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(db_ruta)
    indice, registro, trazas = Indice(db), Registro(db), Trazas(db=db)

    indice.ingerir_foto(caso, EVALS / "casos" / caso / "foto")                      # F0
    candidatos = candidatos_itemizado_eett(indice, caso) if modulo == "C" else []    # F2
    registro.guardar_candidatos(caso, candidatos)

    tarea = Tarea(caso_id=caso, modo=verdad["modo"], descripcion=DESCRIPCION[modulo])
    req = armar_request(tarea, perfil=None, ficha=None, candidatos=candidatos)
    resultado = ciclo(                                                                # F3
        cliente, system=req["system"], herramientas=req["tools"], mensajes=req["messages"],
        ejecutar=Herramientas(caso, verdad["modo"], indice, registro),
        ctx=Ctx(caso, "F3", modulo), trazas=trazas,
        esfuerzo=config.ESFUERZO[f"F3_{modulo}"], max_iter=config.MAX_ITER["F3"],
        max_tokens=config.MAX_TOKENS["F3"])

    filas = db.execute("SELECT datos_json, estado FROM candidatos WHERE caso_id=?",
                       (caso,)).fetchall()
    cands = [{**json.loads(d), "estado": e} for d, e in filas]
    metricas = evaluar(verdad, registro.hallazgos(caso), registro.intentos(caso), cands,
                       trazas.resumen(caso), modulo)
    return {"caso": caso, "modulo": modulo, "cliente": cliente_nombre,
            "esfuerzo": config.ESFUERZO[f"F3_{modulo}"], "estado_ciclo": resultado.estado,
            "motivo": resultado.motivo, "iteraciones": resultado.iteraciones,
            "anomalias": resultado.anomalias, **metricas,
            "hallazgos_detalle": registro.hallazgos(caso),
            "candidatos_detalle": [{"id": c["id"], "codigo": c["codigo"], "estado": c["estado"]}
                                   for c in cands]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--caso", default="C01")
    ap.add_argument("--modulo", default="C", choices=["C"])
    ap.add_argument("--cliente", default="repetir", choices=["vivo", "grabar", "repetir"])
    ap.add_argument("--etiqueta", default="r1")
    a = ap.parse_args()

    corridas = EVALS / "corridas"
    corridas.mkdir(exist_ok=True)
    db_ruta = corridas / f"{a.caso}-{a.modulo}-{a.cliente}-{a.etiqueta}.sqlite"
    db_ruta.unlink(missing_ok=True)            # cada corrida parte de una base limpia
    r = correr(a.caso, a.modulo, crear_cliente(a.cliente), str(db_ruta), a.cliente)

    salida = EVALS / "resultados" / f"{a.caso}-{a.modulo}-{a.cliente}-{a.etiqueta}.json"
    salida.parent.mkdir(exist_ok=True)
    salida.write_text(json.dumps(r, ensure_ascii=False, indent=1))
    claves = ["estado_ciclo", "motivo", "iteraciones", "precision", "cobertura", "cobertura_por_dificultad",
              "falsos_positivos", "casi_defectos_marcados", "citas_validas",
              "numeros_huerfanos_detectados", "candidatos", "costo_usd", "tasa_acierto_cache",
              "prefijos_distintos", "latencia_s", "tokens", "anomalias"]
    for k in claves:
        print(f"{k:32} {r[k]}")
    print(f"\nResultado completo en {salida}")


if __name__ == "__main__":
    main()
