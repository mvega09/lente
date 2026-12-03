"""Fase 6: ayudas teóricas «¿Qué es esto?» de cada paso de la actividad.

El contenido sale SOLO de «Explicación para los compañeros de la teoría de Van Dijk»
(copia textual en docs/teoria-van-dijk.md). Por validez del estudio no se agregan
conceptos ni ejemplos nuevos: la ayuda repite la teoría que se vio en clase.

- media (10.° y 11.°, el piloto): casi textual; las preguntas son las del documento,
  palabra por palabra (lo comprueba tests/test_ayudas.py).
- secundaria y primaria: las mismas ideas con palabras más sencillas (RF-19), para que
  las revisen Julián y Paula (tabla en docs/ayudas-teoricas.md).
"""

AYUDAS: dict[str, dict[str, dict]] = {
    "media": {
        "macro": {
            "titulo": "Idea principal · macroestructura",
            "que_es": "La macroestructura corresponde al tema global o la idea principal del texto. "
                      "Identificarla permite reconocer de qué trata realmente la noticia y cuál es el "
                      "mensaje central que el medio desea comunicar.",
            "preguntas": ["¿Cuál es el tema principal de la noticia?",
                          "¿Qué hecho busca comunicar el autor?",
                          "¿Cuál considera que es la idea más importante del texto?"],
        },
        "super": {
            "titulo": "Organización · superestructura",
            "que_es": "La superestructura es la organización del discurso. Las noticias siguen una "
                      "estructura en la que algunos hechos ocupan posiciones privilegiadas, mientras otros "
                      "aparecen al final o incluso desaparecen del relato. Esta organización no es casual: "
                      "influye en la forma como el lector interpreta la información.",
            "preguntas": ["¿Cómo está organizada la información?",
                          "¿Qué información aparece primero y cuál después?",
                          "¿Qué hechos reciben mayor importancia?",
                          "¿Existe información que parece quedar incompleta o poco desarrollada?"],
        },
        "micro": {
            "titulo": "Lenguaje · microestructura",
            "que_es": "Las microestructuras corresponden a las elecciones lingüísticas del autor. La selección "
                      "de determinadas palabras, expresiones, adjetivos o verbos puede influir en la percepción "
                      "que el lector construye sobre personas, acontecimientos o grupos sociales. Un mismo hecho "
                      "puede describirse de formas diferentes dependiendo de la intención comunicativa del medio.",
            "preguntas": ["¿Qué palabras utiliza el autor para describir a los protagonistas?",
                          "¿El lenguaje empleado parece neutral o busca generar una emoción específica?",
                          "¿Existen expresiones que favorecen o perjudican a algún actor de la noticia?"],
        },
    },
    "secundaria": {
        "macro": {
            "titulo": "Idea principal",
            "que_es": "La idea principal es el tema central del texto. Encontrarla te ayuda a reconocer de qué "
                      "trata realmente la noticia y cuál es el mensaje que el medio quiere comunicar.",
            "preguntas": ["¿Cuál es el tema principal de la noticia?",
                          "¿Qué hecho quiere comunicar el autor?",
                          "¿Cuál crees que es la idea más importante del texto?"],
        },
        "super": {
            "titulo": "Organización",
            "que_es": "Las noticias tienen un orden. Algunos hechos aparecen en los lugares más importantes y "
                      "otros quedan al final o desaparecen del relato. Ese orden no es casual: cambia la forma "
                      "en que el lector entiende la información.",
            "preguntas": ["¿Cómo está organizada la información?",
                          "¿Qué aparece primero y qué aparece después?",
                          "¿Qué hechos reciben más importancia?",
                          "¿Hay información que parece incompleta o poco desarrollada?"],
        },
        "micro": {
            "titulo": "Lenguaje",
            "que_es": "El autor elige sus palabras: adjetivos, verbos y expresiones. Esas palabras pueden cambiar "
                      "lo que el lector piensa de las personas, de los hechos o de los grupos. Un mismo hecho se "
                      "puede contar de formas diferentes según la intención del medio.",
            "preguntas": ["¿Qué palabras usa el autor para describir a los protagonistas?",
                          "¿El lenguaje parece neutral o busca que sientas una emoción?",
                          "¿Hay expresiones que favorecen o perjudican a alguien de la noticia?"],
        },
    },
    "primaria": {
        "macro": {
            "titulo": "¿De qué trata?",
            "que_es": "Toda noticia tiene una idea principal: lo más importante que quiere contar. Encontrarla "
                      "te ayuda a saber de qué trata de verdad la noticia.",
            "preguntas": ["¿De qué trata la noticia?",
                          "¿Qué hecho nos quiere contar el autor?",
                          "¿Qué es lo más importante del texto?"],
        },
        "super": {
            "titulo": "¿Cómo está armada?",
            "que_es": "En una noticia, algunos hechos se cuentan primero y parecen más importantes. Otros quedan "
                      "al final o no aparecen. Ese orden cambia lo que entendemos.",
            "preguntas": ["¿Qué se cuenta primero y qué se cuenta después?",
                          "¿Qué hechos parecen más importantes?",
                          "¿Falta algo por contar?"],
        },
        "micro": {
            "titulo": "Las palabras que se eligen",
            "que_es": "El autor escoge sus palabras. Algunas palabras pueden hacer que pensemos bien o mal de una "
                      "persona o de un hecho. Lo mismo se puede contar con palabras diferentes.",
            "preguntas": ["¿Qué palabras usa el autor para hablar de las personas de la noticia?",
                          "¿Esas palabras quieren hacerte sentir algo?",
                          "¿Hay palabras que hacen ver bien o mal a alguien?"],
        },
    },
}

FUENTE = "Teoría del análisis del discurso de Teun A. van Dijk, vista en clase."


def ayuda(nivel_escolar: str | None, paso: str) -> dict | None:
    """La ayuda del paso para el nivel del estudiante; None en el resultado."""
    texto = AYUDAS.get(nivel_escolar or "media", AYUDAS["media"]).get(paso)
    return {**texto, "fuente": FUENTE} if texto else None
