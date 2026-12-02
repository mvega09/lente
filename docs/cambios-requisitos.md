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
