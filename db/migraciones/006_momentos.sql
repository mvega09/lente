-- =====================================================================
--  Migración 006 · Los 3 momentos (reunión con Julián, 10-dic-2026)
--
--  Aplica a una base YA CREADA los cambios de schema.sql, sin borrar datos.
--  Todo va en una transacción: si algo falla, no cambia nada. Se puede
--  ejecutar más de una vez.
--
--  En la VM-BD:
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 -f 006_momentos.sql
--
--  Qué agrega:
--   1. Tablas momentos, momentos_del_curso, partes, ejercicios, progreso_partes y
--      respuestas_ejercicio (Curso → Momentos → Partes → Ejercicios → Respuestas).
--   2. calificar_ejercicio(): califica sola los ejercicios cerrados; con la clave
--      PENDIENTE la respuesta se guarda sin calificar y se recalifica al completarla.
--   3. abrir_parte() y completar_parte(): la regla para avanzar (todo respondido Y
--      tiempo mínimo cumplido) se valida en la base, no solo en la pantalla.
--   4. La IA evalúa las respuestas abiertas (tarea evaluar_abierta, vista ia_abiertas,
--      guardar_evaluacion_abierta y el ajuste ia_instrucciones_evaluar_abierta).
--   5. Los cursos que ya existen siguen igual: sin fila en momentos_del_curso, el
--      Momento 3 (análisis de la noticia real) queda habilitado y el 1 y el 2 bloqueados.
-- =====================================================================

\set ON_ERROR_STOP on
BEGIN;
SET search_path = lente, public;
SET ROLE lente_duenio;

-- 1. Tablas
-- 10a. MOMENTOS: la secuencia de clases de cada profesor (reunión con Julián, 10-dic-2026).
--      1 = teoría, 2 = practicar la teoría, 3 = análisis de la noticia real (el flujo de
--      actividades de siempre, que no tiene partes). El contenido es de cada profesor,
--      como su biblioteca de textos; cada curso solo lo habilita o lo bloquea.
CREATE TABLE IF NOT EXISTS momentos (
  id           bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  profesor_id  bigint       NOT NULL REFERENCES usuarios(id),
  numero       smallint     NOT NULL CHECK (numero BETWEEN 1 AND 3),
  titulo       varchar(150) NOT NULL CHECK (length(trim(titulo)) > 0),
  descripcion  text,
  creado_en    timestamptz  NOT NULL DEFAULT now(),
  UNIQUE (profesor_id, numero)
);

-- 10b. MOMENTOS DEL CURSO: qué momentos ve cada curso. Sin fila, el Momento 3 queda
--      habilitado (así funcionaban los cursos antes) y el 1 y el 2 bloqueados.
CREATE TABLE IF NOT EXISTS momentos_del_curso (
  curso_id        bigint      NOT NULL REFERENCES cursos(id) ON DELETE CASCADE,
  numero          smallint    NOT NULL CHECK (numero BETWEEN 1 AND 3),
  habilitado      boolean     NOT NULL DEFAULT false,
  actualizado_en  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (curso_id, numero)
);

-- 10c. PARTES de un momento, en orden. Para pasar a la siguiente hay que responder
--      todo Y cumplir el tiempo mínimo (vacío = sin tiempo mínimo).
CREATE TABLE IF NOT EXISTS partes (
  id               bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  momento_id       bigint       NOT NULL REFERENCES momentos(id) ON DELETE CASCADE,
  orden            smallint     NOT NULL CHECK (orden >= 1),
  titulo           varchar(200) NOT NULL CHECK (length(trim(titulo)) > 0),
  contenido        text         NOT NULL DEFAULT '',     -- teoría con formato sencillo (**negrilla**, listas)
  minutos_minimos  smallint     DEFAULT 10 CHECK (minutos_minimos BETWEEN 0 AND 180),
  UNIQUE (momento_id, orden) DEFERRABLE INITIALLY DEFERRED
);

-- 10d. EJERCICIOS de cada parte (se llaman así para no confundirlos con la tabla
--      actividades, que es un estudiante analizando una noticia).
--      datos: lo que ve el estudiante (opciones, ítems, columnas, tabla).
--      clave: la respuesta correcta; vacía = PENDIENTE (el docente la completa).
CREATE TABLE IF NOT EXISTS ejercicios (
  id                 bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  parte_id           bigint      NOT NULL REFERENCES partes(id) ON DELETE CASCADE,
  orden              smallint    NOT NULL CHECK (orden >= 1),
  tipo               varchar(20) NOT NULL CHECK (tipo IN ('lectura','seleccion_unica','seleccion_multiple','ordenar',
                                                         'relacionar','completar_tabla','abierta_corta','abierta_ia')),
  enunciado          text        NOT NULL,
  datos              jsonb       NOT NULL DEFAULT '{}',
  clave              jsonb,
  retroalimentacion  text,                    -- se muestra después de responder
  criterios_ia       text,                    -- abierta_ia: qué debe mirar la IA
  max_intentos       smallint    NOT NULL DEFAULT 2 CHECK (max_intentos BETWEEN 1 AND 10),
  UNIQUE (parte_id, orden) DEFERRABLE INITIALLY DEFERRED
);

-- 10e. PROGRESO de cada estudiante en cada parte: cuándo la abrió (desde ahí corre el
--      tiempo mínimo) y cuándo la completó.
CREATE TABLE IF NOT EXISTS progreso_partes (
  estudiante_id  bigint      NOT NULL REFERENCES estudiantes(id) ON DELETE CASCADE,
  parte_id       bigint      NOT NULL REFERENCES partes(id) ON DELETE CASCADE,
  iniciada_en    timestamptz NOT NULL DEFAULT now(),
  completada_en  timestamptz,
  PRIMARY KEY (estudiante_id, parte_id)
);

-- 10f. RESPUESTAS A LOS EJERCICIOS: un intento por fila.
--      es_correcta y puntaje (0 a 1) los calcula la base al guardar; vacíos = sin
--      calificar (clave pendiente, respuesta abierta o IA sin terminar).
CREATE TABLE IF NOT EXISTS respuestas_ejercicio (
  id                     bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ejercicio_id           bigint      NOT NULL REFERENCES ejercicios(id) ON DELETE CASCADE,
  estudiante_id          bigint      NOT NULL REFERENCES estudiantes(id) ON DELETE CASCADE,
  intento                smallint    NOT NULL DEFAULT 1,
  codigo_envio           uuid        NOT NULL UNIQUE,
  contenido              jsonb       NOT NULL,
  es_correcta            boolean,
  puntaje                numeric(3,2) CHECK (puntaje BETWEEN 0 AND 1),
  segundos               integer     CHECK (segundos >= 0),      -- tiempo que tardó en responder
  corregida_por_docente  boolean     NOT NULL DEFAULT false,
  -- Revisión de la IA (solo abierta_ia):
  estado_ia              varchar(12) CHECK (estado_ia IN ('pendiente','procesando','lista','fallida')),
  nivel_ia               varchar(12) CHECK (nivel_ia IN ('logrado','en_proceso','por_mejorar')),
  fortalezas_ia          text,
  aspectos_ia            text,
  pregunta_guia_ia       text,
  tiempo_ia_ms           integer,
  enviada_en             timestamptz NOT NULL,
  recibida_en            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (ejercicio_id, estudiante_id, intento)
);
CREATE INDEX IF NOT EXISTS respuestas_ejercicio_por_estudiante ON respuestas_ejercicio(estudiante_id, ejercicio_id);

-- 2. Cola de la IA: la nueva tarea evaluar_abierta
ALTER TABLE cola_ia ADD COLUMN IF NOT EXISTS respuesta_ejercicio_id bigint REFERENCES respuestas_ejercicio(id) ON DELETE CASCADE;
ALTER TABLE cola_ia DROP CONSTRAINT IF EXISTS cola_ia_tarea_check;
ALTER TABLE cola_ia ADD CONSTRAINT cola_ia_tarea_check
  CHECK (tarea IN ('preparar_texto','revisar_idea','analizar_animo','evaluar_abierta'));
ALTER TABLE cola_ia DROP CONSTRAINT IF EXISTS cola_ia_check;
ALTER TABLE cola_ia ADD CONSTRAINT cola_ia_check CHECK ((tarea = 'preparar_texto' AND texto_id IS NOT NULL)
      OR (tarea = 'revisar_idea'   AND respuesta_id IS NOT NULL)
      OR (tarea = 'analizar_animo' AND actividad_id IS NOT NULL)
      OR (tarea = 'evaluar_abierta' AND respuesta_ejercicio_id IS NOT NULL));

-- 3. Funciones y reglas automáticas
-- 3.5 MOMENTOS · Calificar un ejercicio cerrado con su clave (sin IA).
--     Devuelve vacío si el tipo no se califica solo (lectura, abiertas) o si la clave
--     está PENDIENTE: la respuesta se guarda y se califica cuando el docente la complete.
--     Formatos (contenido · clave):
--       seleccion_unica    {"opcion": 2}            · {"opcion": 2}
--       seleccion_multiple {"opciones": [1,3]}      · {"opciones": [1,3,5]}
--       ordenar            {"orden": [4,2,1,3]}     · {"orden": [...]}   (números de los ítems)
--       relacionar         {"pares": [2,1,4,3]}     · {"pares": [...]}   (columna derecha de cada fila)
--       completar_tabla    {"celdas": [[..],[..]]}  · {"celdas": [[null, ["palabra", ...]], ...]}
--         (cada celda con lista de palabras clave cuenta si la respuesta contiene alguna,
--          sin tildes ni mayúsculas; las celdas vacías en la clave no se califican)
CREATE OR REPLACE FUNCTION calificar_ejercicio(p_tipo text, p_clave jsonb, p_contenido jsonb,
                                    OUT es_correcta boolean, OUT puntaje numeric)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_elegidas text[]; v_correctas text[]; v_comunes int; v_union int;
  v_n int; v_aciertos int := 0; v_total int := 0; v_campo text;
  f record; c record; v_resp text;
BEGIN
  IF p_clave IS NULL OR p_tipo NOT IN ('seleccion_unica','seleccion_multiple','ordenar','relacionar','completar_tabla') THEN
    RETURN;
  END IF;
  IF p_tipo = 'seleccion_unica' THEN
    IF p_clave->'opcion' IS NULL THEN RETURN; END IF;
    es_correcta := (p_contenido->'opcion') = (p_clave->'opcion');
    puntaje := CASE WHEN es_correcta THEN 1 ELSE 0 END;
  ELSIF p_tipo = 'seleccion_multiple' THEN
    IF jsonb_typeof(p_clave->'opciones') IS DISTINCT FROM 'array' THEN RETURN; END IF;
    v_elegidas := ARRAY(SELECT DISTINCT x FROM jsonb_array_elements_text(coalesce(p_contenido->'opciones', '[]')) x);
    v_correctas := ARRAY(SELECT DISTINCT x FROM jsonb_array_elements_text(p_clave->'opciones') x);
    v_comunes := cardinality(ARRAY(SELECT unnest(v_elegidas) INTERSECT SELECT unnest(v_correctas)));
    v_union := cardinality(ARRAY(SELECT unnest(v_elegidas) UNION SELECT unnest(v_correctas)));
    es_correcta := v_comunes = cardinality(v_correctas) AND v_union = cardinality(v_correctas);
    puntaje := CASE WHEN v_union = 0 THEN 0 ELSE round(v_comunes::numeric / v_union, 2) END;
  ELSIF p_tipo IN ('ordenar', 'relacionar') THEN
    v_campo := CASE p_tipo WHEN 'ordenar' THEN 'orden' ELSE 'pares' END;
    IF jsonb_typeof(p_clave->v_campo) IS DISTINCT FROM 'array' THEN RETURN; END IF;
    v_n := jsonb_array_length(p_clave->v_campo);
    IF v_n = 0 THEN RETURN; END IF;
    FOR i IN 0 .. v_n - 1 LOOP
      IF (p_contenido->v_campo->i) = (p_clave->v_campo->i) THEN v_aciertos := v_aciertos + 1; END IF;
    END LOOP;
    es_correcta := v_aciertos = v_n;
    puntaje := round(v_aciertos::numeric / v_n, 2);
  ELSE  -- completar_tabla
    IF jsonb_typeof(p_clave->'celdas') IS DISTINCT FROM 'array' THEN RETURN; END IF;
    FOR f IN SELECT valor, n FROM jsonb_array_elements(p_clave->'celdas') WITH ORDINALITY AS t(valor, n) LOOP
      CONTINUE WHEN jsonb_typeof(f.valor) IS DISTINCT FROM 'array';
      FOR c IN SELECT valor, n FROM jsonb_array_elements(f.valor) WITH ORDINALITY AS t(valor, n) LOOP
        CONTINUE WHEN jsonb_typeof(c.valor) IS DISTINCT FROM 'array' OR jsonb_array_length(c.valor) = 0;
        v_total := v_total + 1;
        v_resp := lente.normalizar(coalesce(p_contenido->'celdas'->(f.n::int - 1)->>(c.n::int - 1), ''));
        IF length(trim(v_resp)) > 0 AND EXISTS (
             SELECT 1 FROM jsonb_array_elements_text(c.valor) k
              WHERE length(trim(lente.normalizar(k))) > 0 AND position(trim(lente.normalizar(k)) IN v_resp) > 0) THEN
          v_aciertos := v_aciertos + 1;
        END IF;
      END LOOP;
    END LOOP;
    IF v_total = 0 THEN RETURN; END IF;
    es_correcta := v_aciertos = v_total;
    puntaje := round(v_aciertos::numeric / v_total, 2);
  END IF;
END $$;

-- 3.6 MOMENTOS · El estudiante abre una parte: desde ese momento corre su tiempo mínimo.
--     Solo si el momento está habilitado en su curso y ya completó las partes anteriores.
--     Abrirla otra vez (retomar) no reinicia el tiempo.
CREATE OR REPLACE FUNCTION abrir_parte(p_estudiante bigint, p_parte bigint) RETURNS timestamptz
LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE v_curso bigint; v_profesor bigint; v_momento momentos; v_orden smallint; v_inicio timestamptz;
BEGIN
  SELECT e.curso_id, c.profesor_id INTO v_curso, v_profesor
    FROM estudiantes e JOIN cursos c ON c.id = e.curso_id
   WHERE e.id = p_estudiante AND e.activo;
  SELECT m.* INTO v_momento FROM partes p JOIN momentos m ON m.id = p.momento_id WHERE p.id = p_parte;
  SELECT p.orden INTO v_orden FROM partes p WHERE p.id = p_parte;
  IF v_curso IS NULL OR v_momento.id IS NULL OR v_momento.profesor_id IS DISTINCT FROM v_profesor THEN
    RAISE EXCEPTION 'Esta parte no existe';
  END IF;
  IF NOT coalesce((SELECT habilitado FROM momentos_del_curso WHERE curso_id = v_curso AND numero = v_momento.numero),
                  v_momento.numero = 3) THEN
    RAISE EXCEPTION 'Este momento todavía no está habilitado. Espera a que tu profesor lo abra.';
  END IF;
  IF EXISTS (SELECT 1 FROM partes p
               LEFT JOIN progreso_partes g ON g.parte_id = p.id AND g.estudiante_id = p_estudiante
              WHERE p.momento_id = v_momento.id AND p.orden < v_orden AND g.completada_en IS NULL) THEN
    RAISE EXCEPTION 'Primero termina la parte anterior.';
  END IF;
  INSERT INTO progreso_partes(estudiante_id, parte_id) VALUES (p_estudiante, p_parte)
  ON CONFLICT (estudiante_id, parte_id) DO NOTHING;
  SELECT iniciada_en INTO v_inicio FROM progreso_partes WHERE estudiante_id = p_estudiante AND parte_id = p_parte;
  RETURN v_inicio;
END $$;

-- 3.7 MOMENTOS · Pasar a la siguiente parte. La regla se valida AQUÍ, no solo en la
--     pantalla: hay que haber respondido todos los ejercicios (menos las lecturas) Y
--     cumplido el tiempo mínimo, contado desde que abrió la parte.
CREATE OR REPLACE FUNCTION completar_parte(p_estudiante bigint, p_parte bigint) RETURNS timestamptz
LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE g progreso_partes; v_minutos smallint; v_faltan int; v_quedan int;
BEGIN
  SELECT * INTO g FROM progreso_partes WHERE estudiante_id = p_estudiante AND parte_id = p_parte FOR UPDATE;
  IF g.parte_id IS NULL THEN
    RAISE EXCEPTION 'Primero abre esta parte.';
  END IF;
  IF g.completada_en IS NOT NULL THEN
    RETURN g.completada_en;
  END IF;
  SELECT count(*) INTO v_faltan FROM ejercicios j
   WHERE j.parte_id = p_parte AND j.tipo <> 'lectura'
     AND NOT EXISTS (SELECT 1 FROM respuestas_ejercicio r WHERE r.ejercicio_id = j.id AND r.estudiante_id = p_estudiante);
  IF v_faltan > 0 THEN
    RAISE EXCEPTION 'Todavía te % % por responder.', CASE WHEN v_faltan = 1 THEN 'falta' ELSE 'faltan' END,
          CASE WHEN v_faltan = 1 THEN '1 ejercicio' ELSE v_faltan || ' ejercicios' END;
  END IF;
  SELECT minutos_minimos INTO v_minutos FROM partes WHERE id = p_parte;
  v_quedan := ceil(extract(epoch FROM g.iniciada_en + make_interval(mins => coalesce(v_minutos, 0)) - now()) / 60);
  IF v_quedan > 0 THEN
    RAISE EXCEPTION 'Aún no se cumple el tiempo de esta parte: % para continuar. Aprovéchalo para repasar.',
          CASE WHEN v_quedan = 1 THEN 'falta 1 minuto' ELSE 'faltan ' || v_quedan || ' minutos' END;
  END IF;
  UPDATE progreso_partes SET completada_en = now()
   WHERE estudiante_id = p_estudiante AND parte_id = p_parte
  RETURNING completada_en INTO g.completada_en;
  RETURN g.completada_en;
END $$;

-- 3.8 MOMENTOS · Al recibir la respuesta de un ejercicio: comprueba que la parte esté
--     abierta y sin completar, numera el intento (máximo max_intentos), la califica si
--     es cerrada y deja la abierta_ia pendiente para la IA.
CREATE OR REPLACE FUNCTION al_responder_ejercicio() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE j lente.ejercicios; g lente.progreso_partes; v_hechos int; cal record;
BEGIN
  SELECT * INTO j FROM lente.ejercicios WHERE id = NEW.ejercicio_id;
  IF j.tipo = 'lectura' THEN
    RAISE EXCEPTION 'Este ejercicio es solo de lectura: no necesita respuesta.';
  END IF;
  SELECT * INTO g FROM lente.progreso_partes WHERE estudiante_id = NEW.estudiante_id AND parte_id = j.parte_id;
  IF g.parte_id IS NULL THEN
    RAISE EXCEPTION 'Primero abre esta parte.';
  END IF;
  IF g.completada_en IS NOT NULL THEN
    RAISE EXCEPTION 'Esta parte ya está terminada: tus respuestas quedaron guardadas.';
  END IF;
  IF (j.tipo IN ('abierta_corta','abierta_ia') AND length(trim(coalesce(NEW.contenido->>'texto', ''))) = 0)
     OR (j.tipo = 'seleccion_unica' AND NEW.contenido->'opcion' IS NULL)
     OR (j.tipo = 'seleccion_multiple' AND jsonb_typeof(NEW.contenido->'opciones') IS DISTINCT FROM 'array')
     OR (j.tipo = 'ordenar' AND jsonb_typeof(NEW.contenido->'orden') IS DISTINCT FROM 'array')
     OR (j.tipo = 'relacionar' AND jsonb_typeof(NEW.contenido->'pares') IS DISTINCT FROM 'array')
     OR (j.tipo = 'completar_tabla' AND jsonb_typeof(NEW.contenido->'celdas') IS DISTINCT FROM 'array') THEN
    RAISE EXCEPTION 'A tu respuesta le falta algo: revisa que hayas completado el ejercicio.';
  END IF;
  SELECT count(*) INTO v_hechos FROM lente.respuestas_ejercicio
   WHERE ejercicio_id = NEW.ejercicio_id AND estudiante_id = NEW.estudiante_id;
  IF v_hechos >= j.max_intentos THEN
    RAISE EXCEPTION 'Ya usaste tus % intentos en este ejercicio.', j.max_intentos;
  END IF;
  NEW.intento := v_hechos + 1;
  SELECT * INTO cal FROM lente.calificar_ejercicio(j.tipo, j.clave, NEW.contenido);
  NEW.es_correcta := cal.es_correcta;
  NEW.puntaje := cal.puntaje;
  IF j.tipo = 'abierta_ia' THEN
    NEW.estado_ia := 'pendiente';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION despues_de_responder_ejercicio() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.estado_ia = 'pendiente' THEN
    INSERT INTO lente.cola_ia(tarea, prioridad, respuesta_ejercicio_id, max_intentos)
    VALUES ('evaluar_abierta', 1, NEW.id, 2);
  END IF;
  RETURN NEW;
END $$;

-- 3.9 MOMENTOS · Si el docente completa o corrige la clave de un ejercicio, se
--     recalifican las respuestas que ya estaban guardadas (menos las que él corrigió a mano).
CREATE OR REPLACE FUNCTION al_cambiar_clave_ejercicio() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.clave IS DISTINCT FROM OLD.clave OR NEW.tipo IS DISTINCT FROM OLD.tipo THEN
    UPDATE lente.respuestas_ejercicio r
       SET (es_correcta, puntaje) = (SELECT cal.es_correcta, cal.puntaje
                                       FROM lente.calificar_ejercicio(NEW.tipo, NEW.clave, r.contenido) cal)
     WHERE r.ejercicio_id = NEW.id AND NOT r.corregida_por_docente
       AND NEW.tipo NOT IN ('abierta_corta','abierta_ia');
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS ejercicio_responder ON respuestas_ejercicio;
DROP TRIGGER IF EXISTS ejercicio_a_la_ia ON respuestas_ejercicio;
DROP TRIGGER IF EXISTS ejercicio_recalificar ON ejercicios;
CREATE TRIGGER ejercicio_responder BEFORE INSERT ON respuestas_ejercicio
  FOR EACH ROW EXECUTE FUNCTION al_responder_ejercicio();
CREATE TRIGGER ejercicio_a_la_ia AFTER INSERT ON respuestas_ejercicio
  FOR EACH ROW EXECUTE FUNCTION despues_de_responder_ejercicio();
CREATE TRIGGER ejercicio_recalificar AFTER UPDATE OF clave, tipo ON ejercicios
  FOR EACH ROW EXECUTE FUNCTION al_cambiar_clave_ejercicio();

-- 4. IA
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
  ELSIF c.tarea = 'evaluar_abierta' THEN
    UPDATE respuestas_ejercicio SET estado_ia = 'fallida' WHERE id = c.respuesta_ejercicio_id;
  END IF;
END $$;

-- 5.8 MOMENTOS · Guardar la evaluación de una respuesta abierta (abierta_ia).
--     El nivel se vuelve puntaje: logrado = 1, en proceso = 0,5, por mejorar = 0.
CREATE OR REPLACE FUNCTION guardar_evaluacion_abierta(p_trabajo bigint, p_nivel text, p_fortalezas text,
                                           p_aspectos text, p_pregunta_guia text, p_tiempo_ms int)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = lente, public AS $$
DECLARE v_resp bigint;
BEGIN
  SELECT respuesta_ejercicio_id INTO v_resp FROM cola_ia WHERE id = p_trabajo AND tarea = 'evaluar_abierta';
  IF v_resp IS NULL THEN RAISE EXCEPTION 'El trabajo % no es una evaluación de respuesta abierta', p_trabajo; END IF;
  UPDATE respuestas_ejercicio
     SET estado_ia = 'lista', nivel_ia = p_nivel, fortalezas_ia = p_fortalezas, aspectos_ia = p_aspectos,
         pregunta_guia_ia = p_pregunta_guia, tiempo_ia_ms = p_tiempo_ms,
         es_correcta = CASE WHEN corregida_por_docente THEN es_correcta ELSE p_nivel = 'logrado' END,
         puntaje = CASE WHEN corregida_por_docente THEN puntaje
                        ELSE CASE p_nivel WHEN 'logrado' THEN 1 WHEN 'en_proceso' THEN 0.5 ELSE 0 END END
   WHERE id = v_resp;
  UPDATE cola_ia SET estado = 'lista', terminada_en = now() WHERE id = p_trabajo;
END $$;

-- MOMENTOS · Lo que ve la IA para evaluar una respuesta abierta: la pregunta, la teoría
-- de la parte, los criterios del docente y la respuesta. Sin nombres (RNF-06).
CREATE OR REPLACE VIEW ia_abiertas AS
SELECT c.id AS trabajo_id, j.enunciado AS pregunta, p.contenido AS teoria, j.criterios_ia AS criterios,
       r.contenido->>'texto' AS respuesta, nivel_escolar(e.grado) AS nivel_escolar
  FROM cola_ia c JOIN respuestas_ejercicio r ON r.id = c.respuesta_ejercicio_id
  JOIN ejercicios j ON j.id = r.ejercicio_id JOIN partes p ON p.id = j.parte_id
  JOIN estudiantes e ON e.id = r.estudiante_id
 WHERE c.tarea = 'evaluar_abierta' AND c.estado = 'procesando';

-- 5. Permisos
RESET ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON momentos, momentos_del_curso, partes, ejercicios,
      progreso_partes, respuestas_ejercicio TO lente_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA lente TO lente_app, lente_ia;
REVOKE EXECUTE ON FUNCTION calificar_ejercicio(text,jsonb,jsonb), abrir_parte(bigint,bigint),
      completar_parte(bigint,bigint), al_responder_ejercicio(), despues_de_responder_ejercicio(),
      al_cambiar_clave_ejercicio(), guardar_evaluacion_abierta(bigint,text,text,text,text,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION calificar_ejercicio(text,jsonb,jsonb), abrir_parte(bigint,bigint),
      completar_parte(bigint,bigint), al_responder_ejercicio(), despues_de_responder_ejercicio(),
      al_cambiar_clave_ejercicio() TO lente_app;
GRANT EXECUTE ON FUNCTION guardar_evaluacion_abierta(bigint,text,text,text,text,int) TO lente_ia;
GRANT SELECT ON ia_abiertas TO lente_ia;
SET ROLE lente_duenio;

-- 6. Prompt de la evaluación de respuestas abiertas (editable sin tocar código)
INSERT INTO ajustes(clave, valor, descripcion)
SELECT x.clave, x.valor, x.descripcion
  FROM (VALUES ('ia_instrucciones_evaluar_abierta', to_jsonb('Eres un tutor de Lengua Castellana para estudiantes de grado 10. Evalúa la respuesta según la teoría de análisis del discurso de Van Dijk (contexto, intención, macroestructura, microestructura, ideología, omisión). Responde en JSON: {nivel: ''logrado''|''en_proceso''|''por_mejorar'', fortalezas: string, aspectos_a_mejorar: string, pregunta_guia: string}. No des la respuesta correcta; guía con una pregunta socrática. Lenguaje cercano, máximo 80 palabras en total.'::text), 'Instrucciones (prompt) para evaluar las respuestas abiertas de los momentos')) AS x(clave, valor, descripcion)
 WHERE NOT EXISTS (SELECT 1 FROM ajustes a WHERE a.clave = x.clave AND a.curso_id IS NULL);

COMMIT;
