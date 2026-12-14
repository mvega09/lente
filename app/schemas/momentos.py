"""Los 3 momentos (reunión con Julián, 10-dic-2026): teoría, práctica y noticia real.

Curso → Momentos (1, 2, 3; habilitado o bloqueado) → Partes (en orden, con tiempo
mínimo) → Ejercicios (8 tipos) → Respuestas del estudiante.

Formato de `datos` (lo que ve el estudiante), `clave` (respuesta correcta, vacía =
PENDIENTE) y `contenido` (lo que responde el estudiante), por tipo:

| tipo | datos | clave | contenido |
|---|---|---|---|
| lectura | `{}` o `{"texto": ...}` | — | (no se responde) |
| seleccion_unica | `{"opciones": [...]}` | `{"opcion": 2}` | `{"opcion": 2}` |
| seleccion_multiple | `{"opciones": [...]}` | `{"opciones": [1, 3]}` | `{"opciones": [1, 3]}` |
| ordenar | `{"items": [...]}` | `{"orden": [4, 2, 1, 3]}` | `{"orden": [...]}` |
| relacionar | `{"izquierda": [...], "derecha": [...]}` | `{"pares": [2, 1, 4, 3]}` | `{"pares": [...]}` |
| completar_tabla | `{"columnas": [...], "filas": [["Tema", null, null], ...]}` | `{"celdas": [[null, ["palabra", ...], ...], ...]}` | `{"celdas": [["", "texto", ...], ...]}` |
| abierta_corta / abierta_ia | `{}` | — | `{"texto": "..."}` |

Los números empiezan en 1. En la tabla, `null` en `filas` es una celda que completa el
estudiante; en la clave, cada celda trae las palabras clave que cuentan como correctas.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

TipoEjercicio = Literal["lectura", "seleccion_unica", "seleccion_multiple", "ordenar", "relacionar",
                        "completar_tabla", "abierta_corta", "abierta_ia"]
NivelIA = Literal["logrado", "en_proceso", "por_mejorar"]

TITULOS_MOMENTO = {1: "Teoría", 2: "Practicar la teoría", 3: "Análisis de la noticia real"}


# ---------------------------------------------------------------- docente: contenido

class EjercicioNuevo(BaseModel):
    tipo: TipoEjercicio
    enunciado: str = Field(min_length=1, max_length=4000)
    datos: dict[str, Any] = Field(default_factory=dict)
    clave: dict[str, Any] | None = Field(default=None, description="Vacía = PENDIENTE")
    retroalimentacion: str | None = Field(default=None, max_length=2000)
    criterios_ia: str | None = Field(default=None, max_length=2000)
    max_intentos: int = Field(default=2, ge=1, le=10)


class EjercicioCambios(BaseModel):
    """Solo se cambian los campos enviados. Enviar "clave": null la deja PENDIENTE."""

    tipo: TipoEjercicio | None = None
    enunciado: str | None = Field(default=None, min_length=1, max_length=4000)
    datos: dict[str, Any] | None = None
    clave: dict[str, Any] | None = None
    retroalimentacion: str | None = Field(default=None, max_length=2000)
    criterios_ia: str | None = Field(default=None, max_length=2000)
    max_intentos: int | None = Field(default=None, ge=1, le=10)


class Ejercicio(BaseModel):
    id: int
    parte_id: int
    orden: int
    tipo: str
    enunciado: str
    datos: dict[str, Any]
    clave: dict[str, Any] | None
    clave_pendiente: bool = Field(description="Tipo que se califica solo y todavía sin clave")
    retroalimentacion: str | None
    criterios_ia: str | None
    max_intentos: int
    respuestas: int = Field(description="Cuántas respuestas de estudiantes tiene")


class ParteNueva(BaseModel):
    titulo: str = Field(min_length=1, max_length=200)
    contenido: str = Field(default="", max_length=60000)
    minutos_minimos: int | None = Field(default=10, ge=0, le=180, description="Vacío = sin tiempo mínimo")


class ParteCambios(BaseModel):
    """Solo se cambian los campos enviados. Enviar "minutos_minimos": null quita el tiempo mínimo."""

    titulo: str | None = Field(default=None, min_length=1, max_length=200)
    contenido: str | None = Field(default=None, max_length=60000)
    minutos_minimos: int | None = Field(default=None, ge=0, le=180)


class Parte(BaseModel):
    id: int
    momento_id: int
    orden: int
    titulo: str
    contenido: str
    minutos_minimos: int | None
    ejercicios: list[Ejercicio] = []


class MomentoNuevo(BaseModel):
    numero: Literal[1, 2]
    titulo: str = Field(min_length=1, max_length=150)
    descripcion: str | None = Field(default=None, max_length=2000)


class MomentoCambios(BaseModel):
    titulo: str | None = Field(default=None, min_length=1, max_length=150)
    descripcion: str | None = Field(default=None, max_length=2000)


class Momento(BaseModel):
    id: int
    numero: int
    titulo: str
    descripcion: str | None
    partes: list[Parte] = []
    claves_pendientes: int = Field(description="Ejercicios que se califican solos y aún no tienen clave")


class Orden(BaseModel):
    ids: list[int] = Field(min_length=1, description="Los ids en el orden nuevo (todos los de la lista)")


class CargaBase(BaseModel):
    cargados: list[int] = Field(description="Números de los momentos que se cargaron")
    omitidos: list[int] = Field(description="Momentos que ya tenían contenido y no se tocaron")


# ---------------------------------------------------------------- docente: cursos y seguimiento

class MomentoDelCurso(BaseModel):
    numero: int
    titulo: str
    habilitado: bool
    tiene_contenido: bool = Field(description="El 3 siempre; el 1 y el 2 si el docente ya los cargó o creó")
    partes: int


class Habilitar(BaseModel):
    habilitado: bool


class AvanceParte(BaseModel):
    parte_id: int
    momento: int
    orden: int
    titulo: str
    estado: Literal["sin_empezar", "en_curso", "completada"]
    iniciada_en: datetime | None
    completada_en: datetime | None
    minutos: float | None = Field(description="De abrir a completar; vacío si aún no la termina (ver iniciada_en)")
    ejercicios: int
    respondidos: int
    correctas: int = Field(description="Ejercicios calificables bien resueltos en el primer intento")
    calificables: int = Field(description="Ejercicios con clave que ya respondió")


class SeguimientoEstudiante(BaseModel):
    estudiante_id: int
    nombre: str
    partes: list[AvanceParte]


class RespuestaDocente(BaseModel):
    id: int
    ejercicio_id: int
    momento: int
    parte: int
    parte_titulo: str
    tipo: str
    enunciado: str
    intento: int
    contenido: dict[str, Any]
    es_correcta: bool | None
    puntaje: float | None
    segundos: int | None
    corregida_por_docente: bool
    estado_ia: str | None
    nivel_ia: str | None
    fortalezas_ia: str | None
    aspectos_ia: str | None
    pregunta_guia_ia: str | None
    recibida_en: datetime


class Reinicio(BaseModel):
    parte_id: int = Field(description="Desde qué parte vuelve a empezar (la primera = todo el momento)")
    motivo: str | None = Field(default=None, max_length=300, description="Por qué (se fue la luz, sin internet...)")


class Reiniciado(BaseModel):
    partes_reiniciadas: int


class Correccion(BaseModel):
    es_correcta: bool | None = None
    puntaje: float | None = Field(default=None, ge=0, le=1)


# ---------------------------------------------------------------- estudiante

class MiParteResumen(BaseModel):
    id: int
    orden: int
    titulo: str
    minutos_minimos: int | None
    estado: Literal["bloqueada", "disponible", "en_curso", "completada"]


class MiMomento(BaseModel):
    numero: int
    titulo: str
    descripcion: str | None
    partes: list[MiParteResumen] = Field(description="Vacío en el Momento 3: es «Mis actividades»")
    completado: bool


class EjercicioEstudiante(BaseModel):
    """Lo que ve el estudiante: sin la clave."""

    id: int
    orden: int
    tipo: str
    enunciado: str
    datos: dict[str, Any]
    max_intentos: int
    intentos: int
    ultima: "MiRespuesta | None"


class MiRespuesta(BaseModel):
    id: int
    intento: int
    contenido: dict[str, Any]
    es_correcta: bool | None = Field(description="Vacío: sin calificar (clave pendiente o respuesta abierta)")
    retroalimentacion: str | None = Field(description="La del docente, una vez que respondió")
    estado_ia: str | None
    nivel_ia: str | None
    fortalezas_ia: str | None
    aspectos_ia: str | None
    pregunta_guia_ia: str | None


class MiParte(BaseModel):
    id: int
    momento: int
    orden: int
    titulo: str
    contenido: str
    minutos_minimos: int | None
    iniciada_en: datetime
    completada_en: datetime | None
    ahora: datetime = Field(description="Hora del servidor: el temporizador se sincroniza con ella")
    segundos_restantes: int = Field(description="Para cumplir el tiempo mínimo (0 = ya se cumplió)")
    faltan: int = Field(description="Ejercicios sin responder (sin contar lecturas)")
    puede_continuar: bool
    siguiente_parte_id: int | None
    ejercicios: list[EjercicioEstudiante]


class RespuestaEnvio(BaseModel):
    codigo_envio: UUID
    contenido: dict[str, Any]
    segundos: int | None = Field(default=None, ge=0, le=86400)
    enviada_en: datetime


EjercicioEstudiante.model_rebuild()
