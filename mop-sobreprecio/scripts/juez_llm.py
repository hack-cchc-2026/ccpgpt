"""Revisor de pares original-terminacion con un modelo local de LM Studio (API compatible con OpenAI).

Uso: python3 -I juez_llm.py PARES.csv SALIDA.jsonl [modelo]
PARES.csv necesita las columnas de paso4_v2_pares_para_revisar.csv. Una llamada por par, de a una (para no
cargar la memoria), y cada respuesta se agrega de inmediato a SALIDA.jsonl: si el proceso se corta, al
relanzarlo salta los pares ya juzgados. El modelo solo ve los nombres, unidades y fechas publicadas en
ChileCompra; su juicio es una lectura de texto, no un dato.
"""
import sys, csv, json, time, urllib.request

URL = "http://localhost:1234/v1/chat/completions"
SIS = ("Eres revisor de licitaciones de obras publicas del Ministerio de Obras Publicas de Chile. Decides si una "
       "licitacion posterior es la terminacion (saldo de obra) del MISMO contrato que una licitacion anterior. "
       "Mismo contrato = misma obra fisica: mismo camino o ruta, mismo puente, mismo edificio, mismo lugar. "
       "Distinto tramo, distinta ruta, distinta etapa o distinto lugar = no. Si falta informacion para decidir = duda. "
       "Responde solo con JSON valido, sin texto extra.")


def preguntar(par, modelo):
    u = (f'Formato: {{"misma_obra":"si|no|duda","razon":"max 15 palabras"}}.\n'
         f'Anterior: "{par["original_nombre"]}" (adjudicada {par["original_fecha_adjudicacion"]}, '
         f'unidad {par["unidad"]}, {par["region"]}).\n'
         f'Posterior: "{par["termino_nombre"]}" (publicada {par["termino_fecha_publicacion"][:10]}, misma unidad compradora).\n'
         f'¿Es la posterior la terminacion del contrato anterior?')
    body = json.dumps({"model": modelo, "temperature": 0, "max_tokens": 3000,
                       "messages": [{"role": "system", "content": SIS}, {"role": "user", "content": u}]}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.load(r)
    txt = (d["choices"][0]["message"].get("content") or "").strip()
    try:
        j = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        v = str(j.get("misma_obra", "")).lower()
        v = v if v in ("si", "no", "duda") else "invalida"
        return v, str(j.get("razon", ""))[:200], txt
    except Exception:
        return "invalida", "", txt


def main(entrada, salida, modelo="qwen4-35b-a3b"):
    pares = list(csv.DictReader(open(entrada, encoding="utf-8")))
    hechos = set()
    try:
        for l in open(salida, encoding="utf-8"):
            j = json.loads(l); hechos.add((j["original_codigo"], j["termino_codigo"]))
    except FileNotFoundError:
        pass
    t0 = time.time(); n = 0
    with open(salida, "a", encoding="utf-8") as f:
        for p in pares:
            k = (p["original_codigo"], p["termino_codigo"])
            if k in hechos:
                continue
            try:
                v, razon, txt = preguntar(p, modelo)
            except Exception as e:
                v, razon, txt = "error", str(e)[:200], ""
            f.write(json.dumps({"original_codigo": k[0], "termino_codigo": k[1], "veredicto": v, "razon": razon,
                                "respuesta": txt[:500], "modelo": modelo}, ensure_ascii=False) + "\n")
            f.flush(); hechos.add(k); n += 1
            if n % 10 == 0:
                print(f"{n} pares, {time.time() - t0:.0f} s", flush=True)
    print(f"listo: {n} pares nuevos en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main(*sys.argv[1:])
