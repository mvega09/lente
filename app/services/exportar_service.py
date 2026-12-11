"""Exportar los resultados de un curso a Excel o CSV (Fase 5).

Para el estudio con Décimo 2027 el profesor saca los resultados de su curso: una fila por
actividad con macro, super y micro. Todo sale de dos consultas fijas (el curso con sus
estudiantes y las actividades ya sumadas), sin una consulta por estudiante.

- Con identificar="codigo" el archivo no lleva ningún nombre de estudiante: E01, E02…
  según el orden en que se registraron en el curso (incluidos los retirados, para que el
  código no cambie entre exportaciones).
- Las ideas principales que la IA no revisó salen «sin revisar», con el resultado vacío,
  y no cuentan en el promedio de macro (Fase 4).
- El ánimo NO se exporta (RF-21: es solo apoyo pedagógico para el profesor).

También genera el informe de UN estudiante (botón de su pantalla de Progreso): Resumen con
sus datos, logros y pendientes, Evolución con una gráfica de los tres niveles, Actividades
y Diccionario.
"""

import csv
import io
import logging
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from psycopg import AsyncConnection

from app.core.db import uno, varios
from app.core.errores import DatoInvalido, NoEncontrado

log = logging.getLogger("lente.api")

LOGO = Path(__file__).resolve().parent.parent / "recursos" / "logo-lente.png"
COLOMBIA = ZoneInfo("America/Bogota")
COBALTO, TINTA, HIELO = "2F5BEA", "10193D", "EEF3FF"
BOM = chr(0xFEFF)                              # para que Excel abra el CSV en UTF-8

SQL_CURSO_EXPORTAR = """
SELECT c.id, c.nombre, c.institucion, c.anio, u.nombre AS profesor
  FROM lente.cursos c JOIN lente.usuarios u ON u.id = c.profesor_id
 WHERE c.id = %(curso)s AND c.profesor_id = %(profesor)s
"""

# Todos los estudiantes del curso, en orden de registro: de aquí sale el código E01, E02…
SQL_ESTUDIANTES_EXPORTAR = """
SELECT e.id, e.nombre, e.grado, e.activo
  FROM lente.estudiantes e JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s
 ORDER BY e.id
"""

# Una fila por actividad. Las sumas de super y micro van en subconsultas LATERAL por
# actividad (una sola consulta). Los aciertos de micro se cuentan igual que en
# terminar_actividad: palabras cargadas DISTINTAS que tocan una marca correcta.
SQL_ACTIVIDADES_EXPORTAR = """
SELECT a.id, a.estudiante_id, coalesce(a.grado, e.grado) AS grado,
       lente.nivel_escolar(coalesce(a.grado, e.grado)) AS nivel_escolar,
       t.titulo, a.numero, a.estado, a.paso,
       a.iniciada_en AT TIME ZONE 'America/Bogota' AS iniciada,
       a.terminada_en AT TIME ZONE 'America/Bogota' AS terminada,
       round((extract(epoch FROM a.terminada_en - a.iniciada_en) / 60)::numeric, 1) AS minutos,
       m.estado_ia, m.veredicto_ia, a.resultado_macro,
       round(m.tiempo_ia_ms / 1000.0, 1) AS segundos_ia,
       s.preguntas, s.aciertos, a.resultado_super,
       mi.marcadas, mi.esperadas, mi.acertadas, mi.neutras, mi.tipos_correctos, a.resultado_micro,
       a.puntos_ganados
  FROM lente.actividades a
  JOIN lente.estudiantes e ON e.id = a.estudiante_id
  JOIN lente.cursos c      ON c.id = e.curso_id
  JOIN lente.textos t      ON t.id = a.texto_id
  LEFT JOIN lente.respuestas m ON m.actividad_id = a.id AND m.nivel = 'macro'
  LEFT JOIN LATERAL (
       SELECT count(*) AS preguntas, count(*) FILTER (WHERE r.es_correcta) AS aciertos
         FROM lente.respuestas r WHERE r.actividad_id = a.id AND r.nivel = 'super') s ON true
  LEFT JOIN LATERAL (
       SELECT (SELECT count(*) FROM lente.respuestas r
                WHERE r.actividad_id = a.id AND r.nivel = 'micro') AS marcadas,
              (SELECT count(*) FROM lente.palabras_cargadas p WHERE p.texto_id = a.texto_id) AS esperadas,
              (SELECT count(*) FROM lente.respuestas r
                WHERE r.actividad_id = a.id AND r.nivel = 'micro' AND NOT r.es_correcta) AS neutras,
              (SELECT count(DISTINCT p.id) FROM lente.palabras_cargadas p
                 JOIN lente.respuestas r ON r.actividad_id = a.id AND r.nivel = 'micro' AND r.es_correcta
                WHERE p.texto_id = a.texto_id
                  AND (int4range(p.inicio, p.fin) && int4range(r.inicio, r.fin)
                       OR lente.normalizar(p.palabra) = lente.normalizar(r.texto))) AS acertadas,
              (SELECT count(DISTINCT p.id) FROM lente.palabras_cargadas p
                 JOIN lente.respuestas r ON r.actividad_id = a.id AND r.nivel = 'micro' AND r.es_correcta
                WHERE p.texto_id = a.texto_id AND r.tipo_palabra = p.tipo
                  AND (int4range(p.inicio, p.fin) && int4range(r.inicio, r.fin)
                       OR lente.normalizar(p.palabra) = lente.normalizar(r.texto))) AS tipos_correctos
       ) mi ON true
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s
   AND (%(desde)s::date IS NULL OR (a.iniciada_en AT TIME ZONE 'America/Bogota')::date >= %(desde)s::date)
   AND (%(hasta)s::date IS NULL OR (a.iniciada_en AT TIME ZONE 'America/Bogota')::date <= %(hasta)s::date)
   AND (%(incompletas)s OR a.estado = 'terminada')
   AND (%(estudiante)s::bigint IS NULL OR a.estudiante_id = %(estudiante)s::bigint)
 ORDER BY e.id, a.iniciada_en, a.id
"""

# Informe de UN estudiante: sus datos, su curso y su número de orden en el curso (para el
# código E01, E02…, el mismo que en la exportación del curso).
SQL_ESTUDIANTE_EXPORTAR = """
SELECT e.id, e.curso_id, e.nombre, e.grado, lente.nivel_escolar(e.grado) AS nivel_escolar, e.activo,
       e.puntos, e.racha, e.mejor_racha,
       c.nombre AS curso, c.institucion, c.anio, u.nombre AS profesor,
       (SELECT count(*) FROM lente.estudiantes x WHERE x.curso_id = e.curso_id AND x.id <= e.id) AS orden
  FROM lente.estudiantes e
  JOIN lente.cursos c   ON c.id = e.curso_id
  JOIN lente.usuarios u ON u.id = c.profesor_id
 WHERE e.id = %(estudiante)s AND c.profesor_id = %(profesor)s
"""

SQL_LOGROS_EXPORTAR = """
SELECT l.nombre, l.descripcion, g.ganado_en AT TIME ZONE 'America/Bogota' AS ganado
  FROM lente.logros_ganados g JOIN lente.logros l ON l.id = g.logro_id
 WHERE g.estudiante_id = %(estudiante)s
 ORDER BY g.ganado_en
"""

# Textos activos en su curso que aún no ha terminado
SQL_PENDIENTES_EXPORTAR = """
SELECT t.titulo
  FROM lente.estudiantes s
  JOIN lente.textos_del_curso tc ON tc.curso_id = s.curso_id AND tc.activo
  JOIN lente.textos t ON t.id = tc.texto_id
 WHERE s.id = %(estudiante)s
   AND NOT EXISTS (SELECT 1 FROM lente.actividades a
                    WHERE a.texto_id = tc.texto_id AND a.estudiante_id = s.id AND a.estado = 'terminada')
 ORDER BY tc.activado_en
"""

ESTADOS = {"terminada": "terminada", "en_curso": "en curso", "abandonada": "abandonada"}
PASOS = {"macro": "1. Idea principal", "super": "2. Organización", "micro": "3. Palabras con carga",
         "resultado": "Resultado"}
VEREDICTOS = {"coincide": "coincide", "coincide_en_parte": "coincide en parte", "por_mejorar": "por mejorar"}
VALOR_VEREDICTO = {"coincide": 1.0, "coincide_en_parte": 0.5, "por_mejorar": 0.0}   # como terminar_actividad
REVISION = {"lista": "revisada", "fallida": "sin revisar", "pendiente": "en revisión", "procesando": "en revisión"}

# (encabezado, clave, formato en Excel, explicación para la hoja «Diccionario»)
COLUMNAS = (
    ("estudiante", "estudiante", None, "Nombre del estudiante o su código (E01, E02…), según lo elegido al exportar. "
                                       "El código sigue el orden de registro en el curso y no cambia."),
    ("grado", "grado", "0", "Grado que tenía el estudiante al hacer la actividad (3 a 11)."),
    ("nivel_escolar", "nivel_escolar", None, "Primaria (3.° a 5.°), secundaria (6.° a 9.°) o media (10.° y 11.°)."),
    ("texto", "texto", None, "Título de la noticia o publicación analizada."),
    ("intento", "intento", "0", "1 la primera vez que hace ese texto; 2, 3… si lo repitió en modo aula."),
    ("estado", "estado", None, "terminada, en curso o abandonada (sin actividad por un tiempo)."),
    ("paso_donde_quedo", "paso_donde_quedo", None, "Solo si no terminó: 1. Idea principal, 2. Organización o "
                                                   "3. Palabras con carga."),
    ("iniciada", "iniciada", "yyyy-mm-dd hh:mm", "Fecha y hora de inicio (hora de Colombia)."),
    ("terminada", "terminada", "yyyy-mm-dd hh:mm", "Fecha y hora en que vio su resultado (hora de Colombia)."),
    ("duracion_min", "duracion_min", "0.0", "Minutos entre el inicio y el final."),
    ("macro_veredicto", "macro_veredicto", None, "Revisión de la idea principal: coincide, coincide en parte o "
                                                 "por mejorar. Vacío si la IA no la revisó."),
    ("macro_resultado", "macro_resultado", "0%", "Idea principal de 0 a 1 (coincide = 1, en parte = 0,5, "
                                                 "por mejorar = 0). Vacío = sin revisar: no cuenta en los promedios."),
    ("macro_revision_ia", "macro_revision_ia", None, "revisada, en revisión o sin revisar (la IA falló o no "
                                                     "alcanzó a revisarla; se vuelve a pedir sola)."),
    ("macro_segundos_ia", "macro_segundos_ia", "0.0", "Segundos que tardó la IA en revisar la idea principal."),
    ("super_aciertos", "super_aciertos", "0", "Preguntas de organización acertadas."),
    ("super_preguntas", "super_preguntas", "0", "Preguntas de organización respondidas."),
    ("super_resultado", "super_resultado", "0%", "Organización de 0 a 1: aciertos / preguntas."),
    ("micro_acertadas", "micro_acertadas", "0", "Palabras con carga que encontró (distintas)."),
    ("micro_esperadas", "micro_esperadas", "0", "Palabras con carga que tiene el texto."),
    ("micro_neutras", "micro_neutras", "0", "Palabras sin carga que marcó por error (cada una descuenta)."),
    ("micro_tipos_correctos", "micro_tipos_correctos", "0", "Solo secundaria y media: de las palabras encontradas, "
                                                             "en cuántas acertó el tipo (adjetivo, verbo o expresión). "
                                                             "No cambia la nota."),
    ("micro_resultado", "micro_resultado", "0%", "Palabras con carga de 0 a 1: (acertadas − descuento × neutras) / "
                                                 "esperadas."),
    ("puntos", "puntos", "0", "Puntos que ganó en la actividad."),
)
ENCABEZADOS = tuple(c[0] for c in COLUMNAS)


# ================================================================ momentos (migración 006)
# Una fila por estudiante y parte de los momentos 1 y 2. «correctas» y «calificables»
# cuentan el PRIMER intento de cada ejercicio (lo que se compara en el estudio).
SQL_MOMENTOS_EXPORTAR = """
SELECT e.id AS estudiante_id, m.numero AS momento, p.orden, p.titulo, p.minutos_minimos,
       g.iniciada_en AS iniciada, g.completada_en AS completada,
       round((extract(epoch FROM g.completada_en - g.iniciada_en) / 60)::numeric, 1) AS minutos,
       (SELECT count(*) FROM lente.ejercicios j WHERE j.parte_id = p.id AND j.tipo <> 'lectura') AS ejercicios,
       (SELECT count(DISTINCT r.ejercicio_id) FROM lente.respuestas_ejercicio r
          JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id) AS respondidos,
       (SELECT count(*) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id) AS intentos,
       (SELECT count(*) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id AND r.intento = 1 AND r.es_correcta) AS correctas,
       (SELECT count(*) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id AND r.intento = 1
           AND r.puntaje IS NOT NULL) AS calificables,
       (SELECT avg(r.puntaje) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id AND r.intento = 1) AS puntaje,
       (SELECT sum(r.segundos) FROM lente.respuestas_ejercicio r JOIN lente.ejercicios j ON j.id = r.ejercicio_id
         WHERE j.parte_id = p.id AND r.estudiante_id = e.id) AS segundos
  FROM lente.estudiantes e
  JOIN lente.cursos c ON c.id = e.curso_id
  JOIN lente.momentos m ON m.profesor_id = c.profesor_id
  JOIN lente.partes p ON p.momento_id = m.id
  LEFT JOIN lente.progreso_partes g ON g.estudiante_id = e.id AND g.parte_id = p.id
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s
 ORDER BY m.numero, e.id, p.orden
"""

# Respuestas abiertas (abierta_corta y abierta_ia) con la retroalimentación de la IA
SQL_ABIERTAS_EXPORTAR = """
SELECT e.id AS estudiante_id, m.numero AS momento, p.orden AS parte, j.tipo, j.enunciado, r.intento,
       r.contenido->>'texto' AS respuesta, r.nivel_ia, r.fortalezas_ia, r.aspectos_ia, r.pregunta_guia_ia,
       r.estado_ia, r.puntaje, r.segundos, r.recibida_en
  FROM lente.respuestas_ejercicio r
  JOIN lente.ejercicios j ON j.id = r.ejercicio_id
  JOIN lente.partes p ON p.id = j.parte_id
  JOIN lente.momentos m ON m.id = p.momento_id
  JOIN lente.estudiantes e ON e.id = r.estudiante_id
  JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s AND j.tipo IN ('abierta_corta','abierta_ia')
 ORDER BY m.numero, e.id, p.orden, j.orden, r.intento
"""

ESTADOS_PARTE = {"completada": "completada", "en_curso": "en curso", "sin_empezar": "sin empezar"}
NIVELES_IA = {"logrado": "logrado", "en_proceso": "en proceso", "por_mejorar": "por mejorar"}

# (encabezado, formato en Excel, explicación para «Diccionario»)
COLUMNAS_MOMENTO = (
    ("estudiante", None, "Nombre o código del estudiante (E01, E02…), igual que en las otras hojas."),
    ("parte", "0", "Número de la parte del momento (1, 2, 3…)."),
    ("titulo_parte", None, "Título de la parte."),
    ("estado_parte", None, "sin empezar, en curso o completada."),
    ("abierta", "yyyy-mm-dd hh:mm", "Cuándo abrió la parte por primera vez (desde ahí corre su tiempo mínimo)."),
    ("completada", "yyyy-mm-dd hh:mm", "Cuándo pasó a la siguiente parte."),
    ("minutos_en_parte", "0.0", "Minutos entre abrir y completar la parte."),
    ("minutos_minimos", "0", "Tiempo mínimo que pedía la parte (vacío = sin mínimo)."),
    ("ejercicios", "0", "Ejercicios de la parte que piden respuesta (no cuenta las lecturas)."),
    ("respondidos", "0", "Ejercicios que respondió."),
    ("intentos", "0", "Total de intentos en la parte (cada ejercicio permite los que fijó el docente)."),
    ("correctas_primer_intento", "0", "Ejercicios bien resueltos en el primer intento."),
    ("calificados_primer_intento", "0", "Ejercicios calificados en el primer intento (con clave o revisados por la "
                                        "IA). Los de clave PENDIENTE no cuentan hasta que el docente la complete."),
    ("puntaje_primer_intento", "0%", "Promedio de 0 a 1 de los primeros intentos calificados."),
    ("segundos_respondiendo", "0", "Suma del tiempo que tardó en responder cada intento."),
)
COLUMNAS_ABIERTAS = (
    ("estudiante", None), ("momento", "0"), ("parte", "0"), ("tipo", None), ("pregunta", None), ("intento", "0"),
    ("respuesta", None), ("nivel_ia", None), ("fortalezas_ia", None), ("aspectos_a_mejorar_ia", None),
    ("pregunta_guia_ia", None), ("puntaje", "0%"), ("segundos", "0"), ("enviada", "yyyy-mm-dd hh:mm"),
)


# ================================================================ datos

def codigo(n: int) -> str:
    return f"E{n:02d}"


def _num(v):
    return float(v) if v is not None else None


def fila_actividad(a: dict, quien: str) -> dict:
    """Una fila de la hoja «Actividades» a partir de la consulta."""
    terminada = a["estado"] == "terminada"
    revisada = a["estado_ia"] == "lista"
    super_respondida = (a["preguntas"] or 0) > 0
    micro_respondida = terminada or (a["marcadas"] or 0) > 0
    return {
        "estudiante": quien,
        "grado": a["grado"],
        "nivel_escolar": a["nivel_escolar"],
        "texto": a["titulo"],
        "intento": a["numero"],
        "estado": ESTADOS.get(a["estado"], a["estado"]),
        "paso_donde_quedo": None if terminada else PASOS.get(a["paso"], a["paso"]),
        "iniciada": a["iniciada"],
        "terminada": a["terminada"],
        "duracion_min": _num(a["minutos"]),
        "macro_veredicto": VEREDICTOS.get(a["veredicto_ia"]) if revisada else None,
        # Si aún no terminó, la base no ha guardado el resultado: se deduce del veredicto
        "macro_resultado": ((_num(a["resultado_macro"]) if a["resultado_macro"] is not None
                             else VALOR_VEREDICTO.get(a["veredicto_ia"])) if revisada else None),
        "macro_revision_ia": REVISION.get(a["estado_ia"]) if a["estado_ia"] else None,
        "macro_segundos_ia": _num(a["segundos_ia"]) if revisada else None,
        "super_aciertos": a["aciertos"] if super_respondida else None,
        "super_preguntas": a["preguntas"] if super_respondida else None,
        "super_resultado": _num(a["resultado_super"]),
        "micro_acertadas": a["acertadas"] if micro_respondida else None,
        "micro_esperadas": a["esperadas"] if micro_respondida else None,
        "micro_neutras": a["neutras"] if micro_respondida else None,
        "micro_tipos_correctos": (a["tipos_correctos"] if micro_respondida and a["nivel_escolar"] != "primaria"
                                  else None),
        "micro_resultado": _num(a["resultado_micro"]),
        "puntos": a["puntos_ganados"],
    }


def _promedio(valores) -> float | None:
    v = [x for x in valores if x is not None]
    return round(mean(v), 2) if v else None


def armar(curso: dict, estudiantes: list[dict], actividades: list[dict], identificar: str) -> dict:
    """Las filas de «Actividades», «Por estudiante» y los números del «Resumen»."""
    quien = {e["id"]: (codigo(i) if identificar == "codigo" else e["nombre"])
             for i, e in enumerate(estudiantes, start=1)}
    filas = [fila_actividad(a, quien.get(a["estudiante_id"], "?")) for a in actividades]

    por_estudiante, detalle = [], []
    for e in estudiantes:
        suyas = [f for a, f in zip(actividades, filas) if a["estudiante_id"] == e["id"]]
        if not e["activo"] and not suyas:
            continue                          # retirado sin nada en el rango: no aporta
        hechas = [f for f in suyas if f["estado"] == "terminada"]
        detalle.append(suyas)                 # mismo orden que por_estudiante
        por_estudiante.append({
            "estudiante": quien[e["id"]],
            "grado": e["grado"],
            "estado": "activo" if e["activo"] else "retirado",
            "actividades_terminadas": len(hechas),
            "promedio_macro": _promedio(f["macro_resultado"] for f in hechas),
            "ideas_sin_revisar": sum(1 for f in hechas if f["macro_resultado"] is None),
            "promedio_super": _promedio(f["super_resultado"] for f in hechas),
            "promedio_micro": _promedio(f["micro_resultado"] for f in hechas),
            "puntos": sum(f["puntos"] or 0 for f in suyas),
            "ultima_actividad": max((f["iniciada"] for f in suyas), default=None),
        })

    terminadas = [f for f in filas if f["estado"] == "terminada"]
    activos = [e for e in estudiantes if e["activo"]]
    con_terminada = {a["estudiante_id"] for a in actividades if a["estado"] == "terminada"}
    participaron = sum(1 for e in activos if e["id"] in con_terminada)
    resumen = {
        "estudiantes_activos": len(activos),
        "participaron": participaron,
        "participacion": round(participaron / len(activos), 2) if activos else None,
        "actividades": len(filas),
        "terminadas": len(terminadas),
        "en_curso": sum(1 for f in filas if f["estado"] == "en curso"),
        "abandonadas": sum(1 for f in filas if f["estado"] == "abandonada"),
        "promedio_macro": _promedio(f["macro_resultado"] for f in terminadas),
        "ideas_sin_revisar": sum(1 for f in terminadas if f["macro_resultado"] is None),
        "promedio_super": _promedio(f["super_resultado"] for f in terminadas),
        "promedio_micro": _promedio(f["micro_resultado"] for f in terminadas),
        "puntos": sum(f["puntos"] or 0 for f in filas),
    }
    return {"curso": curso, "filas": filas, "por_estudiante": por_estudiante, "resumen": resumen,
            "detalle": detalle}


# ================================================================ Excel


def _local(v):
    """Fecha de la base (con zona) en hora de Colombia, sin zona (Excel no admite zonas)."""
    return v.astimezone(COLOMBIA).replace(tzinfo=None) if isinstance(v, datetime) and v.tzinfo else v


def armar_momentos(estudiantes: list[dict], partes: list[dict], abiertas: list[dict], identificar: str) -> dict:
    """Filas de las hojas «Momento 1», «Momento 2» y «Respuestas abiertas» (vacío = sin momentos)."""
    quien = {e["id"]: (codigo(i) if identificar == "codigo" else e["nombre"])
             for i, e in enumerate(estudiantes, start=1)}
    por_momento: dict[int, list[dict]] = {}
    for f in partes:
        estado = "completada" if f["completada"] else "en_curso" if f["iniciada"] else "sin_empezar"
        por_momento.setdefault(f["momento"], []).append({
            "estudiante": quien.get(f["estudiante_id"], "?"), "parte": f["orden"], "titulo_parte": f["titulo"],
            "estado_parte": ESTADOS_PARTE[estado], "abierta": _local(f["iniciada"]),
            "completada": _local(f["completada"]), "minutos_en_parte": _num(f["minutos"]),
            "minutos_minimos": f["minutos_minimos"], "ejercicios": f["ejercicios"],
            "respondidos": f["respondidos"], "intentos": f["intentos"],
            "correctas_primer_intento": f["correctas"], "calificados_primer_intento": f["calificables"],
            "puntaje_primer_intento": None if f["puntaje"] is None else round(float(f["puntaje"]), 2),
            "segundos_respondiendo": f["segundos"]})
    filas_abiertas = [{
        "estudiante": quien.get(a["estudiante_id"], "?"), "momento": a["momento"], "parte": a["parte"],
        "tipo": "abierta con IA" if a["tipo"] == "abierta_ia" else "abierta corta",
        "pregunta": a["enunciado"].replace("**", ""), "intento": a["intento"], "respuesta": a["respuesta"],
        "nivel_ia": NIVELES_IA.get(a["nivel_ia"]) if a["nivel_ia"] else (
            "sin revisar" if a["estado_ia"] == "fallida" else "en revisión" if a["estado_ia"] else None),
        "fortalezas_ia": a["fortalezas_ia"], "aspectos_a_mejorar_ia": a["aspectos_ia"],
        "pregunta_guia_ia": a["pregunta_guia_ia"],
        "puntaje": None if a["puntaje"] is None else float(a["puntaje"]),
        "segundos": a["segundos"], "enviada": _local(a["recibida_en"])} for a in abiertas]
    return {"por_momento": por_momento, "abiertas": filas_abiertas}


def _encabezado(hoja, columnas: tuple[str, ...], fila: int = 1) -> None:
    relleno = PatternFill("solid", fgColor=COBALTO)
    for i, titulo in enumerate(columnas, start=1):
        c = hoja.cell(row=fila, column=i, value=titulo)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = relleno
        c.alignment = Alignment(vertical="center")


def _anchos(hoja, columnas: tuple[str, ...], filas: list[list]) -> None:
    for i, titulo in enumerate(columnas, start=1):
        largos = [len(str(titulo))] + [len(f"{f[i - 1]:%Y-%m-%d %H:%M}") if isinstance(f[i - 1], datetime)
                                       else len(str(f[i - 1])) for f in filas[:300] if f[i - 1] is not None]
        hoja.column_dimensions[get_column_letter(i)].width = min(max(largos) + 2, 60)


def _tabla(hoja, columnas: tuple[str, ...], filas: list[list], formatos: tuple) -> None:
    _encabezado(hoja, columnas)
    for f in filas:
        hoja.append(f)
    for i, fmt in enumerate(formatos, start=1):
        if fmt:
            for (celda,) in hoja.iter_rows(min_row=2, min_col=i, max_col=i):
                celda.number_format = fmt
    _anchos(hoja, columnas, filas)
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}{max(len(filas) + 1, 2)}"


def _poner_logo(hoja) -> bool:
    """Logo arriba a la izquierda. Si la imagen no carga, el archivo sale igual sin logo."""
    try:
        from openpyxl.drawing.image import Image as ImagenExcel
        logo = ImagenExcel(str(LOGO))
        logo.width = logo.height = 72
        hoja.add_image(logo, "A1")
        return True
    except Exception as e:                    # sin Pillow, sin archivo o imagen dañada
        log.warning("Exportación sin logo: %s", e)
        return False


def _cabecera(hoja, titulo: str) -> None:
    """Logo, título y subtítulo de la hoja «Resumen»."""
    hoja.title = "Resumen"
    con_logo = _poner_logo(hoja)
    for fila in range(1, 5):
        hoja.row_dimensions[fila].height = 15
    hoja.column_dimensions["A"].width = 14
    hoja.column_dimensions["B"].width = 34
    hoja.column_dimensions["C"].width = 48
    hoja["B2"] = titulo
    hoja["B2"].font = Font(bold=True, size=18, color=COBALTO)
    hoja["B3"] = "Análisis crítico del discurso: macro, super y microestructura"
    hoja["B3"].font = Font(italic=True, color="4B5563")
    if not con_logo:
        hoja["A2"] = "LENTE"
        hoja["A2"].font = Font(bold=True, size=14, color=COBALTO)


def _rango(filtros: dict) -> str:
    desde, hasta = filtros["desde"], filtros["hasta"]
    return "todas las fechas" if not desde and not hasta else f"{desde or 'el inicio'} a {hasta or 'hoy'}"


PORCENTAJES = {"Participación", "Promedio idea principal (macro)", "Promedio organización (super)",
               "Promedio palabras con carga (micro)"}


def _secciones(hoja, secciones: list[tuple[str, list[tuple[str, object]]]], fila: int = 6) -> int:
    """Bloques «título / clave → valor» en las columnas B y C. Devuelve la siguiente fila libre."""
    for titulo, pares in secciones:
        c = hoja.cell(row=fila, column=2, value=titulo)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=COBALTO)
        hoja.cell(row=fila, column=3).fill = PatternFill("solid", fgColor=COBALTO)
        fila += 1
        for clave, valor in pares:
            hoja.cell(row=fila, column=2, value=clave).font = Font(bold=True, color=TINTA)
            v = hoja.cell(row=fila, column=3, value="—" if valor is None else valor)
            v.alignment = Alignment(horizontal="left", wrap_text=True)
            if isinstance(valor, datetime):
                v.number_format = "yyyy-mm-dd hh:mm"
            if clave in PORCENTAJES and valor is not None:
                v.number_format = "0%"
            fila += 1
        fila += 1
    hoja.cell(row=fila, column=2, value="Los resultados van de 0 a 1 (0 % a 100 %). La hoja «Diccionario» "
                                        "explica cada columna.").font = Font(italic=True, color="4B5563")
    return fila + 1


def _filtros(filtros: dict, identificar_texto: str) -> tuple[str, list]:
    return ("Filtros", [
        ("Fechas de inicio", _rango(filtros)),
        ("Actividades en curso o abandonadas", "incluidas" if filtros["incompletas"] else "no incluidas"),
        (identificar_texto, "código (E01, E02…)" if filtros["identificar"] == "codigo" else "nombre"),
    ])


def _hoja_resumen(hoja, datos: dict, filtros: dict, generado: datetime) -> None:
    curso, r = datos["curso"], datos["resumen"]
    _cabecera(hoja, "Resultados de LENTE")
    secciones = [
        ("Curso", [
            ("Curso", curso["nombre"]),
            ("Colegio", curso.get("institucion") or "—"),
            ("Año", curso["anio"]),
            ("Profesor", curso["profesor"]),
            ("Generado", generado.strftime("%Y-%m-%d %H:%M") + " (hora de Colombia)"),
        ]),
        _filtros(filtros, "Estudiantes identificados por"),
        ("Resultados", [
            ("Estudiantes activos", r["estudiantes_activos"]),
            ("Participaron (al menos una actividad terminada)", r["participaron"]),
            ("Participación", r["participacion"]),
            ("Actividades en el archivo", r["actividades"]),
            ("Terminadas", r["terminadas"]),
            ("En curso", r["en_curso"]),
            ("Abandonadas", r["abandonadas"]),
            ("Promedio idea principal (macro)", r["promedio_macro"]),
            ("Ideas principales sin revisar (no cuentan en el promedio)", r["ideas_sin_revisar"]),
            ("Promedio organización (super)", r["promedio_super"]),
            ("Promedio palabras con carga (micro)", r["promedio_micro"]),
            ("Puntos ganados", r["puntos"]),
        ]),
    ]
    _secciones(hoja, secciones)


def _hoja_diccionario(hoja, del_curso: bool = False, con_momentos: bool = False) -> None:
    hoja.title = "Diccionario"
    _encabezado(hoja, ("columna", "qué significa"))
    for titulo, _, _, explicacion in COLUMNAS:
        hoja.append([titulo, explicacion])
    hoja.append([])
    hoja.append(["Escala", "Los resultados van de 0 a 1 (en Excel se ven como 0 % a 100 %). "
                           "Una celda vacía significa que no aplica o que aún no hay dato."])
    hoja.append(["Ánimo", "No se exporta: es solo apoyo pedagógico para el profesor (RF-21)."])
    if con_momentos:
        hoja.append([])
        hoja.append(["Hojas «Momento 1» y «Momento 2»", "Una fila por estudiante y parte del momento "
                     "(teoría y práctica). Columnas:"])
        for titulo, _, explicacion in COLUMNAS_MOMENTO:
            hoja.append([titulo, explicacion])
        hoja.append(["Respuestas abiertas", "Cada respuesta abierta de los momentos con la retroalimentación de la "
                     "IA (logrado, en proceso o por mejorar; fortalezas, aspectos a mejorar y pregunta guía)."])
    if del_curso:
        hoja.append(["Por estudiante", "Una fila por estudiante con sus promedios de las actividades terminadas y, "
                                       "debajo, una gráfica de barras para compararlos por nivel."])
        hoja.append(["Detalle por estudiante", "Todos los estudiantes en una hoja, uno debajo del otro: en la franja "
                                               "azul su resumen y debajo cada actividad que hizo."])
    hoja.column_dimensions["A"].width = 24
    hoja.column_dimensions["B"].width = 100
    for fila in hoja.iter_rows(min_row=2):
        fila[0].font = Font(bold=True, color=TINTA)
        fila[1].alignment = Alignment(wrap_text=True, vertical="top")
    hoja.freeze_panes = "A2"


POR_ESTUDIANTE = (
    ("estudiante", None), ("grado", "0"), ("estado", None), ("actividades_terminadas", "0"),
    ("promedio_macro", "0%"), ("ideas_sin_revisar", "0"), ("promedio_super", "0%"), ("promedio_micro", "0%"),
    ("puntos", "0"), ("ultima_actividad", "yyyy-mm-dd hh:mm"),
)


def _grafica_comparativa(hoja, n: int) -> None:
    """Barras horizontales con los tres promedios de cada estudiante, debajo de la tabla."""
    if n == 0:
        return
    from openpyxl.chart import BarChart, Reference, Series
    from openpyxl.chart.data_source import AxDataSource, StrRef
    grafica = BarChart()
    grafica.type = "bar"                                  # barras horizontales: caben los nombres
    grafica.grouping = "clustered"
    grafica.title = "Promedio de cada estudiante por nivel (actividades terminadas)"
    grafica.y_axis.scaling.min, grafica.y_axis.scaling.max = 0, 1
    grafica.y_axis.number_format = "0%"
    grafica.y_axis.majorGridlines = None
    grafica.x_axis.scaling.orientation = "maxMin"         # el primer estudiante arriba, como en la tabla
    grafica.height = max(7.5, 1.1 * n + 3)                # cm: más alto si hay más estudiantes
    grafica.width = 24
    grafica.gapWidth = 60
    columnas = [c for c, _ in POR_ESTUDIANTE]
    # Los nombres (o códigos) son texto: strRef, para que el eje muestre los nombres y no 1, 2, 3…
    nombres = f"'{hoja.title}'!$A$2:$A${n + 1}"
    for clave, titulo, color in (("promedio_macro", "Idea principal (macro)", COBALTO),
                                 ("promedio_super", "Organización (super)", "22A559"),
                                 ("promedio_micro", "Palabras con carga (micro)", "E8603C")):
        col = columnas.index(clave) + 1
        serie = Series(Reference(hoja, min_col=col, min_row=2, max_row=n + 1), title=titulo)
        serie.graphicalProperties.solidFill = color
        serie.graphicalProperties.line.solidFill = color
        serie.cat = AxDataSource(strRef=StrRef(f=nombres))
        grafica.series.append(serie)
    hoja.add_chart(grafica, f"A{n + 4}")
    hoja.cell(row=n + 3, column=1, value="Vacío = sin actividades terminadas o idea principal sin revisar "
                                          "(no cuenta como 0).").font = Font(italic=True, color="4B5563")


DETALLE = (("texto", None, 44), ("iniciada", "yyyy-mm-dd hh:mm", 17), ("estado", None, 12),
           ("paso_donde_quedo", None, 22), ("macro_veredicto", None, 18), ("macro_resultado", "0%", 10),
           ("super_resultado", "0%", 10), ("micro_resultado", "0%", 10), ("puntos", "0", 8))


def _hoja_detalle(hoja, datos: dict) -> None:
    """Todos los estudiantes en una hoja, uno debajo del otro: su resumen y luego sus actividades."""
    cobalto, hielo = PatternFill("solid", fgColor=COBALTO), PatternFill("solid", fgColor=HIELO)
    ancho = len(DETALLE)
    for i, (_, _, w) in enumerate(DETALLE, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = w
    pct = lambda v: "—" if v is None else f"{round(v * 100)} %"   # noqa: E731
    fila = 1
    for e, suyas in zip(datos["por_estudiante"], datos["detalle"]):
        partes = [str(e["estudiante"]), f"{e['grado']}.°" if e["grado"] else "sin grado"]
        if e["estado"] == "retirado":
            partes.append("retirado")
        n = e["actividades_terminadas"]
        partes += [f"{n} {'terminada' if n == 1 else 'terminadas'}", f"macro {pct(e['promedio_macro'])}",
                   f"super {pct(e['promedio_super'])}", f"micro {pct(e['promedio_micro'])}", f"{e['puntos']} puntos"]
        if e["ideas_sin_revisar"]:
            partes.append(f"{e['ideas_sin_revisar']} idea(s) sin revisar")
        c = hoja.cell(row=fila, column=1, value=" · ".join(partes))
        c.font, c.fill = Font(bold=True, color="FFFFFF", size=12), cobalto
        hoja.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=ancho)
        hoja.row_dimensions[fila].height = 20
        fila += 1
        if not suyas:
            hoja.cell(row=fila, column=1, value="Sin actividades en este rango.").font = Font(italic=True,
                                                                                            color="4B5563")
            fila += 2
            continue
        for i, (clave, _, _) in enumerate(DETALLE, start=1):
            c = hoja.cell(row=fila, column=i, value=clave)
            c.font, c.fill = Font(bold=True, color=TINTA), hielo
        fila += 1
        for f in suyas:
            for i, (clave, fmt, _) in enumerate(DETALLE, start=1):
                c = hoja.cell(row=fila, column=i, value=f[clave])
                if fmt:
                    c.number_format = fmt
            if f["macro_revision_ia"] == "sin revisar":
                hoja.cell(row=fila, column=5, value="sin revisar").font = Font(italic=True, color="8A4B00")
            fila += 1
        fila += 1                                         # una fila en blanco entre estudiantes
    if not datos["por_estudiante"]:
        hoja.cell(row=1, column=1, value="El curso no tiene estudiantes en este rango.")
    hoja.sheet_view.showGridLines = False


def xlsx(datos: dict, filtros: dict, generado: datetime) -> bytes:
    libro = Workbook()
    _hoja_resumen(libro.active, datos, filtros, generado)
    _tabla(libro.create_sheet("Actividades"), ENCABEZADOS,
           [[f[c[1]] for c in COLUMNAS] for f in datos["filas"]], tuple(c[2] for c in COLUMNAS))
    por_estudiante = libro.create_sheet("Por estudiante")
    _tabla(por_estudiante, tuple(c for c, _ in POR_ESTUDIANTE),
           [[e[c] for c, _ in POR_ESTUDIANTE] for e in datos["por_estudiante"]],
           tuple(f for _, f in POR_ESTUDIANTE))
    _grafica_comparativa(por_estudiante, len(datos["por_estudiante"]))
    _hoja_detalle(libro.create_sheet("Detalle por estudiante"), datos)
    momentos = datos.get("momentos") or {"por_momento": {}, "abiertas": []}
    for numero, filas in sorted(momentos["por_momento"].items()):
        _tabla(libro.create_sheet(f"Momento {numero}"), tuple(c for c, _, _ in COLUMNAS_MOMENTO),
               [[f[c] for c, _, _ in COLUMNAS_MOMENTO] for f in filas], tuple(f for _, f, _ in COLUMNAS_MOMENTO))
    if momentos["abiertas"]:
        _tabla(libro.create_sheet("Respuestas abiertas"), tuple(c for c, _ in COLUMNAS_ABIERTAS),
               [[f[c] for c, _ in COLUMNAS_ABIERTAS] for f in momentos["abiertas"]],
               tuple(f for _, f in COLUMNAS_ABIERTAS))
    _hoja_diccionario(libro.create_sheet("Diccionario"), del_curso=True,
                      con_momentos=bool(momentos["por_momento"]))
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ================================================================ informe de un estudiante

EVOLUCION = (("n", "0"), ("texto", None), ("terminada", "yyyy-mm-dd hh:mm"), ("macro", "0%"),
             ("super", "0%"), ("micro", "0%"), ("puntos", "0"))


def _hoja_evolucion(hoja, filas: list[dict]) -> None:
    """Las actividades terminadas en orden, con una gráfica de los tres niveles."""
    hechas = [f for f in filas if f["estado"] == "terminada"]
    datos = [[i, f["texto"], f["terminada"], f["macro_resultado"], f["super_resultado"], f["micro_resultado"],
              f["puntos"]] for i, f in enumerate(hechas, start=1)]
    _tabla(hoja, tuple(c for c, _ in EVOLUCION), datos, tuple(f for _, f in EVOLUCION))
    hoja.column_dimensions["B"].width = min(hoja.column_dimensions["B"].width, 45)
    if not datos:
        hoja.cell(row=3, column=2, value="Aún no hay actividades terminadas en este rango.")
        return
    from openpyxl.chart import LineChart, Reference
    grafica = LineChart()
    grafica.title = "Evolución por nivel (0 % a 100 %)"
    grafica.y_axis.title = "Resultado"
    grafica.x_axis.title = "Actividad terminada (n)"
    grafica.y_axis.scaling.min, grafica.y_axis.scaling.max = 0, 1
    grafica.y_axis.number_format = "0%"
    grafica.height, grafica.width = 8, 18
    grafica.add_data(Reference(hoja, min_col=4, max_col=6, min_row=1, max_row=len(datos) + 1), titles_from_data=True)
    grafica.set_categories(Reference(hoja, min_col=1, min_row=2, max_row=len(datos) + 1))
    for serie, color in zip(grafica.series, (COBALTO, "22A559", "E8603C")):
        serie.graphicalProperties.line.solidFill = color
        serie.graphicalProperties.line.width = 28000
        serie.marker.symbol = "circle"
    hoja.add_chart(grafica, "I2")


def informe_xlsx(est: dict, datos: dict, logros: list[dict], pendientes: list[dict], filtros: dict,
                 generado: datetime) -> bytes:
    """Informe de un estudiante: Resumen, Evolución, Actividades y Diccionario."""
    libro = Workbook()
    hoja = libro.active
    _cabecera(hoja, "Informe del estudiante")
    filas = datos["filas"]
    hechas = [f for f in filas if f["estado"] == "terminada"]
    quien = codigo(est["orden"]) if filtros["identificar"] == "codigo" else est["nombre"]
    secciones = [
        ("Estudiante", [
            ("Estudiante", quien),
            ("Grado", est["grado"]),
            ("Nivel escolar", est["nivel_escolar"]),
            ("Estado", "activo" if est["activo"] else "retirado"),
            ("Curso", est["curso"]),
            ("Colegio", est.get("institucion") or "—"),
            ("Año", est["anio"]),
            ("Profesor", est["profesor"]),
            ("Generado", generado.strftime("%Y-%m-%d %H:%M") + " (hora de Colombia)"),
        ]),
        _filtros(filtros, "Estudiante identificado por"),
        ("Resultados", [
            ("Actividades terminadas", len(hechas)),
            ("En curso", sum(1 for f in filas if f["estado"] == "en curso")),
            ("Abandonadas", sum(1 for f in filas if f["estado"] == "abandonada")),
            ("Promedio idea principal (macro)", _promedio(f["macro_resultado"] for f in hechas)),
            ("Ideas principales sin revisar (no cuentan en el promedio)",
             sum(1 for f in hechas if f["macro_resultado"] is None)),
            ("Promedio organización (super)", _promedio(f["super_resultado"] for f in hechas)),
            ("Promedio palabras con carga (micro)", _promedio(f["micro_resultado"] for f in hechas)),
            ("Puntos ganados en el rango", sum(f["puntos"] or 0 for f in filas)),
            ("Puntos totales", est["puntos"]),
            ("Racha actual (días seguidos)", est["racha"]),
            ("Mejor racha", est["mejor_racha"]),
            ("Última actividad", max((f["iniciada"] for f in filas), default=None)),
        ]),
        ("Logros ganados", [(g["nombre"], g["descripcion"]) for g in logros] or [("Logros", "aún ninguno")]),
        ("Textos pendientes en su curso", [(f"{i}.", p["titulo"]) for i, p in enumerate(pendientes, start=1)]
         or [("Pendientes", "ninguno: va al día")]),
    ]
    _secciones(hoja, secciones)
    _hoja_evolucion(libro.create_sheet("Evolución"), filas)
    _tabla(libro.create_sheet("Actividades"), ENCABEZADOS,
           [[f[c[1]] for c in COLUMNAS] for f in filas], tuple(c[2] for c in COLUMNAS))
    _hoja_diccionario(libro.create_sheet("Diccionario"))
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ================================================================ CSV

def _celda_csv(v) -> str:
    """Excel en Colombia: punto y coma, coma decimal. Se neutralizan las fórmulas."""
    if v is None:
        return ""
    if isinstance(v, datetime):
        return f"{v:%Y-%m-%d %H:%M}"
    if isinstance(v, float):
        return f"{v:g}".replace(".", ",")
    texto = str(v)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@") else texto


def csv_actividades(datos: dict) -> bytes:
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    w.writerow(ENCABEZADOS)
    for f in datos["filas"]:
        w.writerow([_celda_csv(f[c[1]]) for c in COLUMNAS])
    return (BOM + salida.getvalue()).encode("utf-8")


# ================================================================ entrada

def nombre_archivo(curso: str, hoy: date, formato: str, prefijo: str = "resultados") -> str:
    sin_tildes = unicodedata.normalize("NFKD", curso).encode("ascii", "ignore").decode()
    limpio = re.sub(r"[^A-Za-z0-9]+", "_", sin_tildes).strip("_") or "curso"
    return f"LENTE_{prefijo}_{limpio}_{hoy:%Y-%m-%d}.{formato}"


def _validar_fechas(desde: date | None, hasta: date | None) -> None:
    if desde and hasta and desde > hasta:
        raise DatoInvalido("La fecha «desde» no puede ser posterior a «hasta»")


async def exportar_estudiante(conn: AsyncConnection, profesor_id: int, estudiante_id: int, formato: str,
                              identificar: str, desde: date | None, hasta: date | None,
                              incompletas: bool) -> tuple[bytes, str]:
    """Informe de un estudiante (Excel con su resumen, evolución y actividades) o sus actividades en CSV."""
    _validar_fechas(desde, hasta)
    est = await uno(conn, SQL_ESTUDIANTE_EXPORTAR, {"estudiante": estudiante_id, "profesor": profesor_id})
    if est is None:
        raise NoEncontrado("El estudiante")
    actividades = await varios(conn, SQL_ACTIVIDADES_EXPORTAR,
                               {"curso": est["curso_id"], "profesor": profesor_id, "desde": desde, "hasta": hasta,
                                "incompletas": incompletas, "estudiante": estudiante_id})
    quien = codigo(est["orden"]) if identificar == "codigo" else est["nombre"]
    datos = {"filas": [fila_actividad(a, quien) for a in actividades]}
    generado = datetime.now(COLOMBIA).replace(tzinfo=None)
    filtros = {"desde": desde, "hasta": hasta, "incompletas": incompletas, "identificar": identificar}
    if formato == "xlsx":
        logros = await varios(conn, SQL_LOGROS_EXPORTAR, {"estudiante": estudiante_id})
        pendientes = await varios(conn, SQL_PENDIENTES_EXPORTAR, {"estudiante": estudiante_id})
        contenido = informe_xlsx(est, datos, logros, pendientes, filtros, generado)
    else:
        contenido = csv_actividades(datos)
    log.info("Exportación de resultados: profesor %s, estudiante %s (curso %s), %s, por %s, %d actividades",
             profesor_id, estudiante_id, est["curso_id"], formato, identificar, len(datos["filas"]))
    return contenido, nombre_archivo(quien, generado.date(), formato, prefijo="informe")


async def exportar(conn: AsyncConnection, profesor_id: int, curso_id: int, formato: str, identificar: str,
                   desde: date | None, hasta: date | None, incompletas: bool) -> tuple[bytes, str]:
    _validar_fechas(desde, hasta)
    curso = await uno(conn, SQL_CURSO_EXPORTAR, {"curso": curso_id, "profesor": profesor_id})
    if curso is None:
        raise NoEncontrado("Curso no encontrado")
    p = {"curso": curso_id, "profesor": profesor_id}
    estudiantes = await varios(conn, SQL_ESTUDIANTES_EXPORTAR, p)
    actividades = await varios(conn, SQL_ACTIVIDADES_EXPORTAR,
                               p | {"desde": desde, "hasta": hasta, "incompletas": incompletas, "estudiante": None})
    datos = armar(curso, estudiantes, actividades, identificar)
    if formato == "xlsx":
        # Momentos 1 y 2: una hoja por momento y otra con las respuestas abiertas (migración 006)
        datos["momentos"] = armar_momentos(estudiantes, await varios(conn, SQL_MOMENTOS_EXPORTAR, p),
                                           await varios(conn, SQL_ABIERTAS_EXPORTAR, p), identificar)
    generado = datetime.now(COLOMBIA).replace(tzinfo=None)
    filtros = {"desde": desde, "hasta": hasta, "incompletas": incompletas, "identificar": identificar}
    contenido = xlsx(datos, filtros, generado) if formato == "xlsx" else csv_actividades(datos)
    # Registro: quién exportó qué y cuándo, sin los datos exportados
    log.info("Exportación de resultados: profesor %s, curso %s, %s, por %s, %d actividades",
             profesor_id, curso_id, formato, identificar, len(datos["filas"]))
    return contenido, nombre_archivo(curso["nombre"], generado.date(), formato)
