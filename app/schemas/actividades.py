from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas.textos import TipoPalabra


class ActividadNueva(BaseModel):
    # El profesor indica el estudiante; el estudiante con su cuenta no lo envía (sale del token)
    estudiante_id: int | None = None
    texto_id: int


class PreguntaActividad(BaseModel):
    """Pregunta tal como la ve el estudiante: sin la respuesta correcta."""

    id: int
    orden: int
    pregunta: str
    opciones: list[str]
    dificultad: int


class Ayuda(BaseModel):
    titulo: str
    que_es: str = Field(description="Explicación corta tomada del texto de la teoría de Van Dijk")
    preguntas: list[str] = Field(description="Preguntas orientadoras del mismo texto")
    fuente: str


class ActividadVista(BaseModel):
    id: int
    estudiante_id: int
    estudiante: str
    texto_id: int
    titulo: str
    cuerpo: str | None
    fuente: str | None
    numero: int
    estado: str
    paso: str
    grado: int | None
    nivel_escolar: str
    instruccion: str = Field(description="Instrucción adaptada al grado (RF-19)")
    preguntas: list[PreguntaActividad] = Field(default=[], description="Solo en el paso de superestructura")
    palabras_esperadas: int | None = Field(default=None, description="Solo primaria, en el paso micro: "
                                           "pista de cuántas palabras cargadas hay (RF-19)")
    ayuda: Ayuda | None = Field(default=None, description="«¿Qué es esto?» del paso, adaptada al grado (Fase 6)")
    iniciada_en: datetime


# ---------------------------------------------------------------- respuestas (RNF-03)

class _Envio(BaseModel):
    codigo_envio: UUID = Field(description="Lo genera el navegador; reenviar el mismo código no duplica")


class RespuestaMacro(_Envio):
    texto: str = Field(min_length=1, max_length=2000)
    enviada_en: datetime = Field(description="Hora del dispositivo al responder")


class EstadoMacro(BaseModel):
    """Mientras estado_ia sea 'pendiente' o 'procesando', el estudiante ve 'analizando'."""

    estado_ia: str
    analizando: bool
    mensaje: str | None = Field(default=None, description="Aviso si tarda más de lo normal o si la IA falló")
    veredicto: str | None = None
    faltantes: str | None = None
    explicacion: str | None = None
    cita: str | None = None
    idea_principal: str | None = Field(default=None, description="Se revela después de responder: con la revisión o al seguir sin ella (RF-10)")
    puede_seguir: bool = Field(default=False, description="La revisión tarda más de segundos_para_seguir: el estudiante puede pasar al paso 2 sin ella")
    sin_revisar: bool = Field(default=False, description="La IA no pudo revisarla: sin veredicto ni nota; se reintentará más tarde")


class RespuestaPregunta(_Envio):
    pregunta_id: int
    opcion_elegida: int = Field(ge=1, le=6)


class RespuestaSuper(BaseModel):
    respuestas: list[RespuestaPregunta] = Field(min_length=1)
    enviada_en: datetime


class ResultadoPregunta(BaseModel):
    pregunta_id: int
    es_correcta: bool
    correcta: int
    opcion_correcta: str


class EstadoSuper(BaseModel):
    paso: str
    resultados: list[ResultadoPregunta]
    faltan: int = Field(description="Preguntas que aún no ha respondido")
    consejo: str | None


class Marca(_Envio):
    texto: str = Field(min_length=1, max_length=200)
    inicio: int = Field(ge=0)
    fin: int = Field(gt=0)
    tipo_palabra: TipoPalabra | None = None

    @model_validator(mode="after")
    def _rango(self):
        if self.fin <= self.inicio:
            raise ValueError("'fin' debe ser mayor que 'inicio'")
        return self


class RespuestaMicro(BaseModel):
    marcas: list[Marca] = Field(min_length=1, max_length=60)
    enviada_en: datetime


class Recibido(BaseModel):
    recibidas: int
    paso: str


# ---------------------------------------------------------------- resultado (RF-16)

class NivelResultado(BaseModel):
    resultado: float = Field(description="0 a 1")
    logrado: bool


class ResultadoMacro(BaseModel):
    resultado: float | None = Field(description="0 a 1; vacío si la idea aún está sin revisar")
    logrado: bool
    sin_revisar: bool = Field(default=False, description="La IA aún no la revisa: el resultado y sus puntos llegan después")
    tu_respuesta: str
    veredicto: str | None
    faltantes: str | None
    explicacion: str | None
    cita: str | None
    idea_principal: str | None


class DetallePregunta(BaseModel):
    orden: int
    pregunta: str
    tu_opcion: str
    opcion_correcta: str
    es_correcta: bool


class ResultadoSuper(NivelResultado):
    preguntas: list[DetallePregunta]
    explicacion: str | None


class PalabraResultado(BaseModel):
    palabra: str
    tipo: str | None = None
    explicacion: str | None = None
    tu_tipo: str | None = Field(default=None, description="El tipo que eligió el estudiante (vacío en primaria)")
    tipo_correcto: bool | None = Field(default=None, description="Si acertó el tipo; vacío si no lo eligió")


class ResultadoMicro(NivelResultado):
    aciertos: list[PalabraResultado]
    omisiones: list[PalabraResultado]
    neutras_marcadas: list[PalabraResultado]
    explicacion: str | None
    tipos_evaluados: int = Field(default=0, description="Aciertos en los que el estudiante eligió un tipo")
    tipos_correctos: int = Field(default=0, description="De esos, cuántos tipos acertó (no cambia la nota)")


class Logro(BaseModel):
    nombre: str
    descripcion: str


class ResultadoActividad(BaseModel):
    actividad_id: int
    titulo: str
    puntos_ganados: int
    macro: ResultadoMacro
    super: ResultadoSuper
    micro: ResultadoMicro
    recomendaciones: list[str]
    logros_nuevos: list[Logro]
    instruccion: str


EstadoActividad = Literal["en_curso", "terminada", "abandonada"]
