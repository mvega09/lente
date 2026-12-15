# API

> Generado automáticamente con `python -m scripts.generar_docs_api`. No editar a mano.

La referencia interactiva completa (esquemas de entrada y salida, ejemplos y
pruebas en vivo) está en **`/docs`** (Swagger) y **`/redoc`** de la API.

## Autenticación

`POST /auth/login` devuelve un token. Envíelo en cada solicitud con la
cabecera `Authorization: Bearer <token>`. El rol del token decide qué rutas
puede usar: **administrador** (rutas `/admin`) o **profesor** (el resto).
Un profesor solo ve sus propios cursos, estudiantes, textos y resultados: si
pide algo de otro profesor recibe **404** (RNF-05).

## Errores

| Código | Cuándo |
|---|---|
| 401 | Sin token o token vencido |
| 403 | El rol no puede usar esa ruta |
| 404 | No existe o es de otro profesor |
| 409 | La operación no se puede hacer en el estado actual (por ejemplo, saltar un paso) |
| 422 | Algún dato no es válido |

## Rutas


### Actividad del estudiante

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/actividades` | Abrir (o retomar) la actividad de un estudiante con un texto activo |
| `GET` | `/actividades/{actividad_id}` | Estado de la actividad: paso actual, texto e instrucción según el grado |
| `GET` | `/actividades/{actividad_id}/macro` | Consultar la revisión de la idea principal ('analizando' mientras la IA trabaja) |
| `POST` | `/actividades/{actividad_id}/macro` | Enviar la idea principal; la IA la revisa en segundo plano (RF-10) |
| `POST` | `/actividades/{actividad_id}/micro` | Marcar palabras y expresiones con carga emocional (RF-12) |
| `DELETE` | `/actividades/{actividad_id}/micro/{inicio}` | Quitar una marca antes de terminar |
| `GET` | `/actividades/{actividad_id}/resultado` | Resultado de una actividad terminada (RF-16) |
| `POST` | `/actividades/{actividad_id}/super` | Responder las preguntas de superestructura (RF-11) |
| `POST` | `/actividades/{actividad_id}/terminar` | «Ver mi resultado»: calcula resultados, puntos, racha y logros (RF-16, RF-17, RF-18) |

### Administración

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/admin/ajustes` | Valores generales: puntos, umbrales, modelo y prompts |
| `PUT` | `/admin/ajustes/{clave}` | Cambiar un valor general sin tocar código (RNF-08) |
| `GET` | `/admin/estudiantes` | Estudiantes registrados (RF-04) |
| `GET` | `/admin/logros` | Logros que se pueden ganar (RF-18) |
| `POST` | `/admin/logros` | Crear un logro con una de las reglas existentes (RF-18, RNF-08) |
| `PATCH` | `/admin/logros/{logro_id}` | Cambiar nombre, descripción o meta de un logro, o desactivarlo (RNF-08) |
| `GET` | `/admin/profesores` | Profesores registrados (RF-02, RF-04) |
| `POST` | `/admin/profesores` | Crear cuenta de profesor; usuario y clave temporal se generan si no se envían (RF-02) |
| `GET` | `/admin/profesores/{profesor_id}` | Ver un profesor |
| `PATCH` | `/admin/profesores/{profesor_id}` | Modificar nombre o activar/desactivar la cuenta (RF-02) |
| `POST` | `/admin/profesores/{profesor_id}/clave` | Restablecer contraseña temporal y desbloquear; sin clave, el sistema la genera (RF-02) |
| `GET` | `/admin/resumen` | Totales de profesores y estudiantes (RF-04) |

### Autenticación

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/auth/cambiar-clave` | Cambiar la contraseña (obligatorio tras una clave temporal) |
| `POST` | `/auth/login` | Inicio de sesión de administrador, profesor o estudiante (RF-01) |
| `GET` | `/auth/yo` | Datos del usuario de la sesión actual |

### Cursos y estudiantes

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/cursos` | Mis cursos |
| `POST` | `/cursos` | Crear curso |
| `GET` | `/cursos/{curso_id}` | Ver un curso |
| `PATCH` | `/cursos/{curso_id}` | Modificar o desactivar un curso |
| `GET` | `/cursos/{curso_id}/estudiantes` | Estudiantes del curso (RF-05) |
| `POST` | `/cursos/{curso_id}/estudiantes` | Agregar estudiante solo con su nombre (RF-03); se le crea su cuenta (clave visible una vez) |
| `POST` | `/cursos/{curso_id}/estudiantes/carga` | Cargar estudiantes desde la plantilla: vista previa (confirmar=false) o crear (confirmar=true) |
| `POST` | `/cursos/{curso_id}/estudiantes/cuentas` | Crear la cuenta de todos los estudiantes del curso que aún no tienen (claves visibles una vez) |
| `GET` | `/cursos/{curso_id}/estudiantes/plantilla` | Descargar la plantilla para cargar estudiantes (nombre_completo y grado) |
| `GET` | `/estudiantes/{estudiante_id}` | Ver un estudiante |
| `PATCH` | `/estudiantes/{estudiante_id}` | Editar nombre, grado (RF-20), curso o activar/desactivar (RF-03) |
| `DELETE` | `/estudiantes/{estudiante_id}` | Desactivar estudiante (se conserva su historial) |
| `POST` | `/estudiantes/{estudiante_id}/clave` | Restablecer la clave del estudiante y desbloquear su cuenta (clave temporal nueva) |
| `POST` | `/estudiantes/{estudiante_id}/cuenta` | Crear la cuenta del estudiante (usuario y clave temporal, que se muestra una sola vez) |

### Estudiante

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/estudiantes/yo` | Mi perfil: nombre, curso, puntos, nivel y racha |
| `GET` | `/estudiantes/yo/actividades` | Mis actividades: los textos activos en mi curso, en orden, con su estado |
| `POST` | `/estudiantes/yo/ejercicios/{ejercicio_id}/respuestas` | Responder un ejercicio (un intento; sin duplicados con codigo_envio) |
| `GET` | `/estudiantes/yo/momentos` | Mis momentos habilitados, con el estado de cada parte (el 3 es «Mis actividades») |
| `GET` | `/estudiantes/yo/partes/{parte_id}` | Abrir una parte (desde ahí corre su tiempo mínimo; retomarla no lo reinicia) |
| `POST` | `/estudiantes/yo/partes/{parte_id}/completar` | Continuar: la base exige todo respondido Y el tiempo mínimo cumplido (si no, 409) |
| `GET` | `/estudiantes/yo/respuestas/{respuesta_id}` | Mi respuesta, para ver si ya llegó la retroalimentación de la IA |

### Imagenes

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/imagenes/{nombre}` | Ver una imagen subida (sin sesión: el nombre no se puede adivinar) |
| `POST` | `/momentos/imagenes` | Subir una imagen para la teoría de un momento (opcional) |

### Momentos

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/cursos/{curso_id}/momentos` | Qué momentos están habilitados en el curso |
| `GET` | `/cursos/{curso_id}/momentos/seguimiento` | En qué parte va cada estudiante: estado, tiempos y aciertos del primer intento |
| `PUT` | `/cursos/{curso_id}/momentos/{numero}` | Habilitar o bloquear un momento en el curso |
| `PATCH` | `/ejercicios/{ejercicio_id}` | Editar un ejercicio; al completar la clave se recalifican las respuestas guardadas |
| `DELETE` | `/ejercicios/{ejercicio_id}` | Borrar un ejercicio sin respuestas |
| `POST` | `/estudiantes/{estudiante_id}/momentos/reiniciar` | Reiniciar a un estudiante desde una parte (esa y las siguientes del momento) |
| `GET` | `/estudiantes/{estudiante_id}/momentos/respuestas` | Respuestas de un estudiante en los momentos, con la retroalimentación de la IA |
| `GET` | `/momentos` | Mis momentos 1 y 2 con sus partes y ejercicios (el 3 es el análisis de noticias de siempre) |
| `POST` | `/momentos` | Crear un momento vacío (1 o 2) para llenarlo en el editor |
| `POST` | `/momentos/cargar-base` | Cargar el contenido base de los momentos 1 y 2 (docx de Julián); no toca uno que ya exista |
| `PATCH` | `/momentos/respuestas/{respuesta_id}` | Corregir a mano una respuesta (por ejemplo, una celda de la tabla) |
| `PATCH` | `/momentos/{momento_id}` | Cambiar el título o la descripción |
| `PUT` | `/momentos/{momento_id}/orden` | Cambiar el orden de las partes |
| `POST` | `/momentos/{momento_id}/partes` | Agregar una parte al final del momento |
| `PATCH` | `/partes/{parte_id}` | Editar título, teoría o tiempo mínimo ("minutos_minimos": null = sin tiempo mínimo) |
| `DELETE` | `/partes/{parte_id}` | Borrar una parte que ningún estudiante ha abierto |
| `POST` | `/partes/{parte_id}/ejercicios` | Agregar un ejercicio al final de la parte (clave vacía = PENDIENTE) |
| `PUT` | `/partes/{parte_id}/orden` | Cambiar el orden de los ejercicios |

### Salud

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/` | Información básica de la API |
| `GET` | `/salud` | Comprueba que la API y la base de datos respondan |

### Seguimiento del profesor

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/alertas` | Alertas de acompañamiento (RF-21) |
| `POST` | `/alertas/{alerta_id}/atender` | Marcar la alerta como atendida, con una nota opcional |
| `GET` | `/cursos/{curso_id}/ajustes` | Reglas de puntos, niveles y alertas que usa el curso (RF-18, RNF-08) |
| `PUT` | `/cursos/{curso_id}/ajustes/{clave}` | Cambiar una regla solo para este curso |
| `DELETE` | `/cursos/{curso_id}/ajustes/{clave}` | Volver al valor general de una regla |
| `GET` | `/cursos/{curso_id}/panel` | Panel del docente: participación, avance, recompensas y clima del curso |
| `GET` | `/cursos/{curso_id}/resultados/exportar` | Exportar los resultados del curso a Excel (con logo y resumen) o CSV (Fase 5) |
| `GET` | `/estudiantes/{estudiante_id}/historial` | Historial de respuestas del estudiante (RF-07) |
| `GET` | `/estudiantes/{estudiante_id}/progreso` | Progreso individual, estadísticas, logros y evolución (RF-06, RF-08, RF-18) |
| `GET` | `/estudiantes/{estudiante_id}/resultados/exportar` | Informe de un estudiante: Excel con resumen, evolución y actividades, o CSV de sus actividades |

### Textos

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/cursos/{curso_id}/textos` | Textos del curso |
| `POST` | `/cursos/{curso_id}/textos` | Activar un texto aprobado en el curso |
| `DELETE` | `/cursos/{curso_id}/textos/{texto_id}` | Retirar un texto del curso |
| `GET` | `/textos` | Mi biblioteca de textos |
| `POST` | `/textos` | Cargar un texto; con cuerpo, la IA prepara el paquete en segundo plano (RF-09) |
| `GET` | `/textos/{texto_id}` | Texto con su paquete, preguntas y palabras |
| `PATCH` | `/textos/{texto_id}` | Editar título, fuente, nota o enlace |
| `DELETE` | `/textos/{texto_id}` | Archivar el texto |
| `POST` | `/textos/{texto_id}/aprobar` | Aprobar el paquete; sin idea principal no se aprueba (RF-09) |
| `DELETE` | `/textos/{texto_id}/definitivo` | Borrar definitivamente un texto que ningún estudiante ha usado |
| `POST` | `/textos/{texto_id}/palabras` | Agregar palabra o expresión con carga emocional (RF-12) |
| `DELETE` | `/textos/{texto_id}/palabras/{palabra_id}` | Quitar palabra |
| `PATCH` | `/textos/{texto_id}/paquete` | Revisar la idea principal, los elementos clave y los consejos (RF-09) |
| `POST` | `/textos/{texto_id}/preguntas` | Agregar pregunta orientadora de superestructura (RF-11) |
| `PATCH` | `/textos/{texto_id}/preguntas/{pregunta_id}` | Editar pregunta |
| `DELETE` | `/textos/{texto_id}/preguntas/{pregunta_id}` | Quitar pregunta |
| `POST` | `/textos/{texto_id}/preparar` | Pedir a la IA que (re)prepare el paquete |
| `GET` | `/textos/{texto_id}/resaltados` | Resaltados del modo explicación (RF-13, RF-14) |
| `POST` | `/textos/{texto_id}/resaltados` | Resaltar un fragmento con su explicación; el texto original no cambia |
| `PATCH` | `/textos/{texto_id}/resaltados/{resaltado_id}` | Cambiar el nivel o la explicación de un resaltado (RF-14) |
| `DELETE` | `/textos/{texto_id}/resaltados/{resaltado_id}` | Quitar resaltado |
| `POST` | `/textos/{texto_id}/revisar` | Volver un texto aprobado a revisión (se retira de los cursos) |
