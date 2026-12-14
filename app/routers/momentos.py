"""Los 3 momentos (reunión con Julián, 10-dic-2026): lo que maneja el docente.

- Contenido (suyo, como la biblioteca): momentos, partes y ejercicios, con claves y tiempos.
- Por curso: habilitar o bloquear cada momento y ver el seguimiento de cada estudiante.
Lo del estudiante (consultar y responder) está en el router de estudiantes (/estudiantes/yo).
"""

from fastapi import APIRouter, status

from app.core.deps import Conn, Profesor
from app.schemas.momentos import (CargaBase, Correccion, Ejercicio, EjercicioCambios, EjercicioNuevo, Habilitar,
                                  Momento, MomentoCambios, MomentoDelCurso, MomentoNuevo, Orden, Parte, ParteCambios,
                                  ParteNueva, Reiniciado, Reinicio, RespuestaDocente, SeguimientoEstudiante)
from app.services import momentos_service as svc

router = APIRouter(tags=["momentos"])
NC = status.HTTP_204_NO_CONTENT


# ---------------------------------------------------------------- contenido

@router.get("/momentos", response_model=list[Momento],
            summary="Mis momentos 1 y 2 con sus partes y ejercicios (el 3 es el análisis de noticias de siempre)")
async def listar(yo: Profesor, conn: Conn):
    return await svc.listar(conn, yo.id)


@router.post("/momentos/cargar-base", response_model=CargaBase,
             summary="Cargar el contenido base de los momentos 1 y 2 (docx de Julián); no toca uno que ya exista")
async def cargar_base(yo: Profesor, conn: Conn):
    return await svc.cargar_base(conn, yo.id)


@router.post("/momentos", response_model=Momento, status_code=status.HTTP_201_CREATED,
             summary="Crear un momento vacío (1 o 2) para llenarlo en el editor")
async def crear_momento(datos: MomentoNuevo, yo: Profesor, conn: Conn):
    return await svc.crear_momento(conn, yo.id, datos.numero, datos.titulo, datos.descripcion)


@router.patch("/momentos/{momento_id}", response_model=Momento, summary="Cambiar el título o la descripción")
async def cambiar_momento(momento_id: int, datos: MomentoCambios, yo: Profesor, conn: Conn):
    return await svc.cambiar_momento(conn, yo.id, momento_id, datos.model_dump(exclude_unset=True))


@router.post("/momentos/{momento_id}/partes", response_model=Parte, status_code=status.HTTP_201_CREATED,
             summary="Agregar una parte al final del momento")
async def crear_parte(momento_id: int, datos: ParteNueva, yo: Profesor, conn: Conn):
    return await svc.crear_parte(conn, yo.id, momento_id, datos.model_dump())


@router.put("/momentos/{momento_id}/orden", response_model=Momento, summary="Cambiar el orden de las partes")
async def reordenar_partes(momento_id: int, datos: Orden, yo: Profesor, conn: Conn):
    return await svc.reordenar_partes(conn, yo.id, momento_id, datos.ids)


@router.patch("/partes/{parte_id}", response_model=Parte,
              summary="Editar título, teoría o tiempo mínimo (\"minutos_minimos\": null = sin tiempo mínimo)")
async def cambiar_parte(parte_id: int, datos: ParteCambios, yo: Profesor, conn: Conn):
    return await svc.cambiar_parte(conn, yo.id, parte_id, datos.model_dump(exclude_unset=True))


@router.delete("/partes/{parte_id}", status_code=NC, summary="Borrar una parte que ningún estudiante ha abierto")
async def borrar_parte(parte_id: int, yo: Profesor, conn: Conn):
    await svc.borrar_parte(conn, yo.id, parte_id)


@router.post("/partes/{parte_id}/ejercicios", response_model=Ejercicio, status_code=status.HTTP_201_CREATED,
             summary="Agregar un ejercicio al final de la parte (clave vacía = PENDIENTE)")
async def crear_ejercicio(parte_id: int, datos: EjercicioNuevo, yo: Profesor, conn: Conn):
    return await svc.crear_ejercicio(conn, yo.id, parte_id, datos.model_dump())


@router.put("/partes/{parte_id}/orden", response_model=Parte, summary="Cambiar el orden de los ejercicios")
async def reordenar_ejercicios(parte_id: int, datos: Orden, yo: Profesor, conn: Conn):
    return await svc.reordenar_ejercicios(conn, yo.id, parte_id, datos.ids)


@router.patch("/ejercicios/{ejercicio_id}", response_model=Ejercicio,
              summary="Editar un ejercicio; al completar la clave se recalifican las respuestas guardadas")
async def cambiar_ejercicio(ejercicio_id: int, datos: EjercicioCambios, yo: Profesor, conn: Conn):
    return await svc.cambiar_ejercicio(conn, yo.id, ejercicio_id, datos.model_dump(exclude_unset=True))


@router.delete("/ejercicios/{ejercicio_id}", status_code=NC, summary="Borrar un ejercicio sin respuestas")
async def borrar_ejercicio(ejercicio_id: int, yo: Profesor, conn: Conn):
    await svc.borrar_ejercicio(conn, yo.id, ejercicio_id)


# ---------------------------------------------------------------- por curso

@router.get("/cursos/{curso_id}/momentos", response_model=list[MomentoDelCurso],
            summary="Qué momentos están habilitados en el curso")
async def momentos_del_curso(curso_id: int, yo: Profesor, conn: Conn):
    return await svc.momentos_del_curso(conn, yo.id, curso_id)


@router.put("/cursos/{curso_id}/momentos/{numero}", response_model=list[MomentoDelCurso],
            summary="Habilitar o bloquear un momento en el curso")
async def habilitar(curso_id: int, numero: int, datos: Habilitar, yo: Profesor, conn: Conn):
    return await svc.habilitar(conn, yo.id, curso_id, numero, datos.habilitado)


@router.get("/cursos/{curso_id}/momentos/seguimiento", response_model=list[SeguimientoEstudiante],
            summary="En qué parte va cada estudiante: estado, tiempos y aciertos del primer intento")
async def seguimiento(curso_id: int, yo: Profesor, conn: Conn):
    return await svc.seguimiento(conn, yo.id, curso_id)


@router.get("/estudiantes/{estudiante_id}/momentos/respuestas", response_model=list[RespuestaDocente],
            summary="Respuestas de un estudiante en los momentos, con la retroalimentación de la IA")
async def respuestas_de_estudiante(estudiante_id: int, yo: Profesor, conn: Conn):
    return await svc.respuestas_de_estudiante(conn, yo.id, estudiante_id)


@router.post("/estudiantes/{estudiante_id}/momentos/reiniciar", response_model=Reiniciado,
             summary="Reiniciar a un estudiante desde una parte (esa y las siguientes del momento)")
async def reiniciar(estudiante_id: int, datos: Reinicio, yo: Profesor, conn: Conn):
    n = await svc.reiniciar(conn, yo.id, estudiante_id, datos.parte_id, datos.motivo)
    return {"partes_reiniciadas": n}


@router.patch("/momentos/respuestas/{respuesta_id}", status_code=NC,
              summary="Corregir a mano una respuesta (por ejemplo, una celda de la tabla)")
async def corregir(respuesta_id: int, datos: Correccion, yo: Profesor, conn: Conn):
    await svc.corregir(conn, yo.id, respuesta_id, datos.es_correcta, datos.puntaje)
