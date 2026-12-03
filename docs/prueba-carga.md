# Prueba de carga: 12 estudiantes a la vez

**Pregunta:** ¿aguanta LENTE una clase de la sala de sistemas, con 12 estudiantes que
entran y hacen la actividad al mismo tiempo, cada uno con su cuenta?

Medido el 3 de diciembre de 2026 (00:20 a 00:45 UTC, sin clases) con
`scripts/prueba_carga_aula.py`, desde la VM-APP **por la dirección pública**
(`https://lente.interlabit.net/api`, pasando por nginx como los estudiantes).

- Cuenta «Profesor PRUEBA (borrar)», cursos «PRUEBA - Carga …» (ids 6 a 11) y estudiantes
  «PRUEBA - … Carga» de 10.° (nivel media): nada del curso del piloto.
- Cada estudiante simulado hace todo lo que hace la página: inicia sesión, abre «Mis
  actividades», envía la idea principal y consulta cada 2 s hasta la revisión o
  «Seguir sin la revisión» (30 s), responde organización y lenguaje (10 a 25 s en cada
  paso), termina y, si siguió sin revisión, espera a que su resultado se complete.
- Configuración de la IA (primera ronda): VM-IA de 8 vCPU sin GPU, `qwen3:4b`,
  `OLLAMA_NUM_PARALLEL=4`, 4 workers, límite de 90 s por revisión. La segunda ronda, más abajo,
  usa una revisión a la vez.

## Primera ronda: 4 revisiones a la vez (`OLLAMA_NUM_PARALLEL=4`)

| Prueba | Texto | Envío de la idea principal | Revisiones antes de 30 s | Revisión más lenta | Todo listo en |
|---|---|---|---|---|---|
| 1. Ráfaga | largo (3.879 caracteres) | los 12 en el mismo segundo | 0 de 12 | 271 s | 4,5 min |
| 2. Escalonada | largo | grupos de 4 cada 20 s | 0 de 12 | 127 s | 2,8 min |
| 3. Realista | largo | cada uno entre 44 y 118 s | 0 de 12 | 119 s | 3,9 min |
| 4. Ráfaga | corto (601 caracteres) | los 12 en el mismo segundo | 0 de 12 | 124 s | 2,1 min |
| 5. Un solo estudiante | largo | — | 1 de 1 (**13 s**) | — | — |
| 6. Un solo estudiante | corto | — | 1 de 1 (**9 s**) | — | — |

**Lo que funcionó bien**

- **Cero errores** en 1.748 peticiones. La API y la base van sobradas: la VM-APP estuvo
  entre 2 % y 16 % de CPU.
- Tiempos de la API con los 12 a la vez (mediana / p95 en milisegundos): inicio de sesión
  478 / 563; «Mis actividades» 165 / 194; abrir la actividad 198 / 311; enviar la idea
  231 / 408; organización 321 / 560; lenguaje 315 / 667; terminar 185 / 332; resultado
  297 / 434. Nada pasó de 1,3 s.
- **Nadie se quedó bloqueado:** a los 30 s los 48 estudiantes simulados vieron «Seguir sin la
  revisión», terminaron la actividad en 1 a 2 minutos y su revisión llegó después al
  resultado (con 1 excepción, ver abajo).

**Lo que no funcionó**

1. **La IA es el único cuello de botella.** La VM-IA estuvo al 100 % de CPU toda la prueba.
   Ninguna revisión llegó antes de 30 s cuando había varios estudiantes.
2. **Revisar 4 a la vez no ayuda en esta VM.** Sola, una revisión tarda 11 s (texto largo) o
   7 s (corto). Con 4 a la vez, cada una tarda 46–48 s (largo) o 32 s (corto): 4 veces más.
   Se terminan las mismas revisiones por minuto (≈ 5 con el texto largo, ≈ 8 con el corto)
   que de una en una, pero **todos esperan más**, incluso el primero.
3. **En la ráfaga con el texto largo, las 4 primeras revisiones pasaron el límite de 90 s y
   fallaron**: la IA arrancó «en frío» con 4 noticias largas a la vez. Ese trabajo se perdió
   y volvieron a la fila; por eso esa prueba tardó 4,5 min.
4. **Error de cruce (corregible):** si el estudiante pulsa «Ver mi resultado» en el mismo
   instante en que la IA guarda la revisión (en la prueba 2, con 22 ms de diferencia), ninguna
   de las dos operaciones completa la nota: la idea principal queda «Pendiente» para siempre y
   el estudiante no recibe esos puntos. Pasó 1 vez en 48 actividades. No afectó datos reales
   (la única actividad afectada es de la prueba).
5. **El texto largo duplica la espera** frente al corto (todo listo en 4,5 min contra 2,1 min).

## Segunda ronda: revisar de una en una (`OLLAMA_NUM_PARALLEL=1`)

El mismo día (00:53 UTC) se cambió la VM-IA a una revisión a la vez y se repitieron las pruebas.
Espera de cada estudiante desde que envió su idea hasta que llegó su revisión:

| Prueba | Antes de 30 s | Antes de 60 s | Primera | Mediana | Última |
|---|---|---|---|---|---|
| Ráfaga, texto largo · 4 a la vez | 0 | 0 | 158 s | 210 s | 267 s |
| Ráfaga, texto largo · **1 a la vez** | 1 | 3 | **12 s** | **104 s** | **195 s** |
| Realista, texto largo · 4 a la vez | 0 | 0 | 64 s | 91 s | 117 s |
| Realista, texto largo · **1 a la vez** | **2** | **4** | **17 s** | **74 s** | **109 s** |
| Escalonada, texto largo · 4 a la vez | 0 | 0 | 62 s | 90 s | 124 s |
| Ráfaga, texto corto · 4 a la vez | 0 | 4 | 32 s | 68 s | 124 s |
| Ráfaga, texto corto · 1 a la vez | 1 | 3 | 26 s | 89 s | 157 s |

- **Con texto largo, de una en una es mejor:** el primero recibe su revisión en 12–17 s,
  la mediana baja de 210 a 104 s (ráfaga) y de 91 a 74 s (realista), y no hubo fallos de 90 s.
- Con texto corto la ráfaga salió algo peor (mediana 89 s contra 68 s): al final de la fila
  el **análisis de ánimo** de los que ya terminaron se metía entre las revisiones y las hacía
  más lentas (cada una pasó de ≈ 7 s a ≈ 13 s). La migración 005 lo corrige: el ánimo espera a
  que no haya revisiones de estudiantes en la fila.
- **Arranque en frío:** después de reiniciar Ollama la primera revisión tardó **67 s** (cargar
  el modelo); ya caliente, 12 s. Hay que calentar la IA antes de cada clase.
- Con 4 workers y una revisión a la vez, una revisión puede esperar en la fila de Ollama a las
  otras 3: en la ráfaga algunas llegaron a 70 s, cerca del límite de 90 s. Conviene subir el
  límite a 180 s (`OLLAMA_TIMEOUT_REVISION_S=180`).

## Tercera ronda: con la migración 005 y el límite de 180 s

Misma ráfaga de 12 estudiantes, ya con `OLLAMA_NUM_PARALLEL=1`, la migración 005 aplicada y
`OLLAMA_TIMEOUT_REVISION_S=180` (cursos 17 y 18). Espera de cada estudiante desde que envía la
idea principal hasta que su revisión queda guardada:

| Ráfaga | Configuración | Primera | Mediana | Máxima | < 30 s | < 60 s |
|---|---|---|---|---|---|---|
| Texto largo (3.879 caracteres) | P1 | 12 s | 104 s | 195 s | 1 | — |
| Texto largo (3.879 caracteres) | P1 + 005 + 180 s | 20 s | 96 s | 180 s | 1 | 3 |
| Texto corto (601 caracteres) | P1 | 26 s | 89 s | 157 s | 1 | — |
| Texto corto (601 caracteres) | P1 + 005 + 180 s | 9 s | 74 s | 142 s | 2 | 5 |

- **0 errores** de la API y **0 resultados incompletos**: el cruce de «Ver mi resultado» ya no
  deja notas sin completar.
- El **análisis de ánimo** empezó justo cuando terminó la última revisión de estudiante, en las
  dos ráfagas: ya no se mete entre las revisiones. Con texto corto la mediana bajó de 89 s a 74 s.
- Ninguna revisión llegó al límite de 180 s ni se perdió.
- La IA sostiene ≈ 4–5 revisiones por minuto: es el techo de la VM-IA solo con CPU, no de LENTE.

## Conclusión

LENTE **sí aguanta** una clase de 12 estudiantes a la vez: no hay errores, la página responde
rápido y nadie se queda bloqueado gracias a «Seguir sin la revisión». Con los ajustes aplicados
(revisiones de una en una, migración 005 y límite de 180 s) todas las revisiones llegan y
cuentan. Pero si los 12 envían la idea principal **al mismo tiempo**, solo los primeros 1 o 2
la reciben antes de 30 s; el resto la ve en su resultado entre 1 y 3 minutos después. Para el
estudio no es grave, pero se pierde parte de la retroalimentación inmediata del paso 1. En una
clase real los estudiantes no envían todos en el mismo segundo (la prueba «realista» dio una
mediana de 74 s), y escalonar el envío o usar textos cortos lo acerca a los 30 s.

## Qué se puede mejorar (en orden)

1. **Corregir el error de cruce** y **dejar el ánimo para después de las revisiones**:
   `db/migraciones/005_carga_aula.sql` (también completa las notas que quedaron incompletas).
   **Aplicada** y medida en la tercera ronda.
2. **Revisar de una en una** (`OLLAMA_NUM_PARALLEL=1` en la VM-IA): **aplicado** y medido
   arriba. Mejor con textos largos y, con la migración 005, también con los cortos.
3. **Subir el límite de la revisión de 90 s a 180 s** (`OLLAMA_TIMEOUT_REVISION_S=180` en el
   `.env` de la VM-APP y reiniciar los workers): **aplicado**. La espera en la fila o un
   arranque en frío ya no tiran el trabajo hecho.
4. **Preferir noticias cortas** en el piloto (hasta ≈ 2.000 caracteres): cada revisión tarda
   casi la mitad. Es una decisión pedagógica de Julián y Paula.
5. **En clase, escalonar el envío** de la idea principal: con revisiones de una en una
   (≈ 11 s cada una), un estudiante cada 10–15 s tendría su revisión antes de 30 s.
6. **Calentar la IA antes de la clase** con el texto del día (una revisión de prueba).
7. **A futuro, una GPU** en la VM-IA: bajaría cada revisión a 2–4 s y resolvería todo lo
   anterior.

## Cómo repetir la prueba

```bash
ssh lente-app
cd ~/lente && set -a && . ~/.lente_profesor_prueba && set +a
PYTHONPATH=. .venv/bin/python -m scripts.prueba_carga_aula --texto 6 --modo rafaga      # o escalonado, realista
PYTHONPATH=. .venv/bin/python -m scripts.prueba_carga_aula --texto 6 --estudiantes 1    # un solo estudiante
```

Cada corrida crea un curso «PRUEBA - Carga …» con sus estudiantes bajo el profesor de prueba.
El detalle de cada petición queda en el JSON de `--salida`.
