"""El estudiante con su propia cuenta (Fase 2): su perfil y sus actividades.

Se registra ANTES que el router de cursos: si no, /estudiantes/yo chocaría con
/estudiantes/{estudiante_id} (que espera un número) y respondería 422.
"""

from fastapi import APIRouter

from app.core.deps import Conn, Estudiante
from app.schemas.estudiantes import MiActividad, MiPerfil
from app.schemas.momentos import MiMomento, MiParte, MiRespuesta, RespuestaEnvio
from app.services import estudiantes_service as svc
from app.services import momentos_service

router = APIRouter(prefix="/estudiantes/yo", tags=["estudiante"])


@router.get("", response_model=MiPerfil, summary="Mi perfil: nombre, curso, puntos, nivel y racha")
async def mi_perfil(yo: Estudiante, conn: Conn):
    return await svc.mi_perfil(conn, yo.estudiante_id)


@router.get("/actividades", response_model=list[MiActividad],
            summary="Mis actividades: los textos activos en mi curso, en orden, con su estado")
async def mis_actividades(yo: Estudiante, conn: Conn):
    return await svc.mis_actividades(conn, yo.estudiante_id)


# ---------------------------------------------------------------- los 3 momentos (migración 006)

@router.get("/momentos", response_model=list[MiMomento],
            summary="Mis momentos habilitados, con el estado de cada parte (el 3 es «Mis actividades»)")
async def mis_momentos(yo: Estudiante, conn: Conn):
    return await momentos_service.mis_momentos(conn, yo.estudiante_id)


@router.get("/partes/{parte_id}", response_model=MiParte,
            summary="Abrir una parte (desde ahí corre su tiempo mínimo; retomarla no lo reinicia)")
async def mi_parte(parte_id: int, yo: Estudiante, conn: Conn):
    return await momentos_service.mi_parte(conn, yo.estudiante_id, parte_id)


@router.post("/ejercicios/{ejercicio_id}/respuestas", response_model=MiRespuesta,
             summary="Responder un ejercicio (un intento; sin duplicados con codigo_envio)")
async def responder(ejercicio_id: int, datos: RespuestaEnvio, yo: Estudiante, conn: Conn):
    return await momentos_service.responder(conn, yo.estudiante_id, ejercicio_id, datos.model_dump())


@router.get("/respuestas/{respuesta_id}", response_model=MiRespuesta,
            summary="Mi respuesta, para ver si ya llegó la retroalimentación de la IA")
async def mi_respuesta(respuesta_id: int, yo: Estudiante, conn: Conn):
    return await momentos_service.mi_respuesta(conn, yo.estudiante_id, respuesta_id)


@router.post("/partes/{parte_id}/completar", response_model=MiParte,
             summary="Continuar: la base exige todo respondido Y el tiempo mínimo cumplido (si no, 409)")
async def completar(parte_id: int, yo: Estudiante, conn: Conn):
    return await momentos_service.completar(conn, yo.estudiante_id, parte_id)
