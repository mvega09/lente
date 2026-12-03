# Ayudas teóricas «¿Qué es esto?» (Fase 6)

En cada paso de la actividad (idea principal, organización y lenguaje) el estudiante tiene
un botón **«¿Qué es esto?»**. Abre una ventana corta con:

1. **Qué es:** dos o tres frases que explican el nivel del discurso.
2. **Pregúntate:** las preguntas orientadoras del mismo nivel.
3. La fuente («Teoría del análisis del discurso de Teun A. van Dijk, vista en clase») y el
   botón «ENTENDIDO».

Abrir la ayuda no cambia los puntos ni el paso. La ventana está dentro del modo aula, así que
copiar y pegar sigue bloqueado.

## De dónde sale el contenido

**Validez del estudio:** las ayudas repiten la teoría que se vio en clase y no agregan
contenido nuevo. La única fuente es el documento «Explicación para los compañeros de la teoría
de Van Dijk», copiado sin cambios en [Teoría de Van Dijk](teoria-van-dijk.md).

- **Media (10.° y 11.°, grupo del piloto):** casi textual, con los nombres macroestructura,
  superestructura y microestructura. Las preguntas son las del documento palabra por palabra;
  `tests/test_ayudas.py` falla si alguna se aparta de él.
- **Secundaria y primaria:** las mismas ideas con palabras más sencillas y sin los términos
  técnicos (RF-19). Son paráfrasis: **deben revisarlas Julián y Paula** con la lista del final.
- **Sin ejemplos inventados:** el documento no trae ejemplos de noticias, así que el «ejemplo»
  que pedía la fase son las preguntas orientadoras del propio documento. Un ejemplo con una
  noticia tendría que escribirlo el equipo.
- **Lo que no entra:** la parte del documento sobre ideología, fuentes, voces ausentes y
  evidencias no tiene un paso propio en la actividad, así que no aparece en estas ayudas.
- **Uso de la ayuda:** por ahora no se registra cuántas veces la abre cada estudiante. Si el
  estudio lo necesita, hace falta una migración pequeña.

## Dónde está en el código

| Qué | Archivo |
|---|---|
| Textos por nivel y paso | `app/core/ayudas.py` |
| Campo `ayuda` de la actividad (`GET /actividades/{id}`, `POST /actividades`) | `app/schemas/actividades.py`, `app/services/actividades_service.py` |
| Botón y ventana | frontend: `src/pages/Actividad.tsx` |
| Pruebas (preguntas textuales, niveles completos, campo en la vista) | `tests/test_ayudas.py` |

Para cambiar un texto: editar `app/core/ayudas.py`, actualizar esta página y correr las pruebas.
Si cambia el documento fuente, volver a copiarlo en [Teoría de Van Dijk](teoria-van-dijk.md).

## Textos por paso y por grado

## Paso 1 · Idea principal

**Del documento:**

> En primer lugar, se encuentra la macroestructura, que corresponde al tema global o la idea principal del texto. Identificar esta dimensión permite reconocer de qué trata realmente la noticia y cuál es el mensaje central que el medio desea comunicar.

### Media (10.° y 11.°, el piloto)

**Idea principal · macroestructura**

La macroestructura corresponde al tema global o la idea principal del texto. Identificarla permite reconocer de qué trata realmente la noticia y cuál es el mensaje central que el medio desea comunicar.

Pregúntate:

- ¿Cuál es el tema principal de la noticia?
- ¿Qué hecho busca comunicar el autor?
- ¿Cuál considera que es la idea más importante del texto?

### Secundaria (6.° a 9.°)

**Idea principal**

La idea principal es el tema central del texto. Encontrarla te ayuda a reconocer de qué trata realmente la noticia y cuál es el mensaje que el medio quiere comunicar.

Pregúntate:

- ¿Cuál es el tema principal de la noticia?
- ¿Qué hecho quiere comunicar el autor?
- ¿Cuál crees que es la idea más importante del texto?

### Primaria (3.° a 5.°)

**¿De qué trata?**

Toda noticia tiene una idea principal: lo más importante que quiere contar. Encontrarla te ayuda a saber de qué trata de verdad la noticia.

Pregúntate:

- ¿De qué trata la noticia?
- ¿Qué hecho nos quiere contar el autor?
- ¿Qué es lo más importante del texto?

## Paso 2 · Organización

**Del documento:**

> Un segundo nivel corresponde a la superestructura, es decir, la organización del discurso. En el caso de las noticias, Van Dijk explica que estas siguen una estructura determinada en la que algunos hechos ocupan posiciones privilegiadas mientras otros aparecen al final o incluso desaparecen del relato. Esta organización no es casual, pues influye en la forma como el lector interpreta la información.

### Media (10.° y 11.°, el piloto)

**Organización · superestructura**

La superestructura es la organización del discurso. Las noticias siguen una estructura en la que algunos hechos ocupan posiciones privilegiadas, mientras otros aparecen al final o incluso desaparecen del relato. Esta organización no es casual: influye en la forma como el lector interpreta la información.

Pregúntate:

- ¿Cómo está organizada la información?
- ¿Qué información aparece primero y cuál después?
- ¿Qué hechos reciben mayor importancia?
- ¿Existe información que parece quedar incompleta o poco desarrollada?

### Secundaria (6.° a 9.°)

**Organización**

Las noticias tienen un orden. Algunos hechos aparecen en los lugares más importantes y otros quedan al final o desaparecen del relato. Ese orden no es casual: cambia la forma en que el lector entiende la información.

Pregúntate:

- ¿Cómo está organizada la información?
- ¿Qué aparece primero y qué aparece después?
- ¿Qué hechos reciben más importancia?
- ¿Hay información que parece incompleta o poco desarrollada?

### Primaria (3.° a 5.°)

**¿Cómo está armada?**

En una noticia, algunos hechos se cuentan primero y parecen más importantes. Otros quedan al final o no aparecen. Ese orden cambia lo que entendemos.

Pregúntate:

- ¿Qué se cuenta primero y qué se cuenta después?
- ¿Qué hechos parecen más importantes?
- ¿Falta algo por contar?

## Paso 3 · Lenguaje

**Del documento:**

> El tercer nivel hace referencia a las microestructuras, que corresponden a las elecciones lingüísticas realizadas por el autor. La selección de determinadas palabras, expresiones, adjetivos o verbos puede influir en la percepción que el lector construye sobre personas, acontecimientos o grupos sociales. Un mismo hecho puede describirse de formas diferentes dependiendo de la intención comunicativa del medio.

### Media (10.° y 11.°, el piloto)

**Lenguaje · microestructura**

Las microestructuras corresponden a las elecciones lingüísticas del autor. La selección de determinadas palabras, expresiones, adjetivos o verbos puede influir en la percepción que el lector construye sobre personas, acontecimientos o grupos sociales. Un mismo hecho puede describirse de formas diferentes dependiendo de la intención comunicativa del medio.

Pregúntate:

- ¿Qué palabras utiliza el autor para describir a los protagonistas?
- ¿El lenguaje empleado parece neutral o busca generar una emoción específica?
- ¿Existen expresiones que favorecen o perjudican a algún actor de la noticia?

### Secundaria (6.° a 9.°)

**Lenguaje**

El autor elige sus palabras: adjetivos, verbos y expresiones. Esas palabras pueden cambiar lo que el lector piensa de las personas, de los hechos o de los grupos. Un mismo hecho se puede contar de formas diferentes según la intención del medio.

Pregúntate:

- ¿Qué palabras usa el autor para describir a los protagonistas?
- ¿El lenguaje parece neutral o busca que sientas una emoción?
- ¿Hay expresiones que favorecen o perjudican a alguien de la noticia?

### Primaria (3.° a 5.°)

**Las palabras que se eligen**

El autor escoge sus palabras. Algunas palabras pueden hacer que pensemos bien o mal de una persona o de un hecho. Lo mismo se puede contar con palabras diferentes.

Pregúntate:

- ¿Qué palabras usa el autor para hablar de las personas de la noticia?
- ¿Esas palabras quieren hacerte sentir algo?
- ¿Hay palabras que hacen ver bien o mal a alguien?
## Lista de revisión para Julián y Paula

- [ ] Cada «Qué es» dice lo mismo que el documento, sin ideas nuevas.
- [ ] Las versiones de secundaria y primaria no cambian el sentido de la teoría.
- [ ] Las preguntas de primaria («¿Falta algo por contar?», «¿Esas palabras quieren hacerte
      sentir algo?»…) corresponden a las del documento.
- [ ] Los títulos de cada ventana son adecuados para cada grado.
