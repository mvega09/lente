"""Actividad de análisis del estudiante (RF-10 a RF-17, RF-19, RNF-03).

Dos formas de trabajar: el profesor abre la actividad para un estudiante en modo
aula, o el estudiante entra con su propia cuenta y solo llega a las suyas.
Orden obligatorio: macro → super → micro → resultado.
"""

from fastapi import APIRouter, status

from app.core.deps import ActorActividad, Conn
from app.core.errores import DatoInvalido, NoEncontrado
from app.schemas.actividades import (ActividadNueva, ActividadVista, EstadoMacro, EstadoSuper, Recibido,
                                     RespuestaMacro, RespuestaMicro, RespuestaSuper, ResultadoActividad)
from app.services import actividades_service as svc
from app.services import estudiantes_service

router = APIRouter(prefix="/actividades", tags=["actividad del estudiante"])


@router.post("", response_model=ActividadVista, status_code=status.HTTP_201_CREATED,
             summary="Abrir (o retomar) la actividad de un estudiante con un texto activo")
async def abrir(datos: ActividadNueva, quien: ActorActividad, conn: Conn):
    if quien.estudiante_id is not None:
        # El estudiante con su cuenta solo abre las suyas (su id sale del token)
        if datos.estudiante_id not in (None, quien.estudiante_id):
            raise NoEncontrado("El estudiante")
        return await estudiantes_service.abrir_propia(conn, quien, datos.texto_id)
    if datos.estudiante_id is None:
        raise DatoInvalido("Indique el estudiante (estudiante_id)")
    return await svc.abrir(conn, quien, datos.estudiante_id, datos.texto_id)


@router.get("/{actividad_id}", response_model=ActividadVista,
            summary="Estado de la actividad: paso actual, texto e instrucción según el grado")
async def ver(actividad_id: int, quien: ActorActividad, conn: Conn):
    return await svc.ver(conn, quien, actividad_id)


@router.post("/{actividad_id}/macro", response_model=EstadoMacro,
             summary="Enviar la idea principal; la IA la revisa en segundo plano (RF-10)")
async def responder_macro(actividad_id: int, datos: RespuestaMacro, quien: ActorActividad, conn: Conn):
    return await svc.responder_macro(conn, quien, actividad_id, datos.texto, datos.codigo_envio, datos.enviada_en)


@router.get("/{actividad_id}/macro", response_model=EstadoMacro,
            summary="Consultar la revisión de la idea principal ('analizando' mientras la IA trabaja)")
async def estado_macro(actividad_id: int, quien: ActorActividad, conn: Conn):
    return await svc.estado_macro(conn, quien, actividad_id)


@router.post("/{actividad_id}/super", response_model=EstadoSuper,
             summary="Responder las preguntas de superestructura (RF-11)")
async def responder_super(actividad_id: int, datos: RespuestaSuper, quien: ActorActividad, conn: Conn):
    return await svc.responder_super(conn, quien, actividad_id,
                                     [r.model_dump() for r in datos.respuestas], datos.enviada_en)


@router.post("/{actividad_id}/micro", response_model=Recibido,
             summary="Marcar palabras y expresiones con carga emocional (RF-12)")
async def responder_micro(actividad_id: int, datos: RespuestaMicro, quien: ActorActividad, conn: Conn):
    return await svc.responder_micro(conn, quien, actividad_id,
                                     [m.model_dump() for m in datos.marcas], datos.enviada_en)


@router.delete("/{actividad_id}/micro/{inicio}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Quitar una marca antes de terminar")
async def quitar_marca(actividad_id: int, inicio: int, quien: ActorActividad, conn: Conn):
    await svc.quitar_marca(conn, quien, actividad_id, inicio)


@router.post("/{actividad_id}/terminar", response_model=ResultadoActividad,
             summary="«Ver mi resultado»: calcula resultados, puntos, racha y logros (RF-16, RF-17, RF-18)")
async def terminar(actividad_id: int, quien: ActorActividad, conn: Conn):
    return await svc.terminar(conn, quien, actividad_id)


@router.get("/{actividad_id}/resultado", response_model=ResultadoActividad,
            summary="Resultado de una actividad terminada (RF-16)")
async def resultado(actividad_id: int, quien: ActorActividad, conn: Conn):
    return await svc.resultado(conn, quien, actividad_id)
