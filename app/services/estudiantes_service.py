"""Cuentas de estudiantes (migración 003).

El profesor crea la cuenta de cada estudiante de sus cursos y la restablece si el
estudiante olvida la clave o se bloquea (5 intentos). La clave se cifra en
PostgreSQL con bcrypt (lente.crear_cuenta_estudiante) y se muestra UNA sola vez:
nunca se guarda en texto plano ni se escribe en registros.

Decisiones del equipo (Fase 1):
- El estudiante NO tiene que cambiar la clave en el primer ingreso: la clave
  temporal es fácil de leer y el profesor la restablece si hace falta.
- Usuario corto para que un niño lo escriba: primer nombre + primer apellido.
"""

import secrets

from psycopg import AsyncConnection

from app.core.db import ejecutar, uno
from app.core.errores import Conflicto, NoEncontrado
from app.services.admin_service import proponer_usuario, usuario_libre

# Palabras cortas y conocidas, sin tildes ni ñ (el usuario de la base solo admite a-z)
_PALABRAS = (
    "arco", "bote", "cafe", "casa", "cubo", "dado", "duna", "faro", "foca", "gato", "hada",
    "lago", "luna", "mapa", "mesa", "nube", "nido", "pato", "pera", "puma", "rana", "roca",
    "rosa", "sapo", "seda", "sopa", "taza", "tren", "vaca", "vela", "uva", "yate", "zorro",
    "barco", "cielo", "fresa", "mango", "piano", "selva", "tigre",
)
_DIGITOS = "23456789"   # sin 0 ni 1, que se confunden con o y l

# Datos de la cuenta de un estudiante de los cursos del profesor
SQL_CUENTA_DE_ESTUDIANTE = """
SELECT e.id, e.nombre, e.activo, e.usuario_id, u.usuario
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
  LEFT JOIN lente.usuarios u ON u.id = e.usuario_id
 WHERE e.id = %(id)s AND c.profesor_id = %(profesor)s
"""

SQL_CREAR_CUENTA = "SELECT lente.crear_cuenta_estudiante(%(id)s, %(usuario)s, %(clave)s) AS usuario_id"

# Decisión del equipo: el estudiante no cambia la clave en su primer ingreso
SQL_SIN_CAMBIO_OBLIGATORIO = "UPDATE lente.usuarios SET debe_cambiar_clave = false WHERE id = %(usuario)s"

SQL_RESTABLECER_CLAVE = """
UPDATE lente.usuarios u
   SET clave_cifrada = public.crypt(%(clave)s, public.gen_salt('bf', 10)),
       intentos_fallidos = 0,
       debe_cambiar_clave = false
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.id = %(id)s AND c.profesor_id = %(profesor)s AND u.id = e.usuario_id AND u.rol = 'estudiante'
RETURNING u.usuario
"""

# Cada petición de un estudiante comprueba que su cuenta y su matrícula sigan activas
SQL_ESTUDIANTE_ACTIVO = """
SELECT e.id
  FROM lente.estudiantes e
  JOIN lente.usuarios u ON u.id = e.usuario_id
 WHERE e.id = %(estudiante)s AND u.id = %(usuario)s AND e.activo AND u.activo
"""


def generar_clave_estudiante() -> str:
    """Clave temporal fácil de leer y dictar: «rana-nube-47»."""
    a, b = secrets.choice(_PALABRAS), secrets.choice(_PALABRAS)
    while b == a:
        b = secrets.choice(_PALABRAS)
    return f"{a}-{b}-{secrets.choice(_DIGITOS)}{secrets.choice(_DIGITOS)}"


def proponer_usuario_estudiante(nombre: str) -> str:
    """«Ana María Duque Pérez» → «ana.duque»; «Juan Pérez» → «juan.perez».

    Primer nombre + primer apellido (con 4 o más palabras, el penúltimo; con 2 o 3,
    el segundo), en el formato que acepta lente.usuarios.
    """
    partes = proponer_usuario(nombre).removesuffix(".profe").split(".")
    if len(partes) >= 4:
        base = f"{partes[0]}.{partes[-2]}"
    elif len(partes) >= 2:
        base = f"{partes[0]}.{partes[1]}"
    else:
        base = partes[0]
    return base if len(base) >= 3 else f"{base}.est"


async def _cuenta(conn: AsyncConnection, profesor_id: int, estudiante_id: int) -> dict:
    fila = await uno(conn, SQL_CUENTA_DE_ESTUDIANTE, {"id": estudiante_id, "profesor": profesor_id})
    if fila is None:
        raise NoEncontrado("El estudiante")
    return fila


async def crear_cuenta(conn: AsyncConnection, profesor_id: int, estudiante_id: int) -> dict:
    est = await _cuenta(conn, profesor_id, estudiante_id)
    if est["usuario_id"] is not None:
        raise Conflicto("Este estudiante ya tiene cuenta. Si olvidó la clave, restablécela.")
    usuario = await usuario_libre(conn, proponer_usuario_estudiante(est["nombre"]))
    clave = generar_clave_estudiante()
    nueva = await uno(conn, SQL_CREAR_CUENTA, {"id": estudiante_id, "usuario": usuario, "clave": clave})
    await ejecutar(conn, SQL_SIN_CAMBIO_OBLIGATORIO, {"usuario": nueva["usuario_id"]})
    return {"estudiante_id": estudiante_id, "nombre": est["nombre"], "usuario": usuario, "clave_temporal": clave}


async def restablecer_clave(conn: AsyncConnection, profesor_id: int, estudiante_id: int) -> dict:
    """Clave nueva y desbloqueo (intentos en cero). La clave anterior deja de servir."""
    est = await _cuenta(conn, profesor_id, estudiante_id)
    if est["usuario_id"] is None:
        raise Conflicto("Este estudiante aún no tiene cuenta. Créala primero.")
    clave = generar_clave_estudiante()
    fila = await uno(conn, SQL_RESTABLECER_CLAVE, {"id": estudiante_id, "profesor": profesor_id, "clave": clave})
    if fila is None:
        raise NoEncontrado("El estudiante")
    return {"estudiante_id": estudiante_id, "nombre": est["nombre"], "usuario": fila["usuario"], "clave_temporal": clave}


async def sigue_activo(conn: AsyncConnection, usuario_id: int, estudiante_id: int) -> bool:
    return await uno(conn, SQL_ESTUDIANTE_ACTIVO, {"usuario": usuario_id, "estudiante": estudiante_id}) is not None
