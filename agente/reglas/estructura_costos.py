"""Estructura de costos de la empresa: entrada, importación y cruce con el presupuesto oficial.

El presupuesto oficial (ficha + itemizado traídos al presente con INE IPMIC) dice cuánto paga
el mandante. Este módulo agrega lo que solo la constructora sabe: cuánto le cuesta a ella
ejecutar cada partida (sus APU), cómo se compone su costo directo (materiales, mano de obra,
equipos, subcontratos) y sus gastos generales y utilidad.

Con esos datos el cruce entrega, de forma determinista:
- costo directo de la empresa partida por partida (cantidad oficial × costo unitario propio),
  con sus costos llevados a la misma fecha que el presupuesto si se indica su mes;
- partidas donde el precio oficial actualizado no cubre el costo directo más gastos generales;
- costo total (directo + gastos generales) y precio mínimo con la utilidad de la empresa,
  comparados con el presupuesto oficial actualizado;
- el peso de materiales y la utilidad propios, para que la prueba de estrés y el motor de
  riesgo dejen de usar los supuestos fijos (55 % materiales, costo = 88 % del presupuesto).

Sin red. Todo lo que no viene de la empresa se marca como supuesto.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

COMPONENTES = ("materiales", "mano_obra", "equipos", "subcontratos")
# Bajo esta cobertura del itemizado con APU propios, el costo total depende sobre todo del supuesto.
COBERTURA_MINIMA_CONFIABLE = 0.50
EXTENSIONES_IMPORTABLES = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm")
MAX_FILAS_IMPORTACION = 20_000


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s.lower()).strip()


def normalizar_codigo(codigo) -> str:
    """«2.1.», «02.01» y « 2.1 » son la misma partida."""
    s = _norm(codigo).replace(" ", "").rstrip(".")
    partes = [(p.lstrip("0") or "0") if p.isdigit() else p for p in s.split(".")]
    return ".".join(partes)


def _q_clp(valor: Decimal) -> int:
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _q(valor: Decimal, dec: int = 4) -> float:
    return float(valor.quantize(Decimal(10) ** -dec, rounding=ROUND_HALF_UP))


def _num(nombre: str, valor, minimo: float | None = None, maximo: float | None = None) -> Decimal:
    if isinstance(valor, bool) or valor is None:
        raise ValueError(f"«{nombre}» debe ser un número.")
    if isinstance(valor, str):
        valor = parsear_monto(valor)
        if valor is None:
            raise ValueError(f"«{nombre}» debe ser un número.")
    try:
        d = Decimal(str(valor))
    except Exception as e:
        raise ValueError(f"«{nombre}» debe ser un número, no «{valor}».") from e
    if not d.is_finite():
        raise ValueError(f"«{nombre}» debe ser un número finito.")
    if minimo is not None and d < Decimal(str(minimo)):
        raise ValueError(f"«{nombre}» no puede ser menor que {minimo}.")
    if maximo is not None and d > Decimal(str(maximo)):
        raise ValueError(f"«{nombre}» no puede ser mayor que {maximo}.")
    return d


def parsear_monto(texto) -> float | None:
    """Montos chilenos: «$ 12.500», «12.500,75», «12500.5», «1.234.567». None si no es número."""
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        return float(texto)
    s = str(texto or "").strip().replace("$", "").replace("CLP", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")          # 12.500 = doce mil quinientos
    try:
        return float(s)
    except ValueError:
        return None


def _porcentaje(nombre: str, valor) -> Decimal:
    """Acepta 12 (por ciento) o 0,12 (fracción); devuelve fracción."""
    d = _num(nombre, valor, minimo=0)
    if d > 1:
        d = d / Decimal(100)
    if d > Decimal("0.9"):
        raise ValueError(f"«{nombre}» sobre 90 % no es plausible: revisa la cifra.")
    return d


def normalizar_estructura(raw: dict) -> dict:
    """Valida la estructura entregada por la empresa y la deja en un formato único.

    Campos (todos opcionales, pero debe venir al menos uno útil):
      empresa: nombre o etiqueta.
      fecha_costos: mes de los precios de la empresa («2026-06»). Si viene, sus costos se
        llevan con INE IPMIC a la misma fecha que el presupuesto.
      composicion: {materiales, mano_obra, equipos, subcontratos} en fracción o %.
      gastos_generales_pct / utilidad_pct: sobre costo directo / sobre costo total (12 o 0,12).
      costo_directo_clp: costo directo total estimado por la empresa.
      costos_unitarios: [{codigo, costo_unitario_clp, descripcion?}] = APU propios por partida.
    """
    if not isinstance(raw, dict):
        raise ValueError("La estructura de costos debe ser un objeto.")
    out: dict = {"empresa": None, "fecha_costos": None, "composicion": None,
                 "gastos_generales_pct": None, "utilidad_pct": None,
                 "costo_directo_clp": None, "costos_unitarios": []}

    if raw.get("empresa") is not None:
        out["empresa"] = str(raw["empresa"]).strip()[:120] or None

    if raw.get("fecha_costos"):
        from agente.reglas.presupuesto import normalizar_anio_mes
        out["fecha_costos"] = normalizar_anio_mes(str(raw["fecha_costos"]))[0]

    comp = raw.get("composicion")
    if comp is not None:
        if not isinstance(comp, dict):
            raise ValueError("«composicion» debe ser un objeto {materiales, mano_obra, equipos, subcontratos}.")
        desconocidos = set(comp) - set(COMPONENTES)
        if desconocidos:
            raise ValueError(f"«composicion» tiene claves desconocidas: {', '.join(sorted(desconocidos))}. "
                             f"Usa {', '.join(COMPONENTES)}.")
        valores = {k: _num(f"composicion.{k}", v, minimo=0) for k, v in comp.items() if v is not None}
        total = sum(valores.values(), Decimal(0))
        if total <= 0:
            raise ValueError("La suma de «composicion» debe ser mayor a cero.")
        # 55 + 30 + 15 (en %) o 0,55 + 0,30 + 0,15: se normaliza a fracciones que suman 1.
        out["composicion"] = {k: _q(valores.get(k, Decimal(0)) / total) for k in COMPONENTES}
        out["composicion_suma_original"] = _q(total, 2)

    if raw.get("gastos_generales_pct") is not None:
        out["gastos_generales_pct"] = _q(_porcentaje("gastos_generales_pct", raw["gastos_generales_pct"]))
    if raw.get("utilidad_pct") is not None:
        out["utilidad_pct"] = _q(_porcentaje("utilidad_pct", raw["utilidad_pct"]))

    if raw.get("costo_directo_clp") is not None:
        d = _num("costo_directo_clp", raw["costo_directo_clp"])
        if d <= 0:
            raise ValueError("«costo_directo_clp» debe ser mayor a cero.")
        out["costo_directo_clp"] = _q_clp(d)

    cus = raw.get("costos_unitarios") or []
    if isinstance(cus, dict):       # {"2.1": 12500, ...}
        cus = [{"codigo": k, "costo_unitario_clp": v} for k, v in cus.items()]
    if not isinstance(cus, list):
        raise ValueError("«costos_unitarios» debe ser una lista de {codigo, costo_unitario_clp}.")
    vistos: dict[str, dict] = {}
    for i, f in enumerate(cus, 1):
        if not isinstance(f, dict) or not str(f.get("codigo") or "").strip():
            raise ValueError(f"«costos_unitarios» fila {i}: falta «codigo» de la partida.")
        cu = _num(f"costos_unitarios fila {i} ({f['codigo']})", f.get("costo_unitario_clp"), minimo=0)
        cod = normalizar_codigo(f["codigo"])
        vistos[cod] = {"codigo": str(f["codigo"]).strip(), "codigo_norm": cod,
                       "costo_unitario_clp": float(cu),
                       "descripcion": (str(f.get("descripcion")).strip()[:200]
                                       if f.get("descripcion") else None)}
    out["costos_unitarios"] = list(vistos.values())

    if not any((out["composicion"], out["gastos_generales_pct"] is not None,
                out["utilidad_pct"] is not None, out["costo_directo_clp"], out["costos_unitarios"])):
        raise ValueError("La estructura de costos no trae datos: indica composicion, gastos_generales_pct, "
                         "utilidad_pct, costo_directo_clp o costos_unitarios.")
    return out


# --- Importación de APU desde planilla ------------------------------------------------------

_COL_CODIGO = ("codigo", "cod", "item", "partida", "n", "no", "nro", "numero")
_COL_COSTO = ("costo unitario", "costo_unitario", "costo directo unitario", "cu", "costo",
              "precio unitario", "precio_unitario", "p.u.", "pu", "valor unitario", "unitario")
_COL_DESC = ("descripcion", "designacion", "glosa", "nombre", "detalle")


def _indice_columna(cabecera: list[str], candidatos: tuple[str, ...]) -> int | None:
    norm = [_norm(c) for c in cabecera]
    for cand in candidatos:                 # exacta primero
        if cand in norm:
            return norm.index(cand)
    for cand in candidatos:                 # luego «contiene» (solo candidatos largos)
        if len(cand) < 4:
            continue
        for i, c in enumerate(norm):
            if cand in c:
                return i
    return None


def _filas_desde_archivo(ruta: Path) -> list[list]:
    ext = ruta.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
        try:
            ws = wb.active
            return [list(f) for _, f in zip(range(MAX_FILAS_IMPORTACION + 50),
                                            ws.iter_rows(values_only=True))]
        finally:
            wb.close()
    texto = ruta.read_text(encoding="utf-8-sig", errors="replace")
    muestra = texto[:4096]
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=";,\t|")
    except csv.Error:
        class dialecto(csv.excel):
            delimiter = ";" if muestra.count(";") >= muestra.count(",") else ","
    return [f for _, f in zip(range(MAX_FILAS_IMPORTACION + 50), csv.reader(io.StringIO(texto), dialecto))]


def importar_costos_unitarios(ruta: str | Path) -> dict:
    """Lee una planilla de APU propios (CSV o Excel) con columnas de código y costo unitario.

    Busca la fila de cabecera en las primeras 30 filas. Devuelve los costos y las filas omitidas,
    para que la persona vea qué no se pudo leer.
    """
    ruta = Path(ruta).expanduser()
    if ruta.suffix.lower() not in EXTENSIONES_IMPORTABLES:
        raise ValueError(f"Formato no soportado ({ruta.suffix}). Usa {', '.join(EXTENSIONES_IMPORTABLES)}.")
    if not ruta.is_file():
        raise ValueError(f"No existe el archivo {ruta}.")
    filas = _filas_desde_archivo(ruta)

    cab_idx = i_cod = i_cu = i_desc = None
    for n, fila in enumerate(filas[:30]):
        cab = ["" if c is None else str(c) for c in fila]
        a, b = _indice_columna(cab, _COL_CODIGO), _indice_columna(cab, _COL_COSTO)
        if a is not None and b is not None and a != b:
            cab_idx, i_cod, i_cu, i_desc = n, a, b, _indice_columna(cab, _COL_DESC)
            break
    if cab_idx is None:
        raise ValueError("No encontré la cabecera: la planilla debe tener una columna de código de partida "
                         "(«código», «ítem» o «partida») y una de costo unitario («costo unitario», «P.U.»).")

    costos, omitidas = [], []
    for n, fila in enumerate(filas[cab_idx + 1:], start=cab_idx + 2):
        if len(costos) >= MAX_FILAS_IMPORTACION:
            omitidas.append({"fila": n, "motivo": f"sobre el máximo de {MAX_FILAS_IMPORTACION} filas"})
            break
        celdas = list(fila) + [None] * 3
        cod = celdas[i_cod]
        if cod is None or not str(cod).strip():
            continue
        cu = parsear_monto(celdas[i_cu])
        if cu is None:
            continue                         # títulos de capítulo o filas sin costo
        if cu < 0:
            omitidas.append({"fila": n, "codigo": str(cod), "motivo": "costo negativo"})
            continue
        desc = celdas[i_desc] if i_desc is not None else None
        costos.append({"codigo": str(cod).strip(), "costo_unitario_clp": cu,
                       "descripcion": str(desc).strip() if desc else None})
    if not costos:
        raise ValueError("La planilla no tiene filas con código y costo unitario numérico.")
    return {"archivo": str(ruta), "fila_cabecera": cab_idx + 1, "costos_unitarios": costos,
            "n_filas_leidas": len(costos), "filas_omitidas": omitidas[:50]}


# --- Cruce con el presupuesto oficial actualizado -------------------------------------------

def _llevar_a_fecha(monto: Decimal, desde: str | None, hasta: str | None, *, division: str,
                    serie: dict | None, ipmic: dict | None) -> tuple[Decimal, float | None]:
    """Reajusta un costo propio de su mes al mes del presupuesto con la misma serie INE."""
    if not desde or not hasta or desde == hasta or monto <= 0:
        return monto, None
    from agente.reglas.presupuesto import actualizar_presupuesto_global
    grupo = serie["codigo"] if serie and serie.get("nivel") == "grupo" else None
    div = serie["codigo"] if serie and serie.get("nivel") == "division" else division
    res = actualizar_presupuesto_global(monto, desde, hasta, division=div, grupo=grupo, ipmic=ipmic)
    f = Decimal(str(res["serie"]["indice_destino"])) / Decimal(str(res["serie"]["indice_base"]))
    return monto * f, _q(f)


def cruzar_con_presupuesto(
    estructura: dict,
    *,
    monto_actualizado_clp: int | float,
    partidas_actualizadas: list[dict] | None = None,
    fecha_destino: str | None = None,
    division: str = "42",
    ipmic: dict | None = None,
) -> dict:
    """Cruza la estructura (ya normalizada) con el presupuesto oficial actualizado.

    `partidas_actualizadas`: el detalle `partidas` de actualizar_itemizado (precios oficiales a la
    fecha destino, con la serie IPMIC de cada partida). Sin itemizado solo se usan
    costo_directo_clp, composicion, gastos generales y utilidad.
    """
    total_oficial = Decimal(str(monto_actualizado_clp))
    if total_oficial <= 0:
        raise ValueError("El presupuesto actualizado debe ser mayor a cero para cruzarlo con los costos.")
    avisos: list[str] = []
    gg = Decimal(str(estructura.get("gastos_generales_pct") or 0))
    ut = estructura.get("utilidad_pct")
    fecha_costos = estructura.get("fecha_costos")
    cus = {c["codigo_norm"]: c for c in estructura.get("costos_unitarios") or []}

    detalle: list[dict] = []
    costo_cubierto = Decimal(0)
    precio_cubierto = Decimal(0)
    usados: set[str] = set()
    if cus and partidas_actualizadas:
        for p in partidas_actualizadas:
            cod = normalizar_codigo(p.get("codigo"))
            c = cus.get(cod)
            if c is None:
                continue
            usados.add(cod)
            cant = Decimal(str(p["cantidad"]))
            cu, factor = _llevar_a_fecha(Decimal(str(c["costo_unitario_clp"])), fecha_costos, fecha_destino,
                                         division=division, serie=p.get("ipmic_aplicado"), ipmic=ipmic)
            costo_dir = cant * cu
            precio_of = Decimal(str(p["total_actualizado_clp"]))
            costo_con_gg = costo_dir * (1 + gg)
            costo_cubierto += costo_dir
            precio_cubierto += precio_of
            margen = (1 - costo_con_gg / precio_of) if precio_of > 0 else None
            detalle.append({
                "codigo": p["codigo"],
                "descripcion": p.get("descripcion"),
                "unidad": p.get("unidad"),
                "cantidad_oficial": str(cant),
                "precio_unitario_oficial_actualizado_clp": p.get("precio_unitario_actualizado_clp"),
                "costo_unitario_empresa_clp": _q_clp(cu),
                "factor_reajuste_costo_empresa": factor,
                "costo_directo_empresa_clp": _q_clp(costo_dir),
                "costo_con_gastos_generales_clp": _q_clp(costo_con_gg),
                "precio_oficial_actualizado_clp": _q_clp(precio_of),
                "margen_sobre_costo_con_gg_pct": _q(margen * 100, 2) if margen is not None else None,
                "no_cubre_costo": precio_of < costo_con_gg,
            })
    elif cus and not partidas_actualizadas:
        avisos.append("La licitación no tiene itemizado valorizado: los costos unitarios por partida de la "
                      "empresa no se pueden cruzar. Se usan solo costo_directo_clp, composición, gastos "
                      "generales y utilidad.")

    sin_partida = [c["codigo"] for k, c in cus.items() if k not in usados] if partidas_actualizadas else []
    if sin_partida:
        avisos.append(f"{len(sin_partida)} código(s) de la planilla de la empresa no calzan con partidas del "
                      f"itemizado: {', '.join(sin_partida[:10])}{'…' if len(sin_partida) > 10 else ''}.")

    # Costo directo total
    cobertura = _q(precio_cubierto / total_oficial) if precio_cubierto > 0 else 0.0
    if detalle:
        razon_cubierta = costo_cubierto / precio_cubierto if precio_cubierto > 0 else Decimal(0)
        resto = max(total_oficial - precio_cubierto, Decimal(0))
        costo_resto = resto * razon_cubierta
        costo_directo = costo_cubierto + costo_resto
        origen = "apu_empresa_por_partida"
        if resto > 0:
            origen = "apu_empresa_por_partida_mas_extrapolacion"
            avisos.append(
                f"Los APU de la empresa cubren el {cobertura:.0%} del presupuesto actualizado; el resto "
                f"({_q_clp(resto):,} CLP) se estimó con la misma razón costo/precio de las partidas cubiertas "
                f"({_q(razon_cubierta * 100, 1)} %). Es un supuesto.")
        if cobertura < COBERTURA_MINIMA_CONFIABLE:
            avisos.append("Cobertura baja: el costo total depende más de la extrapolación que de los APU. "
                          "Completa los costos de las partidas de mayor monto.")
    elif estructura.get("costo_directo_clp"):
        costo_directo, factor = _llevar_a_fecha(Decimal(str(estructura["costo_directo_clp"])), fecha_costos,
                                                fecha_destino, division=division, serie=None, ipmic=ipmic)
        origen = "costo_directo_total_empresa"
        if factor:
            avisos.append(f"El costo directo de la empresa se reajustó de {fecha_costos} a {fecha_destino} "
                          f"con la división {division} del INE (factor {factor}).")
    else:
        costo_directo = None
        origen = None
        avisos.append("Sin costos de la empresa (APU por partida ni costo directo total): no se calcula "
                      "costo ni holgura; solo se usan composición, gastos generales y utilidad.")

    resumen: dict = {"origen_costo": origen, "cobertura_itemizado_con_apu": cobertura,
                     "presupuesto_oficial_actualizado_clp": _q_clp(total_oficial)}
    costo_total = None
    if costo_directo is not None:
        costo_total = costo_directo * (1 + gg)
        resumen.update({
            "costo_directo_empresa_clp": _q_clp(costo_directo),
            "gastos_generales_pct": _q(gg * 100, 2),
            "gastos_generales_es_supuesto": estructura.get("gastos_generales_pct") is None,
            "costo_total_empresa_clp": _q_clp(costo_total),
            "margen_bruto_a_precio_oficial_pct": _q((1 - costo_total / total_oficial) * 100, 2),
        })
        if estructura.get("gastos_generales_pct") is None:
            avisos.append("La empresa no indicó gastos generales: el costo total es solo el costo directo.")
        if ut is not None:
            precio_min = costo_total * (1 + Decimal(str(ut)))
            resumen.update({
                "utilidad_pct": _q(Decimal(str(ut)) * 100, 2),
                "precio_minimo_con_utilidad_clp": _q_clp(precio_min),
                "holgura_vs_presupuesto_clp": _q_clp(total_oficial - precio_min),
                "razon_precio_minimo_sobre_presupuesto": _q(precio_min / total_oficial),
            })
            if precio_min > total_oficial:
                avisos.append(
                    f"Con los costos y la utilidad de la empresa, el precio mínimo ({_q_clp(precio_min):,} CLP) "
                    f"supera el presupuesto oficial actualizado ({_q_clp(total_oficial):,} CLP).")

    no_cubren = sorted((d for d in detalle if d["no_cubre_costo"]),
                       key=lambda d: d["precio_oficial_actualizado_clp"] - d["costo_con_gastos_generales_clp"])
    comp = estructura.get("composicion")
    return {
        "empresa": estructura.get("empresa"),
        "fecha_costos_empresa": fecha_costos,
        "fecha_destino": fecha_destino,
        "resumen": resumen,
        "composicion_costo_directo": comp,
        "partidas_cruzadas": len(detalle),
        "partidas_que_no_cubren_costo": [
            {"codigo": d["codigo"], "descripcion": d["descripcion"],
             "precio_oficial_actualizado_clp": d["precio_oficial_actualizado_clp"],
             "costo_con_gastos_generales_clp": d["costo_con_gastos_generales_clp"],
             "deficit_clp": d["costo_con_gastos_generales_clp"] - d["precio_oficial_actualizado_clp"]}
            for d in no_cubren[:15]
        ],
        "detalle_partidas": detalle,
        "codigos_empresa_sin_partida": sin_partida[:50],
        # Lo que consumen la prueba de estrés y el motor de riesgo en vez de sus supuestos fijos.
        "para_motores": {
            "costo_estimado_clp": _q_clp(costo_total) if costo_total is not None else None,
            "peso_materiales": comp["materiales"] if comp else None,
            "margen_meta_pct": _q(Decimal(str(ut)) * 100, 2) if ut is not None else None,
        },
        "avisos": avisos,
    }
