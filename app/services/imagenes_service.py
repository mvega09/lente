"""Imágenes que sube el docente para la teoría de los momentos (pedido de Julián, 14-dic-2026).

- Son opcionales: una parte sin imagen funciona igual. Nada en el flujo de los textos las pide.
- Se guardan en la base (tabla imagenes) para que entren en las copias de seguridad, y no
  hay que configurar carpetas ni permisos en las máquinas.
- Lente las vuelve a codificar siempre: JPG de máximo 1600 px, sin los datos ocultos de la
  foto (ubicación GPS, cámara). Así pesan poco con el internet del colegio y no se sirve
  nunca el archivo tal como llegó.
- Cada una recibe un nombre aleatorio que no se repite: una imagen nueva nunca choca con
  la copia que guardó Cloudflare de otra.
"""

import base64
import binascii
import io
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError
from psycopg import AsyncConnection

from app.core.db import uno
from app.core.errores import Conflicto, DatoInvalido

FORMATOS = {"JPEG", "PNG", "WEBP"}
LADO_MAXIMO = 1600
PIXELES_MAXIMOS = 40_000_000        # una foto de 40 megapíxeles; más que eso no es una foto normal
POR_PROFESOR = 500
NO_ES_IMAGEN = ("No pudimos leer la imagen. Usa una foto JPG, PNG o WEBP. "
                "Si es una foto de iPhone (HEIC), conviértela antes a JPG.")


def decodificar(datos_base64: str) -> bytes:
    """Acepta el base64 solo o con el prefijo «data:image/...;base64,» que da el navegador."""
    if datos_base64.startswith("data:"):
        datos_base64 = datos_base64.split(",", 1)[-1]
    try:
        return base64.b64decode(datos_base64, validate=True)
    except (binascii.Error, ValueError):
        raise DatoInvalido(NO_ES_IMAGEN) from None


def procesar(crudo: bytes) -> tuple[bytes, int, int]:
    """Devuelve (jpg, ancho, alto) listos para guardar."""
    try:
        with Image.open(io.BytesIO(crudo)) as prueba:
            formato, (ancho, alto) = prueba.format, prueba.size
            if formato not in FORMATOS:
                raise DatoInvalido(NO_ES_IMAGEN)
            if ancho * alto > PIXELES_MAXIMOS:
                raise DatoInvalido("La imagen es demasiado grande. Usa una de menos de 40 megapíxeles.")
            prueba.verify()
        with Image.open(io.BytesIO(crudo)) as im:
            im = ImageOps.exif_transpose(im)              # gira las fotos del celular como se tomaron
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                fondo = Image.new("RGB", im.size, (255, 255, 255))
                fondo.paste(im, mask=im.getchannel("A"))
                im = fondo
            else:
                im = im.convert("RGB")
            im.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.LANCZOS)
            salida = io.BytesIO()
            im.save(salida, "JPEG", quality=82, optimize=True, progressive=True)   # sin EXIF
            return salida.getvalue(), im.width, im.height
    except DatoInvalido:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise DatoInvalido(NO_ES_IMAGEN) from None


SQL_CUANTAS = "SELECT count(*) AS n FROM lente.imagenes WHERE profesor_id = %(profesor)s"
SQL_GUARDAR = """
INSERT INTO lente.imagenes (profesor_id, nombre, datos, ancho, alto, bytes)
VALUES (%(profesor)s, %(nombre)s, %(datos)s, %(ancho)s, %(alto)s, %(bytes)s)
RETURNING nombre, ancho, alto, bytes
"""
SQL_LEER = "SELECT datos FROM lente.imagenes WHERE nombre = %(nombre)s"


async def subir(conn: AsyncConnection, profesor_id: int, datos_base64: str) -> dict:
    jpg, ancho, alto = procesar(decodificar(datos_base64))
    if (await uno(conn, SQL_CUANTAS, {"profesor": profesor_id}))["n"] >= POR_PROFESOR:
        raise Conflicto(f"Ya tienes {POR_PROFESOR} imágenes subidas: es el máximo.")
    fila = await uno(conn, SQL_GUARDAR, {"profesor": profesor_id, "nombre": f"{uuid.uuid4().hex}.jpg",
                                         "datos": jpg, "ancho": ancho, "alto": alto, "bytes": len(jpg)})
    # La teoría guarda esta ruta; el frontend la convierte en la dirección de la API.
    return {"ruta": f"/imagenes/subidas/{fila['nombre']}", "ancho": fila["ancho"], "alto": fila["alto"],
            "bytes": fila["bytes"]}


async def leer(conn: AsyncConnection, nombre: str) -> bytes | None:
    fila = await uno(conn, SQL_LEER, {"nombre": nombre})
    return None if fila is None else bytes(fila["datos"])
