# Cambios a los requisitos (v1.1 → v1.2)

Cambios que el desarrollo para el piloto con Décimo 2027 introduce frente al documento
de requisitos v1.1. Sirven para actualizarlo y para el artículo.

## Cuentas de estudiantes (Fase 1 · migración 003)

**Por qué:** en el piloto, 12 estudiantes trabajan a la vez en la sala de sistemas, cada
uno en su equipo. Con el modo aula (sesión del profesor en cada equipo) habría que iniciar
sesión 12 veces con la cuenta del profesor, y el estudiante podía llegar al panel del
profesor.

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-01 Inicio de sesión | Solo administrador y profesor inician sesión | También el **estudiante**, con la cuenta que le crea su profesor. Mismo mensaje genérico ante error y mismo bloqueo tras 5 intentos |
| RF-03 Estudiantes | «El estudiante no tiene cuenta»; el profesor solo registra el nombre (y el grado) | El profesor registra al estudiante y **le crea una cuenta**: usuario (primer nombre + primer apellido) y clave temporal que se muestra una sola vez. Puede restablecerla y así desbloquearla. El modo aula del profesor se mantiene |
| RNF-05 Aislamiento | Un profesor no ve datos de otro profesor | Además, **un estudiante solo ve lo suyo**: su id sale del token y recibe 403 en todas las rutas de profesor y de administrador. Si su profesor lo retira, pierde el acceso de inmediato |
| RNF-06 Privacidad ante la IA | El rol de la IA no ve nombres | Sin cambio: el nombre del estudiante también queda en `usuarios`, a la que el rol de la IA no tiene acceso |
| RF-21 Ánimo | Solo lo ve el profesor | Sin cambio, ahora explícito: el estudiante con cuenta **nunca** recibe su ánimo ni alertas |

**Decisiones del equipo (1 de diciembre de 2026):**

- El estudiante **no** tiene que cambiar la clave en su primer ingreso. La clave temporal es
  fácil de dictar (p. ej. `rana-nube-47`, sin 0 ni 1) y el profesor la restablece si hace falta.
- La sesión del estudiante dura **2 horas** (la del profesor, 8): los equipos de la sala son
  compartidos.

## «Mis actividades» del estudiante (Fase 2)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-10 a RF-17 Actividad | La abre el profesor en modo aula | También la abre **el estudiante con su cuenta**, desde «Mis actividades», con las mismas reglas: secuencia macro → super → micro → resultado (RF-15), idea principal oculta hasta responder (RF-10), envíos sin duplicados (RNF-03). El modo aula se mantiene |
| RF-15 Secuencia | Dentro de una actividad | Además, **entre actividades**: el estudiante hace los textos en el orden en que el profesor los activó |
| RF-17 Repetición | El profesor podía abrir otro intento | El estudiante con su cuenta **no repite** un texto que ya terminó (sí puede ver su resultado). El profesor aún puede abrir otro intento en modo aula |

**Decisiones del equipo (1 de diciembre de 2026):** una sola vez por texto, orden fijo y sin
fecha límite (en el piloto las actividades se hacen en clase, el mismo día).

## Carga de estudiantes desde archivo y credenciales (Fase 3)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-03 Estudiantes | El profesor agrega estudiantes de uno en uno | También **desde una plantilla** (Excel o CSV: `nombre_completo` y `grado`). Primero ve una vista previa con las filas que entran y las que no (y por qué: ejemplo sin borrar, nombre vacío o inválido, grado fuera de 3 a 11, repetido en el archivo o ya en el curso). Al confirmar se crean todos con su cuenta, **todo o nada**. Máximo 500 filas y 1 MB |
| RF-03 Cuentas | — | Al agregar un estudiante (uno a uno o por archivo) se le crea la cuenta. Botón para crear la de todos los que aún no tienen |
| RNF-05 Seguridad | — | Las claves temporales se muestran **una sola vez**; el servidor solo guarda su cifrado. El profesor las imprime en tarjetas o las descarga en CSV (generado en su navegador, con las celdas que empiezan por `= + - @` neutralizadas). Si se pierde una, se restablece |

**Decisiones del equipo (1 de diciembre de 2026):** usuario = primer nombre + primer apellido
(con número si se repite, p. ej. `ana.duque2`); clave de dos palabras y dos dígitos; sin cambio
obligatorio en el primer ingreso; en LENTE no queda ninguna copia legible de las claves.

## Ajustes indispensables para el piloto (Fase 4 · migración 004)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-10 / RNF-01 Revisión de la idea | Si la IA falla, se muestra solo la idea principal aprobada (la base la dejaba como «por mejorar») | Si la IA falla, la idea queda **sin revisar**: sin veredicto, sin nota y fuera de los promedios y del ánimo. Se vuelve a pedir sola cada 10 min (hasta 3 veces), detrás de los estudiantes que esperan. Cuando llega, se completa el resultado y se suman sus puntos |
| RF-10 / RF-15 Espera | El estudiante espera la revisión para seguir | Si tarda más de **30 s** (ajuste `segundos_para_seguir`), puede **«Seguir sin la revisión»**: ve la idea principal y pasa al paso 2; la revisión llega a su resultado |
| RNF-01 Rendimiento | — | La VM-IA (solo CPU) prepara **una noticia a la vez** y solo cuando no hay revisiones de estudiantes en la fila |
| RF-09 Preguntas de organización | 3 opciones, una correcta | Se le pide a la IA que las incorrectas sean **creíbles** (hechos o fuentes reales del texto que responden mal) y de largo parecido a la correcta. En la prueba (3 textos, 12 preguntas) las incorrectas salieron del texto en 22 de 24 casos, pero la correcta siguió siendo a veces la más larga (5 de 12): **el profesor lo revisa** al aprobar el texto |
| RNF-05 Seguridad | — | En internet: `/api/docs`, `/api/redoc` y `/api/openapi.json` bloqueados en nginx (en la red interna siguen en `10.60.14.182:8000/docs`; `DOCS_PUBLICAS=false` los apaga del todo) y `/salud` sin versión de PostgreSQL ni usuario de la base |

**Datos del estudio:** la migración corrige las ideas que habían quedado «por mejorar» por un
fallo de la IA (pasan a sin revisar y se vuelven a revisar). Los puntos ya entregados no se quitan.

## Exportar resultados del curso (Fase 5)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-06 / RF-08 Seguimiento | El profesor ve el progreso y el panel en pantalla | Además **exporta los resultados de su curso** desde el Panel: Excel (hojas «Resumen» con el logo de LENTE, «Actividades», «Por estudiante» con una gráfica que compara a los estudiantes por nivel, «Detalle por estudiante» con todos en una hoja y «Diccionario») o CSV (solo «Actividades»). Una fila por actividad con macro, super, micro, tiempos y puntos. Filtros: fechas de inicio e incluir o no las actividades en curso o abandonadas |
| RNF-05 Privacidad | — | Opción **«código»** (E01, E02… según el orden de registro en el curso): el archivo no lleva ningún nombre de estudiante. Solo el profesor dueño del curso (o el administrador supervisándolo) puede exportar. El registro del servidor guarda quién exportó qué curso, sin los datos |
| RF-06 Progreso individual | El profesor ve el progreso del estudiante en pantalla | Además descarga su **informe** desde esa pantalla: Excel con su resumen, logros, textos pendientes, una gráfica de su evolución por nivel y cada actividad (o CSV de sus actividades). También por código |
| RF-21 Ánimo | Solo lo ve el profesor | Sin cambio: el ánimo **no se exporta** |
| RF-10 Revisión de la idea | — | Las ideas que la IA no revisó salen «sin revisar», con el resultado vacío, y no cuentan en los promedios (Fase 4) |

**Decisiones del equipo (2 de diciembre de 2026):** sin informe en PDF por ahora (el Excel con
el logo se puede imprimir); el ánimo no se exporta.

## Ayudas teóricas «¿Qué es esto?» (Fase 6)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RF-19 Adaptación por grado | Instrucciones de cada paso según el nivel escolar | Además, cada paso (idea principal, organización, lenguaje) tiene el botón **«¿Qué es esto?»**: una explicación corta y las preguntas orientadoras, adaptadas a primaria, secundaria o media. Abrirla no cambia puntos ni pasos |
| Validez del estudio | — | El contenido sale **solo** del documento «Explicación para los compañeros de la teoría de Van Dijk» ([copia textual](teoria-van-dijk.md)); no se agregan conceptos ni ejemplos. En media (el piloto) las preguntas son las del documento palabra por palabra, comprobado por las pruebas. Las versiones de primaria y secundaria las revisan Julián y Paula ([Ayudas teóricas](ayudas-teoricas.md)) |

**Decisiones del equipo (2 de diciembre de 2026):** la fuente es ese documento; el «ejemplo» son
las preguntas orientadoras del propio documento (no se inventan noticias de ejemplo); por ahora
no se registra cuántas veces se abre la ayuda (necesitaría una migración).

## Prueba de carga con 12 estudiantes (migración 005)

| Requisito | Decía (v1.1) | Dice ahora |
|---|---|---|
| RNF-01 Rendimiento | La revisión de la idea en 15 s o menos (p95) con 1, 5 y 20 estudiantes | Medido con 12 a la vez ([Prueba de carga](prueba-carga.md)): sin errores y nadie se queda bloqueado («Seguir sin la revisión»), pero la VM-IA (solo CPU) revisa ≈ 4–5 ideas por minuto: en una ráfaga, 1 o 2 la reciben antes de 30 s y el resto en su resultado (mediana 74–96 s, máximo 3 min). Se revisa **una idea a la vez** (`OLLAMA_NUM_PARALLEL=1`) y el análisis de ánimo espera a que no haya revisiones de estudiantes |
| RF-10 / RF-16 Resultado | — | Corregido un cruce: si el estudiante pulsaba «Ver mi resultado» justo cuando llegaba su revisión, la nota de la idea quedaba incompleta. La migración completa las que quedaron así |
