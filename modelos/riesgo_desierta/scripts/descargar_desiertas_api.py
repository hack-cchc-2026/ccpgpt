# -*- coding: utf-8 -*-
"""
Descarga desde la API de Mercado Público las licitaciones DESIERTAS 2020-2025
de las unidades de compra MOP / MINVU-SERVIU presentes en tus CSV.
Sirve para encontrar las que quedaron desiertas sin ninguna oferta
(no aparecen en los CSV porque esos solo traen licitaciones con ofertas).

Uso (Windows):
  1. Pide tu ticket gratis en https://api.mercadopublico.cl (con tu Clave Única).
  2. Abre una terminal en esta carpeta y ejecuta:
         python descargar_desiertas_api.py
     Te pedirá el ticket (no se muestra al escribir y no se guarda).
  3. Si se corta (límite diario de la API), vuelve a ejecutarlo: retoma donde quedó.
Resultado: desiertas_api_2020_2025.csv (y desiertas_api_raw.jsonl) en esta carpeta.
Solo usa la librería estándar de Python.
"""
import json, os, sys, time, csv, getpass, urllib.request, urllib.parse
from datetime import date, timedelta

DESDE, HASTA = date(2020, 1, 1), date(2025, 12, 31)
BASE = "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(AQUI, "_cache_api_desiertas")
PREFIJOS = set(['6', '48', '331', '587', '613', '614', '615', '632', '638', '640', '642', '643', '644', '645', '646', '649', '650', '651', '653', '654', '655', '656', '657', '658', '659', '660', '661', '691', '728', '817', '818', '819', '820', '821', '822', '823', '824', '825', '826', '827', '828', '829', '889', '890', '891', '892', '893', '894', '895', '896', '897', '911', '912', '913', '914', '915', '975', '976', '977', '978', '979', '980', '993', '994', '995', '996', '997', '998', '999', '1000', '1001', '1002', '1003', '1004', '1005', '1006', '1016', '1017', '1018', '1019', '1020', '1024', '1026', '1027', '1028', '1029', '1030', '1040', '1041', '1042', '1043', '1044', '1045', '1046', '1069', '1070', '1071', '1072', '1073', '1074', '1075', '1077', '1078', '1079', '1081', '1082', '1093', '1094', '1095', '1096', '1097', '1098', '1106', '1114', '1148', '1149', '1150', '1151', '1152', '1154', '1176', '1177', '1178', '1180', '1181', '1182', '1183', '1184', '1185', '1186', '1187', '1204', '1262', '1263', '1264', '1265', '1266', '1267', '1268', '1269', '1270', '1271', '1272', '1273', '1278', '1280', '1291', '1292', '1297', '1336', '1337', '1340', '1358', '1359', '1362', '1369', '1459', '1501', '1502', '1503', '1504', '1505', '1506', '1507', '1518', '1519', '1851', '1894', '1895', '1896', '1904', '1909', '1937', '1939', '1966', '1995', '2005', '2006', '2007', '2008', '2009', '2010', '2011', '2216', '2261', '2262', '2263', '2313', '4466', '4590', '4591', '4592', '4597', '4605', '4809', '4973', '5048', '5261', '5268', '5283', '5284', '5407', '5596', '5611', '5617', '5648', '5660', '5661', '5663', '5668', '5683', '5722', '5750', '5751', '5891', '5895', '5946', '513302', '557970', '589713', '603128', '607754', '607764', '607780', '607788', '608559', '687236', '704093', '712307', '761984', '861693', '874787', '894863', '1045415', '1051425', '1062488', '1062807', '1063487', '1064388', '1068829', '1069723', '1070997', '1085111', '1164956', '1263503', '1391828', '1423921'])

def get(params, ticket, intentos=6):
    url = BASE + "?" + urllib.parse.urlencode(dict(params, ticket=ticket))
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
        except Exception as e:
            time.sleep(3 + 3 * i)
    raise RuntimeError("Falló: " + url.split("&ticket=")[0])

def main():
    ticket = os.environ.get("MP_TICKET") or getpass.getpass("Ticket API Mercado Público: ").strip()
    os.makedirs(CACHE, exist_ok=True)
    # 1) listado diario de desiertas
    dias = (HASTA - DESDE).days + 1
    codigos = {}
    for k in range(dias):
        f = DESDE + timedelta(days=k)
        p = os.path.join(CACHE, "dia_%s.json" % f.isoformat())
        if os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
        else:
            d = get({"fecha": f.strftime("%d%m%Y"), "estado": "desierta"}, ticket)
            json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            time.sleep(0.6)
        for x in d.get("Listado", []) or []:
            c = x.get("CodigoExterno", "")
            if c.split("-")[0] in PREFIJOS:
                codigos[c] = f.isoformat()
        if k % 30 == 0:
            print("Días %d/%d  desiertas candidatas: %d" % (k + 1, dias, len(codigos)), flush=True)
    print("Candidatas en unidades MOP/MINVU:", len(codigos))
    # 2) detalle de cada candidata
    filas = []
    raw = open(os.path.join(AQUI, "desiertas_api_raw.jsonl"), "w", encoding="utf-8")
    for i, (c, dia) in enumerate(sorted(codigos.items())):
        p = os.path.join(CACHE, "det_%s.json" % c.replace("/", "_"))
        if os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
        else:
            d = get({"codigo": c}, ticket)
            json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            time.sleep(0.6)
        L = (d.get("Listado") or [{}])[0]
        raw.write(json.dumps(L, ensure_ascii=False) + "\n")
        comp, fe, adj = L.get("Comprador") or {}, L.get("Fechas") or {}, L.get("Adjudicacion") or {}
        filas.append({
            "CodigoExterno": c, "DiaListado": dia, "Nombre": L.get("Nombre"), "Estado": L.get("Estado"),
            "CodigoEstado": L.get("CodigoEstado"), "Tipo": L.get("Tipo"), "Moneda": L.get("Moneda"),
            "MontoEstimado": L.get("MontoEstimado"), "Organismo": comp.get("NombreOrganismo"),
            "Unidad": comp.get("NombreUnidad"), "Region": comp.get("RegionUnidad"), "Comuna": comp.get("ComunaUnidad"),
            "FechaPublicacion": fe.get("FechaPublicacion"), "FechaCierre": fe.get("FechaCierre"),
            "FechaAdjudicacion": fe.get("FechaAdjudicacion"), "NumeroOferentes": adj.get("NumeroOferentes"),
            "TipoAdjudicacion": adj.get("Tipo"), "NumeroActo": adj.get("Numero"), "UrlActa": adj.get("UrlActa"),
            "Descripcion": (L.get("Descripcion") or "")[:1000],
        })
        if i % 50 == 0:
            print("Detalle %d/%d" % (i + 1, len(codigos)), flush=True)
    raw.close()
    out = os.path.join(AQUI, "desiertas_api_2020_2025.csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()) if filas else ["CodigoExterno"], delimiter=";")
        w.writeheader(); w.writerows(filas)
    print("Listo:", out, "-", len(filas), "licitaciones")

if __name__ == "__main__":
    main()
