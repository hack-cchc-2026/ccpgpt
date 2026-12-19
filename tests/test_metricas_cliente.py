"""Etapa 5 del análisis de cliente: métricas deterministas (agente/reglas/metricas_cliente.py)."""
from datetime import date

from agente.reglas.metricas_cliente import N_MINIMO, metricas_cliente, objeto_de, relicitaciones

HOY = date(2026, 12, 19)


def reg(codigo, atraso=None, estado="Adjudicada", final=True, oferentes=2, estimado=None, adjudicado=None,
        prorroga=0, programada="2025-01-10T22:00", resuelta="si", reclamos=17, fecha="2025-01-20"):
    real = None
    if resuelta == "si" and atraso is not None:
        real = f"2025-{1 + (10 + atraso) // 28:02d}-{1 + (10 + atraso) % 28:02d}T10:00"
    return {"codigo": codigo, "nombre": f"obra {codigo}", "estado": estado, "final": final,
            "fechas": {"publicacion": "2024-12-01T10:00", "cierre_programado": "2024-12-20T15:00",
                       "cierre_real": "2024-12-20T15:00", "adjudicacion_programada": programada,
                       "resolucion_real": real},
            "dias": {"publicacion_a_cierre": 19, "prorroga_cierre": prorroga,
                     "cierre_a_resolucion": None if atraso is None else 21 + atraso,
                     "atraso_resolucion": atraso},
            "monto_estimado_clp": estimado, "monto_publicado": estimado is not None,
            "monto_adjudicado_clp": adjudicado, "n_oferentes": oferentes, "reclamos_pago_12m": reclamos,
            "criterios": [{"nombre": "Oferta económica", "ponderacion_pct": 60.0},
                          {"nombre": "Plazo", "ponderacion_pct": 40.0}],
            "garantias": ["Garantía fiel de Cumplimiento de Contrato"], "fecha_descarga": fecha}


def fila(codigo, anio=2025, estado="Adjudicada a uno o varios proveedores", nombre=None, **extra):
    return {"codigo": codigo, "nombre": nombre or f"obra {codigo}", "estado": estado,
            "fecha_publicacion": f"{anio}-03-01", **extra}


def test_plazos_atraso_con_n_y_codigos():
    regs = [reg(f"{i}-1-LE25", atraso=a) for i, a in enumerate([-3, 0, 1, 5, 12, 40], 1)]
    regs.append(reg("9-1-LE25", atraso=None, estado="Cerrada", final=False, resuelta="no"))   # vencida
    m = metricas_cliente([fila(r["codigo"]) for r in regs], regs, HOY)
    p = m["plazos"]
    assert p["atraso_resolucion_dias"]["n"] == 6 and p["atraso_resolucion_dias"]["mediana"] == 3
    assert p["atraso_resolucion_dias"]["mayores"][0] == {"codigo": "6-1-LE25", "valor": 40}
    # Tolerancia de 1 día: 0 y 1 no cuentan como atraso.
    assert p["resueltas_despues_de_lo_programado"]["casos"] == 3
    assert p["resueltas_mas_de_30_dias_tarde"]["ejemplos"] == ["6-1-LE25"]
    assert p["abiertas_con_resolucion_vencida"]["n"] == 1
    assert p["atraso_resolucion_dias"]["pocos_datos"] == (6 < N_MINIMO)


def test_resultados_competencia_y_cobertura():
    regs = [reg("1-1-LE25", atraso=0), reg("2-1-LE25", estado="Desierta (o art. 3 ó 9 Ley 19.886)", oferentes=0),
            reg("3-1-LE25", estado="Revocada", oferentes=0), reg("4-1-LE25", atraso=2, oferentes=1)]
    universo = [fila(r["codigo"]) for r in regs] + [fila("5-1-LE25", estado="Sin ofertas recibidas"),
                                                    fila("6-1-LE25", estado="Cancelada por el organismo")]
    m = metricas_cliente(universo, regs, HOY)
    cob = m["cobertura"]
    assert {k: cob[k] for k in ("universo", "con_historial", "pct", "completa", "preliminar")} == {
        "universo": 6, "con_historial": 4, "pct": 66.7, "completa": False, "preliminar": True}
    assert cob["por_anio"] == {"2025": {"con_historial": 4, "universo": 6}}
    r = m["resultados"]
    assert r["finales_con_historial"]["adjudicada"]["casos"] == 2 and r["n_finales"] == 4
    assert r["universo_por_estado"] == {"adjudicada": 4, "desierta": 1, "cancelada": 1}
    c = m["competencia"]
    assert c["sin_oferentes"]["casos"] == 2 and c["con_un_oferente"]["ejemplos"] == ["4-1-LE25"]


def test_montos_detecta_adjudicado_sin_iva():
    regs = [reg("1-1-LE25", atraso=0, estimado=119_000_000, adjudicado=100_000_000),   # mismo monto sin IVA
            reg("2-1-LE25", atraso=0, estimado=100_000_000, adjudicado=110_000_000),
            reg("3-1-LE25", atraso=0, estimado=None, adjudicado=5_000_000)]
    m = metricas_cliente([fila(r["codigo"]) for r in regs], regs, HOY)["montos"]
    assert m["adjudicado_igual_al_estimado_sin_iva"]["ejemplos"] == ["1-1-LE25"]
    assert m["adjudicadas_sobre_el_estimado"]["ejemplos"] == ["2-1-LE25"]
    assert m["total_adjudicado_clp"] == 215_000_000 and m["sin_monto_publicado"]["casos"] == 1
    assert "1,19" in m["nota_iva"]


def test_objeto_sin_numero_de_llamado():
    assert objeto_de("Segundo llamado: Construcción Nichos Cementerio") == "construccion nichos cementerio"
    assert objeto_de("RELICITACIÓN CONSTRUCCIÓN NICHOS CEMENTERIO II") == "construccion nichos cementerio"


def test_relicitaciones_por_nombre_y_por_bip():
    u = [fila("1-1-LE22", 2022, "Sin ofertas recibidas", "Mejoramiento Área Verde Ex Feria"),
         fila("2-1-LE22", 2022, "Sin ofertas recibidas", "2do llamado Mejoramiento Area Verde Ex Feria"),
         fila("3-1-LE23", 2023, nombre="Mejoramiento área verde ex feria"),
         fila("4-1-LE23", 2023, "Sin ofertas recibidas", nombre="Reposición Escuela Rural", codigos_bip=["30111111"]),
         fila("5-1-LE24", 2024, nombre="Obras escuela (etapa final)", codigos_bip=["30111111"]),
         fila("6-1-LE24", 2024, nombre="Obras menores"), fila("7-1-LE24", 2024, nombre="Obras menores")]
    r = relicitaciones(u)
    assert r["objetos_relicitados"] == 2 and r["licitaciones_involucradas"] == 5
    primero = r["mas_repetidos"][0]
    assert primero["veces"] == 3 and [s["codigo"] for s in primero["secuencia"]] == ["1-1-LE22", "2-1-LE22", "3-1-LE23"]
    assert r["mas_repetidos"][1]["por"] == "bip"


def test_pago_toma_el_dato_mas_reciente_del_organismo():
    regs = [reg("1-1-LE25", atraso=0, reclamos=10, fecha="2026-01-01"),
            reg("2-1-LE25", atraso=0, reclamos=17, fecha="2026-12-19")]
    u = [fila("1-1-LE25", compras_12m=200), fila("2-1-LE25", 2026, compras_12m=241)]
    p = metricas_cliente(u, regs, HOY)["pago"]
    assert p["reclamos_pago_12m"] == 17 and p["compras_12m"] == 241 and p["reclamos_por_100_compras"] == 7.05


def test_sin_registros_no_se_cae():
    m = metricas_cliente([fila("1-1-LE25")], [{"codigo": "1-1-LE25", "error": "x"}], HOY)
    assert m["cobertura"]["con_historial"] == 0 and m["plazos"]["atraso_resolucion_dias"] is None
