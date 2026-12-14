"""Los 3 momentos (reunión con Julián, 10-dic-2026).

La lógica vive en PostgreSQL (migración 006): la calificación de los ejercicios cerrados
(calificar_ejercicio), la regla para avanzar (abrir_parte y completar_parte) y la cola
de la IA para las respuestas abiertas. Aquí solo se leen y escriben las tablas.

- El contenido (momentos, partes y ejercicios) es de cada profesor, como su biblioteca;
  cada curso solo habilita o bloquea cada momento (momentos_del_curso).
- Aislamiento (RNF-05): todo lo del docente filtra por su profesor_id; lo del estudiante,
  por su estudiante_id del token y el profesor de su curso. Lo ajeno responde 404.
"""

import json
import pathlib
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.core.db import ejecutar, uno, varios
from app.core.errores import Conflicto, DatoInvalido, NoEncontrado
from app.schemas.momentos import TITULOS_MOMENTO

CALIFICABLES = {"seleccion_unica", "seleccion_multiple", "ordenar", "relacionar", "completar_tabla"}
BASE = pathlib.Path(__file__).resolve().parent.parent / "recursos" / "momentos_base.json"

# ================================================================ docente: contenido

SQL_MOMENTOS_DEL_PROFESOR = """
SELECT m.id, m.numero, m.titulo, m.descripcion
  FROM lente.momentos m
 WHERE m.profesor_id = %(profesor)s
 ORDER BY m.numero
"""

SQL_PARTES_DEL_PROFESOR = """
SELECT p.id, p.momento_id, p.orden, p.titulo, p.contenido, p.minutos_minimos
  FROM lente.partes p JOIN lente.momentos m ON m.id = p.momento_id
 WHERE m.profesor_id = %(profesor)s
 ORDER BY m.numero, p.orden
"""

SQL_EJERCICIOS_DEL_PROFESOR = """
SELECT j.id, j.parte_id, j.orden, j.tipo, j.enunciado, j.datos, j.clave, j.retroalimentacion,
       j.criterios_ia, j.max_intentos,
       (SELECT count(*) FROM lente.respuestas_ejercicio r WHERE r.ejercicio_id = j.id) AS respuestas
  FROM lente.ejercicios j
  JOIN lente.partes p ON p.id = j.parte_id
  JOIN lente.momentos m ON m.id = p.momento_id
 WHERE m.profesor_id = %(profesor)s
 ORDER BY p.orden, j.orden
"""

SQL_CREAR_MOMENTO = """
INSERT INTO lente.momentos (profesor_id, numero, titulo, descripcion)
VALUES (%(profesor)s, %(numero)s, %(titulo)s, %(descripcion)s)
RETURNING id
"""

SQL_MOMENTO_DEL_PROFESOR = """
SELECT m.id, m.numero, m.titulo, m.descripcion FROM lente.momentos m
 WHERE m.id = %(id)s AND m.profesor_id = %(profesor)s
"""

SQL_GUARDAR_MOMENTO = """
UPDATE lente.momentos SET titulo = %(titulo)s, descripcion = %(descripcion)s
 WHERE id = %(id)s AND profesor_id = %(profesor)s
RETURNING id
"""

SQL_CREAR_PARTE = """
INSERT INTO lente.partes (momento_id, orden, titulo, contenido, minutos_minimos)
SELECT m.id, coalesce((SELECT max(p.orden) FROM lente.partes p WHERE p.momento_id = m.id), 0) + 1,
       %(titulo)s, %(contenido)s, %(minutos_minimos)s
  FROM lente.momentos m
 WHERE m.id = %(momento)s AND m.profesor_id = %(profesor)s
RETURNING id
"""

SQL_PARTE_DEL_PROFESOR = """
SELECT p.id, p.momento_id, p.orden, p.titulo, p.contenido, p.minutos_minimos,
       EXISTS (SELECT 1 FROM lente.progreso_partes g WHERE g.parte_id = p.id) AS con_estudiantes
  FROM lente.partes p JOIN lente.momentos m ON m.id = p.momento_id
 WHERE p.id = %(id)s AND m.profesor_id = %(profesor)s
"""

SQL_GUARDAR_PARTE = """
UPDATE lente.partes SET titulo = %(titulo)s, contenido = %(contenido)s, minutos_minimos = %(minutos_minimos)s
 WHERE id = %(id)s
"""

SQL_BORRAR_PARTE = "DELETE FROM lente.partes WHERE id = %(id)s"

SQL_RENUMERAR_PARTES = """
UPDATE lente.partes p SET orden = x.n
  FROM (SELECT q.id, row_number() OVER (ORDER BY q.orden, q.id) AS n
          FROM lente.partes q WHERE q.momento_id = %(momento)s) x
 WHERE p.id = x.id
"""

SQL_IDS_PARTES = "SELECT p.id FROM lente.partes p WHERE p.momento_id = %(momento)s"

SQL_REORDENAR_PARTES = """
UPDATE lente.partes p SET orden = x.n
  FROM unnest(%(ids)s::bigint[]) WITH ORDINALITY AS x(id, n)
 WHERE p.id = x.id AND p.momento_id = %(momento)s
"""

SQL_CREAR_EJERCICIO = """
INSERT INTO lente.ejercicios (parte_id, orden, tipo, enunciado, datos, clave, retroalimentacion,
                              criterios_ia, max_intentos)
VALUES (%(parte)s, coalesce((SELECT max(j.orden) FROM lente.ejercicios j WHERE j.parte_id = %(parte)s), 0) + 1,
        %(tipo)s, %(enunciado)s, %(datos)s, %(clave)s, %(retroalimentacion)s, %(criterios_ia)s, %(max_intentos)s)
RETURNING id
"""

SQL_EJERCICIO_DEL_PROFESOR = """
SELECT j.id, j.parte_id, j.orden, j.tipo, j.enunciado, j.datos, j.clave, j.retroalimentacion,
       j.criterios_ia, j.max_intentos,
       (SELECT count(*) FROM lente.respuestas_ejercicio r WHERE r.ejercicio_id = j.id) AS respuestas
  FROM lente.ejercicios j
  JOIN lente.partes p ON p.id = j.parte_id
  JOIN lente.momentos m ON m.id = p.momento_id
 WHERE j.id = %(id)s AND m.profesor_id = %(profesor)s
"""

SQL_GUARDAR_EJERCICIO = """
UPDATE lente.ejercicios
   SET tipo = %(tipo)s, enunciado = %(enunciado)s, datos = %(datos)s, clave = %(clave)s,
       retroalimentacion = %(retroalimentacion)s, criterios_ia = %(criterios_ia)s, max_intentos = %(max_intentos)s
 WHERE id = %(id)s
"""

SQL_BORRAR_EJERCICIO = "DELETE FROM lente.ejercicios WHERE id = %(id)s"

SQL_RENUMERAR_EJERCICIOS = """
UPDATE lente.ejercicios j SET orden = x.n
  FROM (SELECT q.id, row_number() OVER (ORDER BY q.orden, q.id) AS n
          FROM lente.ejercicios q WHERE q.parte_id = %(parte)s) x
 WHERE j.id = x.id
"""

SQL_IDS_EJERCICIOS = "SELECT j.id FROM lente.ejercicios j WHERE j.parte_id = %(parte)s"

SQL_REORDENAR_EJERCICIOS = """
UPDATE lente.ejercicios j SET orden = x.n
  FROM unnest(%(ids)s::bigint[]) WITH ORDINALITY AS x(id, n)
 WHERE j.id = x.id AND j.parte_id = %(parte)s
"""


def _numero_lista(v: Any, n: int, nombre: str) -> None:
    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= n:
        raise DatoInvalido(f"{nombre}: debe ser un número entre 1 y {n}")


def validar_ejercicio(tipo: str, datos: dict, clave: dict | None) -> None:
    """Revisa que datos y clave tengan la forma del tipo (tabla en app/schemas/momentos.py)."""
    if tipo in ("seleccion_unica", "seleccion_multiple"):
        opciones = datos.get("opciones")
        if not isinstance(opciones, list) or len(opciones) < 2:
            raise DatoInvalido("El ejercicio necesita al menos 2 opciones")
        if clave is not None and tipo == "seleccion_unica":
            _numero_lista(clave.get("opcion"), len(opciones), "La opción correcta")
        if clave is not None and tipo == "seleccion_multiple":
            elegidas = clave.get("opciones")
            if not isinstance(elegidas, list) or not elegidas:
                raise DatoInvalido("Marque al menos una opción correcta")
            for x in elegidas:
                _numero_lista(x, len(opciones), "Cada opción correcta")
    elif tipo == "ordenar":
        items = datos.get("items")
        if not isinstance(items, list) or len(items) < 2:
            raise DatoInvalido("Para ordenar hacen falta al menos 2 ideas")
        if clave is not None:
            orden = clave.get("orden")
            if not isinstance(orden, list) or sorted(orden) != list(range(1, len(items) + 1)):
                raise DatoInvalido(f"La clave debe ordenar todas las ideas, del 1 al {len(items)}, sin repetir")
    elif tipo == "relacionar":
        izq, der = datos.get("izquierda"), datos.get("derecha")
        if not isinstance(izq, list) or not isinstance(der, list) or len(izq) < 2 or len(der) < 2:
            raise DatoInvalido("Para relacionar hacen falta al menos 2 elementos en cada columna")
        if clave is not None:
            pares = clave.get("pares")
            if not isinstance(pares, list) or len(pares) != len(izq):
                raise DatoInvalido("La clave debe relacionar cada elemento de la izquierda")
            for x in pares:
                _numero_lista(x, len(der), "Cada pareja")
    elif tipo == "completar_tabla":
        filas, columnas = datos.get("filas"), datos.get("columnas")
        if not isinstance(filas, list) or not filas or not isinstance(columnas, list):
            raise DatoInvalido("La tabla necesita columnas y al menos una fila")
        if any(not isinstance(f, list) or len(f) != len(columnas) for f in filas):
            raise DatoInvalido("Cada fila de la tabla debe tener una celda por columna")
        if clave is not None:
            celdas = clave.get("celdas")
            if not isinstance(celdas, list) or len(celdas) != len(filas):
                raise DatoInvalido("La clave de la tabla debe tener una fila por cada fila")


def _ejercicio(fila: dict) -> dict:
    fila = dict(fila)
    fila["clave_pendiente"] = fila["tipo"] in CALIFICABLES and fila["clave"] is None
    return fila


async def listar(conn: AsyncConnection, profesor_id: int) -> list[dict]:
    """Los momentos 1 y 2 del docente, con sus partes y ejercicios (con claves)."""
    p = {"profesor": profesor_id}
    momentos = [dict(m) | {"partes": []} for m in await varios(conn, SQL_MOMENTOS_DEL_PROFESOR, p)]
    partes = {x["id"]: dict(x) | {"ejercicios": []} for x in await varios(conn, SQL_PARTES_DEL_PROFESOR, p)}
    for j in await varios(conn, SQL_EJERCICIOS_DEL_PROFESOR, p):
        if j["parte_id"] in partes:
            partes[j["parte_id"]]["ejercicios"].append(_ejercicio(j))
    por_momento = {m["id"]: m for m in momentos}
    for parte in partes.values():
        if parte["momento_id"] in por_momento:
            por_momento[parte["momento_id"]]["partes"].append(parte)
    for m in momentos:
        m["claves_pendientes"] = sum(j["clave_pendiente"] for x in m["partes"] for j in x["ejercicios"])
    return momentos


async def crear_momento(conn: AsyncConnection, profesor_id: int, numero: int, titulo: str,
                        descripcion: str | None) -> dict:
    await uno(conn, SQL_CREAR_MOMENTO, {"profesor": profesor_id, "numero": numero,
                                        "titulo": titulo.strip(), "descripcion": descripcion})
    return await obtener_momento(conn, profesor_id, numero=numero)


async def obtener_momento(conn: AsyncConnection, profesor_id: int, momento_id: int | None = None,
                          numero: int | None = None) -> dict:
    for m in await listar(conn, profesor_id):
        if m["id"] == momento_id or m["numero"] == numero:
            return m
    raise NoEncontrado("El momento")


async def cambiar_momento(conn: AsyncConnection, profesor_id: int, momento_id: int, cambios: dict) -> dict:
    actual = await uno(conn, SQL_MOMENTO_DEL_PROFESOR, {"id": momento_id, "profesor": profesor_id})
    if actual is None:
        raise NoEncontrado("El momento")
    datos = {"titulo": actual["titulo"], "descripcion": actual["descripcion"]} | cambios
    await uno(conn, SQL_GUARDAR_MOMENTO, datos | {"id": momento_id, "profesor": profesor_id})
    return await obtener_momento(conn, profesor_id, momento_id)


async def crear_parte(conn: AsyncConnection, profesor_id: int, momento_id: int, datos: dict) -> dict:
    nueva = await uno(conn, SQL_CREAR_PARTE, datos | {"momento": momento_id, "profesor": profesor_id})
    if nueva is None:
        raise NoEncontrado("El momento")
    return await _parte(conn, profesor_id, nueva["id"])


async def _parte(conn: AsyncConnection, profesor_id: int, parte_id: int) -> dict:
    for m in await listar(conn, profesor_id):
        for p in m["partes"]:
            if p["id"] == parte_id:
                return p
    raise NoEncontrado("La parte")


async def cambiar_parte(conn: AsyncConnection, profesor_id: int, parte_id: int, cambios: dict) -> dict:
    actual = await uno(conn, SQL_PARTE_DEL_PROFESOR, {"id": parte_id, "profesor": profesor_id})
    if actual is None:
        raise NoEncontrado("La parte")
    datos = {k: actual[k] for k in ("titulo", "contenido", "minutos_minimos")} | cambios
    await ejecutar(conn, SQL_GUARDAR_PARTE, datos | {"id": parte_id})
    return await _parte(conn, profesor_id, parte_id)


async def borrar_parte(conn: AsyncConnection, profesor_id: int, parte_id: int) -> None:
    actual = await uno(conn, SQL_PARTE_DEL_PROFESOR, {"id": parte_id, "profesor": profesor_id})
    if actual is None:
        raise NoEncontrado("La parte")
    if actual["con_estudiantes"]:
        raise Conflicto("Esta parte ya tiene estudiantes que la abrieron: edítala en vez de borrarla")
    await ejecutar(conn, SQL_BORRAR_PARTE, {"id": parte_id})
    await ejecutar(conn, SQL_RENUMERAR_PARTES, {"momento": actual["momento_id"]})


async def reordenar_partes(conn: AsyncConnection, profesor_id: int, momento_id: int, ids: list[int]) -> dict:
    if await uno(conn, SQL_MOMENTO_DEL_PROFESOR, {"id": momento_id, "profesor": profesor_id}) is None:
        raise NoEncontrado("El momento")
    actuales = {f["id"] for f in await varios(conn, SQL_IDS_PARTES, {"momento": momento_id})}
    if set(ids) != actuales or len(ids) != len(actuales):
        raise DatoInvalido("Envíe todas las partes del momento, cada una una sola vez")
    await ejecutar(conn, SQL_REORDENAR_PARTES, {"ids": ids, "momento": momento_id})
    return await obtener_momento(conn, profesor_id, momento_id)


async def crear_ejercicio(conn: AsyncConnection, profesor_id: int, parte_id: int, datos: dict) -> dict:
    if await uno(conn, SQL_PARTE_DEL_PROFESOR, {"id": parte_id, "profesor": profesor_id}) is None:
        raise NoEncontrado("La parte")
    validar_ejercicio(datos["tipo"], datos["datos"], datos["clave"])
    nuevo = await uno(conn, SQL_CREAR_EJERCICIO, datos | {
        "parte": parte_id, "datos": Jsonb(datos["datos"]),
        "clave": None if datos["clave"] is None else Jsonb(datos["clave"])})
    return await obtener_ejercicio(conn, profesor_id, nuevo["id"])


async def obtener_ejercicio(conn: AsyncConnection, profesor_id: int, ejercicio_id: int) -> dict:
    fila = await uno(conn, SQL_EJERCICIO_DEL_PROFESOR, {"id": ejercicio_id, "profesor": profesor_id})
    if fila is None:
        raise NoEncontrado("El ejercicio")
    return _ejercicio(fila)


async def cambiar_ejercicio(conn: AsyncConnection, profesor_id: int, ejercicio_id: int, cambios: dict) -> dict:
    """Si cambia la clave, la base recalifica las respuestas guardadas (trigger ejercicio_recalificar)."""
    actual = await obtener_ejercicio(conn, profesor_id, ejercicio_id)
    campos = ("tipo", "enunciado", "datos", "clave", "retroalimentacion", "criterios_ia", "max_intentos")
    datos = {k: actual[k] for k in campos} | cambios
    if actual["respuestas"] and datos["tipo"] != actual["tipo"]:
        raise Conflicto("Este ejercicio ya tiene respuestas: no se puede cambiar su tipo")
    validar_ejercicio(datos["tipo"], datos["datos"], datos["clave"])
    await ejecutar(conn, SQL_GUARDAR_EJERCICIO, datos | {
        "id": ejercicio_id, "datos": Jsonb(datos["datos"]),
        "clave": None if datos["clave"] is None else Jsonb(datos["clave"])})
    return await obtener_ejercicio(conn, profesor_id, ejercicio_id)


async def borrar_ejercicio(conn: AsyncConnection, profesor_id: int, ejercicio_id: int) -> None:
    actual = await obtener_ejercicio(conn, profesor_id, ejercicio_id)
    if actual["respuestas"]:
        raise Conflicto("Este ejercicio ya tiene respuestas de estudiantes: edítalo en vez de borrarlo")
    await ejecutar(conn, SQL_BORRAR_EJERCICIO, {"id": ejercicio_id})
    await ejecutar(conn, SQL_RENUMERAR_EJERCICIOS, {"parte": actual["parte_id"]})


async def reordenar_ejercicios(conn: AsyncConnection, profesor_id: int, parte_id: int, ids: list[int]) -> dict:
    if await uno(conn, SQL_PARTE_DEL_PROFESOR, {"id": parte_id, "profesor": profesor_id}) is None:
        raise NoEncontrado("La parte")
    actuales = {f["id"] for f in await varios(conn, SQL_IDS_EJERCICIOS, {"parte": parte_id})}
    if set(ids) != actuales or len(ids) != len(actuales):
        raise DatoInvalido("Envíe todos los ejercicios de la parte, cada uno una sola vez")
    await ejecutar(conn, SQL_REORDENAR_EJERCICIOS, {"ids": ids, "parte": parte_id})
    return await _parte(conn, profesor_id, parte_id)


def contenido_base() -> list[dict]:
    """Momentos 1 y 2 tal como vienen en los docx de Julián (claves faltantes: PENDIENTE)."""
    return json.loads(BASE.read_text(encoding="utf-8"))["momentos"]


async def cargar_base(conn: AsyncConnection, profesor_id: int) -> dict:
    """Copia el contenido base a la cuenta del docente. No toca un momento que ya tenga."""
    tiene = {m["numero"] for m in await varios(conn, SQL_MOMENTOS_DEL_PROFESOR, {"profesor": profesor_id})}
    cargados, omitidos = [], []
    for m in contenido_base():
        if m["numero"] in tiene:
            omitidos.append(m["numero"])
            continue
        nuevo = await uno(conn, SQL_CREAR_MOMENTO, {"profesor": profesor_id, "numero": m["numero"],
                                                    "titulo": m["titulo"], "descripcion": m.get("descripcion")})
        for parte in m["partes"]:
            p = await uno(conn, SQL_CREAR_PARTE, {"momento": nuevo["id"], "profesor": profesor_id,
                                                  "titulo": parte["titulo"], "contenido": parte["contenido"],
                                                  "minutos_minimos": parte.get("minutos_minimos", 10)})
            for j in parte["ejercicios"]:
                validar_ejercicio(j["tipo"], j.get("datos", {}), j.get("clave"))
                await uno(conn, SQL_CREAR_EJERCICIO, {
                    "parte": p["id"], "tipo": j["tipo"], "enunciado": j["enunciado"],
                    "datos": Jsonb(j.get("datos", {})),
                    "clave": None if j.get("clave") is None else Jsonb(j["clave"]),
                    "retroalimentacion": j.get("retroalimentacion"), "criterios_ia": j.get("criterios_ia"),
                    "max_intentos": j.get("max_intentos", 2)})
        cargados.append(m["numero"])
    return {"cargados": cargados, "omitidos": omitidos}


# ================================================================ docente: cursos y seguimiento

SQL_CURSO_DEL_PROFESOR = "SELECT c.id FROM lente.cursos c WHERE c.id = %(curso)s AND c.profesor_id = %(profesor)s"

SQL_MOMENTOS_DEL_CURSO = """
SELECT mc.numero, mc.habilitado FROM lente.momentos_del_curso mc WHERE mc.curso_id = %(curso)s
"""

SQL_HABILITAR = """
INSERT INTO lente.momentos_del_curso (curso_id, numero, habilitado)
VALUES (%(curso)s, %(numero)s, %(habilitado)s)
ON CONFLICT (curso_id, numero) DO UPDATE SET habilitado = EXCLUDED.habilitado, actualizado_en = now()
RETURNING numero
"""

SQL_SEGUIMIENTO = """
SELECT e.id AS estudiante_id, e.nombre, p.id AS parte_id, m.numero AS momento, p.orden, p.titulo,
       g.iniciada_en, g.completada_en,
       round((extract(epoch FROM g.completada_en - g.iniciada_en) / 60)::numeric, 1) AS minutos,
       (SELECT count(*) FROM lente.ejercicios j WHERE j.parte_id = p.id AND j.tipo <> 'lectura') AS ejercicios,
       (SELECT count(DISTINCT r.ejercicio_id) FROM lente.respuestas_ejercicio r
          JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id) AS respondidos,
       (SELECT count(*) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id AND r.intento = 1 AND r.es_correcta) AS correctas,
       (SELECT count(*) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id AND r.intento = 1
           AND r.es_correcta IS NOT NULL) AS calificables
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
  JOIN lente.momentos m ON m.profesor_id = c.profesor_id
  JOIN lente.partes p ON p.momento_id = m.id
  LEFT JOIN lente.progreso_partes g ON g.estudiante_id = e.id AND g.parte_id = p.id
 WHERE c.id = %(curso)s AND c.profesor_id = %(profesor)s AND e.activo
 ORDER BY e.nombre, e.id, m.numero, p.orden
"""

SQL_ESTUDIANTE_DEL_PROFESOR = """
SELECT e.id FROM lente.estudiantes e JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.id = %(estudiante)s AND c.profesor_id = %(profesor)s
"""

SQL_RESPUESTAS_DEL_ESTUDIANTE = """
SELECT r.id, r.ejercicio_id, m.numero AS momento, p.orden AS parte, p.titulo AS parte_titulo, j.tipo, j.enunciado,
       r.intento, r.contenido, r.es_correcta, r.puntaje, r.segundos, r.corregida_por_docente,
       r.estado_ia, r.nivel_ia, r.fortalezas_ia, r.aspectos_ia, r.pregunta_guia_ia, r.recibida_en
  FROM lente.respuestas_ejercicio r
  JOIN lente.ejercicios j ON j.id = r.ejercicio_id
  JOIN lente.partes p ON p.id = j.parte_id
  JOIN lente.momentos m ON m.id = p.momento_id
  JOIN lente.estudiantes e ON e.id = r.estudiante_id
  JOIN lente.cursos c ON c.id = e.curso_id
 WHERE r.estudiante_id = %(estudiante)s AND c.profesor_id = %(profesor)s
 ORDER BY m.numero, p.orden, j.orden, r.intento
"""

SQL_CORREGIR = """
UPDATE lente.respuestas_ejercicio r
   SET es_correcta = %(es_correcta)s, puntaje = %(puntaje)s, corregida_por_docente = true
  FROM lente.estudiantes e JOIN lente.cursos c ON c.id = e.curso_id
 WHERE r.id = %(id)s AND e.id = r.estudiante_id AND c.profesor_id = %(profesor)s
RETURNING r.id
"""


async def _curso(conn: AsyncConnection, profesor_id: int, curso_id: int) -> None:
    if await uno(conn, SQL_CURSO_DEL_PROFESOR, {"curso": curso_id, "profesor": profesor_id}) is None:
        raise NoEncontrado("El curso")


async def momentos_del_curso(conn: AsyncConnection, profesor_id: int, curso_id: int) -> list[dict]:
    await _curso(conn, profesor_id, curso_id)
    estado = {f["numero"]: f["habilitado"] for f in await varios(conn, SQL_MOMENTOS_DEL_CURSO, {"curso": curso_id})}
    propios = {m["numero"]: m for m in await listar(conn, profesor_id)}
    salida = []
    for n in (1, 2, 3):
        m = propios.get(n)
        salida.append({"numero": n, "titulo": m["titulo"] if m else TITULOS_MOMENTO[n],
                       "habilitado": estado.get(n, n == 3),
                       "tiene_contenido": n == 3 or m is not None,
                       "partes": len(m["partes"]) if m else 0})
    return salida


async def habilitar(conn: AsyncConnection, profesor_id: int, curso_id: int, numero: int, habilitado: bool) -> list[dict]:
    await _curso(conn, profesor_id, curso_id)
    if numero not in (1, 2, 3):
        raise NoEncontrado("El momento")
    if habilitado and numero != 3 and numero not in {m["numero"] for m in await listar(conn, profesor_id)}:
        raise Conflicto("Este momento todavía no tiene contenido: cárgalo o créalo antes de habilitarlo")
    await uno(conn, SQL_HABILITAR, {"curso": curso_id, "numero": numero, "habilitado": habilitado})
    return await momentos_del_curso(conn, profesor_id, curso_id)


def estado_parte(iniciada, completada) -> str:
    return "completada" if completada else "en_curso" if iniciada else "sin_empezar"


async def seguimiento(conn: AsyncConnection, profesor_id: int, curso_id: int) -> list[dict]:
    await _curso(conn, profesor_id, curso_id)
    por_estudiante: dict[int, dict] = {}
    for f in await varios(conn, SQL_SEGUIMIENTO, {"curso": curso_id, "profesor": profesor_id}):
        e = por_estudiante.setdefault(f["estudiante_id"], {"estudiante_id": f["estudiante_id"],
                                                           "nombre": f["nombre"], "partes": []})
        e["partes"].append({
            "parte_id": f["parte_id"], "momento": f["momento"], "orden": f["orden"], "titulo": f["titulo"],
            "estado": estado_parte(f["iniciada_en"], f["completada_en"]),
            "iniciada_en": f["iniciada_en"], "completada_en": f["completada_en"],
            # Solo de las partes terminadas: en una «en curso» el reloj seguiría corriendo
            # aunque el estudiante se haya ido (salían cosas como «5603 min»).
            "minutos": None if f["minutos"] is None else float(f["minutos"]),
            "ejercicios": f["ejercicios"], "respondidos": f["respondidos"],
            "correctas": f["correctas"], "calificables": f["calificables"]})
    return list(por_estudiante.values())


async def reiniciar(conn: AsyncConnection, profesor_id: int, estudiante_id: int, parte_id: int,
                    motivo: str | None) -> int:
    """El estudiante vuelve a empezar desde esa parte (y las siguientes del momento). Lo que
    tenía queda guardado en reinicios_momento: no se pierde nada."""
    fila = await uno(conn, "SELECT lente.reiniciar_partes(%(profesor)s, %(estudiante)s, %(parte)s, %(motivo)s) AS n",
                     {"profesor": profesor_id, "estudiante": estudiante_id, "parte": parte_id, "motivo": motivo})
    if fila is None or fila["n"] is None:
        raise NoEncontrado("El estudiante o la parte")
    return fila["n"]


async def respuestas_de_estudiante(conn: AsyncConnection, profesor_id: int, estudiante_id: int) -> list[dict]:
    if await uno(conn, SQL_ESTUDIANTE_DEL_PROFESOR, {"estudiante": estudiante_id, "profesor": profesor_id}) is None:
        raise NoEncontrado("El estudiante")
    return await varios(conn, SQL_RESPUESTAS_DEL_ESTUDIANTE, {"estudiante": estudiante_id, "profesor": profesor_id})


async def corregir(conn: AsyncConnection, profesor_id: int, respuesta_id: int, es_correcta: bool | None,
                   puntaje: float | None) -> None:
    if es_correcta is not None and puntaje is None:
        puntaje = 1.0 if es_correcta else 0.0
    if await uno(conn, SQL_CORREGIR, {"id": respuesta_id, "profesor": profesor_id,
                                      "es_correcta": es_correcta, "puntaje": puntaje}) is None:
        raise NoEncontrado("La respuesta")


# ================================================================ estudiante

SQL_MIS_MOMENTOS = """
SELECT m.id, m.numero, m.titulo, m.descripcion, mc.habilitado
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
  LEFT JOIN lente.momentos m ON m.profesor_id = c.profesor_id
  LEFT JOIN lente.momentos_del_curso mc ON mc.curso_id = c.id AND mc.numero = m.numero
 WHERE e.id = %(estudiante)s
 ORDER BY m.numero
"""

SQL_MOMENTO_3 = """
SELECT mc.habilitado FROM lente.momentos_del_curso mc JOIN lente.estudiantes e ON e.curso_id = mc.curso_id
 WHERE e.id = %(estudiante)s AND mc.numero = 3
"""

SQL_MIS_PARTES = """
SELECT p.id, p.momento_id, p.orden, p.titulo, p.minutos_minimos, g.iniciada_en, g.completada_en
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
  JOIN lente.momentos m ON m.profesor_id = c.profesor_id
  JOIN lente.partes p ON p.momento_id = m.id
  LEFT JOIN lente.progreso_partes g ON g.parte_id = p.id AND g.estudiante_id = e.id
 WHERE e.id = %(estudiante)s
 ORDER BY m.numero, p.orden
"""

SQL_PARTE_DE_MI_PROFESOR = """
SELECT p.id FROM lente.partes p
  JOIN lente.momentos m ON m.id = p.momento_id
  JOIN lente.cursos c ON c.profesor_id = m.profesor_id
  JOIN lente.estudiantes e ON e.curso_id = c.id
 WHERE p.id = %(parte)s AND e.id = %(estudiante)s
"""

SQL_ABRIR_PARTE = "SELECT lente.abrir_parte(%(estudiante)s, %(parte)s) AS iniciada_en"

SQL_MI_PARTE = """
SELECT p.id, m.numero AS momento, p.orden, p.titulo, p.contenido, p.minutos_minimos,
       g.iniciada_en, g.completada_en, now() AS ahora,
       greatest(0, ceil(extract(epoch FROM g.iniciada_en + make_interval(mins => coalesce(p.minutos_minimos, 0))
                                          - now())))::int AS segundos_restantes,
       (SELECT s.id FROM lente.partes s WHERE s.momento_id = p.momento_id AND s.orden > p.orden
         ORDER BY s.orden LIMIT 1) AS siguiente_parte_id
  FROM lente.partes p
  JOIN lente.momentos m ON m.id = p.momento_id
  JOIN lente.progreso_partes g ON g.parte_id = p.id AND g.estudiante_id = %(estudiante)s
 WHERE p.id = %(parte)s
"""

SQL_EJERCICIOS_DE_PARTE = """
SELECT j.id, j.orden, j.tipo, j.enunciado, j.datos, j.max_intentos, j.retroalimentacion
  FROM lente.ejercicios j
 WHERE j.parte_id = %(parte)s
 ORDER BY j.orden
"""

SQL_MIS_RESPUESTAS_DE_PARTE = """
SELECT r.id, r.ejercicio_id, r.intento, r.contenido, r.es_correcta, r.estado_ia, r.nivel_ia,
       r.fortalezas_ia, r.aspectos_ia, r.pregunta_guia_ia
  FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
 WHERE j.parte_id = %(parte)s AND r.estudiante_id = %(estudiante)s
 ORDER BY r.ejercicio_id, r.intento
"""

SQL_EJERCICIO_DE_MI_PROFESOR = """
SELECT j.id, j.parte_id FROM lente.ejercicios j
  JOIN lente.partes p ON p.id = j.parte_id
  JOIN lente.momentos m ON m.id = p.momento_id
  JOIN lente.cursos c ON c.profesor_id = m.profesor_id
  JOIN lente.estudiantes e ON e.curso_id = c.id
 WHERE j.id = %(ejercicio)s AND e.id = %(estudiante)s
"""

SQL_RESPUESTA_POR_CODIGO = """
SELECT r.id FROM lente.respuestas_ejercicio r
 WHERE r.codigo_envio = %(codigo)s AND r.estudiante_id = %(estudiante)s
"""

# El trigger ejercicio_responder valida la parte, numera el intento y califica
SQL_RESPONDER = """
INSERT INTO lente.respuestas_ejercicio (ejercicio_id, estudiante_id, codigo_envio, contenido, segundos, enviada_en)
VALUES (%(ejercicio)s, %(estudiante)s, %(codigo)s, %(contenido)s, %(segundos)s, %(enviada_en)s)
ON CONFLICT (codigo_envio) DO NOTHING
RETURNING id
"""

SQL_MI_RESPUESTA = """
SELECT r.id, r.intento, r.contenido, r.es_correcta, j.retroalimentacion, r.estado_ia, r.nivel_ia,
       r.fortalezas_ia, r.aspectos_ia, r.pregunta_guia_ia
  FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
 WHERE r.id = %(id)s AND r.estudiante_id = %(estudiante)s
"""

SQL_COMPLETAR_PARTE = "SELECT lente.completar_parte(%(estudiante)s, %(parte)s) AS completada_en"


def estado_mis_partes(partes: list[dict]) -> list[dict]:
    """bloqueada → disponible → en_curso → completada, en orden: cada parte espera a la anterior."""
    salida, anterior_lista = [], True
    for p in partes:
        if p["completada_en"]:
            estado = "completada"
        elif p["iniciada_en"]:
            estado = "en_curso"
        else:
            estado = "disponible" if anterior_lista else "bloqueada"
        salida.append({"id": p["id"], "orden": p["orden"], "titulo": p["titulo"],
                       "minutos_minimos": p["minutos_minimos"], "estado": estado})
        anterior_lista = estado == "completada"
    return salida


async def mis_momentos(conn: AsyncConnection, estudiante_id: int) -> list[dict]:
    """Solo los momentos habilitados en su curso (el 3 sin fila queda habilitado, como antes)."""
    p = {"estudiante": estudiante_id}
    partes: dict[int, list[dict]] = {}
    for x in await varios(conn, SQL_MIS_PARTES, p):
        partes.setdefault(x["momento_id"], []).append(x)
    salida = []
    for m in await varios(conn, SQL_MIS_MOMENTOS, p):
        if m["id"] is None or not m["habilitado"] or m["numero"] == 3:
            continue
        lista = estado_mis_partes(partes.get(m["id"], []))
        salida.append({"numero": m["numero"], "titulo": m["titulo"], "descripcion": m["descripcion"],
                       "partes": lista, "completado": bool(lista) and all(x["estado"] == "completada" for x in lista)})
    m3 = await uno(conn, SQL_MOMENTO_3, p)
    if m3 is None or m3["habilitado"]:
        salida.append({"numero": 3, "titulo": TITULOS_MOMENTO[3], "descripcion": None, "partes": [],
                       "completado": False})
    return salida


def _mi_respuesta(r: dict, retroalimentacion: str | None) -> dict:
    return {"id": r["id"], "intento": r["intento"], "contenido": r["contenido"], "es_correcta": r["es_correcta"],
            "retroalimentacion": retroalimentacion, "estado_ia": r["estado_ia"], "nivel_ia": r["nivel_ia"],
            "fortalezas_ia": r["fortalezas_ia"], "aspectos_ia": r["aspectos_ia"],
            "pregunta_guia_ia": r["pregunta_guia_ia"]}


async def mi_parte(conn: AsyncConnection, estudiante_id: int, parte_id: int) -> dict:
    """Abre la parte (desde ahí corre el tiempo; retomarla no lo reinicia) y la entrega sin claves."""
    p = {"estudiante": estudiante_id, "parte": parte_id}
    if await uno(conn, SQL_PARTE_DE_MI_PROFESOR, p) is None:
        raise NoEncontrado("La parte")
    await uno(conn, SQL_ABRIR_PARTE, p)           # valida momento habilitado y parte anterior completa
    parte = await uno(conn, SQL_MI_PARTE, p)
    respuestas: dict[int, list[dict]] = {}
    for r in await varios(conn, SQL_MIS_RESPUESTAS_DE_PARTE, p):
        respuestas.setdefault(r["ejercicio_id"], []).append(r)
    ejercicios, faltan = [], 0
    for j in await varios(conn, SQL_EJERCICIOS_DE_PARTE, p):
        propias = respuestas.get(j["id"], [])
        if j["tipo"] != "lectura" and not propias:
            faltan += 1
        ejercicios.append({"id": j["id"], "orden": j["orden"], "tipo": j["tipo"], "enunciado": j["enunciado"],
                           "datos": j["datos"], "max_intentos": j["max_intentos"], "intentos": len(propias),
                           "ultima": _mi_respuesta(propias[-1], j["retroalimentacion"]) if propias else None})
    return dict(parte) | {"faltan": faltan, "ejercicios": ejercicios,
                          "puede_continuar": faltan == 0 and parte["segundos_restantes"] == 0}


async def responder(conn: AsyncConnection, estudiante_id: int, ejercicio_id: int, datos: dict) -> dict:
    """Guarda un intento (sin duplicados: mismo codigo_envio = misma respuesta) y lo devuelve calificado."""
    p = {"estudiante": estudiante_id, "ejercicio": ejercicio_id}
    if await uno(conn, SQL_EJERCICIO_DE_MI_PROFESOR, p) is None:
        raise NoEncontrado("El ejercicio")
    codigo = str(datos["codigo_envio"])
    previa = await uno(conn, SQL_RESPUESTA_POR_CODIGO, {"codigo": codigo, "estudiante": estudiante_id})
    if previa is None:
        nueva = await uno(conn, SQL_RESPONDER, p | {"codigo": codigo, "contenido": Jsonb(datos["contenido"]),
                                                    "segundos": datos.get("segundos"),
                                                    "enviada_en": datos["enviada_en"]})
        if nueva is None:      # otro envío con el mismo código llegó primero
            nueva = await uno(conn, SQL_RESPUESTA_POR_CODIGO, {"codigo": codigo, "estudiante": estudiante_id})
        previa = nueva
    fila = await uno(conn, SQL_MI_RESPUESTA, {"id": previa["id"], "estudiante": estudiante_id})
    return _mi_respuesta(fila, fila["retroalimentacion"])


async def mi_respuesta(conn: AsyncConnection, estudiante_id: int, respuesta_id: int) -> dict:
    """Para consultar si ya llegó la retroalimentación de la IA."""
    fila = await uno(conn, SQL_MI_RESPUESTA, {"id": respuesta_id, "estudiante": estudiante_id})
    if fila is None:
        raise NoEncontrado("La respuesta")
    return _mi_respuesta(fila, fila["retroalimentacion"])


async def completar(conn: AsyncConnection, estudiante_id: int, parte_id: int) -> dict:
    """La base valida que respondió todo Y cumplió el tiempo (si no, 409 con el motivo)."""
    p = {"estudiante": estudiante_id, "parte": parte_id}
    if await uno(conn, SQL_PARTE_DE_MI_PROFESOR, p) is None:
        raise NoEncontrado("La parte")
    await uno(conn, SQL_COMPLETAR_PARTE, p)
    return await mi_parte(conn, estudiante_id, parte_id)
