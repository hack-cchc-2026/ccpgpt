#!/usr/bin/env python3
"""Tool BIP: de lo que escriba el usuario a todo el historial del proyecto en el Banco Integrado de Proyectos. Sin LLM.

  python -m bip "cesfam pan de azucar"              # JSON por stdout
  python -m bip "oye, ¿qué pasó con el cesfam de pan de asucar?"   # entiende prompts libres
  python -m bip 20064586 --salida resultados/       # además guarda .json y .md
  python -m bip "ruta 148" --listar                 # solo candidatos
  python -m bip --actualizar                        # baja el último corte mensual del BIP
  python -m bip --revisar                           # solo revisa si el portal publicó un corte nuevo

Desde Python:
  from bip import rastrear
  r = rastrear("cesfam pan de azucar")

r["estado"] (y código de salida del CLI):
  "ok" (0)             r["proyecto"] trae el historial completo
  "ambiguo" (2)        varios calzan igual de bien, o ninguno calza del todo: elegir un código de r["candidatos"]
  "no_encontrado" (3)  nada se parece lo suficiente
  "error" (1)          falla técnica, con el detalle en r["error"]

Fuente: CKAN del Ministerio de Desarrollo Social y Familia (datos abiertos del BIP, CC-BY), corte mensual.
El CKAN no ofrece consulta en línea de estos datos (solo publica cada corte como archivo .rdata, sin
datastore), así que la tool trae el último corte oficial sola: lo baja la primera vez (~336 MB) y
cada vez que el ministerio publica uno nuevo (revisa a lo más una vez al día). Entre cortes, la copia
en datos/bip/ es solo caché del archivo oficial. Sin conexión con el CKAN, usa el último corte bajado
y lo avisa.
Todos los montos del resultado están en pesos, salvo que "moneda" diga otra cosa.
"""
import argparse
import datetime
import difflib
import functools
import json
import math
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import polars as pl
import requests

MAX_CANDIDATOS = 400
OTRA_INTERVENCION = "misma obra, otra intervención"
SEGURO = 0.85  # cobertura mínima del nombre pedido para elegir sin preguntar
MARGEN = 0.005  # diferencia de cobertura bajo la cual dos candidatos empatan

# ------------------------------------------------------------------ texto
VACIAS = set("A AL CON DE DEL EL EN LA LAS LOS LO PARA POR SU UN UNA Y E O U N NO NRO NUM ID COD CODIGO BIP "
             "REGION COMUNA PROVINCIA SECTOR ETAPA LLAMADO PRIMER SEGUNDO TERCER CUARTO QUINTO "
             "1ER 2DO 3ER 4TO 1RA 2DA 3RA HASTA ENTRE DESDE PROYECTO OBRA OBRAS LICITACION PUBLICA".split())
# Verbos de inversión: cambian entre diseño y ejecución del mismo proyecto, así que pesan poco.
ACCIONES = set("CONSTRUCCION REPOSICION MEJORAMIENTO AMPLIACION CONSERVACION DISENO NORMALIZACION HABILITACION "
               "RESTAURACION REPARACION INSTALACION EJECUCION REMODELACION ADQUISICION ACTUALIZACION".split())
ABREV = {
    "CONST": "CONSTRUCCION", "CONSTR": "CONSTRUCCION", "CONSTRUC": "CONSTRUCCION", "CONSERV": "CONSERVACION",
    "CONSV": "CONSERVACION", "REPOS": "REPOSICION", "REP": "REPOSICION", "MEJ": "MEJORAMIENTO",
    "MEJOR": "MEJORAMIENTO", "MEJORAM": "MEJORAMIENTO", "AMPL": "AMPLIACION", "HAB": "HABILITACION",
    "ESC": "ESCUELA", "HOSP": "HOSPITAL", "PAV": "PAVIMENTO", "PAVIM": "PAVIMENTO", "PTE": "PUENTE",
    "CNO": "CAMINO", "AV": "AVENIDA", "AVDA": "AVENIDA", "STA": "SANTA", "STO": "SANTO", "ALC": "ALCANTARILLADO",
    "PAVIMENTOS": "PAVIMENTO", "DISENOS": "DISENO",
}
FRASES = [("CENTRO DE SALUD FAMILIAR", "CESFAM"), ("CENTRO SALUD FAMILIAR", "CESFAM"),
          ("CENTRO COMUNITARIO DE SALUD FAMILIAR", "CECOSF"), ("AGUA POTABLE RURAL", "APR"),
          ("BIO BIO", "BIOBIO"), ("ENTRE LAGOS", "ENTRELAGOS")]   # Entre Lagos es una localidad


def normalizar(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    for a, b in FRASES:
        s = s.replace(a, b)
    return " ".join(ABREV.get(t, t) for t in s.split())


def tokens(s):
    """Tokens con significado, sin repetir y en orden."""
    return list(dict.fromkeys(t for t in normalizar(s).split()
                              if t not in VACIAS and (len(t) > 1 or t.isdigit())))


class Pesos:
    """IDF calculado sobre los nombres del propio BIP: 'AZUCAR' pesa más que 'RURAL'."""
    def __init__(self, frecuencias, n):
        self.f, self.n = frecuencias, n

    def __getitem__(self, t):
        p = math.log((self.n + 1) / (self.f.get(t, 0) + 1)) + 0.1
        return p * 0.25 if t in ACCIONES else p




_COD = r"\d{8}|\d{2}\.\d{3}\.\d{3}"
_CON_CONTEXTO = re.compile(r"\b(?:B\.?I\.?P|IDI|C[OÓ]D(?:IGO)?S?)\b[^0-9\n]{0,30}(%s)(?!\d)" % _COD, re.I)
_CORTO_CON_CONTEXTO = re.compile(r"\b(?:B\.?I\.?P|IDI)\b[^0-9\n]{0,15}(\d{6,7})(?:\s?-\s?[\dkK])?(?![\d-])", re.I)
_SUELTO = re.compile(r"(?<![\d.\-])(%s)\s?-\s?\d(?![\d\-])" % _COD)


def codigos_en_texto(texto, validos):
    """Códigos BIP mencionados en texto libre; solo los que de verdad existen en el BIP."""
    hallados = _CON_CONTEXTO.findall(texto or "") + _SUELTO.findall(texto or "")
    return [c for c in dict.fromkeys(x.replace(".", "") for x in hallados) if c in validos]


# ------------------------------------------------------------------ interpretación del prompt
# Palabras con que se pide algo, no con que se nombra un proyecto. Si alguna SÍ es parte del nombre
# ("sistema de información territorial"), no importa: antes se intenta la búsqueda literal.
RELLENO = set("""
HOLA BUENAS BUENOS DIAS TARDES NOCHES GRACIAS FAVOR PORFA PORFAVOR PORFIS PLIS PLEASE OYE OIGA MIRA BUENO YA OK DALE LISTO
PO PUES WEON WEA WEAS HUEON HUEVON AWEONAO MIERDA CSM CTM BROTHER BRO HERMANO AMIGO COMPADRE LOCO CACHAI TIPO ONDA
QUIERO QUISIERA QUERIA QUEREMOS NECESITO NECESITAMOS PUEDES PUEDE PODRIAS PODRIA PODEMOS PUEDO PODER DEBES DEBE TIENES TIENE TIENEN
TENGO TENEMOS HAY HUBO HABIA ESTA ESTAN ESTABA ESTE ESTO ESTOS ESTAS ESE ESA ESO ESOS ESAS AQUEL AHI ALLI ACA AQUI
DAME DAR DARME DANOS DECIR DIME DIGAS DIGA CUENTAME CONTAR MOSTRAR MUESTRA MUESTRAME MUESTREME ENSENAME ENTREGA ENTREGAME
BUSCA BUSCAR BUSCAME BUSQUE BUSCO BUSCANDO BUSQUEDA ENCUENTRA ENCONTRAR ENCUENTRAME UBICA UBICAR RASTREA RASTREAR INVESTIGA
INVESTIGAR ANALIZA ANALIZAR ANALISIS REVISA REVISAR REVISEMOS VER VEAMOS VEO CONSULTA CONSULTAR AVERIGUA AVERIGUAR EXTRAE EXTRAER
EXTRAIGAS SACA SACAR SACAME SAQUES OBTEN OBTENER OBTENGAS DESCARGA DESCARGAR TRAE TRAEME TRAER COMPARA COMPARAR LISTA LISTAR
LISTAME RESUME RESUMEN RESUMIR EXPLICA EXPLICAME EXPLICAR AYUDA AYUDAR AYUDAME HACER HACE HAZ HAGAS INTERESA INTERESO GUSTARIA
SABER SABES SABE SE CONOCER CONOCES ENTENDER
QUE QUIEN QUIENES CUAL CUALES COMO CUANDO CUANTO CUANTA CUANTOS CUANTAS DONDE PORQUE ES SON FUE FUERON ERA ERAN SER SIDO SEA
HA HAN HE FUI IBA VA VAN VAYA ME TE LE LES NOS MI MIS TU TUS LO SI NO PERO SINO AUNQUE TAMBIEN ADEMAS MAS MENOS MUY TAN TANTO
TANTOS SOBRE ACERCA RESPECTO SEGUN SIN TRAS LLAMADO LLAMA LLAMAN DICE DICEN MISMO CADA VEZ VECES TIEMPO TODAVIA AUN SIEMPRE
TODO TODA TODOS TODAS TODITO COMPLETO COMPLETA ENTERO POSIBLE POSIBLES ALGUN ALGUNA ALGO NADA OTRO OTRA COSA COSAS PARTE
INFORMACION INFO DATOS DATO DETALLE DETALLES ANTECEDENTES DOCUMENTO DOCUMENTOS DOCUMENTACION ARCHIVO ARCHIVOS FICHA FICHAS IDI
HISTORIAL HISTORICO TRAYECTORIA ESTADO ACTUAL ACTUALMENTE SITUACION STATUS AVANCE AVANCES FECHA FECHAS ANO ANOS MES MESES
PASO PASA PASANDO PASADO OCURRIO SUCEDIO PARTIO EMPEZO COMENZO INICIO TERMINO TERMINARON TERMINADO
COSTO COSTOS CUESTA COSTARON VALE VALOR PLATA MONTO MONTOS PRESUPUESTO LUCAS GASTO GASTARON GASTADO PAGO PAGARON INVERSION INVIRTIERON
FINANCIO FINANCIA FINANCIAMIENTO FINANCIARON RATE RECOMENDACION
DEMORO DEMORA DEMORANDO DEMORARON TARDO TARDARON ATRASO ATRASADO ATRASOS ATRASADA PARALIZO PARALIZADO PARALIZADA PARADO DETENIDO ABANDONO
ABANDONADA ABANDONADO FRACASO PROBLEMA PROBLEMAS
LICITO LICITAR LICITADO LICITARON LICITACION LICITACIONES LICITANDO DESIERTA DESIERTO DESIERTAS QUEDO ADJUDICO ADJUDICARON ADJUDICADA
ADJUDICADO ADJUDICACION GANO CONTRATO CONTRATISTA EMPRESA OFERTAS OFERENTES COMPRADOR RELICITO MERCADO
CONSTRUIR CONSTRUYO CONSTRUYERON CONSTRUYENDO CONSTRUIDO CONSTRUIDA CONSTRUIRON HICIERON HIZO HACIENDO HECHO HARAN HARA
CAMBIO CAMBIARON CAMBIADO CAMBIOS CODIGOS BIP PIP VIP BIPP VIB NUMERO NOMBRE LLAMADOS PROYECTOS INICIATIVA INICIATIVAS
PAGINA WEB SITIO BASE SISTEMA PORTAL INTERNET ETAPAS RELACIONADO RELACIONADOS RELACIONADA COMUNAS REGIONES
MUNICIPIO MUNICIPAL MUNICIPALIDAD MUNI PRIMERO ULTIMO ULTIMA NUEVO LADO CERCA ALREDEDOR COMPARACION VERSUS VS
""".split())
_FRASES_RELLENO = re.compile(r"\b(BANCO INTEGRADO( DE)?( LOS)? PROYECTOS?|MERCADO PUBLICO|BASES? DE DATOS?|EN QUE (ANO|ETAPA|ESTADO)|"
                             r"CODIGO (BIP|PIP|VIP))\b")
# Se equivoca la voz o el dedo: siglas que no se parecen lo suficiente para corregirlas por distancia.
ALIAS = {x: "CESFAM" for x in "CFAM CEFAM SEFAM SESFAM CESFAN CEFAN SESFAN CFAN SECFAM CESFAMM CEZFAM".split()}
SINONIMOS = [set(g.split()) for g in (
    "RUTA CARRETERA CAMINO AUTOPISTA", "ESCUELA COLEGIO LICEO", "CESFAM CONSULTORIO POSTA CECOSF",
    "CICLOVIA CICLOPISTA CICLORUTA CICLOBANDA", "CANCHA MULTICANCHA", "COMISARIA CUARTEL RETEN TENENCIA SUBCOMISARIA",
    "VEREDA ACERA", "LUMINARIA ALUMBRADO", "APR SSR", "GIMNASIO POLIDEPORTIVO", "VERTEDERO BASURAL")]
_ROMANOS = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI".split()
_ORDINALES = ("PRIMERA SEGUNDA TERCERA CUARTA QUINTA SEXTA SEPTIMA OCTAVA NOVENA DECIMA UNDECIMA DUODECIMA "
              "DECIMOTERCERA DECIMOCUARTA DECIMOQUINTA DECIMOSEXTA").split()
_NUM_REGION = [169, 170, 171, 172, 173, 174, 175, 176, 177, 178, 179, 180, 181, 184, 185, 186]
_NOMBRE_REGION = {"TARAPACA": 169, "ANTOFAGASTA": 170, "ATACAMA": 171, "COQUIMBO": 172, "VALPARAISO": 173, "O HIGGINS": 174,
                  "OHIGGINS": 174, "LIBERTADOR": 174, "MAULE": 175, "BIOBIO": 176, "ARAUCANIA": 177, "LOS LAGOS": 178,
                  "AYSEN": 179, "AISEN": 179, "MAGALLANES": 180, "METROPOLITANA": 181, "LOS RIOS": 184, "ARICA": 185, "NUBLE": 186}
# Regiones creadas al dividir otra: los proyectos antiguos siguen registrados en la de origen.
_REGION_ORIGEN = {186: 176, 184: 178, 185: 169}


def _region_pedida(t):
    """'... IV REGION', 'REGION DEL MAULE' -> (clave de región o None, texto sin esa frase)."""
    clave = {}
    for i, k in enumerate(_NUM_REGION):
        clave[_ROMANOS[i]] = clave[_ORDINALES[i]] = clave[str(i + 1)] = k
    num = "|".join(sorted(clave, key=len, reverse=True))
    for patron, mapa in ((r"\b(%s)(?: A)? REGION\b" % num, clave), (r"\bREGION (%s)\b" % num, clave),
                         (r"\bREGION (?:DE LA |DE LOS |DEL |DE |LA |LOS )?(%s)\b" %
                          "|".join(x[4:] if x.startswith("LOS ") else x for x in _NOMBRE_REGION),
                          {(x[4:] if x.startswith("LOS ") else x): k for x, k in _NOMBRE_REGION.items()}),
                         (r"\b(METROPOLITANA)\b", _NOMBRE_REGION)):
        m = re.search(patron, t)
        if m:
            return mapa[m.group(1)], (t[:m.start()] + " " + t[m.end():]).strip()
    return None, t


def _fonetica(t):
    """Clave aproximada de cómo suena en Chile: 'ASUCAR' y 'AZUCAR', 'VIOBIO' y 'BIOBIO' dan lo mismo."""
    for a, b in (("QU", "K"), ("CH", "1"), ("LL", "Y"), ("C(?=[EI])", "S"), ("G(?=[EI])", "J"), ("[ZX]", "S"), ("V", "B"),
                 ("W", "GU"), ("C", "K"), ("H", ""), ("Y(?=$)", "I"), (r"(.)\1+", r"\1")):
        t = re.sub(a, b, t)
    return t


def limpiar_codigo(c):
    """'20064586-0', '20.064.586 - 0' -> '20064586'. None si no parece código BIP."""
    c = re.sub(r"[.\s]", "", str(c or ""))
    m = re.fullmatch(r"(\d{6,8})(?:-\d)?", c)
    return m.group(1) if m else None


# ------------------------------------------------------------------ base del BIP
CKAN = "https://bid-ckan.ministeriodesarrollosocial.gob.cl/api/3/action/package_show"
DATASET = "proyectos-de-inversion-rdata"
DATOS = Path(os.environ.get("RASTREADOR_DATOS") or Path(__file__).resolve().parents[1] / "datos")

REGIONES = {169: "Tarapacá", 170: "Antofagasta", 171: "Atacama", 172: "Coquimbo", 173: "Valparaíso",
            174: "O'Higgins", 175: "Maule", 176: "Biobío", 177: "Araucanía", 178: "Los Lagos", 179: "Aysén",
            180: "Magallanes", 181: "Metropolitana", 182: "Interregional", 183: "Internacional",
            184: "Los Ríos", 185: "Arica y Parinacota", 186: "Ñuble"}
TIPOLOGIAS = {791: "PROYECTO", 792: "PROGRAMA", 793: "ESTUDIO BASICO"}
RATES = {"RS": "Recomendado satisfactoriamente", "FI": "Falta información", "OT": "Objetado técnicamente",
         "RE": "Reevaluación", "IN": "Incumplimiento de normativa"}

NUMERICAS = ["EBI_ANO_POSTULA", "EBI_GASTO_ANTERIOR", "EBI_SOLICITADO", "EBI_SALDO_INV", "EBI_COSTO_TOTAL",
             "EBI_ASIGNADO_VIGENTE", "EBI_GASTO_VIGENTE", "EBI_COSTO_INICIAL", "EBI_COSTO_MODIFICADO",
             "EBI_COSTO_LICITACION", "EBI_COSTO_ETAPA_M$", "EBI_MONTO_APORTE_DIRECTO_M$", "EBI_BENEFICIARIOS",
             "REG_CLAVE", "CMN_CLAVE", "TIP_CLAVE"]


# ------------------------------------------------------------------ construcción del índice
def corregir_int64(serie):
    """R guarda los enteros de 64 bits como si fueran decimales: 1.138.194 se lee 5.6e-318.
    Si todos los valores no nulos son así de absurdos, se reinterpretan los bits."""
    import numpy as np
    a = serie.to_numpy()
    if a.dtype != np.float64:
        return serie
    v = np.abs(a[~np.isnan(a) & (a != 0)])
    if not len(v) or v.max() > 1e-290:
        return serie
    import pandas as pd
    b = a.copy().view("int64")
    return pd.Series(np.where(b == np.iinfo("int64").min, np.nan, b.astype("float64")), index=serie.index)


def _descargar(url, destino, aviso):
    """Descarga reanudable: el servidor corta la conexión a mitad de archivo con frecuencia."""
    parcial = Path(str(destino) + ".part")
    total, fallos = None, 0
    while True:
        pos = parcial.stat().st_size if parcial.exists() else 0
        if total and pos >= total:
            break
        try:
            with requests.get(url, stream=True, timeout=60, headers={"Range": "bytes=%d-" % pos}) as r:
                if r.status_code == 416:
                    break
                r.raise_for_status()
                if r.status_code == 206:
                    total = int(r.headers["Content-Range"].rsplit("/", 1)[1])
                else:
                    pos, total = 0, int(r.headers.get("Content-Length") or 0) or None
                with open(parcial, "ab" if pos else "wb") as f:
                    for trozo in r.iter_content(1 << 20):
                        f.write(trozo)
            if total is None:
                break
        except requests.RequestException as e:
            nuevo = parcial.stat().st_size if parcial.exists() else 0
            fallos = 0 if nuevo > pos else fallos + 1
            if fallos >= 8:
                raise requests.ConnectionError("No se pudo descargar %s: %s" % (url, e)) from e
            aviso("conexión cortada en %d MB, se retoma" % (nuevo >> 20))
            time.sleep(2)
    parcial.replace(destino)


# El portal publica la foto del mes M entre el día 1 y 5 del mes M+1, a veces con semanas de atraso
# y a veces se salta un mes (no hubo julio 2026). Revisar cuesta una consulta de pocos KB.
REVISION_HORAS = 24          # cada cuánto se pregunta al portal si hay un corte nuevo
EDAD_MAX_DIAS = 70           # foto del mes M con más días que esto desde fin de M: el portal se atrasó
COMANDO_ACTUALIZAR = "python -m bip --actualizar"
FUENTE_CKAN = "CKAN del Ministerio de Desarrollo Social y Familia (datos abiertos del BIP)"


def _pedir_catalogo():
    r = requests.get(CKAN, params={"id": DATASET}, timeout=30)
    r.raise_for_status()
    return r.json()


def corte_publicado(obtener=None):
    """(corte AAAAMM, url) más reciente que publica el portal. obtener() devuelve el JSON de package_show."""
    cortes = []
    for x in (obtener or _pedir_catalogo)()["result"]["resources"]:
        m = re.search(r"(\d{6})\.rdata$", x["url"], re.I)
        if m:
            cortes.append((m.group(1), x["url"]))
    if not cortes:
        raise RuntimeError("El catálogo CKAN no publica ningún corte .rdata")
    return max(cortes)


def _fin_de_mes(corte):
    if not re.fullmatch(r"\d{4}(0[1-9]|1[0-2])", str(corte or "")):
        raise ValueError(f"Corte BIP inválido: {corte!r} (se espera AAAAMM)")
    anio, mes = int(corte[:4]), int(corte[4:6])
    siguiente = datetime.date(anio + (mes == 12), mes % 12 + 1, 1)
    return siguiente - datetime.timedelta(days=1)


def _leer_json(ruta) -> dict:
    try:
        datos = json.loads(ruta.read_text()) if ruta.exists() else {}
    except (ValueError, OSError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _fecha_naive(texto):
    """ISO con o sin zona («Z», «+00:00») a hora local sin zona; inválida → None."""
    if not isinstance(texto, str) or not texto:
        return None
    try:
        f = datetime.datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    return f.astimezone().replace(tzinfo=None) if f.tzinfo else f


def revisar_corte(forzar=False, obtener=None, ahora=None):
    """¿La base local es la última que publica el portal? Pregunta al portal a lo más cada REVISION_HORAS
    (el resultado queda en datos/bip/revision.json) y nunca descarga. Sin red, responde con lo último sabido."""
    ahora = ahora or datetime.datetime.now()
    carpeta = DATOS / "bip"
    meta_f, rev_f = carpeta / "corte.json", carpeta / "revision.json"
    # corte.json y revision.json son cachés: dañados, con fecha inválida o con zona horaria no
    # tumban proyecto_historial; se tratan como "sin dato" (A09-03).
    local = _leer_json(meta_f).get("corte")
    if local is not None and not re.fullmatch(r"\d{4}(0[1-9]|1[0-2])", str(local)):
        local = None
    rev = _leer_json(rev_f)
    revisado = _fecha_naive(rev.get("revisado"))
    if revisado is not None and revisado > ahora:     # marca del futuro: no frena las revisiones
        revisado = None
    error = None
    if forzar or revisado is None or ahora - revisado >= datetime.timedelta(hours=REVISION_HORAS):
        try:
            publicado, _ = corte_publicado(obtener)
            rev = {"revisado": ahora.isoformat(timespec="seconds"), "corte_publicado": publicado}
            carpeta.mkdir(parents=True, exist_ok=True)
            tmp = rev_f.with_name(rev_f.name + ".tmp")
            tmp.write_text(json.dumps(rev))
            os.replace(tmp, rev_f)
        except Exception as e:                     # sin red o portal caído: no bloquea la consulta
            error = "%s: %s" % (type(e).__name__, e)
    publicado = rev.get("corte_publicado")
    edad = (ahora.date() - _fin_de_mes(local)).days if local else None
    hay_nuevo = bool(local and publicado and publicado > local)
    if not local:
        aviso = ("Todavía no se ha traído ningún corte del BIP desde el CKAN; la próxima consulta lo baja "
                 "sola (~336 MB) o se puede adelantar con «%s»." % COMANDO_ACTUALIZAR)
    elif hay_nuevo:
        aviso = ("El CKAN publicó un corte más nuevo del BIP (%s) que el traído (%s); la próxima consulta lo "
                 "baja sola (~336 MB) o se puede adelantar con «%s»." % (publicado, local, COMANDO_ACTUALIZAR))
    elif edad is not None and edad > EDAD_MAX_DIAS:
        aviso = ("La base del BIP es del corte %s (datos de hace %d días) y el portal no ha publicado uno más "
                 "nuevo: dilo al citar montos o etapas recientes." % (local, edad))
    else:
        aviso = None
    return {"corte_local": local, "corte_publicado": publicado, "al_dia": bool(local) and not hay_nuevo,
            "hay_corte_nuevo": hay_nuevo, "edad_dias": edad, "revisado": rev.get("revisado"),
            "error_revision": error, "aviso": aviso}


def actualizar(aviso=print, forzar=False):
    """Descarga el último corte mensual del BIP y lo deja en datos/bip/bip.parquet."""
    carpeta = DATOS / "bip"
    carpeta.mkdir(parents=True, exist_ok=True)
    corte, url = corte_publicado()
    (carpeta / "revision.json").write_text(json.dumps(
        {"revisado": datetime.datetime.now().isoformat(timespec="seconds"), "corte_publicado": corte}))
    meta = carpeta / "corte.json"
    if not forzar and (carpeta / "bip.parquet").exists() and meta.exists() \
            and json.loads(meta.read_text())["corte"] == corte:
        aviso("El BIP ya está al día (corte %s)" % corte)
        return corte
    crudo = carpeta / ("inversiones_%s.rdata" % corte)
    if not crudo.exists():
        aviso("Descargando BIP, corte %s..." % corte)
        _descargar(url, crudo, aviso)
    aviso("Convirtiendo a Parquet...")
    df = _leer_rdata(crudo)
    tmp = carpeta / "bip.parquet.tmp"
    df.write_parquet(tmp)
    tmp.replace(carpeta / "bip.parquet")
    meta.write_text(json.dumps({"corte": corte, "url": url, "registros": df.height,
                                "codigos": df["EBI_CODIGO"].n_unique(), "indexado": time.strftime("%Y-%m-%dT%H:%M:%S")}))
    for viejo in carpeta.glob("inversiones_*.rdata"):     # ~330 MB cada uno: solo se guarda el último
        if viejo != crudo:
            viejo.unlink(missing_ok=True)
    cargar.cache_clear()                                   # el índice en memoria era del corte anterior
    aviso("BIP listo: %d registros, corte %s" % (df.height, corte))
    return corte


def asegurar_corte(aviso=print, obtener=None, ahora=None, bajar=None):
    """Deja disponible el último corte que publica el CKAN antes de consultar.

    Sin corte traído, o con uno más nuevo publicado, lo baja (`bajar`, por defecto `actualizar`).
    Si el CKAN no responde: con un corte ya traído sigue con ese y lo avisa; sin ninguno, lanza
    requests.ConnectionError (error de conexión con el BIP, no del usuario).
    Devuelve el estado de la fuente: corte usado, corte publicado, si se actualizó y avisos."""
    bajar = bajar or actualizar
    estado = revisar_corte(obtener=obtener, ahora=ahora)
    actualizado, avisos = False, []
    if not estado["corte_local"] or estado["hay_corte_nuevo"]:
        carpeta = DATOS / "bip"
        carpeta.mkdir(parents=True, exist_ok=True)
        candado = carpeta / "descarga.lock"
        try:
            with _candado(candado):
                # Otro proceso pudo terminar la descarga mientras se esperaba el candado.
                estado = revisar_corte(obtener=obtener, ahora=ahora)
                if not estado["corte_local"] or estado["hay_corte_nuevo"]:
                    aviso("Trayendo el corte %s del BIP desde el CKAN..." % (estado["corte_publicado"] or "más reciente"))
                    bajar(aviso=aviso)
                    actualizado = True
        except (requests.RequestException, OSError, RuntimeError) as e:
            if not estado["corte_local"]:
                raise requests.ConnectionError("No se pudo traer el BIP desde el CKAN: %s" % e) from e
            avisos.append("No se pudo traer el corte nuevo del BIP desde el CKAN (%s); se usó el corte %s."
                          % (e, estado["corte_local"]))
        estado = revisar_corte(obtener=obtener, ahora=ahora)
    if estado["error_revision"] and not actualizado:
        avisos.append("No se pudo confirmar en el CKAN si hay un corte más nuevo del BIP (%s); se usó el corte %s."
                      % (estado["error_revision"], estado["corte_local"]))
    if estado["aviso"] and not estado["hay_corte_nuevo"] and estado["corte_local"]:
        avisos.append(estado["aviso"])                    # base vieja porque el portal se atrasó
    meta = DATOS / "bip" / "corte.json"
    url = json.loads(meta.read_text()).get("url") if meta.exists() else None
    return {"origen": FUENTE_CKAN, "dataset": DATASET, "corte": estado["corte_local"],
            "corte_publicado": estado["corte_publicado"], "url": url, "actualizado_ahora": actualizado,
            "revisado": estado["revisado"], "avisos": avisos}


class _candado:
    """Candado de archivo: dos consultas a la vez no bajan dos veces los ~336 MB."""

    def __init__(self, ruta, espera_max=1800):
        self.ruta, self.espera_max, self.f = Path(ruta), espera_max, None

    def __enter__(self):
        self.f = open(self.ruta, "w")
        inicio = time.time()
        while True:
            try:
                _bloquear_archivo(self.f)
                return self
            except OSError:               # BlockingIOError en POSIX, PermissionError en Windows
                if time.time() - inicio > self.espera_max:
                    self.f.close()
                    raise RuntimeError("otra consulta lleva demasiado tiempo bajando el BIP")
                time.sleep(2)

    def __exit__(self, *_):
        _soltar_archivo(self.f)
        self.f.close()


def _bloquear_archivo(f):
    """Candado exclusivo sin espera: fcntl en macOS/Linux, msvcrt en Windows (no tiene fcntl)."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _soltar_archivo(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)


def _leer_rdata(ruta):
    import pyreadr
    d = next(iter(pyreadr.read_r(str(ruta)).values()))
    for c in d.columns:
        if str(d[c].dtype) == "category":
            d[c] = d[c].astype(object)
        d[c] = corregir_int64(d[c])
    df = pl.from_pandas(d)
    df = df.with_columns([pl.col(c).cast(pl.Float64, strict=False) for c in NUMERICAS if c in df.columns])
    return df.with_columns(pl.col("EBI_ANO_POSTULA").cast(pl.Int32)).sort("EBI_CODIGO", "EBI_ANO_POSTULA")


# ------------------------------------------------------------------ consultas
@functools.lru_cache(maxsize=1)
def cargar():
    """Índice de nombres en memoria: se arma una vez por proceso (~3 s)."""
    return Bip()


class Bip:
    def __init__(self):
        ruta = DATOS / "bip" / "bip.parquet"
        if not ruta.exists():
            raise FileNotFoundError("Falta la base del BIP. Ejecute: python -m bip --actualizar")
        self.ruta = ruta
        self.meta = json.loads((DATOS / "bip" / "corte.json").read_text())
        n = (pl.scan_parquet(ruta).select("EBI_CODIGO", "EBI_NOMBRE", "EBI_ANO_POSTULA", "REG_CLAVE", "EBI_INS_RESPONSABLE")
             .filter(pl.col("EBI_NOMBRE").is_not_null())
             .group_by("EBI_CODIGO", "EBI_NOMBRE")
             .agg(pl.col("EBI_ANO_POSTULA").min().alias("desde"), pl.col("EBI_ANO_POSTULA").max().alias("hasta"),
                  pl.col("REG_CLAVE").last().alias("region"),
                  pl.col("EBI_INS_RESPONSABLE").drop_nulls().unique().sort().str.join(" ").alias("responsable")).sort("EBI_CODIGO", "hasta", "EBI_NOMBRE").collect())
        self.nombres = n
        self.toks = [frozenset(tokens(x)) for x in n["EBI_NOMBRE"].to_list()]
        frec = {}
        self.inverso = {}
        for i, ts in enumerate(self.toks):
            for t in ts:
                frec[t] = frec.get(t, 0) + 1
                self.inverso.setdefault(t, []).append(i)
        self.pesos = Pesos(frec, len(self.toks))
        # Lugar e institución: permiten pedir "hospitales en el Maule" aunque el nombre no diga Maule.
        self.contexto = {}
        previos = {}
        for i, (resp, reg) in enumerate(zip(n["responsable"].to_list(), n["region"].to_list())):
            if (resp, reg) not in previos:
                previos[resp, reg] = [t for t in tokens("%s %s" % (resp or "", REGIONES.get(int(reg or 0), "")))
                                      if t not in RELLENO]
            for t in previos[resp, reg]:
                self.contexto.setdefault(t, []).append(i)
        self.vocabulario = set(self.inverso) | set(self.contexto)
        self.sonidos = {}
        for t in self.vocabulario:
            if len(t) > 3 and not t.isdigit() and len(_fonetica(t)) >= 3:
                self.sonidos.setdefault(_fonetica(t), []).append(t)
        self.codigos = set(n["EBI_CODIGO"].to_list())

    # ---- del prompt a lo que hay que buscar
    def interpretar(self, prompt):
        """Texto libre -> códigos, palabras del nombre, región y años. Solo reglas: mismo prompt, mismo resultado."""
        texto = unicodedata.normalize("NFC", str(prompt or ""))
        vistos = [x.replace(".", "") for x in re.findall(r"(?<!\d)(\d{8}|\d{2}\.\d{3}\.\d{3})(?!\d)", texto)]
        pedido = limpiar_codigo(texto)  # códigos antiguos de 6 o 7 dígitos: solo si vienen solos
        if pedido and pedido not in vistos:
            vistos.append(pedido)
        # O con contexto («bip 900062», «código IDI 1000087-K»), si existen en la base.
        for c in _CORTO_CON_CONTEXTO.findall(texto):
            if c in self.codigos and c not in vistos:
                vistos.append(c)
        vistos = list(dict.fromkeys(vistos))
        r = {"codigos": [c for c in vistos if c in self.codigos], "codigos_inexistentes": [c for c in vistos if c not in self.codigos],
             "region": None, "anios": [], "palabras": [], "ignoradas": [], "correcciones": {}, "no_reconocidas": []}
        texto = re.sub(r"(?<!\d)(?:\d{8}|\d{2}\.\d{3}\.\d{3})(?:\s?-\s?\d)?(?!\d)", " ", texto)
        comillas = re.search(r"[\"“«](.{5,}?)[\"”»]", texto)
        if comillas:
            texto = comillas.group(1)
        literal = [] if pedido else tokens(texto)  # tal cual, por si el nombre contiene palabras "de relleno"
        t = re.sub(r"([A-Z]{3,})(\d)", r"\1 \2", normalizar(texto))  # RUTA148 -> RUTA 148
        t = _FRASES_RELLENO.sub(" ", t)
        region, t = _region_pedida(t)
        if region:
            r["region"] = REGIONES[region]
        r["_region"] = region
        r["_literal"] = literal
        if pedido:
            return r
        for x in tokens(t):
            x = ALIAS.get(x, x)
            if re.fullmatch(r"199\d|20[0-3]\d", x):
                r["anios"].append(int(x))
            elif x in RELLENO:
                r["ignoradas"].append(x)
            elif x not in r["palabras"]:
                r["palabras"] += [y for y in self._separar(x) if y not in r["palabras"]]
        return r

    def _separar(self, t):
        """'PANDEAZUCAR' -> ['PAN', 'AZUCAR'], solo si la palabra no existe y las partes son comunes."""
        if t in self.vocabulario or len(t) < 7 or t.isdigit() or self._parecidas(t, 0.88):
            return [t]
        mejor = {0: []}
        for fin in range(2, len(t) + 1):
            for ini in range(max(0, fin - 14), fin - 1):
                p = t[ini:fin]
                if ini in mejor and (p in ("DE", "EL", "LA", "DEL", "LOS", "LAS") or
                                     len(p) > 2 and len(self.inverso.get(p, ())) >= 40):
                    cand = mejor[ini] + [p]
                    if fin not in mejor or len(cand) < len(mejor[fin]):
                        mejor[fin] = cand
        partes = mejor.get(len(t), [])
        return [p for p in partes if p not in VACIAS] if 1 < len(partes) <= 4 else [t]

    @functools.lru_cache(maxsize=4096)
    def _parecidas(self, t, minimo=0.8):
        """Palabras del BIP que se escriben o suenan como `t`: ((palabra, parecido), ...)."""
        clave = _fonetica(t)
        # Una clave fonética muy corta («AAAA…» → «A») o una palabra de largo muy distinto no es
        # la misma palabra mal escrita.
        v = ({x: 0.95 for x in self.sonidos.get(clave, ()) if abs(len(x) - len(t)) <= max(3, len(t) // 3)}
             if len(t) > 3 and len(clave) >= 3 else {})
        if len(t) > 3:
            m = difflib.SequenceMatcher(b=t, autojunk=False)
            letras = set(t)
            for x in self.vocabulario:
                if abs(len(x) - len(t)) <= 2 and len(letras & set(x)) >= len(letras) - 2 and not x.isdigit():
                    m.set_seq1(x)
                    if m.real_quick_ratio() >= minimo and m.quick_ratio() >= minimo:
                        p = m.ratio()
                        if p >= minimo:
                            v[x] = max(v.get(x, 0), min(p, 0.95))
        v.pop(t, None)
        return tuple(sorted(v.items(), key=lambda kv: (-kv[1], -len(self.inverso.get(kv[0], ())), kv[0]))[:8])

    def _variantes(self, t):
        """Formas equivalentes de una palabra pedida y cuánto vale cada una."""
        g = {t: 1.0} if t in self.vocabulario else {}
        if t.isdigit():
            return g
        plural = [t + "S", t + "ES"] + ([t[:-1]] if t.endswith("S") and len(t) > 4 else []) + \
                 ([t[:-2]] if t.endswith("ES") and len(t) > 5 else [])
        for x in plural:
            if x in self.vocabulario:
                g.setdefault(x, 1.0)
        for x in {t, *plural}:
            for grupo in SINONIMOS:
                if x in grupo:
                    for y in grupo & self.vocabulario:
                        g.setdefault(y, 0.9)
        usos = max((len(self.inverso.get(x, ())) + len(self.contexto.get(x, ())) for x in g), default=0)
        if not g:
            g = dict(self._parecidas(t))
            usos_de = lambda x: len(self.inverso.get(x, ()))
            comun = max(g, key=usos_de, default=None)
            if comun and usos_de(comun) >= 30:  # «DESAROLLO» es un error del BIP: no gana a «DESARROLLO» por una letra
                cerca = [p for x, p in g.items() if usos_de(x) * 20 <= usos_de(comun) and p - g[comun] <= 0.1]
                g[comun] = max([g[comun], *cerca])
        elif usos <= 3:  # existe, pero tan poco que puede ser un error de tipeo del propio BIP
            for x, p in self._parecidas(t):
                if len(self.inverso.get(x, ())) >= 30:
                    g.setdefault(x, p)
        return g

    def buscar(self, prompt, limite=10):
        """Candidatos ordenados para un prompt, un nombre o un código."""
        return self.resolver(prompt, limite)[1]

    def resolver(self, prompt, limite=10):
        """-> (interpretación, candidatos, total de proyectos que calzan tan bien como el primero)."""
        q = self.interpretar(prompt)
        region, literal = q.pop("_region"), q.pop("_literal")
        if q["codigos"]:
            c = [{**self._ficha_corta(x, 1.0), "cobertura": 1.0} for x in q["codigos"]]
            if len(c) == 1 and len(q["palabras"]) > 1:
                # Código y nombre pueden apuntar a proyectos distintos ("DREN CULLINCO COD. VIG. 30057956"): mostrar ambos.
                otros, _ = self._puntuar(q["palabras"], prompt, region, [], limite, q["correcciones"], [])
                suyo = next((x["cobertura"] for x in otros if x["codigo_bip"] == c[0]["codigo_bip"]), 0)
                c += [x for x in otros if x["cobertura"] >= SEGURO and x["cobertura"] > suyo + MARGEN]
            return q, c[:limite], len(c)
        # 1) literal: un nombre real puede traer palabras "de relleno"; si lo escrito ES un nombre, no se descarta nada
        if len(literal) > 1 and set(literal) & RELLENO:
            c, n = self._puntuar(literal, prompt, None, [], limite, {}, [], solo_exacto=True)
            if c:
                q["palabras"], q["ignoradas"], q["anios"] = literal, [], []
                return q, c, n
        # 2) interpretada
        if not q["palabras"]:
            return q, [], 0
        c, n = self._puntuar(q["palabras"], prompt, region, q["anios"], limite, q["correcciones"], q["no_reconocidas"])
        return q, c, n

    def _puntuar(self, palabras, texto, region, anios, limite, correcciones, desconocidas, solo_exacto=False):
        grupos = []
        for t in palabras:
            g = ({t: 1.0} if t in self.inverso else {}) if solo_exacto else self._variantes(t)
            if not g:
                if solo_exacto:
                    return [], 0
                desconocidas.append(t)
                continue
            if t not in g:
                correcciones[t] = next(iter(g))
            grupos.append((min(self.pesos[v] for v in g if v in self.inverso or len(g) == 1 or v == t), g)
                          if any(v in self.inverso or v == t for v in g) else (max(self.pesos[v] for v in g), g))
        if not grupos:
            return [], 0
        total = sum(p for p, _ in grupos)
        cob, nom = {}, {}  # cobertura contando lugar/institución, y solo con el nombre
        for peso, g in grupos:
            aporte, propio = {}, {}
            for v, parecido in g.items():
                for i in self.inverso.get(v, ()):
                    if parecido > propio.get(i, 0):
                        propio[i] = aporte[i] = parecido
                for i in self.contexto.get(v, ()):
                    if parecido > aporte.get(i, 0):
                        aporte[i] = parecido
            for i, a in aporte.items():
                cob[i] = cob.get(i, 0) + a * peso
            for i, a in propio.items():
                nom[i] = nom.get(i, 0) + a * peso
        piso = 0.999 if solo_exacto else 0.45
        exacto = normalizar(texto)
        buscadas = {v for _, g in grupos for v in g}
        regs = {region, _REGION_ORIGEN.get(region)}
        mejores = {}
        for i, s in cob.items():
            c = s / total
            if c < piso:
                continue
            cod, nombre, desde, hasta, reg, _ = self.nombres.row(i)
            propio = nom.get(i, 0) / total
            sobra = sum(self.pesos[t] for t in self.toks[i] if t not in buscadas)
            igual = normalizar(nombre) == exacto
            if solo_exacto and s < 0.9 * (s + sobra):
                continue  # lo literal solo vale si es prácticamente el nombre completo
            fuera = bool(region) and reg not in regs
            # 2: el año está en el propio nombre ("CAMARON NAILON 2001"); 1: se postuló en esos años
            vigente = 2 if any(str(a) in self.toks[i] for a in anios) else \
                int(not anios or (desde <= max(anios) and hasta >= min(anios)))
            p = 1.0 if igual else 0.75 * c + 0.1 * propio + 0.14 * s / (total + sobra)
            orden = (not fuera, igual, round(c, 3), vigente, p)
            if cod not in mejores or orden > mejores[cod][0]:
                mejores[cod] = (orden, nombre, c, p)
        if not mejores:
            return [], 0
        lista = sorted(mejores.items(), key=lambda kv: (tuple(-float(x) for x in kv[1][0]), kv[0]))
        _, (o, _, c0, _) = lista[0]
        # empatan los que cubren lo pedido igual de bien que el primero (misma condición de región, nombre exacto y año)
        n = sum(x[0][0] == o[0] and x[0][1] == o[1] and x[2] >= c0 - MARGEN and x[0][3] >= o[3] for _, x in lista)
        return [{**self._ficha_corta(k, x[3], x[1]), "cobertura": round(x[2], 3),
                 **({} if x[0][0] else {"aviso": "está en otra región que la pedida"})} for k, x in lista[:limite]], n

    def _ficha_corta(self, cod, puntaje, nombre=None):
        x = self.nombres.filter(pl.col("EBI_CODIGO") == cod).sort("hasta")
        return {"codigo_bip": cod, "nombre": nombre or x["EBI_NOMBRE"][-1], "desde": x["desde"].min(),
                "hasta": x["hasta"].max(), "region": REGIONES.get(int(x["region"][-1] or 0)),
                "puntaje": round(puntaje, 3)}

    def proyecto(self, cod):
        """Historial completo de un código BIP: una entrada por año y etapa, más los cambios detectados."""
        df = (pl.scan_parquet(self.ruta).filter(pl.col("EBI_CODIGO") == cod).collect()
              .unique(maintain_order=True).sort("EBI_ANO_POSTULA", "EBI_ETAPA_POSTULA"))
        if df.is_empty():
            return None
        f = _unir_repetidas([{k: _limpio(v) for k, v in r.items()} for r in df.to_dicts()])
        ult = f[-1]
        rel = self._relacionados(cod, f)
        contratos = {}
        for r in f:  # el monto contratado vigente se repite en cada año: vale el último por etapa
            if r.get("EBI_COSTO_LICITACION") and r.get("EBI_SIMBOLO_MONEDA") != "MUS$":
                contratos[r["EBI_ETAPA_POSTULA"]] = r["EBI_COSTO_LICITACION"] * 1000
        instituciones = []
        for r in f:
            for c in ("EBI_INS_RESPONSABLE", "EBI_INS_TECNICA", "EBI_INS_FINANCIERAS"):
                if r.get(c):
                    instituciones.append(r[c])
        return {
            "codigo_bip": cod, "nombre": ult["EBI_NOMBRE"],
            "otros_nombres": [x for x in dict.fromkeys(r["EBI_NOMBRE"] for r in f) if x != ult["EBI_NOMBRE"]],
            "tipologia": TIPOLOGIAS.get(int(ult.get("TIP_CLAVE") or 0)),
            "region": REGIONES.get(int(ult.get("REG_CLAVE") or 0)),
            "localizacion": ult.get("EBI_LOCALIZACION_GEOGRAFICA"),
            "etapa_actual": ult.get("EBI_ETAPA_ACTUAL"), "desde": f[0]["EBI_ANO_POSTULA"], "hasta": ult["EBI_ANO_POSTULA"],
            "descripcion": ult.get("EBI_DESCRIPCION_ETAPA") or ult.get("EBI_DESCRIPCION"),
            "beneficiarios": None if ult.get("EBI_BENEFICIARIOS") is None else int(ult["EBI_BENEFICIARIOS"]), "seia": ult.get("EBI_SEIA"),
            "magnitud": " ".join(str(ult[c]) for c in ("EBI_VALOR_MAGNITUD", "EBI_MAGNITUD") if ult.get(c)) or None,
            "instituciones": list(dict.fromkeys(instituciones)),
            "contrato_vigente_clp": contratos,
            "historial": [self._anio(r) for r in f],
            "ejecucion_presupuestaria": _ejecucion(ult.get("EBI_EJECUCION_PRESUPUESTARIA")),
            "cambios": _cambios(f), "relacionados": rel, "registros_completos": f}

    def historiales(self, codigos):
        """Historial resumido de varios códigos, en una sola lectura: {codigo: [años]}."""
        df = (pl.scan_parquet(self.ruta).filter(pl.col("EBI_CODIGO").is_in(list(codigos))).collect()
              .unique(maintain_order=True).sort("EBI_ANO_POSTULA", "EBI_ETAPA_POSTULA"))
        filas = {c: [] for c in codigos}
        for r in df.to_dicts():
            filas[r["EBI_CODIGO"]].append({k: _limpio(v) for k, v in r.items()})
        return {c: [self._anio(r) for r in _unir_repetidas(f)] for c, f in filas.items()}

    @functools.cached_property
    def uniones(self):
        from bip.unir import Uniones
        return Uniones(self, ACCIONES, tokens, normalizar)

    @functools.cached_property
    def instituciones(self):
        """[(nombre, columna, region_clave, códigos)]: cada institución responsable, técnica o
        financiera del BIP con los proyectos donde aparece. Se arma una vez por proceso."""
        lf = pl.scan_parquet(self.ruta)
        columnas = [c for c in ("EBI_INS_RESPONSABLE", "EBI_INS_TECNICA", "EBI_INS_FINANCIERAS")
                    if c in lf.collect_schema().names()]
        filas = []
        for col in columnas:
            df = (lf.select(pl.col(col).alias("nombre"), "REG_CLAVE", "EBI_CODIGO")
                  .filter(pl.col("nombre").is_not_null())
                  .group_by("nombre", "REG_CLAVE").agg(pl.col("EBI_CODIGO").unique().sort().alias("codigos"))
                  .collect())
            filas += [(r["nombre"], col, None if r["REG_CLAVE"] is None else int(r["REG_CLAVE"]), r["codigos"])
                      for r in df.to_dicts()]
        return filas

    def por_institucion(self, nombre, region_mp=None):
        """Instituciones del BIP que calzan con un organismo comprador de Mercado Público y sus
        proyectos (ver bip/instituciones.py)."""
        from bip.instituciones import alias_en_bip
        return alias_en_bip(nombre, region_mp, self.instituciones)

    @staticmethod
    def _anio(r):
        m = lambda c: None if r.get(c) is None else int(round(r[c] * 1000))  # M$ / MUS$ vienen en miles
        return {"anio": r["EBI_ANO_POSTULA"], "postula_a": r["EBI_ETAPA_POSTULA"], "situacion": r.get("EBI_SITUACION"),
                "rate": r.get("EBI_RATE"), "fecha_rate": r.get("EBI_FEC_RATE"), "fuentes": r.get("EBI_FUENTES_FINAN"),
                "financia": r.get("EBI_INS_FINANCIERAS"), "moneda": "USD" if r.get("EBI_SIMBOLO_MONEDA") == "MUS$" else "CLP",
                "solicitado": m("EBI_SOLICITADO"), "costo_total": m("EBI_COSTO_TOTAL"),
                "asignado": m("EBI_ASIGNADO_VIGENTE"), "gastado": m("EBI_GASTO_VIGENTE"),
                "observaciones_rate": r.get("EBI_OBSERVACIONES_RATE")}

    def _relacionados(self, cod, filas):
        """Vínculos declarados (en ambos sentidos). SUSTITUTO es el rastro de un cambio de código."""
        rel = {}
        for r in filas:
            for tipo, c in re.findall(r"([A-Za-zÁÉÍÓÚÑñ ]+):\s*(\d{6,8})", r.get("EBI_INICIATIVA_RELACIONADA") or ""):
                rel.setdefault((c, tipo.strip().upper()), "declarado en este proyecto")
        inv = (pl.scan_parquet(self.ruta)
               .filter(pl.col("EBI_INICIATIVA_RELACIONADA").str.contains(cod, literal=True) & (pl.col("EBI_CODIGO") != cod))
               .select("EBI_CODIGO", "EBI_INICIATIVA_RELACIONADA").unique().sort("EBI_CODIGO").collect())
        for c, txt in inv.iter_rows():
            for tipo, destino in re.findall(r"([A-Za-zÁÉÍÓÚÑñ ]+):\s*(\d{6,8})", txt):
                if destino == cod:
                    rel.setdefault((c, tipo.strip().upper()), "el otro proyecto apunta a este")
        # códigos citados en las observaciones del analista ("eliminar la iniciativa..., código X, por duplicar")
        for r in filas:
            for campo in ("EBI_NOMBRE", "EBI_OBSERVACIONES_RATE", "EBI_DESCRIPCION", "EBI_DESCRIPCION_ETAPA"):
                txt = r.get(campo) or ""
                for c in codigos_en_texto(txt, self.codigos):
                    if c != cod and not any(k[0] == c for k in rel):
                        i = txt.replace(".", "").find(c)
                        cita = re.sub(r"\s+", " ", txt.replace(".", "")[max(0, i - 200):i + 80]).strip()
                        rel[(c, "CITADO EN TEXTO")] = "%s %s: «…%s…»" % (r["EBI_ANO_POSTULA"], r["EBI_ETAPA_POSTULA"], cita)
        # mismo nombre con otro código: posible reingreso no declarado
        propios = {normalizar(r["EBI_NOMBRE"]) for r in filas}
        region = {r.get("REG_CLAVE") for r in filas}
        base = tokens(filas[-1]["EBI_NOMBRE"])
        if base:
            raro = max(base, key=lambda t: self.pesos[t])
            for i in self.inverso.get(raro, ()):
                c, nom, _, _, reg, _ = self.nombres.row(i)
                if c != cod and normalizar(nom) in propios and reg in region and not any(k[0] == c for k in rel):
                    rel[(c, "MISMO NOMBRE")] = "mismo nombre y región, sin vínculo declarado"
        out = []
        for (c, tipo), origen in rel.items():
            d = self._ficha_corta(c, 0) if c in self.codigos else {"codigo_bip": c, "nombre": None}
            d.pop("puntaje", None)
            out.append({**d, "relacion": tipo, "origen": origen})
        return out


def _limpio(v):
    if isinstance(v, float) and v != v:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    if isinstance(v, str):
        v = v.strip().replace("Declaraci??n", "Declaración")
        if "Ã" in v:  # UTF-8 leído como Latin-1 en la base de origen
            try:
                v = v.encode("cp1252").decode("utf-8")
            except UnicodeError:
                pass
        return v or None
    return v


def _unir_repetidas(filas):
    """La base repite la postulación completa por cada institución financiera: queda una fila con todas."""
    out = {}
    for r in filas:
        clave = tuple((k, v) for k, v in r.items() if k != "EBI_INSTITUCION_FI")
        if clave in out:
            previas = out[clave]["EBI_INSTITUCION_FI"] or ""
            if r["EBI_INSTITUCION_FI"] and r["EBI_INSTITUCION_FI"] not in previas.split("; "):
                out[clave]["EBI_INSTITUCION_FI"] = "; ".join(x for x in (previas, r["EBI_INSTITUCION_FI"]) if x)
        else:
            out[clave] = r
    return list(out.values())


def _ejecucion(txt):
    """'2016: Asignado 10, Gastado 9 - ...' (miles de pesos) -> [{anio, asignado, gastado}] en pesos."""
    num = lambda s: int(float(s.replace(",", "."))) * 1000
    filas = [{"anio": int(a), "asignado": num(b), "gastado": num(c)} for a, b, c in
             re.findall(r"(\d{4}):\s*Asignado\s*(-?[\d.]+),\s*Gastado\s*(-?[\d.]+)", txt or "")]
    return [x for x in filas if x["asignado"] or x["gastado"]]


def _cambios(f):
    out = []
    for campo, etiqueta in (("EBI_NOMBRE", "nombre"), ("EBI_INS_FINANCIERAS", "financista"),
                            ("EBI_INS_RESPONSABLE", "responsable")):
        previo = None
        for r in f:
            if r.get(campo) and previo and r[campo] != previo:
                out.append({"anio": r["EBI_ANO_POSTULA"], "tipo": etiqueta, "antes": previo, "despues": r[campo]})
            previo = r.get(campo) or previo
    anios = sorted({r["EBI_ANO_POSTULA"] for r in f})
    for a, b in zip(anios, anios[1:]):
        if b - a > 1:
            out.append({"anio": a + 1, "tipo": "sin postulación", "antes": a, "despues": b})
    return sorted(out, key=lambda c: c["anio"])


# ------------------------------------------------------------------ punto de entrada del tool
def rastrear(nombre, listar=False, mercado_publico=True, buscar_mp=None):
    """Prompt libre, nombre o código BIP -> dict serializable a JSON con todo lo que hay en el BIP.

    Antes de buscar se asegura de tener el último corte que publica el CKAN (ver `asegurar_corte`).
    buscar_mp: buscador de Mercado Público a usar (el del conector inyecta su transporte)."""
    fuente = asegurar_corte(aviso=_log)
    bip = cargar()
    q, c, n = bip.resolver(nombre, limite=MAX_CANDIDATOS)
    # Varios códigos pueden ser la misma obra: se muestran, y se eligen, juntos.
    obras = bip.uniones.agrupar(c[:n]) if n > 1 else []
    mejor = c[0] if c else None
    c = (obras if n > 1 else c)[:10]
    r = {"consulta": nombre, "fuente": {"base": FUENTE_CKAN, "corte": bip.meta["corte"], "url": fuente["url"],
                                        "corte_publicado": fuente["corte_publicado"],
                                        "actualizado_ahora": fuente["actualizado_ahora"], "avisos": fuente["avisos"]},
         "interpretacion": q, "coincidencias": n, "obras": len(obras) or n, "candidatos": c}
    if not c:
        if q["codigos_inexistentes"]:
            m = "El código %s no existe en el BIP." % ", ".join(q["codigos_inexistentes"])
        elif q["palabras"]:
            m = "Ningún proyecto del BIP se parece a «%s»." % " ".join(q["palabras"])
        else:
            m = "El texto no nombra ningún proyecto. Indique un nombre o un código BIP."
        return {**r, "estado": "no_encontrado", "mensaje": m}
    # Nunca se elige en silencio: ante cualquier duda se devuelven los candidatos.
    dudas = []
    if len(obras) > 1:
        dudas.append("%s%d obras distintas calzan igual de bien (%d códigos BIP)" % (
            "más de " if n > MAX_CANDIDATOS else "", len(obras), n))
    if mejor["cobertura"] < SEGURO:
        dudas.append("ningún nombre contiene todo lo pedido")
    if q["no_reconocidas"]:
        dudas.append("no aparece en el BIP: %s" % ", ".join(q["no_reconocidas"]))
    if mejor.get("aviso"):
        dudas.append("el más parecido " + mejor["aviso"])
    if q["codigos_inexistentes"]:
        dudas.append("el código %s no existe" % ", ".join(q["codigos_inexistentes"]))
    if listar or dudas:
        return {**r, "estado": "ambiguo", "mensaje": "Elija un código de la lista%s. Motivo: %s." % (
            " o diga la comuna o el nombre del recinto" if len(obras) > 1 else "", "; ".join(dudas) or "listado pedido")}
    p = bip.proyecto(c[0]["codigo_bip"])
    from bip.unir import MAX_UNIDOS
    todos = bip.uniones.unir(p["codigo_bip"], p["relacionados"])
    unidos = todos[:MAX_UNIDOS]
    historias = bip.historiales([x["codigo_bip"] for x in unidos]) if unidos else {}
    for x in unidos:
        x["historial"] = historias[x["codigo_bip"]]
    del_proyecto = [x for x in unidos if x["relacion"] != OTRA_INTERVENCION]
    r.update(estado="ok", proyecto=p, obra={
        "codigos": [p["codigo_bip"]] + [x["codigo_bip"] for x in unidos], "unidos": unidos,
        "sin_mostrar": [x["codigo_bip"] for x in todos[MAX_UNIDOS:]],
        "desde": min([p["desde"]] + [x["desde"] for x in unidos]), "hasta": max([p["hasta"]] + [x["hasta"] for x in unidos])})

    # Todo lo que sirve para encontrar las licitaciones de este proyecto.
    r["consulta_mercado_publico"] = {
        "codigo_bip": p["codigo_bip"],
        "codigos_alternativos": [x["codigo_bip"] for x in unidos],
        "nombres": list(dict.fromkeys([p["nombre"]] + p["otros_nombres"] + [x["nombre"] for x in del_proyecto])),
        "instituciones": p["instituciones"], "region": p["region"],
        "desde": r["obra"]["desde"], "hasta": r["obra"]["hasta"], "contrato_vigente_clp": p["contrato_vigente_clp"]}

    r["mercado_publico"] = None
    from bip.licitaciones import buscar_licitaciones, calce, linea_de_tiempo  # usa el extractor del equipo
    from sea.vinculos import buscar_expedientes
    if mercado_publico:
        r["mercado_publico"] = buscar_licitaciones(**r["consulta_mercado_publico"],
                                                   **({"buscar": buscar_mp} if buscar_mp else {}))
    # SEIA: solo lee los expedientes guardados en local (docs/sea.md); no usa la red.
    r["seia"] = {"declarado_en_bip": p["seia"], **buscar_expedientes(
        calce=lambda nombres, texto: calce(nombres, texto, bip.pesos), **r["consulta_mercado_publico"])}
    r["linea_de_tiempo"] = linea_de_tiempo(p, (r["mercado_publico"] or {}).get("licitaciones", ()), r["seia"]["expedientes"], unidos)
    return r


def a_markdown(r):
    p = r["proyecto"]
    plata = lambda v: "-" if v is None else "{:,.0f}".format(v).replace(",", ".")
    celda = lambda v: "-" if v in (None, "") else re.sub(r"\s+", " ", str(v)).replace("|", "/")
    L = ["# %s" % p["nombre"], "", "**Código BIP:** %s · **Etapa actual:** %s · **Región:** %s · **Postulaciones:** %s a %s"
         % (p["codigo_bip"], celda(p["etapa_actual"]), celda(p["region"]), p["desde"], p["hasta"]),
         "", "Fuente: %s, corte %s." % (r["fuente"]["base"], r["fuente"]["corte"]), ""]
    if p["descripcion"]:
        L += [p["descripcion"], ""]
    for k, v in (("Localización", p["localizacion"]), ("Magnitud", p["magnitud"]), ("Beneficiarios", p["beneficiarios"]),
                 ("SEIA", p["seia"]), ("Instituciones", "; ".join(p["instituciones"])),
                 ("Nombres anteriores", "; ".join(p["otros_nombres"]))):
        if v:
            L.append("- **%s:** %s" % (k, celda(v)))
    for e, v in p["contrato_vigente_clp"].items():
        L.append("- **Contrato vigente, %s:** $%s" % (e, plata(v)))
    L += ["", "## Historial", "", "| Año | Postula a | RATE | Financia | Solicitado | Costo total | Asignado | Gastado |",
          "|---|---|---|---|---:|---:|---:|---:|"]
    for h in p["historial"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            h["anio"], celda(h["postula_a"]), celda(h["rate"]), celda(h["financia"]), plata(h["solicitado"]),
            plata(h["costo_total"]), plata(h["asignado"]), plata(h["gastado"])))
    otras = sorted({h["moneda"] for h in p["historial"]} - {"CLP"})
    if otras:
        L += ["", "Atención: hay montos en %s." % ", ".join(map(str, otras))]
    if p["cambios"]:
        L += ["", "## Cambios detectados", ""]
        L += ["- **%s** %s: %s → %s" % (c["anio"], c["tipo"], celda(c["antes"]), celda(c["despues"])) for c in p["cambios"]]
    if r["obra"]["unidos"]:
        L += ["", "## Otros códigos BIP de la misma obra", "", "| Código | Años | Nombre | Relación | Confianza | Motivo |", "|---|---|---|---|---|---|"]
        L += ["| %s | %s-%s | %s | %s | %s | %s |" % (x["codigo_bip"], x["desde"], x["hasta"], celda(x["nombre"]), x["relacion"],
                                                      x["confianza"], celda(x["motivo"])) for x in r["obra"]["unidos"]]
    L += ["", "## Historia completa", "", "| Fecha | Fuente | Referencia | Hecho | Relación |", "|---|---|---|---|---|"]
    L += ["| %s | %s | %s | %s | %s |" % tuple(celda(h[k]) for k in ("fecha", "fuente", "referencia", "hecho", "relacion"))
          for h in r["linea_de_tiempo"]]
    if p["relacionados"]:
        L += ["", "## Proyectos relacionados", "", "| Código | Relación | Nombre | Años | Origen |", "|---|---|---|---|---|"]
        L += ["| %s | %s | %s | %s-%s | %s |" % (x["codigo_bip"], x["relacion"], celda(x["nombre"]), x.get("desde", ""),
                                                  x.get("hasta", ""), x["origen"]) for x in p["relacionados"]]
    mp = r.get("mercado_publico")
    if mp:
        L += ["", "## Licitaciones en Mercado Público", ""]
        if mp["licitaciones"]:
            L += ["| Publicada | Código | Estado | Nombre | Monto | Confianza | Evidencia |", "|---|---|---|---|---|---|---|"]
            L += ["| %s | %s | %s | %s | %s | %s | %s |" % tuple(celda(x[k]) for k in (
                "fecha_publicacion", "codigo", "estado", "nombre", "monto", "confianza", "evidencia")) for x in mp["licitaciones"]]
        else:
            L.append("No se encontraron licitaciones de este proyecto.")
        L += ["", *["Aviso: no se pudo consultar %s" % e for e in mp["errores"]]]
    sea = r.get("seia")
    if sea:
        L += ["", "## Evaluación ambiental (SEIA)", "", "El BIP declara: %s." % celda(sea["declarado_en_bip"])]
        if sea["aviso"]:
            L += ["", sea["aviso"]]
        for e in sea["expedientes"]:
            L += ["", "### [%s](%s)" % (celda(e.get("nombre")), e["url"]), "",
                  "Estado: %s · %s · %s (%s)" % (celda(e.get("estado")), celda(e.get("forma")), e["confianza"], e["evidencia"]), ""]
            L += ["- %s **%s** %s%s" % (h["fecha"] or "s/f", h["etapa"], h["detalle"] or "",
                                        " ([archivo](%s))" % h["url"] if h["url"] else "") for h in e.get("hitos", [])]
            L += ["- [%s](%s) %s" % (celda(d["nombre"]), d["url"], d["fecha"] or "") for d in e.get("documentos", []) if d["tipo"] == "rca"]
    obs = [h for h in p["historial"] if h["observaciones_rate"]]
    if obs:
        L += ["", "## Observaciones del análisis técnico (RATE)"]
        for h in obs:
            L += ["", "### %s %s: %s" % (h["anio"], h["postula_a"], RATES.get(h["rate"], h["rate"] or "sin RATE")), "",
                  h["observaciones_rate"]]
    return "\n".join(L) + "\n"


def _log(msg):
    print(msg, file=sys.stderr, flush=True)  # stdout queda solo para el JSON


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nombre", nargs="?", help="nombre del proyecto o código BIP")
    ap.add_argument("--salida", metavar="DIR", help="guarda <codigo>.json y <codigo>.md en DIR")
    ap.add_argument("--listar", action="store_true", help="muestra candidatos sin extraer")
    ap.add_argument("--solo-bip", action="store_true", help="no consulta Mercado Público")
    ap.add_argument("--actualizar", action="store_true",
                    help="adelanta la descarga del último corte del CKAN (las consultas la hacen solas)")
    ap.add_argument("--revisar", action="store_true",
                    help="solo pregunta al portal si hay un corte nuevo (no descarga); código 5 si lo hay")
    a = ap.parse_args(argv)
    if a.revisar:
        r = revisar_corte(forzar=True)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 5 if r["hay_corte_nuevo"] or not r["corte_local"] else (1 if r["error_revision"] else 0)
    if not a.nombre and not a.actualizar:
        ap.error("falta el nombre del proyecto")
    try:
        if a.actualizar:
            actualizar(aviso=_log)
            if not a.nombre:
                return 0
        r = rastrear(a.nombre, a.listar, not a.solo_bip)
        if a.salida and r["estado"] == "ok":
            d = Path(a.salida)
            d.mkdir(parents=True, exist_ok=True)
            base = d / r["proyecto"]["codigo_bip"]
            base.with_suffix(".json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
            base.with_suffix(".md").write_text(a_markdown(r), encoding="utf-8")
            _log("Guardado: %s.json y .md" % base)
    except requests.RequestException as e:
        r = {"consulta": a.nombre, "estado": "error",
             "error": "Error de conexión con el BIP (Ministerio de Desarrollo Social): el servicio no respondió "
                      "o falló de su lado, no es un problema de la consulta. Vuelve a intentar en unos minutos. "
                      "Detalle: %s" % e}
    except Exception as e:
        r = {"consulta": a.nombre, "estado": "error", "error": "%s: %s" % (type(e).__name__, e)}
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return {"ok": 0, "ambiguo": 2, "no_encontrado": 3}.get(r["estado"], 1)


if __name__ == "__main__":
    sys.exit(main())
