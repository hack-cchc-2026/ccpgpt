"""Junta los códigos BIP que son de una misma obra. Solo reglas y sin LLM; cada unión dice por qué se hizo.

Un proyecto real suele tener varios códigos: se reingresa, se reemplaza o se postula por partes. Se unen si:
- uno cita al otro como duplicado, reemplazo o código vigente, o lo declara sustituto y los nombres se parecen; o
- están en la misma región, comuna y sector, y tienen el mismo nombre propio (sin contar el verbo ni el equipamiento).

Cuidado aprendido de los datos: 1 de cada 5 «sustitutos» del BIP no se parece en nada al proyecto, y los programas
que se repiten cada año («conservación red vial») comparten nombre sin ser la misma obra. Esos no se unen.
"""
import collections
import json
import re
from pathlib import Path

ORIGEN_REGION = {186: 176, 184: 178, 185: 169}   # regiones nuevas -> aquella de la que salieron
MAX_UNIDOS = 60      # los omitidos se informan en obra.sin_mostrar
ORDEN = {"mismo proyecto": 0, "misma obra, otro intento": 1, "misma obra, otra intervención": 2}
ANIOS_REINGRESO = 5
# No distinguen una obra de otra en el mismo lugar.
GENERICAS = set("""INFRAESTRUCTURA APS EDIFICIO EMERGENCIA AMBULANCIA AMBULANCIAS BASICA BASICO EQUIPADA EQUIPO EQUIPOS EQUIPAMIENTO
    CAMIONETA CAMIONETAS VEHICULO VEHICULOS MINIBUS FURGON MOBILIARIO AUTOCLAVE RURAL URBANO URBANA GENERAL DR DRA SOBRE ACCESO
    ACCESOS OPERACION MANTENCION RELOCALIZACION TERMINACION INTEGRAL PARCIAL TOTAL CUBIERTA CUBIERTAS TECHUMBRE TECHUMBRES
    BODEGA FARMACIA LABORATORIO CLINICO 4X4 CALDERA CALDERAS ELECTRICO ELECTRICA ELECTRICOS RED REDES SISTEMA SERVICIO DIAGNOSTICO
    ESTUDIO PREFACTIBILIDAD FACTIBILIDAD ANTEPROYECTO CENTRO ESTABLECIMIENTO NUEVO NUEVA ANEXO DEPENDENCIAS SAR SAPU IMPLEMENTACION
    NORMALIZACION REGULARIZACION FURGONES TRASLADO PACIENTES DIALIZADOS MINIBUSES ISLA""".split())
IGUALES = {"CONSULTORIO": "CESFAM", "LICEO": "ESCUELA", "COLEGIO": "ESCUELA", "SSR": "APR"}
# Basta el tipo y la comuna para saber cuál es: suele haber uno.
UNICOS = set("CESFAM HOSPITAL POSTA CECOSF CEMENTERIO BIBLIOTECA CONSISTORIAL ARMAS AERODROMO AEROPUERTO MATADERO RODOVIARIO COSAM".split())
CON_NOMBRE = UNICOS | {"ESCUELA", "JARDIN"}        # establecimientos con nombre de persona o lugar
TIPOS = CON_NOMBRE | set("""PLAZA PLAZAS PARQUE SEDE SEDES SOCIAL CANCHA MULTICANCHA GIMNASIO ESTADIO CENTRO CAMINO CAMINOS RUTA CALLE
    CALLES VEREDA VEREDAS PAVIMENTO PAVIMENTOS PUENTE PASARELA APR AGUA POTABLE ALCANTARILLADO LUMINARIAS ALUMBRADO PUBLICO
    COMUNITARIO DEPORTIVO DEPORTIVA INFANTIL SALA CUNA VIAL COMISARIA TENENCIA RETEN CUARTEL BOMBEROS CICLOVIA AREAS VERDES VILLA
    POBLACION JUNTA VECINOS DIVERSOS DIVERSAS VARIOS VARIAS SECTORES LOCALIDAD LOCALIDADES RURALES URBANAS NORTE SUR ORIENTE
    EDUCACIONAL BASICA MEDIA INTERNADO PONIENTE MUNICIPALIDAD MUNICIPAL CAMION CAMIONES MAQUINARIA BASICOS GLOBAL AVENIDA""".split())
PROGRAMAS = set("""PROGRAMA TRANSFERENCIA CAPACITACION DIFUSION APLICACION FORTALECIMIENTO CATASTRO PROTECCION PREVENCION ADMINISTRACION
    MANEJO INVESTIGACION FOMENTO GLOBAL LEVANTAMIENTO""".split())
MENORES = set("CONSERVACION ADQUISICION EQUIPAMIENTO AMBULANCIA AMBULANCIAS CAMIONETA VEHICULO VEHICULOS REPARACION EMERGENCIA AUTOCLAVE "
              "FURGONES CAMION BODEGA FARMACIA LABORATORIO ELECTRICO ELECTRICA ELECTRICOS ELECTRICAS CUBIERTA CUBIERTAS CALEFACCION "
              "CALDERA CALDERAS OPERACION MANTENCION TECHUMBRE TECHUMBRES DIAGNOSTICO EQUIPOS MINIBUS FURGON MOBILIARIO".split())
PROVINCIAS = set("CHILOE LLANQUIHUE VALDIVIA RANCO CAUTIN MALLECO ARAUCO NUBLE BIOBIO LINARES TALCA CURICO COLCHAGUA CACHAPOAL "
                 "ELQUI LIMARI CHOAPA LOA CHANARAL".split())
_REEMPLAZO = re.compile(r"DUPLIC|SUSTITU|REEMPLAZ|VIGENTE|\bVIG\b|MISM[OA] (PROYECTO|INICIATIVA)", re.I)


_ORDINAL = re.compile(r"\b(PRIMER|SEGUND|TERCER|CUART|QUINT|SEXT|SEPTIM|OCTAV|NOVEN|DECIM)[OA]?\b(?! ETAPA)")
COMUNAS_CLAVE_GENERICA = 4   # un nombre repetido en tantas comunas («camión tolva») no identifica una obra
RARA, PESO_NOMBRE = 7.0, 12.0    # rareza de una palabra, y del nombre propio completo


def _anio(t):
    return bool(re.fullmatch(r"(19|20)\d\d", t))


class Uniones:
    """Índice de obras sobre un `Bip` ya cargado."""

    def __init__(self, bip, acciones, tokens, normalizar):
        import polars as pl
        self.bip, self.acciones, self.tokens, self.normalizar = bip, acciones, tokens, normalizar
        d = (pl.scan_parquet(bip.ruta).select("EBI_CODIGO", "EBI_ANO_POSTULA", "REG_CLAVE", "CMN_CLAVE", "SEC_CLAVE", "EBI_INS_RESPONSABLE")
             .sort("EBI_ANO_POSTULA").group_by("EBI_CODIGO")
             .agg(pl.col("REG_CLAVE").drop_nulls().last(), pl.col("CMN_CLAVE").drop_nulls().last(),
                  pl.col("SEC_CLAVE").drop_nulls().last(), pl.col("EBI_INS_RESPONSABLE").drop_nulls().last()).collect())
        self.ficha, votos = {}, collections.defaultdict(collections.Counter)
        for cod, reg, cmn, sec, resp in d.iter_rows():
            reg, cmn = int(reg or 0), int(cmn) if cmn else None
            self.ficha[cod] = (ORIGEN_REGION.get(reg, reg), cmn, str(sec))
            m = re.match(r"(?:I\.? )?MUNICIPALIDAD DE (.+)", resp or "")
            if cmn and m:
                votos[cmn][m[1]] += 1
        # La base no trae el nombre de la comuna: es el del municipio que más postula en ella.
        self.nombre_comuna = {c: re.sub(r" REGION .*", "", v.most_common(1)[0][0]).title() for c, v in votos.items()}
        self.comuna = {c: set(tokens(n)) for c, n in self.nombre_comuna.items()}
        comunas = json.loads((Path(__file__).resolve().parents[1] / "extractor" / "comunas.json").read_text(encoding="utf-8"))["comunas"]
        self.nombres_comuna = sorted((normalizar(c) for c in comunas), key=len, reverse=True)
        self.lugares = PROVINCIAS | {t for c in self.nombres_comuna for t in tokens(c)}
        self._re_comuna = re.compile(r"\bCOMUNAS? (?:DE |DEL )?(%s)\b" % "|".join(map(re.escape, self.nombres_comuna)))
        self.lugar, self.ordinal = {}, {}            # lo que dice el propio nombre
        comunas_de = collections.defaultdict(set)
        self.por_clave, self.claves, self.filas = collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(list)
        self.cods, self.noms = bip.nombres["EBI_CODIGO"].to_list(), bip.nombres["EBI_NOMBRE"].to_list()
        self.desde, self.hasta = bip.nombres["desde"].to_list(), bip.nombres["hasta"].to_list()
        for i, (cod, nombre) in enumerate(zip(self.cods, self.noms)):
            self.filas[cod].append(i)
            k = self.clave(cod, bip.toks[i], nombre)
            if k:
                self.claves[cod].add(k)
                self.por_clave[self.ficha[cod][0], self.ficha[cod][2], k].add(cod)
                comunas_de[k].add(self.ficha[cod][1])
        genericas = {k for k, v in comunas_de.items() if len(v - {None}) >= COMUNAS_CLAVE_GENERICA and not k & CON_NOMBRE}
        for c, ks in self.claves.items():
            ks -= genericas

    def clave(self, cod, toks, nombre):
        """Nombre propio de la obra, como conjunto de palabras; None si no alcanza para identificarla."""
        toks = [IGUALES.get(t, t) for t in toks]
        if PROGRAMAS & set(toks):
            return None
        k = {t for t in toks if t not in self.acciones and t not in GENERICAS and not _anio(t)}
        anios = {t for t in toks if _anio(t)}
        lugar = set(self.comuna.get(self.ficha[cod][1], ()))
        mayus = nombre.upper()
        if "COMUNA" in mayus or any(x in mayus for x in ("PRIM", "SEGUND", "TERC", "CUART", "QUINT")):
            norm = self.normalizar(nombre)
            m, o = self._re_comuna.search(norm), _ORDINAL.findall(norm)
            if m:
                self.lugar[cod] = m[1]
                lugar |= set(self.tokens(m[1]))
            if o:
                self.ordinal[cod] = set(o)
        propio = k - lugar
        if propio - TIPOS:
            k = propio
        elif not (k & UNICOS and k & lugar):     # «plaza», «sede social»: hay muchas en cada comuna
            return None
        return frozenset(k | anios) if not k & UNICOS else frozenset(k)

    def _misma_comuna(self, a, b):
        x, y = self.ficha[a][1], self.ficha[b][1]
        if x is not None and y is not None:
            return x == y
        p, q = self.lugar.get(a), self.lugar.get(b)
        return not (p and q) or p == q

    def _compatibles(self, a, b, k):
        """Sin contradicción de comuna ni de número («primer» y «segundo» juzgado)."""
        oa, ob = self.ordinal.get(a), self.ordinal.get(b)
        if not self._misma_comuna(a, b) or (oa and ob and oa != ob):
            return False
        if self.ficha[a][1] is None or self.ficha[b][1] is None:    # comuna desconocida: exige un nombre poco común
            w = [self.bip.pesos[t] for t in k - TIPOS]
            return max(w, default=0) >= RARA or (bool(k & CON_NOMBRE) and len(w) >= 2 and sum(w) >= PESO_NOMBRE - 2)
        return True

    def _por_nombre(self, cod):
        """Códigos con el mismo nombre propio, en la misma región, sector y comuna."""
        reg, cmn, sec = self.ficha[cod]
        salida = {}
        for k in self.claves.get(cod, ()):
            for c in self.por_clave[reg, sec, k]:
                if c != cod and self._compatibles(cod, c, k):
                    salida[c] = "mismo nombre propio (%s), región y sector" % " ".join(sorted(k))
            if not k & CON_NOMBRE:
                continue
            vistos = set()
            for t in k - TIPOS:
                filas = self.bip.inverso.get(t, ())
                if len(filas) > 2500:
                    continue
                for i in filas:
                    c = self.cods[i]
                    if c == cod or c in salida or c in vistos or self.ficha[c][0] != reg or self.ficha[c][2] != sec:
                        continue
                    vistos.add(c)
                    for z in self.claves.get(c, ()):
                        comun = (k & z) - TIPOS
                        if not (k & z & CON_NOMBRE) or not self._compatibles(cod, c, k & z):
                            continue
                        sobra = k ^ z
                        sin_comuna = not (cmn and self.ficha[c][1])
                        if sin_comuna and sobra & self.lugares:     # «hospital… Copiapó» y «hospital… Huasco»
                            continue
                        if (k <= z or z <= k) and sobra <= self.lugares and len(comun - self.lugares) >= 1 and not sin_comuna:
                            salida[c] = "mismo nombre propio (%s) y comuna" % " ".join(sorted(k & z))
                        elif cmn and len(k ^ z) == 1 and len(comun) >= 2 and not any(x.isdigit() for x in k ^ z):
                            salida[c] = "mismo establecimiento y comuna, con el nombre más o menos completo"
                        elif "HOSPITAL" in k & z and (k <= z or z <= k) and sum(self.bip.pesos[x] for x in comun) >= (
                                PESO_NOMBRE / 2 if cmn and self.ficha[c][1] else PESO_NOMBRE):
                            salida[c] = "es parte del mismo hospital (%s)" % " ".join(sorted(k & z))
        return salida

    def _parecido(self, a, b):
        A, B = ({t for i in self.filas[c] for t in self.bip.toks[i]} - self.acciones for c in (a, b))
        w = lambda s: sum(self.bip.pesos[t] for t in s)
        return w(A & B) / max(1e-9, min(w(A), w(B)))

    def _menor(self, cod):
        t = set(self.bip.toks[self.filas[cod][-1]])
        return bool(t & MENORES)

    def _partes(self, cod):
        """Cuánto agrega el nombre al de la obra: «bodega farmacia del CESFAM X» es una parte de «CESFAM X»."""
        t = {IGUALES.get(x, x) for x in self.bip.toks[self.filas[cod][-1]]}
        propio = set().union(*self.claves.get(cod, ())) & CON_NOMBRE
        return min(map(len, self.claves.get(cod) or [()])) + len((t & (GENERICAS | TIPOS)) - propio - {"DR", "DRA", "RURAL", "GENERAL", "SISTEMA", "SERVICIO", "CENTRO"}) if propio else 0

    def tramo(self, cod):
        return min(self.desde[i] for i in self.filas[cod]), max(self.hasta[i] for i in self.filas[cod])

    def unir(self, cod, relacionados=()):
        """Los demás códigos de la obra de `cod`: [{codigo_bip, relacion, confianza, motivo, ...}]."""
        hallados = {}
        for x in relacionados:
            c = x["codigo_bip"]
            if c not in self.ficha or c == cod:
                continue
            if x["relacion"] == "SUSTITUTO" and self._parecido(cod, c) >= 0.6 and self._misma_comuna(cod, c):
                hallados[c] = ("confirmada", "el BIP lo declara sustituto y los nombres se parecen")
            elif x["relacion"] == "CITADO EN TEXTO" and _REEMPLAZO.search(x["origen"]) and self._parecido(cod, c) >= 0.4:
                hallados[c] = ("confirmada", x["origen"])
        directos = list(hallados)
        for base in [cod, *directos]:
            for c, motivo in self._por_nombre(base).items():
                if c != cod and self._misma_comuna(cod, c):
                    hallados.setdefault(c, ("probable", motivo))
        d0, h0 = self.tramo(cod)
        salida = []
        for c, (confianza, motivo) in hallados.items():
            d, h = self.tramo(c)
            cerca = max(d, d0) - min(h, h0) <= ANIOS_REINGRESO
            mayores = not self._menor(cod) and not self._menor(c)
            relacion = ("mismo proyecto" if confianza == "confirmada" or (cerca and mayores and "parte del" not in motivo) else
                        "misma obra, otro intento" if mayores and "parte del" not in motivo else "misma obra, otra intervención")
            salida.append({"codigo_bip": c, "nombre": self.noms[self.filas[c][-1]], "desde": d, "hasta": h,
                           "relacion": relacion,
                           "confianza": confianza, "motivo": motivo})
        return sorted(salida, key=lambda x: (ORDEN[x["relacion"]], x["desde"], x["codigo_bip"]))

    def agrupar(self, candidatos):
        """Candidatos (uno por código) -> obras, en el mismo orden. Cada obra lleva sus códigos."""
        por_codigo = {c["codigo_bip"]: c for c in candidatos}
        grupos, visto = [], set()
        for c in candidatos:
            if c["codigo_bip"] in visto:
                continue
            g = [c["codigo_bip"]]
            for x in g:                                    # crece mientras recorre: cierre transitivo
                for y in self._por_nombre(x):
                    if y in por_codigo and y not in visto and y not in g and all(self._misma_comuna(y, z) for z in g):
                        g.append(y)
            visto.update(g)
            # principal: la obra completa antes que una parte; luego la de más historia, y la que mejor calzó
            t = self.tramo
            p = max(g, key=lambda y: (not self._menor(y), -self._partes(y), t(y)[1] - t(y)[0], -g.index(y)))
            grupos.append({**por_codigo[p], "comuna": self.nombre_comuna.get(self.ficha[p][1]), "codigos": sorted(g), "desde": min(t(y)[0] for y in g), "hasta": max(t(y)[1] for y in g)})
        return grupos
