"""Exportar los resultados del curso a Excel o CSV (Fase 5)."""

import asyncio
import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.core.errores import DatoInvalido, NoEncontrado
from app.services import exportar_service as exp
from tests.conftest import ConexionFalsa, cabeceras

CURSO = {"id": 2, "nombre": "10°B", "institucion": "Colegio de Prueba", "anio": 2027, "profesor": "Profe Prueba"}
ESTUDIANTES = [
    {"id": 11, "nombre": "PRUEBA - Ana Duque", "grado": 10, "activo": True},
    {"id": 12, "nombre": "PRUEBA - Luis Mora", "grado": 10, "activo": True},
    {"id": 13, "nombre": "PRUEBA - Sara Gil", "grado": 10, "activo": True},      # sin actividades
    {"id": 14, "nombre": "PRUEBA - Retirado Sin Nada", "grado": 10, "activo": False},
]


def actividad(id_, estudiante, estado="terminada", estado_ia="lista", veredicto="coincide", macro="1.00",
              super_="0.75", micro="0.50", puntos=50, paso="resultado", grado=10, nivel="media", marcadas=3,
              preguntas=4, titulo="Vecinos y el parqueadero"):
    return {
        "id": id_, "estudiante_id": estudiante, "grado": grado, "nivel_escolar": nivel, "titulo": titulo,
        "numero": 1, "estado": estado, "paso": paso,
        "iniciada": datetime(2027, 3, 10, 8, 0), "terminada": datetime(2027, 3, 10, 8, 25) if estado == "terminada"
        else None, "minutos": Decimal("25.0") if estado == "terminada" else None,
        "estado_ia": estado_ia, "veredicto_ia": veredicto if estado_ia == "lista" else None,
        "resultado_macro": Decimal(macro) if macro is not None else None,
        "segundos_ia": Decimal("12.3"), "preguntas": preguntas, "aciertos": 3 if preguntas else 0,
        "resultado_super": Decimal(super_) if super_ is not None else None,
        "marcadas": marcadas, "esperadas": 4, "acertadas": 2, "neutras": 1, "tipos_correctos": 1,
        "resultado_micro": Decimal(micro) if micro is not None else None, "puntos_ganados": puntos,
    }


ACTIVIDADES = [
    actividad(1, 11),
    # La IA falló: sin revisar, sin resultado de macro
    actividad(2, 12, estado_ia="fallida", veredicto=None, macro=None, puntos=30),
    # En curso, se quedó en organización
    actividad(3, 12, estado="en_curso", estado_ia="lista", veredicto="coincide_en_parte", macro=None,
              super_=None, micro=None, puntos=0, paso="super", marcadas=0, preguntas=0),
]


def exportar(formato="xlsx", identificar="nombre", actividades=ACTIVIDADES, desde=None, hasta=None,
             incompletas=True):
    conn = ConexionFalsa(CURSO, ESTUDIANTES, actividades)
    contenido, archivo = asyncio.run(exp.exportar(conn, 7, 2, formato, identificar, desde, hasta, incompletas))
    return contenido, archivo, conn


def libro(**kw):
    contenido, _, _ = exportar(**kw)
    return load_workbook(io.BytesIO(contenido))


def todo_el_texto(wb) -> str:
    return " ".join(str(c.value) for h in wb.worksheets for fila in h.iter_rows() for c in fila
                    if c.value is not None)


# ---------------------------------------------------------------- Excel

def test_xlsx_trae_las_4_hojas_con_logo_y_encabezados():
    wb = libro()
    assert wb.sheetnames == ["Resumen", "Actividades", "Por estudiante", "Diccionario"]
    assert len(wb["Resumen"]._images) == 1                       # logo arriba a la izquierda
    assert wb["Resumen"]._images[0].anchor._from.col == 0
    assert wb["Resumen"]["B2"].value == "Resultados de LENTE"
    act = wb["Actividades"]
    assert tuple(c.value for c in act[1]) == exp.ENCABEZADOS
    assert act[1][0].font.bold and act[1][0].fill.fgColor.rgb.endswith(exp.COBALTO)
    assert act.freeze_panes == "A2" and act.auto_filter.ref.startswith("A1:")
    assert act.max_row == 4                                       # encabezado + 3 actividades
    # Porcentajes y fechas con formato
    col = {c.value: c.column for c in act[1]}
    assert act.cell(row=2, column=col["macro_resultado"]).number_format == "0%"
    assert act.cell(row=2, column=col["iniciada"]).number_format == "yyyy-mm-dd hh:mm"
    dicc = [c.value for c in wb["Diccionario"]["A"]]
    assert all(c in dicc for c in exp.ENCABEZADOS)


def test_resumen_con_curso_filtros_y_promedios():
    wb = libro(desde=date(2027, 3, 1), hasta=date(2027, 3, 31))
    pares = {f[1].value: f[2].value for f in wb["Resumen"].iter_rows(min_row=6) if f[1].value}
    assert pares["Curso"] == "10°B" and pares["Colegio"] == "Colegio de Prueba" and pares["Año"] == 2027
    assert pares["Fechas de inicio"] == "2027-03-01 a 2027-03-31"
    assert pares["Estudiantes activos"] == 3
    assert pares["Participaron (al menos una actividad terminada)"] == 2
    assert pares["Participación"] == pytest.approx(0.67)
    assert pares["Terminadas"] == 2 and pares["En curso"] == 1


def test_idea_sin_revisar_no_baja_el_promedio():
    datos = exp.armar(CURSO, ESTUDIANTES, ACTIVIDADES, "nombre")
    sin_revisar = datos["filas"][1]
    assert sin_revisar["macro_revision_ia"] == "sin revisar"
    assert sin_revisar["macro_resultado"] is None and sin_revisar["macro_veredicto"] is None
    # Solo cuenta la idea revisada (1.0); la sin revisar no es «por mejorar» (0)
    assert datos["resumen"]["promedio_macro"] == 1.0
    assert datos["resumen"]["ideas_sin_revisar"] == 1
    luis = next(e for e in datos["por_estudiante"] if e["estudiante"] == "PRUEBA - Luis Mora")
    assert luis["promedio_macro"] is None and luis["ideas_sin_revisar"] == 1


def test_actividad_en_curso_muestra_paso_y_deja_vacio_lo_que_no_hizo():
    f = exp.armar(CURSO, ESTUDIANTES, ACTIVIDADES, "nombre")["filas"][2]
    assert f["estado"] == "en curso" and f["paso_donde_quedo"] == "2. Organización"
    assert f["macro_resultado"] == 0.5                       # deducido del veredicto
    assert f["super_preguntas"] is None and f["micro_acertadas"] is None and f["terminada"] is None


def test_tipos_correctos_solo_en_secundaria_y_media():
    primaria = actividad(4, 11, grado=4, nivel="primaria")
    filas = exp.armar(CURSO, ESTUDIANTES, [ACTIVIDADES[0], primaria], "nombre")["filas"]
    assert filas[0]["micro_tipos_correctos"] == 1 and filas[1]["micro_tipos_correctos"] is None


def test_por_estudiante_incluye_activos_sin_actividades_y_omite_retirados_sin_nada():
    pe = exp.armar(CURSO, ESTUDIANTES, ACTIVIDADES, "nombre")["por_estudiante"]
    nombres = [e["estudiante"] for e in pe]
    assert "PRUEBA - Sara Gil" in nombres and "PRUEBA - Retirado Sin Nada" not in nombres
    sara = pe[nombres.index("PRUEBA - Sara Gil")]
    assert sara["actividades_terminadas"] == 0 and sara["ultima_actividad"] is None


def test_sin_logo_el_archivo_sale_igual(monkeypatch, tmp_path):
    monkeypatch.setattr(exp, "LOGO", tmp_path / "no-existe.png")
    wb = libro()
    assert wb["Resumen"]._images == [] and wb["Resumen"]["A2"].value == "LENTE"
    assert wb.sheetnames == ["Resumen", "Actividades", "Por estudiante", "Diccionario"]


def test_el_logo_existe_en_el_repositorio():
    from PIL import Image
    with Image.open(exp.LOGO) as img:
        assert img.size == (300, 300) and img.mode == "RGBA"


# ---------------------------------------------------------------- privacidad

def test_con_codigo_no_aparece_ningun_nombre():
    wb = libro(identificar="codigo")
    texto = todo_el_texto(wb)
    for e in ESTUDIANTES:
        assert e["nombre"] not in texto
    assert "PRUEBA" not in texto
    col = [c.value for c in wb["Actividades"]["A"]][1:]
    assert col == ["E01", "E02", "E02"]
    pe = [c.value for c in wb["Por estudiante"]["A"]][1:]
    assert pe == ["E01", "E02", "E03"]                    # el retirado (E04) sin nada no sale

    contenido, _, _ = exportar(formato="csv", identificar="codigo")
    assert "PRUEBA" not in contenido.decode("utf-8-sig")


def test_el_codigo_es_estable_aunque_cambie_el_filtro():
    """El código sale del orden de registro en el curso, no de quién aparece en el archivo."""
    solo_luis = exp.armar(CURSO, ESTUDIANTES, [ACTIVIDADES[1]], "codigo")["filas"]
    assert solo_luis[0]["estudiante"] == "E02"
    assert exp.codigo(105) == "E105"


# ---------------------------------------------------------------- CSV

def test_csv_con_bom_punto_y_coma_y_coma_decimal():
    contenido, archivo, _ = exportar(formato="csv")
    assert contenido.startswith(b"\xef\xbb\xbf")
    lineas = contenido.decode("utf-8-sig").splitlines()
    assert lineas[0].split(";") == list(exp.ENCABEZADOS)
    fila = dict(zip(exp.ENCABEZADOS, lineas[1].split(";")))
    assert fila["super_resultado"] == "0,75" and fila["iniciada"] == "2027-03-10 08:00"
    assert archivo.endswith(".csv")


def test_csv_neutraliza_formulas():
    peligrosa = actividad(5, 11, titulo="=1+2")
    contenido, _, _ = exportar(formato="csv", actividades=[peligrosa])
    texto = contenido.decode("utf-8-sig")
    assert ";'=1+2;" in texto and ";=1+2;" not in texto


# ---------------------------------------------------------------- consulta, filtros y errores

def test_filtros_llegan_a_la_consulta_y_aislan_por_profesor():
    _, _, conn = exportar(desde=date(2027, 3, 1), hasta=date(2027, 3, 31), incompletas=False)
    assert len(conn.consultas) == 3                       # sin una consulta por estudiante
    sql, params = conn.consultas[2]
    assert sql == exp.SQL_ACTIVIDADES_EXPORTAR
    assert params == {"curso": 2, "profesor": 7, "desde": date(2027, 3, 1), "hasta": date(2027, 3, 31),
                      "incompletas": False}
    for sql, params in conn.consultas:
        assert "profesor_id = %(profesor)s" in sql and params["profesor"] == 7
    assert "a.estado = 'terminada'" in exp.SQL_ACTIVIDADES_EXPORTAR
    assert "AT TIME ZONE 'America/Bogota')::date >= %(desde)s" in exp.SQL_ACTIVIDADES_EXPORTAR


def test_curso_de_otro_profesor_es_404():
    with pytest.raises(NoEncontrado):
        asyncio.run(exp.exportar(ConexionFalsa(None), 7, 99, "xlsx", "nombre", None, None, False))


def test_fechas_al_reves_es_422():
    with pytest.raises(DatoInvalido):
        asyncio.run(exp.exportar(ConexionFalsa(), 7, 2, "xlsx", "nombre", date(2027, 4, 1), date(2027, 3, 1),
                                 False))


def test_nombre_del_archivo():
    assert exp.nombre_archivo("10°B", date(2027, 3, 10), "xlsx") == "LENTE_resultados_10B_2027-03-10.xlsx"
    assert exp.nombre_archivo("Décimo 2027", date(2027, 3, 10), "csv") == "LENTE_resultados_Decimo_2027_2027-03-10.csv"


def test_registra_quien_exporta_sin_los_datos(caplog):
    with caplog.at_level("INFO", logger="lente.api"):
        exportar(identificar="nombre")
    registro = " ".join(r.getMessage() for r in caplog.records)
    assert "Exportación de resultados: profesor 7, curso 2, xlsx, por nombre, 3 actividades" in registro
    assert "PRUEBA" not in registro


# ---------------------------------------------------------------- ruta

def test_ruta_descarga_xlsx(cliente, monkeypatch):
    llamadas = []

    async def falso(conn, profesor, curso, formato, identificar, desde, hasta, incompletas):
        llamadas.append((profesor, curso, formato, identificar, desde, hasta, incompletas))
        return b"PK-contenido", "LENTE_resultados_10B_2027-03-10.xlsx"

    monkeypatch.setattr(exp, "exportar", falso)
    r = cliente.get("/cursos/2/resultados/exportar?formato=xlsx&identificar=codigo&desde=2027-03-01"
                    "&incluir_incompletas=true", headers=cabeceras("profesor", 7))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="LENTE_resultados_10B_2027-03-10.xlsx"' in r.headers["content-disposition"]
    assert llamadas == [(7, 2, "xlsx", "codigo", date(2027, 3, 1), None, True)]


def test_ruta_valores_por_defecto_y_csv(cliente, monkeypatch):
    llamadas = []

    async def falso(conn, *args):
        llamadas.append(args)
        return b"\xef\xbb\xbfa;b", "x.csv"

    monkeypatch.setattr(exp, "exportar", falso)
    r = cliente.get("/cursos/2/resultados/exportar?formato=csv", headers=cabeceras("profesor", 7))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert llamadas == [(7, 2, "csv", "nombre", None, None, False)]


def test_ruta_rechaza_formato_o_identificacion_invalidos(cliente):
    for consulta in ("formato=pdf", "identificar=documento", "desde=ayer"):
        r = cliente.get(f"/cursos/2/resultados/exportar?{consulta}", headers=cabeceras("profesor", 7))
        assert r.status_code == 422, consulta


def test_estudiante_recibe_403(cliente):
    r = cliente.get("/cursos/2/resultados/exportar", headers=cabeceras("estudiante", 11))
    assert r.status_code == 403


def test_otro_profesor_recibe_404(cliente, monkeypatch):
    async def ajeno(conn, *args):
        raise NoEncontrado("Curso no encontrado")

    monkeypatch.setattr(exp, "exportar", ajeno)
    r = cliente.get("/cursos/2/resultados/exportar", headers=cabeceras("profesor", 8))
    assert r.status_code == 404
