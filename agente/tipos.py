"""Tipos del harness. Sin campos dict (no los admite messages.parse)."""
from typing import Literal

from pydantic import BaseModel, Field

Modo = Literal["mandante", "ofertante"]
EstadoRevision = Literal["esperando_aprobacion", "incompleta", "rechazada"]


class Tarea(BaseModel):
    caso_id: str
    modo: Modo
    descripcion: str


class ExperienciaObra(BaseModel):
    tipo_obra: str
    monto_uf: int | None
    anio: int


class Perfil(BaseModel):
    """Perfil del ofertante. Sin RUT ni nombres de personas naturales."""
    modo: Modo
    razon_social: str
    capital_uf: int | None
    registros: list[str]
    experiencia: list[ExperienciaObra]


class Garantia(BaseModel):
    tipo: str
    porcentaje_o_monto: str


class Ficha(BaseModel):
    tipo_mandante: Literal["MOP", "SERVIU", "municipio", "otro"]
    tipo_contrato: Literal["suma_alzada", "precios_unitarios", "mixto", "no_indica"]
    plazo_dias: int | None
    garantias: list[Garantia]
    requisitos_experiencia: list[str]
    fecha_cierre_foro: str | None


class Resultado(BaseModel):
    caso_id: str
    estado: EstadoRevision          # nunca "publicado" ni "enviado": el agente no decide
    costo_usd: float
    motivo: str | None = None


# --- Enrutador (Condición 1 vs Condición 2) y puertos de presupuesto y riesgo -----------------

Condicion = Literal["condicion_1_vida_proyecto", "condicion_2_dato_especifico"]
# Qué pidió la persona, además de la condición: decide los pasos del plan.
Intencion = Literal["vida", "revision", "riesgo", "presupuesto", "busqueda", "dato", "cliente"]
FuenteSugerida = Literal["MP", "BIP", "SEIA"]
EstadoModuloParalelo = Literal["pendiente_integracion", "conectado"]


class DecisionRuta(BaseModel):
    """Salida estructurada del router único (reemplaza el bucle de subagentes)."""
    condicion: Condicion
    necesita_aclaracion: bool
    pregunta_usuario: str | None
    modo: Modo | None
    codigo_mp: str | None
    codigos_mp: list[str] | None = None
    codigo_bip: str | None
    consulta_proyecto: str | None
    dato_solicitado: str | None
    fuentes: list[FuenteSugerida]
    motivo: str
    # Constructora sin código MP: simula con el monto que entrega (en CLP o UF).
    monto_clp: int | None = None
    monto_uf: float | None = None
    institucion: Literal["MOP", "SERVIU", "MINVU Subsecretaría", "Otra"] | None = None
    # Pedido de búsqueda sin código ni BIP: el plan parte por licitaciones_buscar.
    buscar_licitacion: bool = False
    region: str | None = None
    zona: Literal["chiloe"] | None = None
    comprador: str | None = None
    terminos_busqueda: list[str] | None = None
    # Análisis de cliente: nombre del organismo comprador tal como lo escribió la persona.
    cliente: str | None = None
    # Opcionales del enrutador determinista (el LLM puede omitirlos).
    intenciones: list[Intencion] = Field(default_factory=list)
    codigos_mp_adicionales: list[str] = Field(default_factory=list)
    fecha_base: str | None = None


class ModuloDesconectado(BaseModel):
    """Puerto explícito para módulos en desarrollo paralelo (presupuesto y ML)."""
    estado: EstadoModuloParalelo = "pendiente_integracion"
    calculo_id: str | None = None
    resumen: str | None = None
    nota: str


class SalidaCondicion2(BaseModel):
    """Output 2 (fast-path): respuesta directa a un dato puntual sin ML pesado."""
    tipo_salida: Literal["output_2"] = "output_2"
    ruta: DecisionRuta
    resumen: str
    fuentes_consultadas: list[FuenteSugerida]
    avisos: list[str]


class SalidaCondicion1(BaseModel):
    """Output 1 (vida completa del proyecto): conserva F4 y aprobación humana, con
    puertos explícitos para presupuesto, modelo predictivo y matriz de riesgo."""
    tipo_salida: Literal["output_1"] = "output_1"
    ruta: DecisionRuta
    resumen: str
    fuentes_consultadas: list[FuenteSugerida]
    presupuesto: ModuloDesconectado
    modelo_predictivo: ModuloDesconectado
    matriz_riesgo: ModuloDesconectado
    hallazgos_pendientes: int
    estado_aprobacion: EstadoRevision = "esperando_aprobacion"
    avisos: list[str]
