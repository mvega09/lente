"""Migraciones de db/migraciones: sintaxis válida y mismas funciones que schema.sql.

Una base ya creada se actualiza con la migración; una nueva, con schema.sql.
Si las dos versiones de una función se separan, la base real y la de pruebas
quedarían distintas sin que nadie lo note.
"""

import pathlib
import re

import pglast
import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ESQUEMA = (RAIZ / "db" / "schema.sql").read_text(encoding="utf-8")
MIGRACIONES = sorted((RAIZ / "db" / "migraciones").glob("*.sql"))


def _sin_meta_psql(sql: str) -> str:
    return "\n".join(l for l in sql.splitlines() if not l.lstrip().startswith("\\"))


def _funcion(sql: str, nombre: str) -> str:
    m = re.search(rf"CREATE (?:OR REPLACE )?FUNCTION {nombre}\(.*?END \$\$;", sql, re.S)
    assert m, f"No se encontró la función {nombre}"
    return " ".join(m.group(0).replace("OR REPLACE ", "").split())


def _vista(sql: str, nombre: str) -> str:
    m = re.search(rf"CREATE (?:OR REPLACE )?VIEW {nombre} AS.*?;", sql, re.S)
    assert m, f"No se encontró la vista {nombre}"
    return " ".join(m.group(0).replace("OR REPLACE ", "").split())


def test_hay_migraciones_numeradas():
    assert MIGRACIONES
    assert all(re.match(r"\d{3}_[a-z0-9_]+\.sql$", m.name) for m in MIGRACIONES)


@pytest.mark.parametrize("ruta", MIGRACIONES, ids=[m.name for m in MIGRACIONES])
def test_migracion_es_sql_valido_y_transaccional(ruta):
    sql = ruta.read_text(encoding="utf-8")
    pglast.parse_sql(_sin_meta_psql(sql))
    assert "BEGIN;" in sql and "COMMIT;" in sql
    assert "DROP SCHEMA" not in sql and "DROP TABLE" not in sql      # nunca borra datos


def test_migracion_001_coincide_con_schema():
    sql = (RAIZ / "db" / "migraciones" / "001_trabajos_atascados_y_abandono.sql").read_text(encoding="utf-8")
    assert _funcion(sql, "marcar_abandonadas") == _funcion(ESQUEMA, "marcar_abandonadas")
    assert "tomar_trabajo_ia" in sql          # su versión vigente está en la 004 (ver abajo)
    assert _vista(sql, "ia_animo") == _vista(ESQUEMA, "ia_animo")
    assert "tomado_en" in ESQUEMA and "horas_para_abandono" in ESQUEMA
    assert "marcar_abandonadas(), reintentar_revisiones_fallidas()\n      TO lente_ia" in ESQUEMA


@pytest.mark.parametrize("nombre", ["tomar_trabajo_ia", "marcar_abandonadas", "reportar_error_ia",
                                    "guardar_revision_idea", "reintentar_revisiones_fallidas"])
def test_cuerpo_plpgsql_valido(nombre):
    # PostgreSQL no revisa el cuerpo de una función hasta ejecutarla
    m = re.search(rf"CREATE FUNCTION {nombre}\(.*?END \$\$;", ESQUEMA, re.S)
    assert pglast.parse_plpgsql(m.group(0))


def test_trabajos_interrumpidos_se_recuperan_antes_de_tomar_uno_nuevo():
    cuerpo = _funcion(ESQUEMA, "tomar_trabajo_ia")
    assert cuerpo.index("reportar_error_ia") < cuerpo.index("estado = 'procesando', intentos")
    assert "interval '20 minutes'" in cuerpo          # más que el límite de 15 min de la preparación
    assert "FOR UPDATE SKIP LOCKED" in cuerpo


def test_la_ultima_version_de_cada_funcion_coincide_con_schema():
    """Una función que cambian varias migraciones: la última que la define manda."""
    vigentes = {}
    for ruta in MIGRACIONES:
        sql = ruta.read_text(encoding="utf-8")
        for nombre in re.findall(r"CREATE (?:OR REPLACE )?FUNCTION (\w+)\(", sql):
            vigentes[nombre] = (ruta.name, _funcion(sql, nombre))
    assert {"terminar_actividad", "tomar_trabajo_ia", "reportar_error_ia"} <= vigentes.keys()
    for nombre, (archivo, cuerpo) in vigentes.items():
        assert cuerpo == _funcion(ESQUEMA, nombre), f"{nombre} ({archivo}) no coincide con schema.sql"


def test_migracion_002_cuenta_palabras_distintas():
    sql = (RAIZ / "db" / "migraciones" / "002_micro_palabras_distintas.sql").read_text(encoding="utf-8")
    assert "count(DISTINCT p.id) INTO aciertos" in sql


def test_micro_cuenta_palabras_cargadas_distintas_no_marcas():
    cuerpo = _funcion(ESQUEMA, "terminar_actividad")
    assert "count(DISTINCT p.id) INTO aciertos" in cuerpo
    assert "count(*) FILTER (WHERE es_correcta)" not in cuerpo
    # La consulta nueva, validada con el analizador de PostgreSQL (el de PL/pgSQL de
    # pglast no admite funciones con esquema, como lente.normalizar)
    consulta = re.search(r"SELECT count\(DISTINCT p\.id\) INTO aciertos.*?;", ESQUEMA, re.S).group(0)
    pglast.parse_sql(consulta.replace(" INTO aciertos", ""))


def test_migracion_003_coincide_con_schema_y_con_la_base():
    """Cuentas de estudiantes: Juan la aplico en la base real; el archivo la documenta igual."""
    sql = (RAIZ / "db" / "migraciones" / "003_cuentas_de_estudiantes.sql").read_text(encoding="utf-8")
    for f in ("iniciar_sesion", "crear_cuenta_estudiante"):
        assert _funcion(sql, f) == _funcion(ESQUEMA, f), f
    assert "estudiante_id bigint" in _funcion(ESQUEMA, "iniciar_sesion")
    assert "'administrador','profesor','estudiante'" in ESQUEMA
    assert "usuario_id      bigint      UNIQUE REFERENCES usuarios(id)" in ESQUEMA
    # Se puede ejecutar varias veces (la base real ya tiene el cambio)
    assert "ADD COLUMN IF NOT EXISTS usuario_id" in sql and "DROP CONSTRAINT IF EXISTS" in sql
    assert "DROP FUNCTION IF EXISTS iniciar_sesion(text, text);" in sql
    # Solo la API puede crear cuentas o iniciar sesion; el worker de IA no
    assert "FROM PUBLIC" in sql and "TO lente_app" in sql and "lente_ia" not in sql


# ---------------------------------------------------------------- 004 (Fase 4)

M004 = (RAIZ / "db" / "migraciones" / "004_revision_sin_revisar.sql").read_text(encoding="utf-8")


def test_revision_fallida_queda_sin_revisar_no_por_mejorar():
    cuerpo = _funcion(ESQUEMA, "reportar_error_ia")
    assert "estado_ia = 'fallida', veredicto_ia = NULL, es_correcta = NULL" in cuerpo
    assert "veredicto_ia = 'por_mejorar'" not in cuerpo


def test_terminar_no_espera_a_la_ia_y_deja_la_idea_sin_revisar():
    cuerpo = _funcion(ESQUEMA, "terminar_actividad")
    assert "La IA todavía está revisando" not in cuerpo
    assert "WHEN v_estado_ia IS DISTINCT FROM 'lista' THEN NULL" in cuerpo
    assert "coalesce(round(r_macro * x), 0)" in cuerpo            # sin revisar = 0 puntos por ahora


def test_revision_tardia_completa_el_resultado_y_suma_puntos():
    cuerpo = _funcion(ESQUEMA, "guardar_revision_idea")
    assert "v_act.estado = 'terminada' AND v_act.resultado_macro IS NULL" in cuerpo
    assert "puntos_ganados = puntos_ganados + v_puntos" in cuerpo
    assert "UPDATE estudiantes SET puntos = puntos + v_puntos" in cuerpo
    # La variable no se llama como un alias de tabla (PL/pgSQL lo rechazaría por ambiguo)
    assert " a actividades;" not in cuerpo


def test_una_sola_preparacion_y_despues_de_las_revisiones():
    cuerpo = _funcion(ESQUEMA, "tomar_trabajo_ia")
    assert cuerpo.index("pg_advisory_xact_lock") < cuerpo.index("FOR v_id IN")
    assert "o.tarea = 'preparar_texto' AND o.estado = 'procesando'" in cuerpo
    assert "o.tarea = 'revisar_idea' AND (o.estado = 'procesando' OR (o.estado = 'pendiente'" in cuerpo


def test_reintentos_de_revisiones_fallidas():
    cuerpo = _funcion(ESQUEMA, "reintentar_revisiones_fallidas")
    assert "'revisar_idea', 7" in cuerpo and "< 4" in cuerpo and "interval '10 minutes'" in cuerpo
    assert "reintentar_revisiones_fallidas()\n      TO lente_ia" in ESQUEMA
    assert "GRANT EXECUTE ON FUNCTION reintentar_revisiones_fallidas() TO lente_ia" in M004


def test_migracion_004_corrige_datos_y_agrega_ajuste():
    assert "segundos_para_seguir" in ESQUEMA and "segundos_para_seguir" in M004
    assert "SET veredicto_ia = NULL, es_correcta = NULL" in M004
    assert "SET resultado_macro = NULL" in M004
    assert "DELETE" not in M004.upper().replace("ON DELETE", "")     # no borra datos


# ---------------------------------------------------------------- 005 (prueba de carga)

M005 = (RAIZ / "db" / "migraciones" / "005_carga_aula.sql").read_text(encoding="utf-8")


def test_la_revision_bloquea_la_actividad_antes_de_guardarse():
    # Cruce encontrado con 12 estudiantes: «terminar» y la revisión deben esperarse.
    cuerpo = _funcion(ESQUEMA, "guardar_revision_idea")
    bloqueo = cuerpo.index("FOR UPDATE OF x")
    assert bloqueo < cuerpo.index("UPDATE respuestas SET estado_ia = 'lista'")
    assert "x.estado = 'terminada'" not in cuerpo        # el filtro ya no va en el bloqueo
    # terminar_actividad también bloquea la actividad antes de leer la revisión
    terminar = _funcion(ESQUEMA, "terminar_actividad")
    assert terminar.index("FOR UPDATE") < terminar.index("SELECT estado_ia, veredicto_ia")


def test_el_animo_espera_a_las_revisiones_de_los_estudiantes():
    cuerpo = _funcion(ESQUEMA, "tomar_trabajo_ia")
    assert "tarea = 'revisar_idea' OR NOT EXISTS" in cuerpo        # todo lo demás espera
    assert "o.disponible_desde <= now()" in cuerpo                 # una reprogramada no frena


def test_migracion_005_completa_las_notas_sin_borrar_datos():
    assert "a.estado = 'terminada' AND a.resultado_macro IS NULL AND r.estado_ia = 'lista'" in M005
    assert "UPDATE estudiantes e SET puntos = e.puntos + t.total" in M005
    assert "ON CONFLICT DO NOTHING" in M005
    assert "DELETE" not in M005.upper().replace("ON DELETE", "")
