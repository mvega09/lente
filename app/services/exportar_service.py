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
 ORDER BY e.id, a.iniciada_en, a.id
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

    por_estudiante = []
    for e in estudiantes:
        suyas = [f for a, f in zip(actividades, filas) if a["estudiante_id"] == e["id"]]
        if not e["activo"] and not suyas:
            continue                          # retirado sin nada en el rango: no aporta
        hechas = [f for f in suyas if f["estado"] == "terminada"]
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
    return {"curso": curso, "filas": filas, "por_estudiante": por_estudiante, "resumen": resumen}


# ================================================================ Excel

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


def _hoja_resumen(hoja, datos: dict, filtros: dict, generado: datetime) -> None:
    curso, r = datos["curso"], datos["resumen"]
    hoja.title = "Resumen"
    con_logo = _poner_logo(hoja)
    for fila in range(1, 5):
        hoja.row_dimensions[fila].height = 15
    hoja.column_dimensions["A"].width = 14
    hoja.column_dimensions["B"].width = 34
    hoja.column_dimensions["C"].width = 48
    hoja["B2"] = "Resultados de LENTE"
    hoja["B2"].font = Font(bold=True, size=18, color=COBALTO)
    hoja["B3"] = "Análisis crítico del discurso: macro, super y microestructura"
    hoja["B3"].font = Font(italic=True, color="4B5563")
    if not con_logo:
        hoja["A2"] = "LENTE"
        hoja["A2"].font = Font(bold=True, size=14, color=COBALTO)

    desde, hasta = filtros["desde"], filtros["hasta"]
    rango = ("todas las fechas" if not desde and not hasta
             else f"{desde or 'el inicio'} a {hasta or 'hoy'}")
    secciones = [
        ("Curso", [
            ("Curso", curso["nombre"]),
            ("Colegio", curso.get("institucion") or "—"),
            ("Año", curso["anio"]),
            ("Profesor", curso["profesor"]),
            ("Generado", generado.strftime("%Y-%m-%d %H:%M") + " (hora de Colombia)"),
        ]),
        ("Filtros", [
            ("Fechas de inicio", rango),
            ("Actividades en curso o abandonadas", "incluidas" if filtros["incompletas"] else "no incluidas"),
            ("Estudiantes identificados por", "código (E01, E02…)" if filtros["identificar"] == "codigo"
             else "nombre"),
        ]),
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
    porcentajes = {"Participación", "Promedio idea principal (macro)", "Promedio organización (super)",
                   "Promedio palabras con carga (micro)"}
    fila = 6
    for titulo, pares in secciones:
        c = hoja.cell(row=fila, column=2, value=titulo)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=COBALTO)
        hoja.cell(row=fila, column=3).fill = PatternFill("solid", fgColor=COBALTO)
        fila += 1
        for clave, valor in pares:
            hoja.cell(row=fila, column=2, value=clave).font = Font(bold=True, color=TINTA)
            v = hoja.cell(row=fila, column=3, value="—" if valor is None else valor)
            v.alignment = Alignment(horizontal="left")
            if clave in porcentajes and valor is not None:
                v.number_format = "0%"
            fila += 1
        fila += 1
    hoja.cell(row=fila, column=2, value="Los resultados van de 0 a 1 (0 % a 100 %). La hoja «Diccionario» "
                                        "explica cada columna.").font = Font(italic=True, color="4B5563")


def _hoja_diccionario(hoja) -> None:
    hoja.title = "Diccionario"
    _encabezado(hoja, ("columna", "qué significa"))
    for titulo, _, _, explicacion in COLUMNAS:
        hoja.append([titulo, explicacion])
    hoja.append([])
    hoja.append(["Escala", "Los resultados van de 0 a 1 (en Excel se ven como 0 % a 100 %). "
                           "Una celda vacía significa que no aplica o que aún no hay dato."])
    hoja.append(["Ánimo", "No se exporta: es solo apoyo pedagógico para el profesor (RF-21)."])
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


def xlsx(datos: dict, filtros: dict, generado: datetime) -> bytes:
    libro = Workbook()
    _hoja_resumen(libro.active, datos, filtros, generado)
    _tabla(libro.create_sheet("Actividades"), ENCABEZADOS,
           [[f[c[1]] for c in COLUMNAS] for f in datos["filas"]], tuple(c[2] for c in COLUMNAS))
    _tabla(libro.create_sheet("Por estudiante"), tuple(c for c, _ in POR_ESTUDIANTE),
           [[e[c] for c, _ in POR_ESTUDIANTE] for e in datos["por_estudiante"]],
           tuple(f for _, f in POR_ESTUDIANTE))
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
    return ("﻿" + salida.getvalue()).encode("utf-8")


# ================================================================ entrada

def nombre_archivo(curso: str, hoy: date, formato: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", curso).encode("ascii", "ignore").decode()
    limpio = re.sub(r"[^A-Za-z0-9]+", "_", sin_tildes).strip("_") or "curso"
    return f"LENTE_resultados_{limpio}_{hoy:%Y-%m-%d}.{formato}"


async def exportar(conn: AsyncConnection, profesor_id: int, curso_id: int, formato: str, identificar: str,
                   desde: date | None, hasta: date | None, incompletas: bool) -> tuple[bytes, str]:
    if desde and hasta and desde > hasta:
        raise DatoInvalido("La fecha «desde» no puede ser posterior a «hasta»")
    curso = await uno(conn, SQL_CURSO_EXPORTAR, {"curso": curso_id, "profesor": profesor_id})
    if curso is None:
        raise NoEncontrado("Curso no encontrado")
    p = {"curso": curso_id, "profesor": profesor_id}
    estudiantes = await varios(conn, SQL_ESTUDIANTES_EXPORTAR, p)
    actividades = await varios(conn, SQL_ACTIVIDADES_EXPORTAR,
                               p | {"desde": desde, "hasta": hasta, "incompletas": incompletas})
    datos = armar(curso, estudiantes, actividades, identificar)
    generado = datetime.now(COLOMBIA).replace(tzinfo=None)
    filtros = {"desde": desde, "hasta": hasta, "incompletas": incompletas, "identificar": identificar}
    contenido = xlsx(datos, filtros, generado) if formato == "xlsx" else csv_actividades(datos)
    # Registro: quién exportó qué y cuándo, sin los datos exportados
    log.info("Exportación de resultados: profesor %s, curso %s, %s, por %s, %d actividades",
             profesor_id, curso_id, formato, identificar, len(datos["filas"]))
    return contenido, nombre_archivo(curso["nombre"], generado.date(), formato)
