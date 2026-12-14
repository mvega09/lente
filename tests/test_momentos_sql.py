"""Momentos (migración 006): reglas que viven en PostgreSQL, comprobadas sin base de datos.

- La regla para avanzar (todo respondido Y tiempo mínimo) está en la base, no solo en la pantalla.
- Con la clave PENDIENTE la respuesta se guarda sin calificar y se recalifica al completarla.
- La IA ve la pregunta, la teoría y la respuesta, pero nunca el nombre del estudiante (RNF-06).
"""

import pathlib
import re

import pglast

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ESQUEMA = (RAIZ / "db" / "schema.sql").read_text(encoding="utf-8")
M006 = (RAIZ / "db" / "migraciones" / "006_momentos.sql").read_text(encoding="utf-8")

TABLAS = ("momentos", "momentos_del_curso", "partes", "ejercicios", "progreso_partes", "respuestas_ejercicio")
FUNCIONES = ("calificar_ejercicio", "abrir_parte", "completar_parte", "al_responder_ejercicio",
             "despues_de_responder_ejercicio", "al_cambiar_clave_ejercicio", "guardar_evaluacion_abierta")


def _funcion(sql: str, nombre: str) -> str:
    m = re.search(rf"CREATE (?:OR REPLACE )?FUNCTION {nombre}\(.*?END \$\$;", sql, re.S)
    assert m, f"No se encontró la función {nombre}"
    return " ".join(m.group(0).replace("OR REPLACE ", "").split())


def test_tablas_en_schema_y_migracion():
    for t in TABLAS:
        assert f"CREATE TABLE {t} (" in ESQUEMA, t
        assert f"CREATE TABLE IF NOT EXISTS {t} (" in M006, t


def test_migracion_se_puede_repetir_y_no_borra_datos():
    assert "BEGIN;" in M006 and "COMMIT;" in M006
    assert "DROP TABLE" not in M006 and "DROP SCHEMA" not in M006
    assert "DELETE FROM" not in M006.upper()                 # solo da permisos; no borra filas
    assert "ADD COLUMN IF NOT EXISTS respuesta_ejercicio_id" in M006
    assert "DROP CONSTRAINT IF EXISTS cola_ia_check" in M006
    assert "WHERE NOT EXISTS (SELECT 1 FROM ajustes a WHERE a.clave = x.clave" in M006


def test_funciones_iguales_en_migracion_y_schema():
    for f in FUNCIONES + ("reportar_error_ia",):
        assert _funcion(M006, f) == _funcion(ESQUEMA, f), f


def test_cuerpos_plpgsql_validos():
    # El analizador de PL/pgSQL de pglast no admite llamadas con esquema (lente.x)
    for f in FUNCIONES:
        m = re.search(rf"CREATE FUNCTION {f}\(.*?END \$\$;", ESQUEMA, re.S).group(0)
        pglast.parse_plpgsql(m.replace("lente.", ""))


def test_avanzar_exige_todo_respondido_y_el_tiempo():
    cuerpo = _funcion(ESQUEMA, "completar_parte")
    assert "j.tipo <> 'lectura'" in cuerpo                     # las lecturas no piden respuesta
    assert "NOT EXISTS (SELECT 1 FROM respuestas_ejercicio r" in cuerpo
    assert "make_interval(mins => coalesce(v_minutos, 0))" in cuerpo   # vacío = sin tiempo mínimo
    assert cuerpo.index("v_faltan > 0") < cuerpo.index("SET completada_en = now()")
    assert cuerpo.index("v_quedan > 0") < cuerpo.index("SET completada_en = now()")


def test_abrir_parte_respeta_el_orden_y_el_momento_habilitado():
    cuerpo = _funcion(ESQUEMA, "abrir_parte")
    assert "p.orden < v_orden AND g.completada_en IS NULL" in cuerpo
    assert "v_momento.numero = 3" in cuerpo          # sin fila: el Momento 3 queda como antes
    assert "ON CONFLICT (estudiante_id, parte_id) DO NOTHING" in cuerpo   # retomar no reinicia el tiempo
    assert "v_momento.profesor_id IS DISTINCT FROM v_profesor" in cuerpo   # contenido de su profesor


def test_responder_valida_intentos_y_parte_abierta():
    cuerpo = _funcion(ESQUEMA, "al_responder_ejercicio")
    assert "v_hechos >= j.max_intentos" in cuerpo
    assert "g.completada_en IS NOT NULL" in cuerpo
    assert "NEW.estado_ia := 'pendiente'" in cuerpo
    assert "ejercicio_responder BEFORE INSERT ON respuestas_ejercicio" in ESQUEMA


def test_clave_pendiente_no_califica_y_se_recalifica():
    cuerpo = _funcion(ESQUEMA, "calificar_ejercicio")
    assert cuerpo.index("IF p_clave IS NULL") < cuerpo.index("seleccion_unica' THEN")
    recal = _funcion(ESQUEMA, "al_cambiar_clave_ejercicio")
    assert "NEW.clave IS DISTINCT FROM OLD.clave" in recal
    assert "NOT r.corregida_por_docente" in recal           # no pisa lo que corrigió el docente
    assert "ejercicio_recalificar AFTER UPDATE OF clave, tipo ON ejercicios" in ESQUEMA


def test_tabla_por_palabras_clave_sin_tildes():
    cuerpo = _funcion(ESQUEMA, "calificar_ejercicio")
    assert "lente.normalizar(k)" in cuerpo and "position(" in cuerpo


def test_la_ia_no_ve_nombres_y_tiene_su_tarea():
    vista = re.search(r"CREATE VIEW ia_abiertas AS.*?;", ESQUEMA, re.S).group(0)
    assert "nombre" not in vista
    assert "'evaluar_abierta'" in ESQUEMA and "respuesta_ejercicio_id IS NOT NULL" in ESQUEMA
    assert "GRANT SELECT ON ia_textos, ia_ideas, ia_animo, ia_abiertas, ajustes TO lente_ia;" in ESQUEMA
    assert "guardar_evaluacion_abierta(bigint,text,text,text,text,int) TO lente_ia" in ESQUEMA
    assert "ia_instrucciones_evaluar_abierta" in ESQUEMA and "ia_instrucciones_evaluar_abierta" in M006


def test_error_final_de_la_ia_deja_la_abierta_fallida():
    cuerpo = _funcion(ESQUEMA, "reportar_error_ia")
    assert "c.tarea = 'evaluar_abierta'" in cuerpo
    assert "UPDATE respuestas_ejercicio SET estado_ia = 'fallida'" in cuerpo


def test_nivel_de_la_ia_se_vuelve_puntaje():
    cuerpo = _funcion(ESQUEMA, "guardar_evaluacion_abierta")
    assert "WHEN 'logrado' THEN 1 WHEN 'en_proceso' THEN 0.5 ELSE 0" in cuerpo
    assert "CASE WHEN corregida_por_docente THEN" in cuerpo


# ---------------------------------------------------------------- 007: reiniciar un momento

M007 = (RAIZ / "db" / "migraciones" / "007_reiniciar_momentos.sql").read_text(encoding="utf-8")


def test_reinicios_en_schema_y_migracion_iguales():
    assert "CREATE TABLE reinicios_momento (" in ESQUEMA
    assert "CREATE TABLE IF NOT EXISTS reinicios_momento (" in M007
    assert _funcion(M007, "reiniciar_partes") == _funcion(ESQUEMA, "reiniciar_partes")
    m = re.search(r"CREATE FUNCTION reiniciar_partes\(.*?END \$\$;", ESQUEMA, re.S).group(0)
    pglast.parse_plpgsql(m)


def test_migracion_007_se_puede_repetir_y_no_borra_datos():
    assert "BEGIN;" in M007 and "COMMIT;" in M007
    assert "DROP TABLE" not in M007 and "DROP SCHEMA" not in M007
    assert "DELETE FROM" not in M007.split("CREATE OR REPLACE FUNCTION")[0]   # solo dentro de la función
    assert "GRANT EXECUTE ON FUNCTION reiniciar_partes(bigint,bigint,bigint,text) TO lente_app" in M007
    assert "REVOKE EXECUTE ON FUNCTION reiniciar_partes(bigint,bigint,bigint,text) FROM PUBLIC" in M007


def test_reiniciar_guarda_copia_antes_de_borrar_y_respeta_al_profesor():
    cuerpo = _funcion(ESQUEMA, "reiniciar_partes")
    assert "m.profesor_id = p_profesor" in cuerpo and "c.profesor_id = p_profesor" in cuerpo
    assert "RETURN NULL" in cuerpo                                       # lo ajeno: el servicio responde 404
    copia = cuerpo.index("INSERT INTO reinicios_momento")
    assert copia < cuerpo.index("DELETE FROM respuestas_ejercicio") and copia < cuerpo.index("DELETE FROM progreso_partes")
    assert "orden >= v_orden" in cuerpo                                  # esa parte y las siguientes
