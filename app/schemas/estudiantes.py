"""El estudiante con su propia cuenta: su perfil y sus actividades (Fase 2)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MiPerfil(BaseModel):
    id: int
    nombre: str
    curso: str
    grado: int | None
    grado_texto: str
    nivel_escolar: str
    puntos: int
    nivel: int
    racha: int
    mejor_racha: int


class MiResultado(BaseModel):
    macro: float | None = Field(description="Vacío si la idea principal aún está sin revisar")
    super: float
    micro: float
    puntos: int


class MiActividad(BaseModel):
    texto_id: int
    titulo: str
    fuente: str | None
    tipo: str
    activado_en: datetime
    estado: Literal["pendiente", "en_curso", "terminada"]
    actividad_id: int | None = Field(description="Para continuar (en curso) o ver el resultado (terminada)")
    bloqueada: bool = Field(description="Orden fijo: falta terminar una actividad anterior")
    resultado: MiResultado | None = Field(description="Solo si está terminada")
