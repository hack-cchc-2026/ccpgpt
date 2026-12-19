"""Seudonimiza los RUT de las salidas antes de subirlas al repositorio (que es público).

Uso:
    python3 -I seudonimizar_salidas.py ORIGEN DESTINO

Copia ORIGEN en DESTINO (archivos .csv, .jsonl, .md y .txt) y:
- Cambia cada RUT por un código J-xxxxxxxxxx (persona jurídica, RUT >= 50.000.000)
  o N-xxxxxxxxxx (persona natural). El código es HMAC-SHA256 con una clave secreta,
  así que el mismo RUT da siempre el mismo código y sin la clave no se puede revertir.
- Borra el nombre de las personas naturales (Ley 19.628): queda «[persona natural]».

La clave y la tabla código -> RUT quedan fuera del repositorio, en ~/.config/ccpgpt/:
    clave_rut.key   (se crea la primera vez; guárdala, sin ella los códigos cambian)
    tabla_rut.csv   (para volver a los RUT reales, solo en el computador de Matías)

Solo biblioteca estándar.
"""
import csv
import hashlib
import hmac
import os
import re
import secrets
import sys

DIR_CLAVE = os.path.expanduser("~/.config/ccpgpt")
ARCHIVO_CLAVE = os.path.join(DIR_CLAVE, "clave_rut.key")
ARCHIVO_TABLA = os.path.join(DIR_CLAVE, "tabla_rut.csv")

# Columnas con RUT (separados por «|» si hay varios) y la columna de nombres alineada.
COL_RUT = {
    "RutProveedor": None,
    "rut_adjudicados": "nombre_adjudicados",
    "original_rut_adjudicados": "original_proveedores",
    "termino_rut_adjudicados": "termino_proveedores",
    "rut": "nombre_proveedor",
}
# RUT con puntos dentro de texto libre (.md, .txt, .jsonl y celdas de otras columnas).
RUT_TEXTO = re.compile(r"\b\d{1,2}\.\d{3}\.\d{3}-[\dkK]\b")
SIN_NOMBRE = "[persona natural]"
OMITIDO = "[nombre omitido]"
FORMA_SOCIETARIA = re.compile(
    r"\b(s\.?\s?a\.?|s\.?p\.?a\.?|ltda\.?|limitada|sociedad|compa[ñn][ií]a|cia\.?|consorcio)(?=\W|$)",
    re.I,
)

csv.field_size_limit(10**9)


def clave():
    os.makedirs(DIR_CLAVE, mode=0o700, exist_ok=True)
    if not os.path.exists(ARCHIVO_CLAVE):
        with open(ARCHIVO_CLAVE, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(ARCHIVO_CLAVE, 0o600)
    return bytes.fromhex(open(ARCHIVO_CLAVE).read().strip())


CLAVE = clave()
TABLA = {}


def numero(rut):
    return int(re.sub(r"[^\d]", "", rut.split("-")[0]) or 0)


def es_natural(rut):
    return numero(rut) < 50_000_000


def codigo(rut):
    rut = rut.strip()
    if not rut:
        return rut
    norm = re.sub(r"[^\dkK-]", "", rut).upper()
    h = hmac.new(CLAVE, norm.encode(), hashlib.sha256).hexdigest()[:10]
    c = ("N-" if es_natural(rut) else "J-") + h
    TABLA[c] = norm
    return c


def nombre(rut, n):
    """Nombre que se puede publicar. Persona natural: se borra. Persona jurídica sin
    forma societaria en el nombre (S.A., SpA, Ltda., EIRL…): se omite, porque suele ser
    una EIRL o empresa con el nombre de una persona."""
    if not rut.strip():
        return n
    if es_natural(rut):
        return SIN_NOMBRE
    return n if FORMA_SOCIETARIA.search(n) else OMITIDO


def texto(s):
    return RUT_TEXTO.sub(lambda m: codigo(m.group(0)), s)


def procesar_csv(origen, destino):
    with open(origen, newline="", encoding="utf-8") as f:
        filas = list(csv.reader(f))
    if not filas:
        return 0
    cab = filas[0]
    idx = {c: i for i, c in enumerate(cab)}
    pares = [(idx[r], idx.get(n) if n else None) for r, n in COL_RUT.items() if r in idx]
    cambios = 0
    for fila in filas[1:]:
        for i_rut, i_nom in pares:
            if i_rut >= len(fila):
                continue
            ruts = fila[i_rut].split("|")
            if i_nom is not None and i_nom < len(fila):
                noms = fila[i_nom].split("|")
                if len(noms) == len(ruts):
                    noms = [nombre(r, n) for r, n in zip(ruts, noms)]
                elif any(r.strip() for r in ruts):
                    noms = [OMITIDO]  # no se puede alinear: se omite todo
                fila[i_nom] = "|".join(noms)
            fila[i_rut] = "|".join(codigo(r) for r in ruts)
            cambios += 1
        for j, v in enumerate(fila):
            if RUT_TEXTO.search(v):
                fila[j] = texto(v)
                cambios += 1
    with open(destino, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(filas)
    return cambios


def main(origen, destino):
    for raiz, _, archivos in os.walk(origen):
        for a in sorted(archivos):
            if not a.endswith((".csv", ".jsonl", ".md", ".txt")):
                continue
            src = os.path.join(raiz, a)
            dst = os.path.join(destino, os.path.relpath(src, origen))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if a.endswith(".csv"):
                procesar_csv(src, dst)
            else:
                with open(src, encoding="utf-8") as f:
                    t = f.read()
                with open(dst, "w", encoding="utf-8") as f:
                    f.write(texto(t))
    previos = {}
    if os.path.exists(ARCHIVO_TABLA):
        with open(ARCHIVO_TABLA, newline="") as f:
            previos = {r["codigo"]: r["rut"] for r in csv.DictReader(f)}
    previos.update(TABLA)
    with open(ARCHIVO_TABLA, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codigo", "rut"])
        w.writerows(sorted(previos.items()))
    os.chmod(ARCHIVO_TABLA, 0o600)
    print(f"RUT distintos seudonimizados: {len(TABLA)}; tabla en {ARCHIVO_TABLA}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
