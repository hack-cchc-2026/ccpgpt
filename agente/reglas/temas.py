"""Temas que una constructora debe revisar en toda licitación, y dónde se habla de ellos (sin LLM).

Las bases no siguen una plantilla, pero sí hablan de lo mismo. Para cada tema se puntúan los
pasajes de todos los documentos y se entregan los mejores, tal cual y con su página, para que el
modelo lea 20 fragmentos en vez de 100 páginas. El código ubica; el modelo interpreta.

estado del tema:
  encontrado      hay un título del tema, o un pasaje que lo regula (obliga, prohíbe o trae cifras)
  solo_mencion    se nombra de pasada: hay que leer la página antes de afirmar algo
  no_encontrado   ningún documento legible lo nombra. No prueba que no exista.
"""
import re

from agente.ingesta.estructura import paginas_indice, plano, secciones

# Patrones sobre texto sin tildes y en minúsculas. El orden es el de lectura sugerido.
TEMAS = {
    "causales_inadmisibilidad": ("Causales de inadmisibilidad o rechazo",
        r"inadmisib|fuera de bases|causal(es)? de (rechazo|exclusion)|rechazos? de las? ofertas?|ofertas? (sera|seran|quedara)n? rechazad"),
    "garantia_seriedad": ("Garantía de seriedad de la oferta", r"seriedad de (la |su )?(oferta|propuesta)|garantias? de seriedad"),
    "garantia_fiel_cumplimiento": ("Garantía de fiel cumplimiento",
        r"(garantia|boleta|poliza|caucion|caucionar|garantizar)[^.;]{0,80}fiel[^.;]{0,30}cumplimiento|fiel y oportuno cumplimiento"),
    "anticipo": ("Anticipo y su garantía", r"\banticipos?\b"),
    "retenciones": ("Retenciones", r"\bretencion(es)?\b(?! (de|en) (las )?(impulsion|agua|humedad))"),
    "multas": ("Multas y sanciones", r"\bmultas?\b|\bsancion(es)?\b"),
    "plazo_ejecucion": ("Plazo de ejecución", r"plazos? (total |maximo )?(de|para la) ejecucion|plazos? (maximo )?(del contrato|de (la|las) obras?|de entrega)"),
    "presupuesto_modalidad": ("Presupuesto y modalidad de contrato",
        r"presupuesto (oficial|estimado|disponible|referencial|maximo)|suma alzada|precios unitarios|monto (maximo )?disponible"),
    "reajuste": ("Reajuste de precios", r"\breajust\w+|polinomic"),
    "forma_pago": ("Forma de pago y estados de pago", r"formas? de pago|estados? de pago|del pago\b"),
    "experiencia": ("Experiencia exigida o evaluada", r"experiencia|obras similares|obras de similar"),
    "equipo_profesional": ("Equipo profesional exigido",
        r"profesional(es)? (residente|a cargo|de la obra)|residente de obra|administrador de obra|jefe de (obra|terreno)|prevencionista|equipo (profesional|de trabajo)"),
    "registro_contratistas": ("Registro o inscripción exigida",
        r"registros? (\w+ ){0,3}(de )?(contratistas|proveedores|consultores)|chileproveedores|\brenac\b|\brentes?\b|inscrit[oa]s? en"),
    "capacidad_economica": ("Capacidad económica exigida", r"capacidad economica|capital (de trabajo|comprobado|minimo|disponible)|patrimonio|linea de credito|estados? financieros?"),
    "visita_terreno": ("Visita a terreno", r"visitas? (informativa )?(a|al|en) (el )?terreno"),
    "consultas_aclaraciones": ("Consultas y aclaraciones", r"(consultas|preguntas) (y|o|e) (respuestas|aclaraciones)|aclaraciones|periodo de (consultas|preguntas)"),
    "criterios_evaluacion": ("Criterios de evaluación", r"(criterios?|pauta|metodologia)( y \w+)? (y pauta )?de evaluacion|evaluacion de (las )?(ofertas|propuestas)|ponderacion"),
    "prelacion_documentos": ("Orden de prelación de los documentos",
        r"(prelacion|precedencia|primara|prevalecera)[^.;]{0,120}(bases|planos|especificaciones|antecedentes|documentos|aclaraciones)|discrepancias?[^.;]{0,60}(entre|planos|bases|documentos)"),
    "subcontratacion": ("Subcontratación", r"subcontrat\w+"),
    "seguros": ("Seguros exigidos", r"\bseguros? (contra|de|todo|por|que)\b|polizas? de (seguro|responsabilidad)|todo riesgo"),
    "modificaciones_obra": ("Aumentos, modificaciones y ampliación de plazo",
        r"(modificacion(es)?|aumentos?|disminucion(es)?)( \w+){0,3} (de|del|al|de las?) (contrato|obras?|plazo)|obras (extraordinarias|adicionales|nuevas)|ampliacion(es)? de plazo"),
    "recepcion_obra": ("Recepción provisoria y definitiva", r"recepcion (provisoria|definitiva|final|de (la|las) obras?)|recepciones parciales"),
    "termino_anticipado": ("Término anticipado del contrato", r"(termino|terminacion) (administrativ\w+ )?anticipad|resciliacion|resolucion del contrato|termino del contrato"),
}
_RE = {t: re.compile(p) for t, (_, p) in TEMAS.items()}
_CIFRA = re.compile(r"\d+([.,]\d+)?\s*(%|utm|uf\b|dias|meses|anos|por (ciento|mil)|pesos)|\$\s*\d|\d+/\d+|(uno|dos|tres|cinco|diez) por (mil|ciento)")
_REGULA = re.compile(r"\bdeber(a|an)\b|\bno (se )?(considera|aplica|contempla|requiere|exig|acepta|admit|otorga|permit|habra|estara|podra)\w*|\bsera(n)?\b|"
                     r"\bpodra(n)?\b|obligatori|se (aplicara|exigira|cobrara|descontara|pagara|retendra|declarara)")
# Basta con esto para que un pasaje regule el tema, aunque no traiga cifras: lo niega u obliga.
_DEFINE = re.compile(r"\bsin (derecho a )?(reajuste|anticipo|retencion|visita|garantia)\w*|\bno (se )?(considera|contempla|requiere|exig|otorga)\w* \w+|obligatori[oa]")
_TITULO_SOLO = {"seguros": "seguro"}             # títulos de una palabra, ambigua dentro de un párrafo
_FIN_FRASE = re.compile(r"[.;:]\s|\n\s*\n")
LARGO = 420                                       # caracteres por fragmento
PESO_TIPO = {"bases_administrativas": 1.0, "aclaraciones": 1.0, "otro": 0.8, "eett": 0.6}


def _fragmento(texto: str, inicio: int, largo: int, titulo: bool) -> tuple[int, int]:
    """Tramo literal de la página que contiene la coincidencia y parte donde parte la idea."""
    if titulo:
        ini = texto.rfind("\n", 0, inicio) + 1
    else:
        desde = max(0, inicio - largo // 3)
        cortes = [m.end() for m in _FIN_FRASE.finditer(texto, desde, inicio)]
        ini = cortes[-1] if cortes else (texto.find(" ", desde, inicio) + 1 or inicio)
    fin = min(len(texto), ini + largo)
    if fin < len(texto):
        corte = texto.rfind(" ", ini, fin)
        fin = corte if corte > inicio else fin
    return ini, fin


def _pasajes_de_pagina(tema: str, llano: str, texto: str, titulos: list[dict], base: float, largo: int) -> list[dict]:
    """Coincidencias de un tema en una página, juntando las que caen en el mismo fragmento."""
    salida = []
    solo = _TITULO_SOLO.get(tema)
    marcas = [(m.start(), m.end()) for m in _RE[tema].finditer(llano)]
    if solo:
        marcas += [(s["fin"] - 1, s["fin"]) for s in titulos if plano(s["titulo"]).startswith(solo)]
    for inicio, fin_marca in sorted(marcas):
        previo = salida[-1] if salida else None
        titulo = next((s for s in titulos if s["pos"] <= inicio <= s["fin"]), None)
        if previo and inicio < previo["fin"] and not titulo:
            previo["n"] += 1
            continue
        ini, fin = _fragmento(texto, titulo["pos"] if titulo else inicio, largo, bool(titulo))
        trozo = llano[ini:fin]
        cerca = llano[max(ini, inicio - 60):min(fin, fin_marca + 60)]
        regula, cifra = bool(_REGULA.search(trozo)), bool(_CIFRA.search(trozo))
        # Un título sin nada debajo (una lista de nombres) no regula el tema.
        puntos = base * ((4 if titulo["fuerte"] else 2.5) if titulo else 0) + base * (1.5 * regula + 1.5 * cifra)
        salida.append({"ini": ini, "fin": fin, "n": 1, "titulo": titulo and titulo["titulo"], "puntos": puntos,
                       "regula": bool(titulo) or (regula and cifra) or bool(_DEFINE.search(cerca))})
    for p in salida:
        p["puntos"] += min(p.pop("n"), 4) * 0.4
    return salida


def ubicar(documentos: list[dict], temas: list[str] | None = None, por_tema: int = 3, largo: int = LARGO) -> dict[str, dict]:
    """documentos: [{doc_id, tipo, paginas: [(n, texto)]}] -> {tema: {nombre, estado, paginas, pasajes}}.

    Las planillas, láminas y actas de evaluación no regulan la oferta: quedan fuera."""
    temas = list(temas or TEMAS)
    hallados: dict[str, list[dict]] = {t: [] for t in temas}
    for d in documentos:
        base = PESO_TIPO.get(d["tipo"], 0)
        if not base:
            continue
        indice = paginas_indice(d["paginas"])
        titulos: dict[int, list[dict]] = {}
        for s in secciones(d["paginas"]):
            titulos.setdefault(s["pagina"], []).append({**s, "fin": s["pos"] + len(s["titulo"]) + len(s["num"] or "") + 6})
        for n, texto in d["paginas"]:
            if n in indice or not texto.strip():
                continue
            # Un salto de línea cae en medio de «plazo de\nejecución»: mismo largo, sin saltos.
            llano = re.sub(r"\s", " ", plano(texto))
            for t in temas:
                for p in _pasajes_de_pagina(t, llano, texto, titulos.get(n, []), base, largo):
                    hallados[t].append({"doc_id": d["doc_id"], "pagina": n, "texto": texto[p["ini"]:p["fin"]].strip(), **p})
    salida = {}
    for t in temas:
        orden = sorted(hallados[t], key=lambda p: (-p["puntos"], p["doc_id"], p["pagina"], p["ini"]))
        elegidos, textos = [], set()
        for p in orden:
            clave = re.sub(r"\W+", "", plano(p["texto"]))[:120]      # la misma cláusula copiada en otro anexo
            if clave in textos:
                continue
            textos.add(clave)
            elegidos.append(p)
            if len(elegidos) == por_tema:
                break
        paginas: dict[str, list[int]] = {}
        for p in orden[:12]:
            if p["pagina"] not in paginas.setdefault(p["doc_id"], []):
                paginas[p["doc_id"]].append(p["pagina"])
        salida[t] = {"nombre": TEMAS[t][0],
                     "estado": ("no_encontrado" if not orden else
                                "encontrado" if any(p["regula"] for p in orden) else "solo_mencion"),
                     "menciones": len(orden),
                     "paginas": {d: ns[:5] for d, ns in paginas.items()},          # de más a menos relevante
                     "pasajes": [{"doc_id": p["doc_id"], "pagina": p["pagina"],
                                  **({"seccion": p["titulo"]} if p["titulo"] else {}), "texto": p["texto"]}
                                 for p in elegidos]}
    return salida
