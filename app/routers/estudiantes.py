"""El estudiante con su propia cuenta (Fase 2): su perfil y sus actividades.

Se registra ANTES que el router de cursos: si no, /estudiantes/yo chocaría con
/estudiantes/{estudiante_id} (que espera un número) y respondería 422.
"""

from fastapi import APIRouter

from app.core.deps import Conn, Estudiante
from app.schemas.estudiantes import MiActividad, MiPerfil
from app.services import estudiantes_service as svc

router = APIRouter(prefix="/estudiantes/yo", tags=["estudiante"])


@router.get("", response_model=MiPerfil, summary="Mi perfil: nombre, curso, puntos, nivel y racha")
async def mi_perfil(yo: Estudiante, conn: Conn):
    return await svc.mi_perfil(conn, yo.estudiante_id)


@router.get("/actividades", response_model=list[MiActividad],
            summary="Mis actividades: los textos activos en mi curso, en orden, con su estado")
async def mis_actividades(yo: Estudiante, conn: Conn):
    return await svc.mis_actividades(conn, yo.estudiante_id)
