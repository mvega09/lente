-- =====================================================================
--  Migración 004 · Revisión «sin revisar», seguir sin la revisión y una sola
--                  preparación a la vez (Fase 4, piloto con Décimo 2027)
--
--  Aplica a una base YA CREADA los cambios de schema.sql, sin borrar datos.
--  Todo va en una transacción: si algo falla, no cambia nada.
--
--  En la VM-BD:
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 -f 004_revision_sin_revisar.sql
--
--  Qué cambia:
--   1. reportar_error_ia(): si la revisión de la idea falla, la respuesta queda SIN
--      REVISAR (sin veredicto ni nota). Antes quedaba «por_mejorar»: castigaba al
--      estudiante por un fallo de la IA y ensuciaba los datos del estudio.
--   2. terminar_actividad(): ya no espera a la IA. Si la idea está sin revisar, el
--      resultado de la idea queda vacío (fuera de los promedios) y sin sus puntos.
--   3. guardar_revision_idea(): si la revisión llega con la actividad ya terminada,
--      completa el resultado de la idea y suma sus puntos.
--   4. reintentar_revisiones_fallidas() (nueva): el worker vuelve a pedir las
--      revisiones fallidas cada 10 min, hasta 3 rondas, detrás de los estudiantes.
--   5. tomar_trabajo_ia(): una sola preparación de noticia a la vez, y solo si no hay
--      revisiones de estudiantes en la fila (la VM-IA solo tiene CPU).
--   6. Ajuste general segundos_para_seguir = 30 (botón «Seguir sin la revisión»).
--   7. Datos ya guardados: las ideas que quedaron «por_mejorar» por un fallo de la
--      IA pasan a sin revisar (y su resultado de idea a vacío) para que se vuelvan a
--      revisar. Los puntos ya entregados no se quitan; si la revisión nueva da
--      puntos, se suman.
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
                    AND (tarea <> 'preparar_texto' OR NOT EXISTS (
                          SELECT 1 FROM cola_ia o
                           WHERE (o.tarea = 'preparar_texto' AND o.estado = 'procesando')
                              OR (o.tarea = 'revisar_idea' AND o.estado IN ('pendiente','procesando'))))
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
  SELECT x.* INTO v_act FROM actividades x JOIN respuestas r ON r.actividad_id = x.id
   WHERE r.id = v_resp AND x.estado = 'terminada' AND x.resultado_macro IS NULL
   FOR UPDATE OF x;
  IF FOUND THEN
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

CREATE OR REPLACE FUNCTION reportar_error_ia(p_trabajo bigint, p_error text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE c cola_ia;
BEGIN
  SELECT * INTO c FROM cola_ia WHERE id = p_trabajo FOR UPDATE;
  IF c.intentos < c.max_intentos THEN
    UPDATE cola_ia SET estado = 'pendiente', ultimo_error = p_error,
           disponible_desde = now() + make_interval(secs => 5 * c.intentos) WHERE id = p_trabajo;
    RETURN;
  END IF;
  UPDATE cola_ia SET estado = 'fallida', ultimo_error = p_error, terminada_en = now() WHERE id = p_trabajo;
  IF c.tarea = 'revisar_idea' THEN
    UPDATE respuestas SET estado_ia = 'fallida', veredicto_ia = NULL, es_correcta = NULL WHERE id = c.respuesta_id;
  ELSIF c.tarea = 'preparar_texto' THEN
    UPDATE textos SET estado = 'borrador', nota = 'La IA no pudo prepararlo. Complételo a mano.'
     WHERE id = c.texto_id;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION reintentar_revisiones_fallidas() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE n int;
BEGIN
  INSERT INTO cola_ia(tarea, prioridad, respuesta_id, max_intentos)
  SELECT 'revisar_idea', 7, r.id, 2
    FROM respuestas r
   WHERE r.nivel = 'macro' AND r.estado_ia = 'fallida'
     AND NOT EXISTS (SELECT 1 FROM cola_ia c WHERE c.respuesta_id = r.id
                       AND c.estado IN ('pendiente','procesando'))
     AND (SELECT count(*) FROM cola_ia c WHERE c.respuesta_id = r.id AND c.tarea = 'revisar_idea') < 4
     AND (SELECT max(coalesce(c.terminada_en, c.creada_en)) FROM cola_ia c WHERE c.respuesta_id = r.id)
         < now() - interval '10 minutes';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION terminar_actividad(p_actividad bigint)
RETURNS TABLE (resultado_macro numeric, resultado_super numeric, resultado_micro numeric, puntos_ganados integer)
LANGUAGE plpgsql AS $$
#variable_conflict use_column
DECLARE
  a        lente.actividades;
  v_curso  bigint;
  x        int;
  bono     int;
  castigo  numeric;
  hoy      date    := (now() AT TIME ZONE 'America/Bogota')::date;
  v_estado_ia text; v_veredicto text;
  r_macro numeric; r_super numeric; r_micro numeric;
  aciertos int; neutras int; esperadas int; v_puntos int;
  e lente.estudiantes;
BEGIN
  SELECT * INTO a FROM lente.actividades WHERE id = p_actividad FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'La actividad % no existe', p_actividad; END IF;
  -- Reglas de puntos: las del curso del estudiante (o las generales)
  SELECT curso_id INTO v_curso FROM lente.estudiantes WHERE id = a.estudiante_id;
  x       := coalesce((lente.ajuste('puntos_por_acierto', v_curso))::int, 20);
  bono    := coalesce((lente.ajuste('puntos_por_terminar', v_curso))::int, 5);
  castigo := coalesce((lente.ajuste('descuento_palabra_neutra', v_curso))::numeric, 0.5);
  IF a.estado = 'terminada' THEN
    RETURN QUERY SELECT a.resultado_macro, a.resultado_super, a.resultado_micro, a.puntos_ganados;
    RETURN;
  END IF;

  -- Deben estar los tres pasos (RF-15)
  IF (SELECT count(DISTINCT nivel) FROM lente.respuestas WHERE actividad_id = p_actividad) < 3 THEN
    RAISE EXCEPTION 'Faltan pasos por responder en la actividad %', p_actividad;
  END IF;

  -- MACRO: según lo que dijo la IA. Si aún no la revisa (el estudiante siguió sin la
  -- revisión) o la revisión falló, queda SIN REVISAR: vacío, sin puntos y fuera de los
  -- promedios. Cuando la revisión llegue, guardar_revision_idea completa el resultado.
  SELECT estado_ia, veredicto_ia INTO v_estado_ia, v_veredicto
    FROM lente.respuestas WHERE actividad_id = p_actividad AND nivel = 'macro';
  r_macro := CASE WHEN v_estado_ia IS DISTINCT FROM 'lista' THEN NULL
                  WHEN v_veredicto = 'coincide' THEN 1 WHEN v_veredicto = 'coincide_en_parte' THEN 0.5 ELSE 0 END;

  -- SUPER: preguntas acertadas / preguntas respondidas
  SELECT avg(CASE WHEN es_correcta THEN 1 ELSE 0 END) INTO r_super
    FROM lente.respuestas WHERE actividad_id = p_actividad AND nivel = 'super';

  -- MICRO: (palabras acertadas − 0,5 × palabras neutras) / palabras cargadas del texto
  --   Aciertos = palabras cargadas DISTINTAS encontradas. El estudiante marca palabra por
  --   palabra: varias marcas dentro de una misma expresión ("turbia y con olor a químicos")
  --   cuentan una sola vez. Antes se contaban marcas y la nota podía llegar al 100 %.
  SELECT count(DISTINCT p.id) INTO aciertos
    FROM lente.palabras_cargadas p
    JOIN lente.respuestas r ON r.actividad_id = p_actividad AND r.nivel = 'micro' AND r.es_correcta
   WHERE p.texto_id = a.texto_id
     AND (int4range(p.inicio, p.fin) && int4range(r.inicio, r.fin)
          OR lente.normalizar(p.palabra) = lente.normalizar(r.texto));
  SELECT count(*) INTO neutras
    FROM lente.respuestas WHERE actividad_id = p_actividad AND nivel = 'micro' AND NOT es_correcta;
  SELECT count(*) INTO esperadas FROM lente.palabras_cargadas WHERE texto_id = a.texto_id;
  r_micro := CASE WHEN esperadas = 0 THEN 0
                  ELSE greatest(0, least(1, (least(aciertos, esperadas) - castigo * neutras) / esperadas)) END;

  v_puntos := coalesce(round(r_macro * x), 0) + round(r_super * x) + round(r_micro * x) + bono;

  UPDATE lente.actividades
     SET estado = 'terminada', paso = 'resultado', terminada_en = now(),
         resultado_macro = round(r_macro, 2), resultado_super = round(r_super, 2),
         resultado_micro = round(r_micro, 2), puntos_ganados = v_puntos
   WHERE id = p_actividad;

  -- Puntos y racha del estudiante
  UPDATE lente.estudiantes s
     SET puntos = s.puntos + v_puntos,
         racha = CASE WHEN s.ultimo_dia = hoy THEN s.racha
                      WHEN s.ultimo_dia = hoy - 1 THEN s.racha + 1 ELSE 1 END,
         ultimo_dia = hoy
   WHERE s.id = a.estudiante_id;
  UPDATE lente.estudiantes s SET mejor_racha = greatest(s.mejor_racha, s.racha)
   WHERE s.id = a.estudiante_id RETURNING * INTO e;

  -- Logros
  INSERT INTO lente.logros_ganados(estudiante_id, logro_id)
  SELECT e.id, l.id FROM lente.logros l
   WHERE l.activo AND CASE l.regla
     WHEN 'actividades_terminadas' THEN
          (SELECT count(*) FROM lente.actividades WHERE estudiante_id = e.id AND estado = 'terminada') >= l.meta
     WHEN 'racha'          THEN e.racha >= l.meta
     WHEN 'micro_perfecto' THEN r_micro >= 1
     WHEN 'idea_correcta'  THEN v_veredicto = 'coincide'
     WHEN 'nivel'          THEN e.puntos / coalesce((lente.ajuste('puntos_por_nivel', v_curso))::int, 100) + 1 >= l.meta
   END
  ON CONFLICT DO NOTHING;

  -- Análisis de ánimo en segundo plano (RF-21)
  INSERT INTO lente.cola_ia(tarea, prioridad, actividad_id) VALUES ('analizar_animo', 9, p_actividad);

  RETURN QUERY SELECT round(r_macro,2), round(r_super,2), round(r_micro,2), v_puntos;
END $$;

INSERT INTO ajustes(clave, valor, descripcion)
VALUES ('segundos_para_seguir', '30', 'Segundos de espera de la revisión tras los que el estudiante puede seguir sin ella')
ON CONFLICT (clave) WHERE curso_id IS NULL DO NOTHING;

COMMENT ON COLUMN respuestas.estado_ia IS 'macro: pendiente, procesando, lista o fallida (fallida = sin revisar: sin veredicto; se reintenta).';

-- Datos ya guardados: un fallo de la IA no es una respuesta mala
UPDATE actividades a SET resultado_macro = NULL
  FROM respuestas r
 WHERE r.actividad_id = a.id AND r.nivel = 'macro' AND r.estado_ia = 'fallida'
   AND a.estado = 'terminada' AND a.resultado_macro IS NOT NULL;
UPDATE respuestas SET veredicto_ia = NULL, es_correcta = NULL
 WHERE nivel = 'macro' AND estado_ia = 'fallida' AND veredicto_ia IS NOT NULL;

RESET ROLE;
REVOKE EXECUTE ON FUNCTION reintentar_revisiones_fallidas() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reintentar_revisiones_fallidas() TO lente_ia, lente_app;

COMMIT;
