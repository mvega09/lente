"""Imágenes de la teoría de los momentos (opcionales).

- Subir: solo el profesor. Lente la comprime y le quita los datos ocultos de la foto.
- Ver: sin sesión, porque una etiqueta <img> no envía el token. El nombre es aleatorio
  (128 bits) y no se puede adivinar; nunca cambia, así que se puede guardar en caché.
"""

import re

from fastapi import APIRouter, Path, Response, status
from pydantic import BaseModel, Field

from app.core.deps import Conn, Profesor
from app.core.errores import NoEncontrado
from app.services import imagenes_service as svc

router = APIRouter(tags=["imagenes"])
NOMBRE = re.compile(r"^[0-9a-f]{32}\.jpg$")


class ImagenNueva(BaseModel):
    datos_base64: str = Field(min_length=8, max_length=4_000_000,
                              description="La imagen en base64 (JPG, PNG o WEBP; unos 3 MB como máximo)")


class ImagenSubida(BaseModel):
    ruta: str = Field(description="Va en la teoría como ![descripción](ruta)")
    ancho: int
    alto: int
    bytes: int


@router.post("/momentos/imagenes", response_model=ImagenSubida, status_code=status.HTTP_201_CREATED,
             summary="Subir una imagen para la teoría de un momento (opcional)")
async def subir(datos: ImagenNueva, yo: Profesor, conn: Conn):
    return await svc.subir(conn, yo.id, datos.datos_base64)


@router.get("/imagenes/{nombre}", summary="Ver una imagen subida (sin sesión: el nombre no se puede adivinar)",
            responses={200: {"content": {"image/jpeg": {}}}})
async def ver(conn: Conn, nombre: str = Path(max_length=40)):
    if not NOMBRE.match(nombre):
        raise NoEncontrado("La imagen")
    datos = await svc.leer(conn, nombre)
    if datos is None:
        raise NoEncontrado("La imagen")
    return Response(content=datos, media_type="image/jpeg",
                    headers={"Cache-Control": "public, max-age=31536000, immutable",
                             "X-Content-Type-Options": "nosniff"})
