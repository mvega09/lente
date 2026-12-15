-- =====================================================================
--  Migración 008 · Imágenes que sube el docente para los momentos (pedido de Julián, 14-dic-2026)
--
--  Aplica a una base YA CREADA los cambios de schema.sql, sin borrar datos.
--  Todo va en una transacción: si algo falla, no cambia nada. Se puede
--  ejecutar más de una vez. Solo AGREGA una tabla vacía.
--
--  En la VM-DB (con «<» y no con «-f»: con -f el archivo lo abre el usuario postgres,
--  que no puede leer la carpeta personal y responde «Permission denied»):
--     sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 < 008_imagenes.sql
-- =====================================================================

\set ON_ERROR_STOP on
BEGIN;
SET search_path = lente, public;
SET ROLE lente_duenio;

-- 10h. IMÁGENES que sube el docente para la teoría de los momentos (opcionales). Lente las
--      guarda ya comprimidas (JPG, máx. 1600 px, sin datos ocultos de la foto). Están en la
--      base para que entren en las copias de seguridad. El nombre es aleatorio y no se repite.
CREATE TABLE IF NOT EXISTS imagenes (
  id           bigint       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  profesor_id  bigint       NOT NULL REFERENCES usuarios(id),
  nombre       varchar(40)  NOT NULL UNIQUE CHECK (nombre ~ '^[0-9a-f]{32}\.jpg$'),
  datos        bytea        NOT NULL,
  ancho        integer      NOT NULL CHECK (ancho > 0),
  alto         integer      NOT NULL CHECK (alto > 0),
  bytes        integer      NOT NULL CHECK (bytes BETWEEN 1 AND 5000000),
  creada_en    timestamptz  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS imagenes_por_profesor ON imagenes(profesor_id);

RESET ROLE;
GRANT SELECT, INSERT ON imagenes TO lente_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA lente TO lente_app;
SET ROLE lente_duenio;

COMMIT;
