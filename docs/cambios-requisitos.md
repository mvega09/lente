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
