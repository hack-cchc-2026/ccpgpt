"""Mide el intérprete de prompts: casos escritos a mano + miles generados. python -m evals.medir_bip [n]"""
import random

from bip import bip_tool as b
from tests.casos_bip import CASOS


def juzgar(r, esperado):
    """bien | pregunta (ofreció candidatos, incluido el correcto) | falla | ERRADO (eligió otro sin avisar)"""
    e, c = r["estado"], [y for x in r["candidatos"] for y in x.get("codigos", [x["codigo_bip"]])]
    if esperado == "nada":
        return "bien" if e == "no_encontrado" else "ERRADO" if e == "ok" else "falla"
    if esperado is None:
        return "bien" if e == "ambiguo" and c else "ERRADO" if e == "ok" else "falla"
    if e == "ok":
        return "bien" if esperado in r["obra"]["codigos"] else "ERRADO"
    return "pregunta" if esperado in c else "falla"


MARCOS = ["{}", "dame toda la información de {}", "¿qué pasó con {}?", "oye, busca {} en el bip porfa", "quiero el historial completo de {}",
          "por qué se demoró tanto {}", "cuánto costó {} y quién lo financió", "necesito saber en qué está el proyecto {}"]


def ensuciar(nombre, rng, modo):
    """Como lo escribiría una persona: minúsculas, sin el verbo inicial, con un error o en otro orden."""
    p = nombre.lower().split()
    if modo == "sin_verbo" and len(p) > 3:
        p = p[1:]
    elif modo == "typo":
        largas = [i for i, x in enumerate(p) if len(x) > 5 and x.isalpha()]
        if largas:
            i = rng.choice(largas)
            k = rng.randrange(1, len(p[i]) - 2)
            p[i] = p[i][:k] + p[i][k + 1] + p[i][k] + p[i][k + 2:]
    elif modo == "desorden":
        rng.shuffle(p)
    return " ".join(p)


def generados(n):
    rng = random.Random(7)
    bip = b.cargar()
    for modo in ("igual", "sin_verbo", "typo", "desorden"):
        cuenta, malos = {}, []
        for cod in rng.sample(sorted(bip.codigos), n):
            nombre = bip._ficha_corta(cod, 0)["nombre"]
            q, c, k = bip.resolver(rng.choice(MARCOS).format(ensuciar(nombre, rng, modo)), 50)
            seguro = k == 1 and c and c[0]["cobertura"] >= b.SEGURO and not q["no_reconocidas"] and not c[0].get("aviso")
            esta = cod in [x["codigo_bip"] for x in c]
            j = ("bien" if c[0]["codigo_bip"] == cod else "ERRADO") if seguro else "pregunta" if esta else "falla"
            if j in ("ERRADO", "falla"):
                malos.append((j, cod, nombre[:70], k, c[0]["codigo_bip"] if c else None, c[0]["nombre"][:70] if c else None, q["palabras"]))
            cuenta[j] = cuenta.get(j, 0) + 1
        print("%-10s" % modo, cuenta)
        for m in malos[:5]:
            print("    ", m)


def _args(argv=None):
    import argparse

    def no_negativo(v):
        n = int(v)
        if n < 0:
            raise argparse.ArgumentTypeError("n debe ser 0 o más")
        return n
    p = argparse.ArgumentParser(prog="python -m evals.medir_bip", description=__doc__)
    p.add_argument("n", nargs="?", type=no_negativo, default=0,
                   help="cuántos prompts generados medir además de los escritos a mano (0: ninguno)")
    return p.parse_args(argv)


def main(argv=None):
    n = _args(argv).n
    cuenta = {}
    for p, esp in CASOS:
        r = b.rastrear(p, mercado_publico=False)
        j = juzgar(r, esp)
        cuenta[j] = cuenta.get(j, 0) + 1
        if j != "bien":
            print("%-9s %-62s esp=%s %s" % (j, p[:62], esp, [(x["codigo_bip"], x["nombre"][:34], x["cobertura"]) for x in r["candidatos"][:2]]))
    print("A mano:", cuenta, "de", len(CASOS))
    if n:
        generados(n)


if __name__ == "__main__":
    main()
