"""Carga masiva de estudiantes (Fase 3): plantilla, lectura, validación y carga."""

import asyncio
import csv
import io

import pytest
from openpyxl import Workbook, load_workbook

from app.core.errores import DatoInvalido, NoEncontrado
from app.services import carga_estudiantes as carga, cursos_service, estudiantes_service
from tests.conftest import ConexionFalsa, cabeceras


def _xlsx(filas) -> bytes:
    libro = Workbook()
    for f in filas:
        libro.active.append(f)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _csv(filas, sep=";", bom=True, codificacion="utf-8") -> bytes:
    s = io.StringIO()
    csv.writer(s, delimiter=sep, lineterminator="\r\n").writerows(filas)
    return (("﻿" if bom else "") + s.getvalue()).encode(codificacion)


ENC = ["nombre_completo", "grado"]


# ---------------------------------------------------------------- plantilla

def test_plantilla_xlsx_con_negrita_ejemplos_e_instrucciones():
    libro = load_workbook(io.BytesIO(carga.plantilla_xlsx()))
    assert libro.sheetnames == ["Estudiantes", "Instrucciones"]
    hoja = libro["Estudiantes"]
    assert [c.value for c in hoja[1]] == ENC and all(c.font.bold for c in hoja[1])
    assert hoja.max_row == 4 and all("Ejemplo" in hoja.cell(r, 1).value for r in (2, 3, 4))
    assert hoja.column_dimensions["A"].width >= 30
    assert "BORRA las filas de ejemplo" in " ".join(str(c.value) for c in libro["Instrucciones"]["A"])


def test_plantilla_csv_utf8_con_bom_y_punto_y_coma():
    datos = carga.plantilla_csv()
    assert datos.startswith(b"\xef\xbb\xbf")
    texto = datos.decode("utf-8-sig")
    assert texto.splitlines()[0] == "nombre_completo;grado" and "Sofía" in texto


def test_la_plantilla_descargada_se_puede_cargar_y_avisa_de_los_ejemplos():
    for nombre, datos in (("p.xlsx", carga.plantilla_xlsx()), ("p.csv", carga.plantilla_csv())):
        r = carga.validar(carga.leer_archivo(nombre, datos), [])
        assert r["validas"] == [] and len(r["omitidas"]) == 3
        assert any("ejemplo" in a for a in r["avisos"])


# ---------------------------------------------------------------- lectura

@pytest.mark.parametrize("datos", [
    _csv([ENC, ["Ana Duque", "7"]], sep=";"),
    _csv([ENC, ["Ana Duque", "7"]], sep=",", bom=False),
    _csv([ENC, ["Ana Duque", "7"]], sep=";", bom=False, codificacion="cp1252"),
])
def test_csv_con_coma_o_punto_y_coma_con_o_sin_bom(datos):
    assert carga.leer_archivo("lista.csv", datos)[1] == ["Ana Duque", "7"]


def test_csv_en_windows_1252_conserva_tildes():
    datos = _csv([ENC, ["Sofía Núñez", "5"]], bom=False, codificacion="cp1252")
    assert carga.leer_archivo("lista.csv", datos)[1][0] == "Sofía Núñez"


def test_xlsx_con_numeros_y_espacios():
    filas = carga.leer_archivo("lista.xlsx", _xlsx([ENC, ["  Ana   Duque ", 7], ["Beto", 10.0]]))
    assert filas[1:] == [["Ana Duque", "7"], ["Beto", "10"]]


@pytest.mark.parametrize(("nombre", "datos", "mensaje"), [
    ("lista.pdf", b"%PDF", "xlsx"),
    ("lista.xlsx", b"no es un zip", "Excel"),
    ("lista.xlsx", b"PK\x03\x04basura", "Excel"),
    ("lista.csv", b"PK\x03\x04", "CSV"),
    ("lista.csv", b"x" * (carga.MAX_BYTES + 1), "1 MB"),
])
def test_archivos_invalidos(nombre, datos, mensaje):
    with pytest.raises(DatoInvalido, match=mensaje):
        carga.leer_archivo(nombre, datos)


# ---------------------------------------------------------------- validación

def test_validacion_fila_por_fila():
    filas = [ENC, ["Ana Duque", "7"], ["", ""], ["Beto Ríos", "15"], ["ana  DUQUE", "7"], ["Carla Paz", ""],
             ["Dani Gil", "10°"], ["", "8"], ["Ernesto Ya Estaba", "9"], ["Juan Pablo Ejemplo Gómez", "7"], ["123", "5"]]
    r = carga.validar(filas, ["Ernesto ya estaba"])
    assert [(v["fila"], v["nombre"], v["grado"]) for v in r["validas"]] == [
        (2, "Ana Duque", 7), (6, "Carla Paz", None), (7, "Dani Gil", 10)]
    motivos = {o["fila"]: o["motivo"] for o in r["omitidas"]}
    assert "grado «15»" in motivos[4] and "repetido" in motivos[5] and "Falta el nombre" in motivos[8]
    assert "Ya está en este curso" in motivos[9] and "ejemplo" in motivos[10] and "no es válido" in motivos[11]
    assert any("1 fila(s) vacía" in a for a in r["avisos"]) and any("ejemplo" in a for a in r["avisos"])


@pytest.mark.parametrize("enc", [["nombre", "grado"], ["grado", "nombre_completo"], []])
def test_encabezados_incorrectos(enc):
    with pytest.raises(DatoInvalido, match="encabezados"):
        carga.validar([enc, ["Ana", "7"]], [])


def test_encabezados_con_mayusculas_y_espacios_sirven():
    assert carga.validar([["Nombre Completo", " GRADO "], ["Ana Duque", "7"]], [])["validas"]


def test_maximo_500_filas():
    with pytest.raises(DatoInvalido, match="500"):
        carga.validar([ENC] + [[f"Estudiante {i}", "7"] for i in range(501)], [])


# ---------------------------------------------------------------- carga

def _con_falsos(monkeypatch, falla_en=None):
    creados = []

    async def curso(conn, profesor, curso_id):
        return {"id": curso_id}

    async def crear(conn, profesor, curso_id, nombre, grado):
        creados.append((nombre, grado))
        return {"id": len(creados)}

    async def cuenta(conn, profesor, estudiante):
        if estudiante == falla_en:
            raise RuntimeError("falla en la base")
        return {"estudiante_id": estudiante, "nombre": "x", "usuario": f"u{estudiante}", "clave_temporal": "rana-nube-47"}
    monkeypatch.setattr(cursos_service, "obtener_curso", curso)
    monkeypatch.setattr(cursos_service, "crear_estudiante", crear)
    monkeypatch.setattr(estudiantes_service, "crear_cuenta", cuenta)
    return creados


def test_vista_previa_no_guarda_nada(monkeypatch):
    creados = _con_falsos(monkeypatch)
    r = asyncio.run(carga.cargar(ConexionFalsa([]), 7, 5, "l.csv", _csv([ENC, ["Ana Duque", "7"]]), confirmar=False))
    assert len(r["validas"]) == 1 and r["creados"] == 0 and r["credenciales"] == [] and creados == []


def test_confirmar_crea_estudiantes_y_cuentas_en_una_transaccion(monkeypatch):
    creados = _con_falsos(monkeypatch)
    conn = ConexionFalsa([{"nombre": "Ya Estaba"}])
    datos = _xlsx([ENC, ["Ana Duque", 7], ["Ya Estaba", 7], ["Beto Ríos", None]])
    r = asyncio.run(carga.cargar(conn, 7, 5, "l.xlsx", datos, confirmar=True))
    assert creados == [("Ana Duque", 7), ("Beto Ríos", None)]
    assert r["creados"] == 2 and [c["usuario"] for c in r["credenciales"]] == ["u1", "u2"]
    assert conn.transacciones == ["confirmada"]


def test_si_algo_falla_se_deshace_todo(monkeypatch):
    _con_falsos(monkeypatch, falla_en=2)
    conn = ConexionFalsa([])
    with pytest.raises(RuntimeError):
        asyncio.run(carga.cargar(conn, 7, 5, "l.csv", _csv([ENC, ["Ana Duque", "7"], ["Beto Ríos", "8"]]), confirmar=True))
    assert conn.transacciones == ["deshecha"]


def test_confirmar_sin_filas_validas(monkeypatch):
    _con_falsos(monkeypatch)
    with pytest.raises(DatoInvalido, match="No hay estudiantes nuevos"):
        asyncio.run(carga.cargar(ConexionFalsa([]), 7, 5, "l.csv", carga.plantilla_csv(), confirmar=True))


def test_curso_ajeno_es_404():
    with pytest.raises(NoEncontrado):
        asyncio.run(carga.cargar(ConexionFalsa(None), 7, 5, "l.csv", b"", confirmar=False))


# ---------------------------------------------------------------- rutas

def test_rutas_de_plantilla(cliente, monkeypatch):
    async def curso(conn, profesor, curso_id):
        return {"id": curso_id}
    monkeypatch.setattr(cursos_service, "obtener_curso", curso)
    r = cliente.get("/cursos/5/estudiantes/plantilla?formato=csv", headers=cabeceras("profesor", 7))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="LENTE_plantilla_estudiantes.csv"' in r.headers["content-disposition"]
    r = cliente.get("/cursos/5/estudiantes/plantilla", headers=cabeceras("profesor", 7))
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats") and r.content.startswith(b"PK")
    assert cliente.get("/cursos/5/estudiantes/plantilla?formato=pdf", headers=cabeceras("profesor", 7)).status_code == 422


def test_ruta_de_carga_recibe_el_archivo(cliente, monkeypatch):
    _con_falsos(monkeypatch)
    r = cliente.post("/cursos/5/estudiantes/carga", headers=cabeceras("profesor", 7),
                     files={"archivo": ("lista.csv", _csv([ENC, ["Ana Duque", "7"]]), "text/csv")})
    assert r.status_code == 200 and r.json()["validas"][0]["nombre"] == "Ana Duque" and r.json()["creados"] == 0


def test_agregar_estudiante_crea_su_cuenta(monkeypatch):
    async def crear(conn, profesor, curso_id, nombre, grado):
        return {"id": 9}

    async def cuenta(conn, profesor, estudiante):
        return {"estudiante_id": 9, "nombre": "Ana", "usuario": "ana.duque", "clave_temporal": "rana-nube-47"}

    async def obtener(conn, profesor, estudiante):
        return {"id": 9, "nombre": "Ana", "usuario": "ana.duque"}
    monkeypatch.setattr(cursos_service, "crear_estudiante", crear)
    monkeypatch.setattr(estudiantes_service, "crear_cuenta", cuenta)
    monkeypatch.setattr(cursos_service, "obtener_estudiante", obtener)
    r = asyncio.run(estudiantes_service.agregar_con_cuenta(ConexionFalsa(), 7, 5, "Ana", 7))
    assert r["usuario"] == "ana.duque" and r["cuenta"]["clave_temporal"] == "rana-nube-47"


def test_cuentas_para_todos_los_que_no_tienen(monkeypatch):
    async def curso(conn, profesor, curso_id):
        return {"id": curso_id}

    async def cuenta(conn, profesor, estudiante):
        return {"estudiante_id": estudiante, "nombre": "x", "usuario": f"u{estudiante}", "clave_temporal": "c"}
    monkeypatch.setattr(cursos_service, "obtener_curso", curso)
    monkeypatch.setattr(estudiantes_service, "crear_cuenta", cuenta)
    conn = ConexionFalsa([{"id": 3}, {"id": 4}])
    r = asyncio.run(estudiantes_service.cuentas_para_todos(conn, 7, 5))
    assert [c["estudiante_id"] for c in r] == [3, 4] and conn.transacciones == ["confirmada"]
    assert "e.usuario_id IS NULL" in estudiantes_service.SQL_SIN_CUENTA_DEL_CURSO and "e.activo" in estudiantes_service.SQL_SIN_CUENTA_DEL_CURSO
