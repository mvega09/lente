-- =====================================================================
--  Migración 005 · Correcciones de la prueba de carga con 12 estudiantes
--
--  Aplica a una base YA CREADA los cambios de schema.sql, sin borrar datos.
--  Todo va en una transacción: si algo falla, no cambia nada.
--
--  En la VM-BD:
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 -f 005_carga_aula.sql
--
--  Qué cambia (ver docs/prueba-carga.md):
--   1. guardar_revision_idea(): bloquea la actividad ANTES de guardar la revisión.
--      Si el estudiante pulsaba «Ver mi resultado» en el mismo instante en que la IA
--      guardaba su revisión, las dos operaciones se cruzaban y ninguna completaba la
--      nota de la idea: quedaba «Pendiente» para siempre y sin sus puntos.
--   2. tomar_trabajo_ia(): el análisis de ánimo (como ya la preparación de noticias)
--      espera a que ningún estudiante esté esperando su revisión. Mezclados, el ánimo
--      hacía más lentas las revisiones. Una revisión reprogramada para más tarde ya no
--      frena a las demás tareas.
--   3. Datos ya guardados: las actividades que quedaron con la idea revisada pero sin
--      nota (por ese cruce) reciben su resultado, sus puntos y el logro si aplica.
-- =====================================================================

\set ON_ERROR_STOP on
BEGIN;
SET search_path = lente, public;
SET ROLE lente_duenio;

CREATE OR REPLACE FUNCTION tomar_trabajo_ia() RETURNS SETOF cola_ia
LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE v_id bigint;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('lente.tomar_trabajo_ia'));
  FOR v_id IN
    SELECT id FROM cola_ia
     WHERE estado = 'procesando'
       AND coalesce(tomado_en, creada_en) < now() - CASE tarea WHEN 'preparar_texto'
                                                   THEN interval '20 minutes' ELSE interval '3 minutes' END
     FOR UPDATE SKIP LOCKED
  LOOP
    PERFORM reportar_error_ia(v_id, 'Trabajo interrumpido: el programa de IA se detuvo antes de terminar');
  END LOOP;

  RETURN QUERY
  UPDATE cola_ia c SET estado = 'procesando', intentos = c.intentos + 1, tomado_en = now()
   WHERE c.id = (SELECT id FROM cola_ia
                  WHERE estado = 'pendiente' AND disponible_desde <= now()
                    -- Una sola preparación de noticia a la vez
                    AND (tarea <> 'preparar_texto' OR NOT EXISTS (
                          SELECT 1 FROM cola_ia o WHERE o.tarea = 'preparar_texto' AND o.estado = 'procesando'))
                    -- Preparar y analizar el ánimo solo cuando ningún estudiante espera su
                    -- revisión: la VM-IA solo tiene CPU y mezclarlas hace más lentas las
                    -- revisiones (prueba de carga de 12 estudiantes, migración 005)
                    AND (tarea = 'revisar_idea' OR NOT EXISTS (
                          SELECT 1 FROM cola_ia o
                           WHERE o.tarea = 'revisar_idea'
                             AND (o.estado = 'procesando' OR (o.estado = 'pendiente' AND o.disponible_desde <= now()))))
                  ORDER BY prioridad, disponible_desde, id
                  FOR UPDATE SKIP LOCKED LIMIT 1)
  RETURNING c.*;
END $$;

CREATE OR REPLACE FUNCTION guardar_revision_idea(p_trabajo bigint, p_veredicto text, p_faltantes text,
                                      p_explicacion text, p_cita text, p_tiempo_ms int)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE v_resp bigint; v_cuerpo text; v_ok boolean;
  v_act actividades; v_curso bigint; r_macro numeric; v_puntos int;
BEGIN
  SELECT respuesta_id INTO v_resp FROM cola_ia WHERE id = p_trabajo AND tarea = 'revisar_idea';
  IF v_resp IS NULL THEN RAISE EXCEPTION 'El trabajo % no es una revisión de idea', p_trabajo; END IF;
  -- Se bloquea la actividad ANTES de guardar la revisión, igual que terminar_actividad():
  -- si el estudiante pulsa «Ver mi resultado» en el mismo instante, una espera a la otra.
  -- Sin esto las dos podían cruzarse y ninguna completaba la nota (migración 005).
  SELECT x.* INTO v_act FROM actividades x JOIN respuestas r ON r.actividad_id = x.id
   WHERE r.id = v_resp
   FOR UPDATE OF x;
  SELECT t.cuerpo INTO v_cuerpo FROM respuestas r
    JOIN actividades a ON a.id = r.actividad_id JOIN textos t ON t.id = a.texto_id
   WHERE r.id = v_resp;
  v_ok := coalesce(length(trim(p_cita)) > 0, false)
          AND position(normalizar(trim(p_cita)) IN normalizar(v_cuerpo)) > 0;
  UPDATE respuestas SET estado_ia = 'lista', veredicto_ia = p_veredicto, faltantes_ia = p_faltantes,
         explicacion_ia = CASE WHEN v_ok THEN p_explicacion END,
         cita_ia = CASE WHEN v_ok THEN p_cita END, cita_valida = v_ok,
         es_correcta = (p_veredicto = 'coincide'), tiempo_ia_ms = p_tiempo_ms
   WHERE id = v_resp;
  UPDATE cola_ia SET estado = 'lista', terminada_en = now() WHERE id = p_trabajo;

  -- Revisión que llega después de terminar: se completa el resultado de la idea
  IF v_act.estado = 'terminada' AND v_act.resultado_macro IS NULL THEN
    SELECT curso_id INTO v_curso FROM estudiantes WHERE id = v_act.estudiante_id;
    r_macro := CASE p_veredicto WHEN 'coincide' THEN 1 WHEN 'coincide_en_parte' THEN 0.5 ELSE 0 END;
    v_puntos := round(r_macro * coalesce((ajuste('puntos_por_acierto', v_curso))::int, 20));
    UPDATE actividades SET resultado_macro = r_macro, puntos_ganados = puntos_ganados + v_puntos
     WHERE id = v_act.id;
    UPDATE estudiantes SET puntos = puntos + v_puntos WHERE id = v_act.estudiante_id;
    IF p_veredicto = 'coincide' THEN
      INSERT INTO logros_ganados(estudiante_id, logro_id)
      SELECT v_act.estudiante_id, l.id FROM logros l WHERE l.activo AND l.regla = 'idea_correcta'
      ON CONFLICT DO NOTHING;
    END IF;
  END IF;
  RETURN v_ok;
END $$;

-- Datos ya guardados: ideas revisadas cuya nota no se completó por el cruce
WITH pendientes AS (
  SELECT a.id, a.estudiante_id, s.curso_id, r.veredicto_ia,
         CASE r.veredicto_ia WHEN 'coincide' THEN 1 WHEN 'coincide_en_parte' THEN 0.5 ELSE 0 END AS r_macro
    FROM actividades a
    JOIN respuestas r ON r.actividad_id = a.id AND r.nivel = 'macro'
    JOIN estudiantes s ON s.id = a.estudiante_id
   WHERE a.estado = 'terminada' AND a.resultado_macro IS NULL AND r.estado_ia = 'lista'
     FOR UPDATE OF a
), con_puntos AS (
  SELECT p.*, round(p.r_macro * coalesce((ajuste('puntos_por_acierto', p.curso_id))::int, 20))::int AS puntos
    FROM pendientes p
), notas AS (
  UPDATE actividades a SET resultado_macro = c.r_macro, puntos_ganados = a.puntos_ganados + c.puntos
    FROM con_puntos c WHERE a.id = c.id
  RETURNING a.id
), puntos AS (
  UPDATE estudiantes e SET puntos = e.puntos + t.total
    FROM (SELECT estudiante_id, sum(puntos) AS total FROM con_puntos GROUP BY estudiante_id) t
   WHERE e.id = t.estudiante_id
  RETURNING e.id
)
INSERT INTO logros_ganados(estudiante_id, logro_id)
SELECT DISTINCT c.estudiante_id, l.id
  FROM con_puntos c JOIN logros l ON l.activo AND l.regla = 'idea_correcta'
 WHERE c.veredicto_ia = 'coincide'
ON CONFLICT DO NOTHING;

RESET ROLE;
COMMIT;
