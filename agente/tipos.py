"""Tipos del harness. Sin campos dict (no los admite messages.parse)."""
from typing import Literal

from pydantic import BaseModel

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
