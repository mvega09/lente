# LENTE · Backend

[![Pruebas](https://github.com/mvega09/lente/actions/workflows/pruebas.yml/badge.svg)](https://github.com/mvega09/lente/actions/workflows/pruebas.yml)

Herramienta web de alfabetización mediática para estudiantes de colegio, basada en el análisis crítico del discurso de Teun A. van Dijk. Trabajo de grado, Programa de Ingeniería de Sistemas, Universidad de Manizales.

**Producción:** https://lente.interlabit.net

## Para qué sirve este repositorio

Contiene **la API, la base de datos y los procesos de inteligencia artificial**. No tiene pantallas: estas viven en el repositorio del frontend.

| Repositorio | Contiene | Trabaje aquí para |
|---|---|---|
| **[mvega09/lente](https://github.com/mvega09/lente)** (este) | API en FastAPI, esquema y migraciones de PostgreSQL, worker de IA, despliegue del servidor | Cambiar reglas de calificación, permisos, rutas, datos o el comportamiento de la IA |
| [maferamirezserna/lente-frontend](https://github.com/maferamirezserna/lente-frontend) | Interfaz web en React | Cambiar pantallas, textos visibles o diseño |

Si un cambio agrega o modifica un dato de la API, primero se publica aquí y después en el frontend.

## Qué hace LENTE

El estudiante analiza una noticia en los tres niveles que propone Van Dijk:

| Nivel | Pregunta | Cómo se evalúa |
|---|---|---|
| Macroestructura | ¿Cuál es la idea principal? | Un modelo de IA local compara la respuesta con la idea aprobada por el profesor y explica qué faltó, citando la noticia |
| Superestructura | ¿Cómo está organizado el texto? | Preguntas de selección múltiple que califica la base de datos |
| Microestructura | ¿Qué palabras muestran una postura? | El estudiante marca palabras y la base las compara con las aprobadas |

Antes de la noticia, los **momentos de aprendizaje** presentan la teoría y la practican con ejercicios.

| Rol | Qué puede hacer |
|---|---|
| Administrador | Crear profesores, restablecer claves, consultar usuarios y entrar en modo supervisión |
| Profesor | Crear cursos y estudiantes, preparar y aprobar noticias, habilitar momentos, seguir el progreso y exportar resultados |
| Estudiante | Entrar con su cuenta, hacer los momentos y las actividades, y ver su resultado |

La IA propone el análisis de cada noticia y **el profesor lo revisa y aprueba** antes de usarlo en clase.

## Arquitectura

```mermaid
flowchart LR
    U[Navegador] -->|HTTPS| N
    subgraph APP[VM de aplicación]
        N[nginx: sirve el frontend] -->|/api| A[API FastAPI]
        W[Workers de IA]
    end
    subgraph BD[VM de base de datos]
        P[(PostgreSQL 16<br/>reglas y cola de IA)]
    end
    subgraph IA[VM de inteligencia artificial]
        O[Ollama<br/>qwen3:4b y qwen3:14b]
    end
    A -->|rol lente_app| P
    W -->|rol lente_ia| P
    W --> O
```

- **La lógica de negocio vive en PostgreSQL:** calificación, puntos, rachas, logros, alertas y secuencia son funciones, disparadores y vistas. La API valida, autoriza y llama a esas funciones.
- **La IA no bloquea las peticiones:** la API deja el trabajo en una cola de la base y un worker lo procesa; el frontend consulta el resultado.
- **Dos roles de base de datos:** la API usa `lente_app`; los workers usan `lente_ia`, que no puede leer los nombres de los estudiantes.
- **Ajustes sin cambiar código:** puntos, umbrales e instrucciones de la IA se leen de la tabla `ajustes`; los modelos, del `.env`.

## Estructura

```text
app/
  main.py          crea la aplicación y registra las rutas
  core/            configuración, conexión, sesiones, errores, grados
  routers/         sesión, admin, cursos, estudiantes, textos, actividades,
                   momentos, imágenes, seguimiento, salud
  schemas/         modelos de entrada y salida (Pydantic)
  services/        consultas SQL (constantes SQL_*) y casos de uso
worker/            procesos de IA: cola, instrucciones, validación de respuestas
db/schema.sql      base completa: tablas, funciones, vistas y roles
db/migraciones/    cambios numerados para una base ya instalada
scripts/           cuentas, mediciones, validación con el docente y prueba de carga
tests/             pruebas unitarias y de integración
deploy/            servicios de systemd, copias de seguridad y base de pruebas
docs/              documentación (MkDocs)
```

## Puesta en marcha para desarrollo

**Requisitos:** Python 3.12, un PostgreSQL 16 con la base creada (siguiente sección) y un servidor [Ollama](https://ollama.com) con los modelos configurados.

```bash
git clone https://github.com/mvega09/lente.git && cd lente
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                   # complete las claves; el .env no se sube
python -m scripts.verificar_conexion   # comprueba la base y la IA sin modificar datos
uvicorn app.main:app --reload --port 8000
python -m worker.ia_worker             # en otra terminal
```

La documentación interactiva de la API queda en `http://localhost:8000/docs`.

## Base de datos

**Instalación nueva.** `db/schema.sql` **borra y vuelve a crear el esquema `lente`**: úselo solo en una base nueva. Antes de ejecutarlo, cambie cada `CAMBIE_ESTA_CLAVE` (usuarios de la base y administrador inicial) en una copia que no se suba al repositorio.

```bash
sudo -u postgres createdb lente
sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 -f schema.sql
```

**Base ya instalada.** Ejecute solo las migraciones nuevas de `db/migraciones/`, en orden y antes de actualizar el código:

```bash
sudo -u postgres psql -d lente -v ON_ERROR_STOP=1 -f db/migraciones/NNN_nombre.sql
```

Para crear una cuenta de profesor o de administrador desde el servidor: `python -m scripts.crear_profesor --help`.

## Configuración

| Variable | Para qué |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME` | Servidor y base de datos |
| `DB_APP_USER`, `DB_APP_PASSWORD` | Usuario de base de datos de la API |
| `DB_IA_USER`, `DB_IA_PASSWORD` | Usuario de base de datos de los workers |
| `JWT_SECRETO`, `JWT_MINUTOS` | Firma y duración de las sesiones |
| `CORS_ORIGENES` | Orígenes permitidos para el frontend |
| `DOCS_PUBLICAS` | Publica o apaga `/docs` |
| `OLLAMA_URL` | Servidor de IA |
| `OLLAMA_MODELO_VALIDACION` | Modelo que revisa la idea principal (`qwen3:4b`) |
| `OLLAMA_MODELO_PREPARACION` | Modelo que prepara las noticias (`qwen3:14b`) |

La lista completa, con valores de ejemplo, está en [`.env.example`](.env.example).

## Pruebas

| Tipo | Cómo se ejecutan | Qué necesitan |
|---|---|---|
| Unitarias | `pytest` | Nada: ni base ni IA |
| Integración | `pytest -m integracion` | Base de pruebas y las variables de abajo |
| Carga de un aula | `python -m scripts.prueba_carga_aula --help` | Sistema en marcha; escribe datos ficticios |
| Automáticas en GitHub | Cada push a `main` y cada pull request | Unitarias y construcción de la documentación |

Las pruebas de integración solo corren contra una base cuyo nombre contenga «prueba». Se crea en el servidor de base de datos con:

```bash
sudo bash deploy/crear_base_pruebas.sh db/schema.sql <IP-de-la-VM-de-aplicación>
```

Luego, en la VM de aplicación:

```bash
DB_NAME=lente_pruebas LENTE_PRUEBAS_INTEGRACION=1 \
LENTE_PRUEBAS_ADMIN_CLAVE=<clave del administrador de la base de pruebas> \
.venv/bin/python -m pytest -m integracion -v
```

## Despliegue y operación

En la VM de aplicación (Ubuntu 24.04), la API y los workers corren como servicios de systemd:

```bash
sudo cp deploy/lente-api.service "deploy/lente-worker@.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now lente-api lente-worker@1 lente-worker@2 lente-worker@3 lente-worker@4
```

| Tarea | Comando |
|---|---|
| Actualizar | Aplicar migraciones, `git pull`, `pip install -r requirements.txt`, `pytest` y reiniciar |
| Reiniciar | `sudo systemctl restart lente-api "lente-worker@*"` |
| Estado | `systemctl is-active lente-api "lente-worker@*"` |
| Registros | `journalctl -u lente-api -u "lente-worker@*" -f` |
| Salud | `GET /api/salud` |

Las copias de seguridad diarias se instalan con los archivos de [`deploy/respaldo/`](deploy/respaldo).

## Rendimiento de la IA

Los modelos corren sin GPU, con 8 núcleos virtuales.

- Un estudiante: la revisión de la idea principal tarda 13,7 s de mediana (meta: 15 s).
- 12 estudiantes enviando a la vez: mediana de 74 s con un texto corto y 96 s con uno largo; la meta no se cumple. Si la revisión tarda, el estudiante puede seguir sin ella y ver el veredicto después.

Detalle en [`docs/benchmark-ia.md`](docs/benchmark-ia.md) y [`docs/prueba-carga.md`](docs/prueba-carga.md).

## Seguridad y privacidad

Los estudiantes son menores de edad.

- Sesiones con JWT: 8 horas para administrador y profesor, 2 horas para estudiante. Claves cifradas con bcrypt.
- Bloqueo tras 5 intentos fallidos; se levanta al restablecer la clave.
- Cada profesor ve solo sus cursos: un recurso ajeno responde **404**.
- Al modelo de IA no se le envían nombres.
- Las respuestas llevan un código de envío, de modo que reenviarlas no las duplica.
- El repositorio no contiene claves. Las pruebas usan datos ficticios con el prefijo «PRUEBA -».

## Historial de cambios

El historial de versiones está en los [commits](https://github.com/mvega09/lente/commits/main) y [pull requests](https://github.com/mvega09/lente/pulls?q=is%3Apr). Cada cambio se integra en `main`, normalmente desde una rama `feature/...`, con un mensaje en español que explica el motivo. Los cambios de la base van además en una migración numerada.

## Documentación

| Tema | Archivo |
|---|---|
| Instalación detallada | [`docs/instalacion.md`](docs/instalacion.md) |
| Operación | [`docs/operacion.md`](docs/operacion.md) |
| Rutas de la API | [`docs/api.md`](docs/api.md) |
| Arquitectura | [`docs/arquitectura.md`](docs/arquitectura.md) |
| Worker de IA | [`docs/worker.md`](docs/worker.md) |
| Teoría de Van Dijk | [`docs/teoria-van-dijk.md`](docs/teoria-van-dijk.md) |
| Cambios a los requisitos | [`docs/cambios-requisitos.md`](docs/cambios-requisitos.md) |
| Guía para el frontend | [`docs/frontend/CLAUDE.md`](docs/frontend/CLAUDE.md) |

Para verla como sitio: `mkdocs serve -a 127.0.0.1:8001`.

## Equipo

| Integrante | Rol |
|---|---|
| María Fernanda Ramírez Serna | Product Owner · frontend |
| Mateo Vega Castaño | Tech Lead · backend, IA y GitHub |
| Juan Fernando Parra Rincón | Scrum Master · base de datos |

Docente solicitante: Julián Danilo Castro García. Dirección del trabajo de grado: Viviana Cardona Posada.

El repositorio no tiene licencia de código abierto: todos los derechos quedan reservados a sus autores.
