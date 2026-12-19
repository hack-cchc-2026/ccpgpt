# -*- coding: utf-8 -*-
"""
Descarga desde la API oficial de Mercado Público el PRESUPUESTO REAL (monto estimado publicado)
y el MONTO ADJUDICADO de las 5.191 licitaciones de obras de tus CSV 2020-2025.

Por qué: en los CSV, la columna MontoEstimadoLicitacion viene reemplazada por el monto
adjudicado en muchas licitaciones adjudicadas, así que no sirve como presupuesto oficial.

Uso (Windows):
  1. Deja este archivo y "ids_obras_2020_2025.txt" en la misma carpeta.
  2. Abre una terminal en esa carpeta y ejecuta:
         python descargar_presupuestos_api.py
     Te pedirá tu ticket de la API (no se muestra al escribir y no se guarda).
  3. Son ~5.200 consultas, dentro del límite diario de la API; tarda 1 a 2 horas.
     Si se corta, vuelve a ejecutarlo: retoma donde quedó (usa la carpeta _cache_api_presupuestos).
Resultado: presupuestos_api_obras.csv y presupuestos_api_raw.jsonl en esta carpeta.
Solo usa la librería estándar de Python.
"""
import json, os, sys, time, csv, getpass, urllib.request, urllib.parse

BASE = "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(AQUI, "_cache_api_presupuestos")
IDS = os.path.join(AQUI, "ids_obras_2020_2025.txt")
PAUSA = 0.7  # segundos entre consultas, para no sobrecargar la API


def get(codigo, ticket, intentos=6):
    url = BASE + "?" + urllib.parse.urlencode({"codigo": codigo, "ticket": ticket})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and d.get("Codigo") and "Listado" not in d:
                msg = str(d.get("Mensaje", ""))
                if "simult" in msg.lower():
                    time.sleep(3 + 3 * i); continue
                if "ticket" in msg.lower() or "limite" in msg.lower() or "límite" in msg.lower():
                    sys.exit("La API respondió: %s\nVuelve a ejecutar mañana o revisa tu ticket." % msg)
            return d
        except Exception:
            time.sleep(3 + 3 * i)
    return None


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    ids = [l.strip() for l in open(IDS, encoding="utf-8") if l.strip()]
    ticket = os.environ.get("MP_TICKET") or getpass.getpass("Ticket API Mercado Público: ").strip()
    os.makedirs(CACHE, exist_ok=True)
    filas, fallidas = [], []
    raw = open(os.path.join(AQUI, "presupuestos_api_raw.jsonl"), "w", encoding="utf-8")
    for i, c in enumerate(ids):
        p = os.path.join(CACHE, "det_%s.json" % c.replace("/", "_"))
        if os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
        else:
            d = get(c, ticket)
            if d is None:
                fallidas.append(c); continue
            json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            time.sleep(PAUSA)
        L = (d.get("Listado") or [{}])[0]
        raw.write(json.dumps(L, ensure_ascii=False) + "\n")
        adj = L.get("Adjudicacion") or {}
        items = ((L.get("Items") or {}).get("Listado")) or []
        monto_adj, n_adj, ruts = 0.0, 0, set()
        for it in items:
            a = it.get("Adjudicacion") or {}
            q, pu = num(a.get("Cantidad")), num(a.get("MontoUnitario"))
            if q is not None and pu is not None:
                monto_adj += q * pu; n_adj += 1
            if a.get("RutProveedor"):
                ruts.add(a.get("RutProveedor"))
        filas.append({
            "CodigoExterno": c, "Estado": L.get("Estado"), "CodigoEstado": L.get("CodigoEstado"),
            "Tipo": L.get("Tipo"), "Moneda": L.get("Moneda"),
            "MontoEstimado": L.get("MontoEstimado"), "VisibilidadMonto": L.get("VisibilidadMonto"),
            "EstimacionMonto": L.get("Estimacion"), "FuenteFinanciamiento": L.get("FuenteFinanciamiento"),
            "Modalidad": L.get("Modalidad"), "TipoPago": L.get("TipoPago"),
            "MontoAdjudicadoItems": monto_adj if n_adj else None, "ItemsAdjudicados": n_adj,
            "ProveedoresAdjudicados": len(ruts), "NumeroOferentes": adj.get("NumeroOferentes"),
            "TipoAdjudicacion": adj.get("Tipo"), "FechaAdjudicacion": (L.get("Fechas") or {}).get("FechaAdjudicacion"),
        })
        if i % 100 == 0:
            print("Licitación %d/%d" % (i + 1, len(ids)), flush=True)
    raw.close()
    out = os.path.join(AQUI, "presupuestos_api_obras.csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()), delimiter=";")
        w.writeheader(); w.writerows(filas)
    print("Listo:", out, "-", len(filas), "licitaciones")
    if fallidas:
        print("No se pudieron descargar %d (vuelve a ejecutar para reintentar)." % len(fallidas))


if __name__ == "__main__":
    main()
