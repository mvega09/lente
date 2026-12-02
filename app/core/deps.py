"""Atajos de dependencias para los routers."""

from typing import Annotated

import logging

from fastapi import Depends, Header, HTTPException, status
from psycopg import AsyncConnection

from app.core.db import get_conn, uno
from app.core.security import requiere_rol, usuario_actual
from app.schemas.auth import Actor, UsuarioSesion
from app.services import estudiantes_service
from app.services.admin_service import SQL_PROFESOR_A_SUPERVISAR

log = logging.getLogger("lente.api")

# scope="function": el COMMIT ocurre ANTES de enviar la respuesta. Con el valor por
# defecto ("request") FastAPI responde primero y confirma después: el frontend podía
# pedir el siguiente paso antes de que se guardara el anterior, y un COMMIT fallido
# llegaba al cliente como éxito (RNF-04).
Conn = Annotated[AsyncConnection, Depends(get_conn, scope="function")]
Sesion = Annotated[UsuarioSesion, Depends(usuario_actual)]
Admin = Annotated[UsuarioSesion, Depends(requiere_rol("administrador"))]


async def profesor_efectivo(
    usuario: Annotated[UsuarioSesion, Depends(usuario_actual)],
    conn: Annotated[AsyncConnection, Depends(get_conn, scope="function")],
    como_profesor: Annotated[int | None, Header(
        alias="X-Como-Profesor",
        description="Solo administrador: id del profesor cuyos módulos quiere ver y editar")] = None,
) -> UsuarioSesion:
    """Quién es «el profesor» de la petición.

    - Un profesor es siempre él mismo: la cabecera se ignora (no puede hacerse pasar por otro).
    - Un administrador elige un profesor con la cabecera X-Como-Profesor y trabaja en sus
      cursos, estudiantes, textos y actividades con los mismos permisos que él (supervisión).
    """
    if usuario.rol == "profesor":
        return usuario
    if usuario.rol != "administrador":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permiso")
    if como_profesor is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Elija el profesor cuyos módulos quiere ver (cabecera X-Como-Profesor)")
    fila = await uno(conn, SQL_PROFESOR_A_SUPERVISAR, {"id": como_profesor})
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El profesor no existe")
    log.info("Administrador %s actúa como profesor %s", usuario.id, fila["id"])
    return UsuarioSesion(id=fila["id"], rol="profesor", nombre=fila["nombre"])


# Rutas del profesor: también las usa el administrador eligiendo un profesor
Profesor = Annotated[UsuarioSesion, Depends(profesor_efectivo)]


async def estudiante_actual(
    usuario: Annotated[UsuarioSesion, Depends(usuario_actual)],
    conn: Annotated[AsyncConnection, Depends(get_conn, scope="function")],
) -> UsuarioSesion:
    """El estudiante de la sesión (cuentas de estudiantes, migración 003).

    - Su estudiante_id sale SOLO del token: nunca de la ruta ni del cuerpo de la petición.
    - En cada petición se comprueba que su cuenta y su matrícula sigan activas: si el
      profesor lo retira, pierde el acceso de inmediato aunque el token no haya vencido.
    """
    if usuario.rol != "estudiante" or usuario.estudiante_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permiso")
    if not await estudiantes_service.sigue_activo(conn, usuario.id, usuario.estudiante_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Tu cuenta ya no está activa. Pídele ayuda a tu profesor.",
                            headers={"WWW-Authenticate": "Bearer"})
    return usuario


# Rutas del estudiante con su propia cuenta
Estudiante = Annotated[UsuarioSesion, Depends(estudiante_actual)]


async def actor_actividad(
    usuario: Annotated[UsuarioSesion, Depends(usuario_actual)],
    conn: Annotated[AsyncConnection, Depends(get_conn, scope="function")],
    como_profesor: Annotated[int | None, Header(
        alias="X-Como-Profesor",
        description="Solo administrador: id del profesor cuyos módulos quiere ver y editar")] = None,
) -> Actor:
    """Quién trabaja con una actividad: el profesor en modo aula (o el administrador que
    supervisa) o el estudiante con su propia cuenta, que solo llega a las suyas."""
    if usuario.rol == "estudiante":
        est = await estudiante_actual(usuario, conn)
        return Actor(estudiante_id=est.estudiante_id)
    prof = await profesor_efectivo(usuario, conn, como_profesor)
    return Actor(profesor_id=prof.id)


ActorActividad = Annotated[Actor, Depends(actor_actividad)]
