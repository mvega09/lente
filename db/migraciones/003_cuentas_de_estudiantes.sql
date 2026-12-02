-- =====================================================================
--  Migración 003 · Cuentas de estudiantes
--
--  Los estudiantes pasan a tener usuario y clave para entrar desde su propio
--  equipo (piloto en la sala de sistemas: 12 estudiantes a la vez).
--
--  - usuarios.rol acepta 'estudiante'.
--  - estudiantes.usuario_id enlaza al estudiante con su cuenta (una cuenta por
--    estudiante; vacío = aún no tiene cuenta).
--  - iniciar_sesion devuelve también estudiante_id y no deja entrar a un
--    estudiante retirado (activo = false). Mismo bloqueo tras 5 intentos.
--  - crear_cuenta_estudiante crea la cuenta con la clave cifrada (bcrypt).
--
--  Juan la aplicó en la base real antes de escribir este archivo: aquí queda
--  documentada tal cual. Se puede ejecutar varias veces sin error y sobre la base
--  actual no cambia nada.
--
--  En la VM-BD:
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 < 003_cuentas_de_estudiantes.sql
-- =====================================================================

\set ON_ERROR_STOP on
BEGIN;
SET search_path = lente, public;
SET ROLE lente_duenio;

ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_rol_check;
ALTER TABLE usuarios ADD CONSTRAINT usuarios_rol_check
  CHECK (rol IN ('administrador','profesor','estudiante'));

ALTER TABLE estudiantes ADD COLUMN IF NOT EXISTS usuario_id bigint UNIQUE REFERENCES usuarios(id);

-- Cambia lo que devuelve (agrega estudiante_id): hay que borrarla y crearla de nuevo
DROP FUNCTION IF EXISTS iniciar_sesion(text, text);
CREATE FUNCTION iniciar_sesion(p_usuario text, p_clave text)
RETURNS TABLE (id bigint, rol varchar, nombre varchar, debe_cambiar_clave boolean, estudiante_id bigint)
LANGUAGE plpgsql AS $$
#variable_conflict use_column
DECLARE u lente.usuarios; v_est bigint; v_est_activo boolean;
BEGIN
  SELECT * INTO u FROM lente.usuarios x WHERE lower(x.usuario) = lower(trim(p_usuario));
  IF NOT FOUND OR NOT u.activo OR u.intentos_fallidos >= 5 THEN RETURN; END IF;
  IF u.rol = 'estudiante' THEN
    SELECT e.id, e.activo INTO v_est, v_est_activo FROM lente.estudiantes e WHERE e.usuario_id = u.id;
    IF v_est IS NULL OR NOT v_est_activo THEN RETURN; END IF;
  END IF;
  IF u.clave_cifrada = public.crypt(p_clave, u.clave_cifrada) THEN
    UPDATE lente.usuarios x SET ultimo_ingreso = now(), intentos_fallidos = 0 WHERE x.id = u.id;
    RETURN QUERY SELECT u.id, u.rol, u.nombre, u.debe_cambiar_clave, v_est;
  ELSE
    UPDATE lente.usuarios x SET intentos_fallidos = x.intentos_fallidos + 1 WHERE x.id = u.id;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION crear_cuenta_estudiante(p_estudiante bigint, p_usuario text, p_clave_temporal text)
RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE v_nombre text; v_tiene bigint; v_usuario bigint;
BEGIN
  SELECT nombre, usuario_id INTO v_nombre, v_tiene FROM lente.estudiantes WHERE id = p_estudiante;
  IF v_nombre IS NULL THEN RAISE EXCEPTION 'El estudiante % no existe', p_estudiante; END IF;
  IF v_tiene IS NOT NULL THEN RAISE EXCEPTION 'El estudiante % ya tiene cuenta', p_estudiante; END IF;
  INSERT INTO lente.usuarios(rol, nombre, usuario, clave_cifrada, debe_cambiar_clave)
  VALUES ('estudiante', v_nombre, lower(trim(p_usuario)),
          public.crypt(p_clave_temporal, public.gen_salt('bf', 10)), true)
  RETURNING id INTO v_usuario;
  UPDATE lente.estudiantes SET usuario_id = v_usuario WHERE id = p_estudiante;
  RETURN v_usuario;
END $$;

-- Solo la API puede usarlas (el worker de IA no)
REVOKE EXECUTE ON FUNCTION iniciar_sesion(text, text), crear_cuenta_estudiante(bigint, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION iniciar_sesion(text, text), crear_cuenta_estudiante(bigint, text, text) TO lente_app;

RESET ROLE;
COMMIT;
