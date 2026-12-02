"""Cursos y estudiantes del profesor (RF-03, RF-05, RF-20). Solo rol 'profesor'."""

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.core.deps import Conn, Profesor
from app.schemas.cursos import (CuentaEstudiante, CursoCambios, CursoNuevo, CursoSalida, EstudianteCambios,
                                EstudianteCreado, EstudianteNuevo, EstudianteSalida, ResultadoCarga)
from app.services import cursos_service as svc
from app.services import carga_estudiantes, estudiantes_service

router = APIRouter(tags=["cursos y estudiantes"])


@router.get("/cursos", response_model=list[CursoSalida], summary="Mis cursos")
async def listar_cursos(yo: Profesor, conn: Conn):
    return await svc.listar_cursos(conn, yo.id)


@router.post("/cursos", response_model=CursoSalida, status_code=status.HTTP_201_CREATED, summary="Crear curso")
async def crear_curso(datos: CursoNuevo, yo: Profesor, conn: Conn):
    return await svc.crear_curso(conn, yo.id, datos.nombre, datos.institucion, datos.anio)


@router.get("/cursos/{curso_id}", response_model=CursoSalida, summary="Ver un curso")
async def obtener_curso(curso_id: int, yo: Profesor, conn: Conn):
    return await svc.obtener_curso(conn, yo.id, curso_id)


@router.patch("/cursos/{curso_id}", response_model=CursoSalida, summary="Modificar o desactivar un curso")
async def actualizar_curso(curso_id: int, datos: CursoCambios, yo: Profesor, conn: Conn):
    return await svc.actualizar_curso(conn, yo.id, curso_id, datos.model_dump(exclude_unset=True))


@router.get("/cursos/{curso_id}/estudiantes", response_model=list[EstudianteSalida],
            summary="Estudiantes del curso (RF-05)")
async def listar_estudiantes(curso_id: int, yo: Profesor, conn: Conn):
    return await svc.listar_estudiantes(conn, yo.id, curso_id)


@router.post("/cursos/{curso_id}/estudiantes", response_model=EstudianteCreado,
             status_code=status.HTTP_201_CREATED,
             summary="Agregar estudiante solo con su nombre (RF-03); se le crea su cuenta (clave visible una vez)")
async def crear_estudiante(curso_id: int, datos: EstudianteNuevo, yo: Profesor, conn: Conn):
    return await estudiantes_service.agregar_con_cuenta(conn, yo.id, curso_id, datos.nombre, datos.grado)


TIPOS = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "csv": "text/csv; charset=utf-8"}


@router.get("/cursos/{curso_id}/estudiantes/plantilla", response_class=Response,
            summary="Descargar la plantilla para cargar estudiantes (nombre_completo y grado)")
async def plantilla_estudiantes(curso_id: int, yo: Profesor, conn: Conn,
                                formato: str = Query("xlsx", pattern="^(xlsx|csv)$")):
    await svc.obtener_curso(conn, yo.id, curso_id)            # 404 si el curso no es suyo
    contenido = carga_estudiantes.plantilla_xlsx() if formato == "xlsx" else carga_estudiantes.plantilla_csv()
    return Response(contenido, media_type=TIPOS[formato],
                    headers={"Content-Disposition": f'attachment; filename="LENTE_plantilla_estudiantes.{formato}"'})


@router.post("/cursos/{curso_id}/estudiantes/carga", response_model=ResultadoCarga,
             summary="Cargar estudiantes desde la plantilla: vista previa (confirmar=false) o crear (confirmar=true)")
async def cargar_estudiantes(curso_id: int, yo: Profesor, conn: Conn,
                             archivo: UploadFile = File(description="Plantilla llena, .xlsx o .csv (máximo 1 MB)"),
                             confirmar: bool = False):
    contenido = await archivo.read(carga_estudiantes.MAX_BYTES + 1)
    return await carga_estudiantes.cargar(conn, yo.id, curso_id, archivo.filename or "", contenido, confirmar)


@router.post("/cursos/{curso_id}/estudiantes/cuentas", response_model=list[CuentaEstudiante],
             summary="Crear la cuenta de todos los estudiantes del curso que aún no tienen (claves visibles una vez)")
async def cuentas_para_todos(curso_id: int, yo: Profesor, conn: Conn):
    return await estudiantes_service.cuentas_para_todos(conn, yo.id, curso_id)


@router.get("/estudiantes/{estudiante_id}", response_model=EstudianteSalida, summary="Ver un estudiante")
async def obtener_estudiante(estudiante_id: int, yo: Profesor, conn: Conn):
    return await svc.obtener_estudiante(conn, yo.id, estudiante_id)


@router.patch("/estudiantes/{estudiante_id}", response_model=EstudianteSalida,
              summary="Editar nombre, grado (RF-20), curso o activar/desactivar (RF-03)")
async def actualizar_estudiante(estudiante_id: int, datos: EstudianteCambios, yo: Profesor, conn: Conn):
    return await svc.actualizar_estudiante(conn, yo.id, estudiante_id, datos.model_dump(exclude_unset=True))


@router.delete("/estudiantes/{estudiante_id}", response_model=EstudianteSalida,
               summary="Desactivar estudiante (se conserva su historial)")
async def desactivar_estudiante(estudiante_id: int, yo: Profesor, conn: Conn):
    return await svc.actualizar_estudiante(conn, yo.id, estudiante_id, {"activo": False})


@router.post("/estudiantes/{estudiante_id}/cuenta", response_model=CuentaEstudiante,
             status_code=status.HTTP_201_CREATED,
             summary="Crear la cuenta del estudiante (usuario y clave temporal, que se muestra una sola vez)")
async def crear_cuenta_estudiante(estudiante_id: int, yo: Profesor, conn: Conn):
    return await estudiantes_service.crear_cuenta(conn, yo.id, estudiante_id)


@router.post("/estudiantes/{estudiante_id}/clave", response_model=CuentaEstudiante,
             summary="Restablecer la clave del estudiante y desbloquear su cuenta (clave temporal nueva)")
async def restablecer_clave_estudiante(estudiante_id: int, yo: Profesor, conn: Conn):
    return await estudiantes_service.restablecer_clave(conn, yo.id, estudiante_id)
