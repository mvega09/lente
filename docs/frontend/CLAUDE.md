# CLAUDE.md · Frontend de LENTE

> Copia este archivo a la raíz del repositorio del frontend con el nombre `CLAUDE.md`.
> Claude Code (y otros asistentes que leen `CLAUDE.md` o `AGENTS.md`) lo cargan solos al
> empezar y así conocen el proyecto sin que haya que explicarlo cada vez.
> Mantenido por el equipo de backend: si la API cambia, se actualiza aquí y en
> `docs/frontend/CLAUDE.md` del repositorio `mvega09/lente`.

## Qué es LENTE

Herramienta de alfabetización mediática para estudiantes de colegio (3.° a 11.°) en Colombia.
El estudiante lee una noticia y la analiza en tres niveles, según el análisis crítico del
discurso de Teun van Dijk:

1. **Macroestructura**: escribe con sus palabras la idea principal. Una IA la compara con la
   idea aprobada por el profesor y le explica qué le faltó, citando la noticia.
2. **Superestructura**: responde preguntas de selección múltiple sobre cómo está organizada.
3. **Microestructura**: marca en el texto las palabras cargadas (adjetivos, verbos, expresiones).

Al final ve su resultado, puntos y logros. El profesor sigue el progreso de cada estudiante y
del curso.

Este repositorio es **solo el frontend**. La tecnología del frontend aún no está definida: no
asumas un framework; si hace falta elegir, pregunta. El backend (API, base de datos e IA) ya
existe y no se modifica desde aquí.

## Usuarios y modo aula

- Inician sesión **administrador**, **profesor** y, desde la migración 003, el **estudiante**
  con la cuenta que le crea su profesor (para entrar desde su propio equipo en la sala de
  sistemas). Su inicio es «Mis actividades» (ver «El estudiante con su propia cuenta»).
- **Modo aula:** el profesor, con su sesión abierta, abre la actividad para un estudiante y el
  estudiante responde en ese mismo dispositivo. La vista de actividad debe ocupar la pantalla
  completa y ocultar el panel del profesor mientras el estudiante trabaja.
- Público de colegio: lenguaje claro, letra legible, botones grandes, mensajes amables.
  Todo en español de Colombia.

## La API

- Dirección: `http://10.60.14.182:8000` (red de la universidad o VPN). Ponla en una variable
  de entorno, nunca en el código.
- Documentación interactiva: `http://10.60.14.182:8000/docs`. Contrato completo:
  `http://10.60.14.182:8000/openapi.json`. **Consulta el contrato antes de inventar un campo**
  y, si la tecnología lo permite, genera los tipos o el cliente desde ese archivo.
- Todo es JSON. Fechas en ISO 8601 con zona horaria. Ids enteros.
- CORS: el backend solo acepta orígenes registrados. Si una petición falla por CORS, pide al
  equipo de backend que agregue la dirección del frontend; no lo resuelvas desde aquí.
- `GET /salud` responde sin sesión (`{"api": "ok", "base_de_datos": "ok"}`) y sirve para mostrar
  si el servidor está disponible.
- Desde internet (`lente.interlabit.net/api/docs`) la documentación está **bloqueada** en nginx
  (`deploy/nginx-lente.conf`): consulta el contrato en la VM-APP (red interna) o en `docs/api.md`.

## Sesión

1. `POST /auth/login` con `{"usuario", "clave"}` → `{"access_token", "token_type": "bearer", "usuario": {"id", "rol", "nombre", "debe_cambiar_clave", "estudiante_id"}}`
   (`estudiante_id` solo viene si `rol` es `estudiante`).
2. Enviar `Authorization: Bearer <access_token>` en todas las demás peticiones.
3. Según `usuario.rol`: `administrador` → panel de administración; `profesor` → sus cursos;
   `estudiante` → «Mis actividades» (Fase 2). Un estudiante recibe 403 en TODAS las rutas
   de profesor y de administrador, y su sesión dura 2 h (la del profesor, 8 h). Si su
   profesor lo retira, la siguiente petición responde 401 aunque el token no haya vencido.
4. Cuentas de estudiantes (solo el profesor del estudiante):
   `POST /estudiantes/{id}/cuenta` crea el usuario (primer nombre + primer apellido, p. ej.
   `ana.duque`) y una clave temporal fácil de dictar (p. ej. `rana-nube-47`);
   `POST /estudiantes/{id}/clave` da una clave nueva y desbloquea la cuenta. Las dos
   responden `{"estudiante_id", "nombre", "usuario", "clave_temporal"}`: muestra la clave
   **una sola vez** (no se puede volver a consultar). 409 si ya tiene cuenta o si aún no la
   tiene. El estudiante no tiene que cambiar la clave en su primer ingreso.
5. Si `debe_cambiar_clave` es `true`, mostrar primero `POST /auth/cambiar-clave` con
   `{"actual", "nueva"}` (mínimo 8 caracteres, distinta a la actual; responde 204) y luego
   volver a iniciar sesión.
6. Al recargar, `GET /auth/yo` devuelve el usuario; un 401 significa sesión vencida (8 h; estudiante, 2 h).
7. Cerrar sesión = borrar el token. No hay endpoint de cierre.
8. Login fallido, cuenta bloqueada (5 intentos) o desactivada responden igual: 401
   «Usuario o clave incorrectos». Muestra ese mensaje sin precisar la causa.

Guarda el token de la forma más segura que permita la tecnología elegida (idealmente una
cookie httpOnly manejada por un servidor; si no, `sessionStorage`, porque los computadores
del colegio son compartidos). Nunca en el código ni en registros.

## Pantallas y endpoints

| Pantalla | Rol | Endpoints |
|---|---|---|
| Inicio de sesión y cambio de clave | todos | `POST /auth/login`, `GET /auth/yo`, `POST /auth/cambiar-clave` |
| Panel de administración | administrador | `GET /admin/resumen`, `GET/POST /admin/profesores`, `PATCH /admin/profesores/{id}`, `POST /admin/profesores/{id}/clave`, `GET /admin/estudiantes`, `GET/PUT /admin/ajustes` |
| Mis cursos y estudiantes | profesor | `GET/POST /cursos`, `PATCH /cursos/{id}`, `GET/POST /cursos/{id}/estudiantes`, `GET/PATCH/DELETE /estudiantes/{id}`, cuentas y carga desde archivo (ver Fase 3 abajo) |
| Biblioteca de textos | profesor | `GET/POST /textos`, `GET/PATCH /textos/{id}`, `DELETE /textos/{id}` (archivar), `DELETE /textos/{id}/definitivo` (borrar; 409 si ya tiene actividades o la IA lo está preparando: ofrece archivar) |
| Revisar lo que propuso la IA | profesor | `PATCH /textos/{id}/paquete`, `POST/PATCH/DELETE /textos/{id}/preguntas`, `POST/DELETE /textos/{id}/palabras`, `POST /textos/{id}/preparar`, `POST /textos/{id}/aprobar`, `POST /textos/{id}/revisar` |
| Modo explicación (resaltados) | profesor | `GET/POST /textos/{id}/resaltados`, `PATCH/DELETE /textos/{id}/resaltados/{id}` (el PATCH cambia nivel o explicación) |
| Textos activos del curso | profesor | `GET/POST/DELETE /cursos/{id}/textos` |
| Actividad del estudiante | profesor (modo aula) | `POST /actividades`, `GET /actividades/{id}`, `POST/GET /actividades/{id}/macro`, `POST /actividades/{id}/super`, `POST /actividades/{id}/micro`, `DELETE /actividades/{id}/micro/{inicio}`, `POST /actividades/{id}/terminar`, `GET /actividades/{id}/resultado` |
| Progreso del estudiante | profesor | `GET /estudiantes/{id}/progreso` (incluye `pendientes` con título), `GET /estudiantes/{id}/historial?nivel=macro\|super\|micro`, `GET /estudiantes/{id}/resultados/exportar` (informe) |
| Panel del curso y alertas | profesor | `GET /cursos/{id}/panel`, `GET /alertas`, `POST /alertas/{id}/atender`, exportar resultados (ver Fase 5 abajo) |
| Reglas del curso (puntos y niveles) | profesor | `GET /cursos/{id}/ajustes`, `PUT/DELETE /cursos/{id}/ajustes/{clave}` |
| Logros | administrador | `GET/POST /admin/logros`, `PATCH /admin/logros/{id}` (desactivar en vez de borrar) |

### El estudiante con su propia cuenta

- `GET /estudiantes/yo` → nombre, curso, grado, puntos, nivel y racha (nunca ánimo ni alertas).
- `GET /estudiantes/yo/actividades` → los textos activos en su curso, **en el orden en que el
  profesor los activó**, cada uno con `estado` (`pendiente` · `en_curso` · `terminada`),
  `actividad_id` (para continuar o ver el resultado), `bloqueada` y `resultado`
  (macro, super, micro y puntos, solo si terminó).
- Decisiones del equipo: **cada texto se hace una sola vez** (terminada → 409 «Ya terminaste
  esta actividad») y **en orden fijo** (`bloqueada` hasta terminar la anterior → 409 «Primero
  termina «…»»). Sin fecha límite.
- Para empezar o continuar: `POST /actividades` con `{"texto_id"}` (sin `estudiante_id`: sale
  del token; si envía otro, 404). Si ya hay una en curso, la retoma.
- Después usa las mismas rutas de `/actividades/{id}/…` que el modo aula; solo llega a las
  suyas (404 para las demás).
- En el modo aula el profesor sigue enviando `estudiante_id` en `POST /actividades` (422 si falta).

### Cuentas de estudiantes y carga desde archivo (Fase 3)

- Cada estudiante de `GET /cursos/{id}/estudiantes` trae `usuario` (`null` si no tiene cuenta).
- `POST /cursos/{id}/estudiantes` ahora **crea también la cuenta** y responde el estudiante con
  `cuenta: {estudiante_id, nombre, usuario, clave_temporal}`.
- `POST /estudiantes/{id}/cuenta` (201, 409 si ya tiene) y `POST /estudiantes/{id}/clave`
  (restablece y desbloquea) responden esa misma `cuenta`.
- `POST /cursos/{id}/estudiantes/cuentas` crea la de todos los activos que no tienen → lista de cuentas.
- **La `clave_temporal` llega una sola vez** (el servidor solo guarda su cifrado): mostrarla en
  una ventana con «Imprimir tarjetas» y «Descargar CSV» generado en el navegador (BOM, «;», y
  anteponer `'` a celdas que empiecen por `= + - @`). No guardarla en `sessionStorage`.
- Plantilla: `GET /cursos/{id}/estudiantes/plantilla?formato=xlsx|csv` (archivo con
  `Content-Disposition`; pedirla con `fetch` y el token, no con un enlace).
- Carga: `POST /cursos/{id}/estudiantes/carga` multipart con el campo `archivo` (.xlsx o .csv,
  máx. 1 MB y 500 filas). Sin `?confirmar=true` es solo la **vista previa** (`validas`,
  `omitidas` con `motivo`, `avisos`); con `?confirmar=true` crea todo o nada y devuelve
  `creados` y `credenciales`. No enviar `Content-Type` a mano (lo pone el navegador).

### Exportar resultados del curso (Fase 5)

- `GET /cursos/{id}/resultados/exportar?formato=xlsx|csv&identificar=nombre|codigo&desde=AAAA-MM-DD&hasta=AAAA-MM-DD&incluir_incompletas=true|false`
  (valores por defecto: `xlsx`, `nombre`, sin fechas, `false`). Archivo con `Content-Disposition`
  (`LENTE_resultados_<curso>_<fecha>.xlsx|csv`): pedirlo con `api.descargar`, no con un enlace.
- Otro profesor → 404; estudiante → 403; `desde` posterior a `hasta` → 422.
- Excel: hojas «Resumen» (con el logo), «Actividades», «Por estudiante» (con una gráfica de barras
  que compara los tres niveles de cada estudiante), «Detalle por estudiante» (todos en una hoja,
  cada uno con su resumen y sus actividades) y «Diccionario».
  CSV: solo «Actividades» (UTF-8 con BOM, `;` y coma decimal). En la ventana avisar «El logo y
  el resumen solo van en Excel».
- `identificar=codigo`: E01, E02… (orden de registro en el curso); el archivo no lleva nombres
  de estudiantes. El ánimo nunca se exporta.
- **Informe de un estudiante** (botón «DESCARGAR INFORME» en su Progreso):
  `GET /estudiantes/{id}/resultados/exportar` con los mismos parámetros. Excel con hojas
  «Resumen» (logo, sus datos, resultados, logros y textos pendientes), «Evolución» (actividades
  terminadas con una gráfica de los tres niveles), «Actividades» y «Diccionario»; CSV con solo
  sus actividades. Con `codigo` lleva su código del curso (el mismo de la exportación del curso).
  Estudiante de otro profesor → 404; rol estudiante → 403.

### El administrador viendo los módulos de un profesor

El administrador puede entrar a **todas** las pantallas del profesor (cursos, estudiantes,
biblioteca, panel, actividades) y crear, editar o borrar como si fuera él. Para eso elige un
profesor en el panel de administración y, mientras supervisa, cada llamada a las rutas del
profesor lleva la cabecera `X-Como-Profesor: <id del profesor>`.

- Sin la cabecera, el administrador recibe **400** en las rutas del profesor («Elija el profesor…»).
- Con un id que no es de un profesor: **404**.
- Si un profesor envía la cabecera, se ignora: siempre trabaja con lo suyo.
- Guarda el profesor elegido en `sessionStorage` y bórralo al cerrar sesión. Muestra siempre
  un aviso visible («Estás viendo los módulos de …») con la opción de terminar.

### Ciclo de un texto

Estados: `borrador` → `preparando` (la IA trabaja, unos 5 min) → `en_revision` (el profesor
revisa y corrige) → `aprobado` → `archivado`. Mientras está `preparando`, consulta
`GET /textos/{id}` cada 10 s y muestra que la IA está trabajando. Solo un texto `aprobado` se
puede activar en un curso, y sin idea principal no se aprueba.

**Noticias solo con enlace:** si el profesor pega el enlace sin el texto, la API lee
la noticia desde la página (solo sitios públicos; 15 s como máximo) y la manda a la
IA, al crear (`POST /textos`) o con `POST /textos/{id}/preparar`. Si la página no se
puede leer (muro de pago, PDF, sitio caído), crear deja el texto en `borrador` con
el motivo en `nota`, y preparar responde 422 con un mensaje para mostrar; en ese caso
el profesor pega el texto una sola vez con `PATCH /textos/{id}` y `{"cuerpo": "..."}`.

### Actividad (el flujo más importante)

El orden es obligatorio: macro → super → micro → resultado. Un paso fuera de orden responde
409. Usa siempre el `paso` que devuelve la API para decidir qué mostrar.

**Ayuda «¿Qué es esto?» (Fase 6):** la vista de la actividad (`POST /actividades` y
`GET /actividades/{id}`) trae `ayuda` con `titulo`, `que_es`, `preguntas` y `fuente`, ya
adaptada al grado del paso actual (`null` en el resultado). En `Actividad.tsx` el componente
`CabezaPaso` pone el botón junto a «PASO n · …» y abre una ventana `dialogo-ayuda`
(se cierra con ENTENDIDO, Escape o tocando fuera). **No escribas teoría en el frontend:** el
texto sale solo de la API (`app/core/ayudas.py`, tomado del documento de Van Dijk de la clase,
ver `docs/ayudas-teoricas.md`), por validez del estudio. `src/api/demo.ts` lleva una copia de
esos mismos textos en `AYUDAS_DEMO`.

1. `POST /actividades` con `{"estudiante_id", "texto_id"}` → `paso`, `cuerpo`, `instruccion`
   (ya adaptada al grado: muéstrala tal cual). Si había una actividad sin terminar, la retoma.
2. **Macro:** `POST /actividades/{id}/macro` con `{"texto", "codigo_envio", "enviada_en"}`.
   Responde enseguida con `analizando: true`.
3. Consulta `GET /actividades/{id}/macro` cada 2 s mientras `analizando` sea `true` y muestra
   un estado de espera amable (tarda de 12 a 22 s). Si llega `mensaje`, muéstralo: avisa que va
   lento o que la IA falló. Al terminar llegan `veredicto` (`coincide`, `coincide_en_parte`,
   `por_mejorar`), `faltantes`, `explicacion` (ya escrita para el estudiante, en «tú»), `cita`
   (fragmento de la noticia: puedes resaltarlo en el texto) e `idea_principal`.
   - **Fase 4:** si la revisión tarda más de 30 s (ajuste `segundos_para_seguir`) llega
     `puede_seguir: true` con la `idea_principal`: muestra el botón «Seguir sin la revisión»,
     que solo vuelve a pedir `GET /actividades/{id}` (el `paso` ya es `super`).
   - Si la IA no pudo revisarla llega `sin_revisar: true` **sin veredicto**: no la muestres como
     «por mejorar». Se reintenta sola más tarde.
   - `terminar` ya no espera a la IA: si la idea sigue sin revisar, el resultado trae
     `macro.resultado: null` y `macro.sin_revisar: true` (muéstralo como «Pendiente», no 0 %);
     en «Mis actividades», `resultado.macro: null`. Cuando la revisión llega, el resultado y los
     puntos se completan solos.
4. **Super:** `GET /actividades/{id}` trae `preguntas` (sin la respuesta correcta). Envía
   `POST /actividades/{id}/super` con `{"respuestas": [{"codigo_envio", "pregunta_id",
   "opcion_elegida"}], "enviada_en"}`; las opciones se numeran desde 1.
5. **Micro:** el estudiante selecciona palabras del `cuerpo`. Envía
   `POST /actividades/{id}/micro` con `{"marcas": [{"codigo_envio", "texto", "inicio", "fin"}],
   "enviada_en"}`. `inicio` y `fin` son posiciones de carácter dentro de `cuerpo` (`fin` no
   incluido) y `texto` debe ser exactamente `cuerpo[inicio:fin]`.
6. `POST /actividades/{id}/terminar` → resultados por nivel, `puntos_ganados`,
   `logros_nuevos` y `recomendaciones`. Después: `GET /actividades/{id}/resultado`.

### Datos listos para las pantallas

- Lista de estudiantes: cada uno trae `porcentaje_macro`, `porcentaje_super` y
  `porcentaje_micro` (0-100, vacío si no ha hecho actividades) para las barras.
- Panel del curso: `avance_macro`, `avance_super`, `avance_micro` (promedio del curso).
- Crear profesor: `usuario` y `clave` son opcionales. Si no se envían, la API
  propone el usuario a partir del nombre y genera una clave temporal que llega
  **una sola vez** en `clave_temporal`: muéstrala al administrador para que la
  entregue y no la guardes. Restablecer la clave funciona igual (responde 200).
- Inicio del estudiante: `GET /estudiantes/{id}/progreso` trae `logros_catalogo`,
  todos los logros activos con `ganado` (sí o no), para mostrar los bloqueados.
- Primaria, paso micro: la vista de la actividad trae `palabras_esperadas` para
  la pista «Hay N palabras fuertes». En secundaria y media llega vacío.
- Tipo de palabra (secundaria y media): envía `tipo_palabra` (adjetivo, verbo o
  expresion) en cada marca. El resultado dice en cada acierto `tu_tipo` y
  `tipo_correcto`, más `tipos_evaluados` y `tipos_correctos`. No cambia la nota.
- Retroalimentación de la micro antes del resultado: al pulsar «Revisar mis
  palabras», llama a `POST /actividades/{id}/terminar` y muestra primero su parte
  `micro` (aciertos, omisiones y neutras); con «Ver mi resultado» muestra el resto
  de la misma respuesta. No hay que llamar otra vez a la API.

## Reglas que el frontend debe respetar

- **No calcules nada en el navegador.** Calificaciones, puntos, niveles, rachas y logros los
  calcula la base de datos. Muestra lo que devuelve la API.
- **Nunca llames a la IA (Ollama) directamente.** Todo pasa por la API.
- **No reveles la idea principal antes de tiempo.** La API solo la envía después de la revisión
  de la macro; no la busques por otros endpoints para mostrarla antes.
- **Envíos sin duplicados:** cada respuesta lleva un `codigo_envio` UUID generado en el
  navegador (`crypto.randomUUID()`). Si la red falla, reintenta con el **mismo** código.
  Genera uno nuevo solo para una respuesta nueva.
- **Ánimo del estudiante: lenguaje no clínico.** Las etiquetas son exactamente «Motivación
  alta», «Neutral» y «Podría necesitar acompañamiento», siempre junto al aviso «Solo apoyo
  pedagógico. No es un diagnóstico y no afecta puntos ni calificación.» (llega como
  `aviso_animo`). Nunca uses palabras como diagnóstico, depresión, ansiedad, trastorno,
  patología, síntoma o terapia. El ánimo no se muestra al estudiante.
- **Privacidad:** un profesor solo ve lo suyo. Un 404 puede significar «es de otro profesor»;
  trátalo como «no encontrado», sin más detalle.
- **Secretos:** ni claves, ni tokens, ni direcciones fijas en el código ni en el repositorio.
  Las cuentas de prueba las entrega el equipo de backend por un canal privado.

## Errores

Todo error trae `detail`: un texto en español listo para mostrar, salvo el 422 de validación,
donde `detail` es una lista con el campo que falló (`loc`).

| Código | Qué hacer |
|---|---|
| 401 | Borrar el token e ir al inicio de sesión (en el login: mostrar `detail`) |
| 403 | El rol no tiene permiso: no muestres esa opción a ese rol |
| 400 en rutas del profesor siendo administrador | Falta elegir el profesor a supervisar (`X-Como-Profesor`) |
| 404 | «No encontrado» |
| 409 | Regla del negocio (paso equivocado, duplicado, texto no aprobado): mostrar `detail` |
| 422 | Marcar el campo indicado en `detail` |
| 400 | Mostrar `detail` (p. ej. clave actual incorrecta) |

Centraliza las llamadas en un solo módulo que agregue el token y maneje el 401.

## Cuentas y datos de prueba

En la base hay un profesor y un administrador de prueba, con 2 cursos, 2 estudiantes, 2 textos
aprobados y 2 actividades terminadas, todos marcados «PRUEBA». Las credenciales están en la
guía privada que entrega el equipo de backend; no las copies a este repositorio.

## Al trabajar con IA en este repositorio

- Antes de usar un endpoint, revisa su forma real en `/openapi.json` o `/docs`.
- Si algo de la API falta o no sirve para una pantalla, no lo simules en el frontend: anótalo
  para el equipo de backend.
- Escribe los textos de la interfaz en español y pensando en estudiantes de colegio.
- Pregunta antes de elegir tecnología, librerías o estructura del proyecto: aún no están
  definidas.
