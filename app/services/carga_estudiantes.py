"""Carga masiva de estudiantes desde una plantilla XLSX o CSV (Fase 3).

El profesor descarga la plantilla (dos columnas: nombre_completo y grado), la llena y
la sube. Primero se ve una vista previa SIN guardar nada (qué filas entran y cuáles se
omiten y por qué); al confirmar se crean los estudiantes y sus cuentas en UNA sola
transacción: o entran todos los válidos o ninguno.

Las claves de las cuentas se devuelven UNA sola vez (el servidor solo guarda su cifrado).
"""

import csv
import io
import re
import unicodedata

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from psycopg import AsyncConnection

from app.core.db import varios
from app.core.errores import DatoInvalido
from app.services import cursos_service, estudiantes_service

ENCABEZADOS = ("nombre_completo", "grado")
MAX_BYTES = 1_000_000
MAX_FILAS = 500
GRADOS = range(3, 12)

# Ejemplos ficticios (con «Ejemplo» en el nombre para reconocerlos si el profesor no los borra)
EJEMPLOS = (("Ana Sofía Ejemplo Ruiz", 5), ("Juan Pablo Ejemplo Gómez", 7), ("Valentina Ejemplo Castro", None))

INSTRUCCIONES = (
    "Cómo llenar la plantilla de estudiantes de LENTE",
    "",
    "1. Escribe un estudiante por fila, desde la fila 2. No cambies los encabezados.",
    "2. nombre_completo: nombres y apellidos del estudiante (máximo 80 caracteres).",
    "3. grado: un número de 3 a 11 (por ejemplo 10). Si no lo sabes, déjalo vacío.",
    "4. No dejes filas vacías en medio de la lista.",
    "5. BORRA las filas de ejemplo (las que dicen «Ejemplo») antes de cargar el archivo.",
    "6. Máximo 500 estudiantes por archivo.",
    "",
    "Al cargar, LENTE te muestra primero una vista previa: qué filas entran y cuáles no, y por qué.",
    "Nada se guarda hasta que confirmes. Al confirmar, a cada estudiante se le crea su cuenta",
    "(usuario y clave temporal), que verás una sola vez para imprimirla o descargarla.",
)

SQL_NOMBRES_DEL_CURSO = """
SELECT e.nombre
  FROM lente.estudiantes e JOIN lente.cursos c ON c.id = e.curso_id
 WHERE e.curso_id = %(curso)s AND c.profesor_id = %(profesor)s
"""


# ================================================================ plantilla

def plantilla_xlsx() -> bytes:
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Estudiantes"
    hoja.append(list(ENCABEZADOS))
    for nombre, grado in EJEMPLOS:
        hoja.append([nombre, grado])
    azul = PatternFill("solid", fgColor="DCE6FF")
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="10193D")
        celda.fill = azul
    hoja.column_dimensions["A"].width = 42
    hoja.column_dimensions["B"].width = 10
    hoja.freeze_panes = "A2"
    ayuda = libro.create_sheet("Instrucciones")
    for linea in INSTRUCCIONES:
        ayuda.append([linea])
    ayuda["A1"].font = Font(bold=True, size=13)
    ayuda.column_dimensions["A"].width = 100
    for fila in ayuda.iter_rows():
        fila[0].alignment = Alignment(wrap_text=True)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def plantilla_csv() -> bytes:
    """UTF-8 con BOM (Excel muestra bien tildes y ñ) y punto y coma (Excel en Colombia)."""
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(ENCABEZADOS)
    for nombre, grado in EJEMPLOS:
        escritor.writerow([nombre, "" if grado is None else grado])
    return ("﻿" + salida.getvalue()).encode("utf-8")


# ================================================================ lectura

def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).replace("﻿", "").split())


def _filas_xlsx(contenido: bytes) -> list[list[str]]:
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - archivo dañado o que no es un Excel real
        raise DatoInvalido("No se pudo abrir el archivo de Excel. Descarga la plantilla de nuevo y llénala.") from e
    hoja = libro.worksheets[0]
    filas = []
    for fila in hoja.iter_rows(values_only=True, max_row=MAX_FILAS + 2):
        filas.append([_texto(v) for v in fila[:2]])
    libro.close()
    return filas


def _filas_csv(contenido: bytes) -> list[list[str]]:
    # Excel guarda «CSV UTF-8» o «CSV (delimitado por comas)» en Windows-1252: se aceptan los dos
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("cp1252", errors="replace")
    primera = texto.split("\n", 1)[0]
    separador = ";" if primera.count(";") >= primera.count(",") else ","
    return [[_texto(v) for v in fila[:2]] for fila in csv.reader(io.StringIO(texto), delimiter=separador)][:MAX_FILAS + 2]


def leer_archivo(nombre_archivo: str, contenido: bytes) -> list[list[str]]:
    """Filas del archivo (con el encabezado), como texto. Valida tipo y tamaño."""
    if len(contenido) > MAX_BYTES:
        raise DatoInvalido("El archivo pesa más de 1 MB. Revisa que sea la plantilla de estudiantes.")
    extension = (nombre_archivo or "").lower().rsplit(".", 1)[-1]
    if extension == "xlsx":
        if not contenido.startswith(b"PK"):
            raise DatoInvalido("El archivo no es un Excel (.xlsx) válido.")
        return _filas_xlsx(contenido)
    if extension == "csv":
        if contenido.startswith(b"PK") or b"\x00" in contenido[:1000]:
            raise DatoInvalido("El archivo no es un CSV de texto.")
        return _filas_csv(contenido)
    raise DatoInvalido("Sube la plantilla en formato .xlsx (Excel) o .csv.")


# ================================================================ validación

def _clave_nombre(nombre: str) -> str:
    t = unicodedata.normalize("NFD", nombre.lower())
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


def _grado(texto: str) -> int | None | str:
    """Número de grado, None si está vacío o el texto «invalido»."""
    if not texto:
        return None
    m = re.fullmatch(r"(\d{1,2})\s*(?:\.?\s*[°º])?", texto.strip())
    if not m or int(m.group(1)) not in GRADOS:
        return "invalido"
    return int(m.group(1))


def validar(filas: list[list[str]], nombres_del_curso: list[str]) -> dict:
    if not filas:
        raise DatoInvalido("El archivo está vacío.")
    encabezado = [_clave_nombre(c).replace(" ", "_") for c in (filas[0] + ["", ""])[:2]]
    if tuple(encabezado) != ENCABEZADOS:
        raise DatoInvalido("Los encabezados deben ser «nombre_completo» y «grado» (fila 1). "
                           "Descarga la plantilla y copia tus datos en ella.")
    datos = filas[1:]
    if len(datos) > MAX_FILAS:
        raise DatoInvalido(f"El archivo tiene más de {MAX_FILAS} filas. Divídelo en varios archivos.")

    en_curso = {_clave_nombre(n) for n in nombres_del_curso}
    vistos: set[str] = set()
    validas, omitidas, vacias, ejemplos = [], [], 0, 0
    for i, fila in enumerate(datos, start=2):
        nombre, grado_txt = (fila + ["", ""])[:2]
        if not nombre and not grado_txt:
            vacias += 1
            continue
        clave = _clave_nombre(nombre)
        if not nombre:
            omitidas.append({"fila": i, "nombre": None, "motivo": "Falta el nombre del estudiante."})
        elif "ejemplo" in clave.split():
            ejemplos += 1
            omitidas.append({"fila": i, "nombre": nombre, "motivo": "Es una fila de ejemplo de la plantilla: bórrala."})
        elif len(nombre) > 80 or not re.search(r"[^\W\d_]", nombre):
            omitidas.append({"fila": i, "nombre": nombre[:80], "motivo": "El nombre no es válido (máximo 80 caracteres, con letras)."})
        elif (grado := _grado(grado_txt)) == "invalido":
            omitidas.append({"fila": i, "nombre": nombre, "motivo": f"El grado «{grado_txt}» no es válido: usa un número de 3 a 11 o déjalo vacío."})
        elif clave in vistos:
            omitidas.append({"fila": i, "nombre": nombre, "motivo": "Está repetido en el archivo."})
        elif clave in en_curso:
            omitidas.append({"fila": i, "nombre": nombre, "motivo": "Ya está en este curso."})
        else:
            vistos.add(clave)
            validas.append({"fila": i, "nombre": nombre, "grado": grado})

    avisos = []
    if ejemplos:
        avisos.append(f"Dejaste {ejemplos} fila(s) de ejemplo de la plantilla: no se cargarán. Bórralas la próxima vez.")
    if vacias:
        avisos.append(f"Se ignoraron {vacias} fila(s) vacía(s).")
    if not validas:
        avisos.append("No hay estudiantes nuevos para cargar.")
    return {"validas": validas, "omitidas": omitidas, "avisos": avisos}


# ================================================================ carga

async def cargar(conn: AsyncConnection, profesor_id: int, curso_id: int, nombre_archivo: str,
                 contenido: bytes, confirmar: bool) -> dict:
    await cursos_service.obtener_curso(conn, profesor_id, curso_id)       # 404 si el curso no es suyo
    filas = leer_archivo(nombre_archivo, contenido)
    nombres = [f["nombre"] for f in await varios(conn, SQL_NOMBRES_DEL_CURSO, {"curso": curso_id, "profesor": profesor_id})]
    resultado = validar(filas, nombres) | {"creados": 0, "credenciales": []}
    if not confirmar:
        return resultado
    if not resultado["validas"]:
        raise DatoInvalido("No hay estudiantes nuevos para cargar.")
    # Todo o nada: si algo falla a mitad, la base deshace los estudiantes y cuentas ya creados
    async with conn.transaction():
        for f in resultado["validas"]:
            nuevo = await cursos_service.crear_estudiante(conn, profesor_id, curso_id, f["nombre"], f["grado"])
            resultado["credenciales"].append(await estudiantes_service.crear_cuenta(conn, profesor_id, nuevo["id"]))
    resultado["creados"] = len(resultado["credenciales"])
    return resultado
