from pydantic import BaseModel, Field, model_validator


class LoginEntrada(BaseModel):
    usuario: str = Field(min_length=1, max_length=80)
    clave: str = Field(min_length=1, max_length=200)


class CambioClave(BaseModel):
    actual: str = Field(min_length=1, max_length=200)
    nueva: str = Field(min_length=8, max_length=200)

    @model_validator(mode="after")
    def _distinta(self):
        if self.actual == self.nueva:
            raise ValueError("La contraseña nueva debe ser distinta a la actual")
        return self


class UsuarioSesion(BaseModel):
    id: int
    rol: str
    nombre: str
    debe_cambiar_clave: bool = False
    # Solo si rol = "estudiante": su id en lente.estudiantes (sale del token, nunca del cliente)
    estudiante_id: int | None = None


class Actor(BaseModel):
    """Quién trabaja con una actividad: el profesor (modo aula, sus cursos) o el
    estudiante con su propia cuenta (solo sus actividades). Uno de los dos va vacío."""

    profesor_id: int | None = None
    estudiante_id: int | None = None

    def params(self) -> dict:
        return {"profesor": self.profesor_id, "estudiante": self.estudiante_id}


class TokenSalida(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioSesion
