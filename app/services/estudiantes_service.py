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

from app.core.db import ejecutar, uno, varios
from app.core.errores import Conflicto, NoEncontrado
from app.schemas.auth import Actor
from app.services import actividades_service, cursos_service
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


# ================================================================ el estudiante con su cuenta (Fase 2)

SQL_MI_PERFIL = """
SELECT v.id, v.nombre, v.curso, v.grado, v.grado_texto, v.nivel_escolar, v.puntos, v.nivel, v.racha, v.mejor_racha
  FROM lente.vista_estudiantes v
 WHERE v.id = %(estudiante)s
"""

# Textos activos en el curso del estudiante, en el orden en que el profesor los activó, con su
# última actividad en cada uno y si ya terminó alguna.
SQL_MIS_ACTIVIDADES = """
SELECT t.id AS texto_id, t.titulo, t.fuente, t.tipo, tc.activado_en,
       ult.id AS actividad_id, ult.estado, ult.paso,
       hecha.resultado_macro, hecha.resultado_super, hecha.resultado_micro, hecha.puntos_ganados,
       hecha.id AS actividad_terminada_id
  FROM lente.estudiantes e
  JOIN lente.textos_del_curso tc ON tc.curso_id = e.curso_id AND tc.activo
  JOIN lente.textos t ON t.id = tc.texto_id
  LEFT JOIN LATERAL (
        SELECT a.id, a.estado, a.paso FROM lente.actividades a
         WHERE a.estudiante_id = e.id AND a.texto_id = t.id
         ORDER BY a.numero DESC LIMIT 1) ult ON true
  LEFT JOIN LATERAL (
        SELECT a.id, a.resultado_macro, a.resultado_super, a.resultado_micro, a.puntos_ganados
          FROM lente.actividades a
         WHERE a.estudiante_id = e.id AND a.texto_id = t.id AND a.estado = 'terminada'
         ORDER BY a.numero DESC LIMIT 1) hecha ON true
 WHERE e.id = %(estudiante)s
   -- Momento 3 (análisis de la noticia real): si el docente lo bloquea en el curso, la lista
   -- queda vacía y tampoco se pueden abrir (abrir_propia usa esta lista). Sin fila, habilitado.
   AND coalesce((SELECT mc.habilitado FROM lente.momentos_del_curso mc
                  WHERE mc.curso_id = e.curso_id AND mc.numero = 3), true)
 ORDER BY tc.activado_en, t.id
"""


async def mi_perfil(conn: AsyncConnection, estudiante_id: int) -> dict:
    fila = await uno(conn, SQL_MI_PERFIL, {"estudiante": estudiante_id})
    if fila is None:
        raise NoEncontrado("El estudiante")
    return fila


def _estado_para_el_estudiante(fila: dict, anteriores_hechas: bool) -> dict:
    """Decisiones del equipo: una sola vez por texto y en orden fijo.

    - terminada: ya la hizo (no se repite; puede ver su resultado).
    - en_curso: la empezó y no la ha terminado (puede continuar).
    - pendiente: nunca la empezó o la abandonó. Bloqueada si falta terminar una anterior.
    """
    if fila["actividad_terminada_id"] is not None:
        estado, actividad = "terminada", fila["actividad_terminada_id"]
    elif fila["estado"] == "en_curso":
        estado, actividad = "en_curso", fila["actividad_id"]
    else:
        estado, actividad = "pendiente", None
    resultado = None
    if estado == "terminada":
        resultado = {k: float(fila[f"resultado_{k}"] or 0) for k in ("super", "micro")}
        # La idea sin revisar queda vacía (no es un 0): la IA la completa después
        resultado["macro"] = None if fila["resultado_macro"] is None else float(fila["resultado_macro"])
        resultado["puntos"] = fila["puntos_ganados"]
    return {"texto_id": fila["texto_id"], "titulo": fila["titulo"], "fuente": fila["fuente"],
            "tipo": fila["tipo"], "activado_en": fila["activado_en"], "estado": estado,
            "actividad_id": actividad, "bloqueada": estado == "pendiente" and not anteriores_hechas,
            "resultado": resultado}


async def mis_actividades(conn: AsyncConnection, estudiante_id: int) -> list[dict]:
    salida, anteriores_hechas = [], True
    for fila in await varios(conn, SQL_MIS_ACTIVIDADES, {"estudiante": estudiante_id}):
        item = _estado_para_el_estudiante(fila, anteriores_hechas)
        salida.append(item)
        anteriores_hechas = anteriores_hechas and item["estado"] == "terminada"
    return salida


async def abrir_propia(conn: AsyncConnection, actor: Actor, texto_id: int) -> dict:
    """El estudiante abre (o retoma) su actividad con un texto activo de su curso."""
    lista = await mis_actividades(conn, actor.estudiante_id)
    item = next((a for a in lista if a["texto_id"] == texto_id), None)
    if item is None:
        raise NoEncontrado("El texto")
    if item["estado"] == "terminada":
        raise Conflicto("Ya terminaste esta actividad. Puedes ver tu resultado.")
    if item["bloqueada"]:
        antes = next(a for a in lista if a["estado"] != "terminada")
        raise Conflicto(f"Primero termina «{antes['titulo']}».")
    return await actividades_service.abrir(conn, actor, actor.estudiante_id, texto_id)


# ================================================================ cuentas desde el curso (Fase 3)

SQL_SIN_CUENTA_DEL_CURSO = """
SELECT e.id
  FROM lente.estudiantes e JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s AND e.activo AND e.usuario_id IS NULL
 ORDER BY e.nombre
"""


async def agregar_con_cuenta(conn: AsyncConnection, profesor_id: int, curso_id: int,
                             nombre: str, grado: int | None) -> dict:
    """Agregar un estudiante ya le crea su cuenta; la clave se muestra una sola vez."""
    nuevo = await cursos_service.crear_estudiante(conn, profesor_id, curso_id, nombre, grado)
    cuenta = await crear_cuenta(conn, profesor_id, nuevo["id"])
    return await cursos_service.obtener_estudiante(conn, profesor_id, nuevo["id"]) | {"cuenta": cuenta}


async def cuentas_para_todos(conn: AsyncConnection, profesor_id: int, curso_id: int) -> list[dict]:
    """Crea la cuenta de cada estudiante activo del curso que aún no tiene (cursos ya creados)."""
    await cursos_service.obtener_curso(conn, profesor_id, curso_id)       # 404 si el curso no es suyo
    async with conn.transaction():
        return [await crear_cuenta(conn, profesor_id, f["id"])
                for f in await varios(conn, SQL_SIN_CUENTA_DEL_CURSO, {"curso": curso_id, "profesor": profesor_id})]
