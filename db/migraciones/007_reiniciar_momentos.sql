-- =====================================================================
--  Migración 007 · Reiniciar un momento a un estudiante (pedido de Julián, 14-dic-2026)
--
--  Aplica a una base YA CREADA los cambios de schema.sql, sin borrar datos.
--  Todo va en una transacción: si algo falla, no cambia nada. Se puede
--  ejecutar más de una vez. Requiere la 006.
--
--  En la VM-BD:
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 < 007_reiniciar_momentos.sql
--  Con «<» y no con «-f»: con -f el archivo lo abre el usuario postgres, que no puede leer
--  la carpeta personal de quien hizo git pull y responde «Permission denied».
--
--  Qué agrega:
--   1. Tabla reinicios_momento: copia del avance y las respuestas que tenía el estudiante.
--   2. reiniciar_partes(): el docente hace volver a empezar a un estudiante desde una parte
--      (esa y las siguientes del momento), con los intentos y el tiempo mínimo en cero.
-- =====================================================================

\set ON_ERROR_STOP on
BEGIN;
SET search_path = lente, public;
SET ROLE lente_duenio;

-- 1. Tabla
-- 10g. REINICIOS de un momento: cuando el docente hace volver a empezar a un estudiante desde
--      una parte, aquí queda copia de su avance y sus respuestas (nada se pierde).
CREATE TABLE IF NOT EXISTS reinicios_momento (
  id             bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  profesor_id    bigint       NOT NULL REFERENCES usuarios(id),
  estudiante_id  bigint       NOT NULL REFERENCES estudiantes(id) ON DELETE CASCADE,
  momento_id     bigint       NOT NULL REFERENCES momentos(id) ON DELETE CASCADE,
  desde_orden    smallint     NOT NULL,
  motivo         varchar(300),
  progreso       jsonb        NOT NULL,
  respuestas     jsonb        NOT NULL,
  creado_en      timestamptz  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reinicios_momento_por_estudiante ON reinicios_momento(estudiante_id, momento_id);

-- 2. Función
-- 3.10 MOMENTOS · El docente reinicia a un estudiante desde una parte (se fue la luz, falló el
--      internet, la plataforma no respondió...): esa parte y las siguientes del mismo momento
--      vuelven a empezar, con los intentos y el tiempo mínimo en cero. No se pierde nada: lo que
--      tenía queda guardado en reinicios_momento, con quién lo reinició, cuándo y por qué.
--      Devuelve cuántas partes reinició, o NULL si la parte o el estudiante son de otro profesor.
CREATE OR REPLACE FUNCTION reiniciar_partes(p_profesor bigint, p_estudiante bigint, p_parte bigint, p_motivo text)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE v_momento bigint; v_orden smallint; v_partes bigint[]; v_progreso jsonb; v_respuestas jsonb; v_n int;
BEGIN
  SELECT p.momento_id, p.orden INTO v_momento, v_orden
    FROM partes p JOIN momentos m ON m.id = p.momento_id
   WHERE p.id = p_parte AND m.profesor_id = p_profesor;
  IF v_momento IS NULL OR NOT EXISTS (SELECT 1 FROM estudiantes e JOIN cursos c ON c.id = e.curso_id
                                       WHERE e.id = p_estudiante AND c.profesor_id = p_profesor) THEN
    RETURN NULL;
  END IF;
  SELECT array_agg(id) INTO v_partes FROM partes WHERE momento_id = v_momento AND orden >= v_orden;
  PERFORM 1 FROM progreso_partes WHERE estudiante_id = p_estudiante AND parte_id = ANY(v_partes) FOR UPDATE;
  SELECT coalesce(jsonb_agg(to_jsonb(g) ORDER BY g.iniciada_en), '[]'::jsonb) INTO v_progreso
    FROM progreso_partes g WHERE g.estudiante_id = p_estudiante AND g.parte_id = ANY(v_partes);
  SELECT coalesce(jsonb_agg(to_jsonb(r) ORDER BY r.id), '[]'::jsonb) INTO v_respuestas
    FROM respuestas_ejercicio r JOIN ejercicios j ON j.id = r.ejercicio_id
   WHERE r.estudiante_id = p_estudiante AND j.parte_id = ANY(v_partes);
  IF v_progreso = '[]'::jsonb AND v_respuestas = '[]'::jsonb THEN
    RETURN 0;
  END IF;
  INSERT INTO reinicios_momento(profesor_id, estudiante_id, momento_id, desde_orden, motivo, progreso, respuestas)
  VALUES (p_profesor, p_estudiante, v_momento, v_orden, nullif(trim(p_motivo), ''), v_progreso, v_respuestas);
  DELETE FROM respuestas_ejercicio r USING ejercicios j
   WHERE j.id = r.ejercicio_id AND r.estudiante_id = p_estudiante AND j.parte_id = ANY(v_partes);
  DELETE FROM progreso_partes WHERE estudiante_id = p_estudiante AND parte_id = ANY(v_partes);
  GET DIAGNOSTICS v_n = ROW_COUNT;
  RETURN v_n;
END $$;

-- 3. Permisos
RESET ROLE;
GRANT SELECT ON reinicios_momento TO lente_app;
REVOKE EXECUTE ON FUNCTION reiniciar_partes(bigint,bigint,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reiniciar_partes(bigint,bigint,bigint,text) TO lente_app;
SET ROLE lente_duenio;

COMMIT;
