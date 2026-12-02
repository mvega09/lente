from pydantic import BaseModel, Field


class CursoNuevo(BaseModel):
    nombre: str = Field(min_length=1, max_length=80, examples=["7°B"])
    institucion: str | None = Field(default=None, max_length=120)
    anio: int | None = Field(default=None, ge=2020, le=2100, description="Vacío = año actual")


class CursoCambios(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    institucion: str | None = Field(default=None, max_length=120)
    activo: bool | None = None


class CursoSalida(BaseModel):
    id: int
    nombre: str
    institucion: str | None
    anio: int
    activo: bool
    estudiantes: int


class EstudianteNuevo(BaseModel):
    """RF-03: solo se pide el nombre. El grado es opcional (RF-20)."""

    nombre: str = Field(min_length=1, max_length=80)
    grado: int | None = Field(default=None, ge=3, le=11)


class EstudianteCambios(BaseModel):
    """Solo se cambian los campos enviados. Enviar "grado": null lo deja "Sin grado"."""

    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    grado: int | None = Field(default=None, ge=3, le=11)
    activo: bool | None = None
    curso_id: int | None = Field(default=None, description="Mover a otro curso del mismo profesor")


class EstudianteSalida(BaseModel):
    id: int
    nombre: str
    # Usuario con el que entra el estudiante; vacío = aún no tiene cuenta
    usuario: str | None = None
    curso_id: int
    curso: str
    grado: int | None
    grado_texto: str
    nivel_escolar: str
    estado: str
    puntos: int
    nivel: int
    racha: int
    mejor_racha: int
    # Avance por nivel (0-100) para las barras de la lista; vacío si no ha hecho actividades
    porcentaje_macro: float | None = None
    porcentaje_super: float | None = None
    porcentaje_micro: float | None = None


class EstudianteAdmin(EstudianteSalida):
    profesor_id: int
    profesor: str


class CuentaEstudiante(BaseModel):
    """Cuenta del estudiante recien creada o restablecida.

    `clave_temporal` se muestra UNA sola vez al profesor: no se guarda en texto plano
    y no se puede volver a consultar (si se pierde, se restablece).
    """

    estudiante_id: int
    nombre: str
    usuario: str
    clave_temporal: str


class EstudianteCreado(EstudianteSalida):
    """Estudiante recién agregado con su cuenta: la clave se muestra UNA sola vez."""

    cuenta: CuentaEstudiante


class FilaCarga(BaseModel):
    fila: int = Field(description="Número de fila en el archivo (la 1 es el encabezado)")
    nombre: str
    grado: int | None


class FilaOmitida(BaseModel):
    fila: int
    nombre: str | None
    motivo: str


class ResultadoCarga(BaseModel):
    """Vista previa (confirmar=false) o resumen de la carga (confirmar=true)."""

    validas: list[FilaCarga]
    omitidas: list[FilaOmitida]
    avisos: list[str]
    creados: int = 0
    credenciales: list[CuentaEstudiante] = Field(default=[], description="Solo al confirmar; se muestran UNA vez")
