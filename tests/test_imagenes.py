"""Imágenes de la teoría de los momentos (migración 008): opcionales, comprimidas y sin datos ocultos."""

import asyncio
import base64
import io
import pathlib

import pglast
import pytest
from PIL import Image

from app.core.errores import Conflicto, DatoInvalido
from app.services import imagenes_service as svc
from tests.conftest import ConexionFalsa, cabeceras

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ESQUEMA = (RAIZ / "db" / "schema.sql").read_text(encoding="utf-8")
M008 = (RAIZ / "db" / "migraciones" / "008_imagenes.sql").read_text(encoding="utf-8")


def correr(coro):
    return asyncio.run(coro)


def imagen(formato="JPEG", tam=(3000, 2000), modo="RGB", exif=False) -> bytes:
    im = Image.new(modo, tam, (200, 30, 30, 128) if modo == "RGBA" else (200, 30, 30))
    b = io.BytesIO()
    if exif:
        datos = Image.Exif()
        datos[0x010F] = "Camara de prueba"            # fabricante
        im.save(b, formato, exif=datos)
    else:
        im.save(b, formato)
    return b.getvalue()


def test_comprime_a_jpg_de_1600_y_quita_los_datos_ocultos():
    jpg, ancho, alto = svc.procesar(imagen(exif=True))
    assert (ancho, alto) == (1600, 1067)
    with Image.open(io.BytesIO(jpg)) as im:
        assert im.format == "JPEG" and not im.getexif()


def test_png_con_transparencia_queda_con_fondo_blanco():
    jpg, _, _ = svc.procesar(imagen("PNG", (100, 100), "RGBA"))
    with Image.open(io.BytesIO(jpg)) as im:
        assert im.mode == "RGB"


def test_una_imagen_pequena_no_se_agranda():
    assert svc.procesar(imagen(tam=(400, 300)))[1:] == (400, 300)


@pytest.mark.parametrize("crudo", [b"esto no es una imagen", imagen("GIF", (50, 50))])
def test_rechaza_lo_que_no_es_jpg_png_o_webp(crudo):
    with pytest.raises(DatoInvalido, match="HEIC"):
        svc.procesar(crudo)


def test_acepta_base64_con_el_prefijo_del_navegador_y_rechaza_basura():
    crudo = imagen(tam=(10, 10))
    texto = base64.b64encode(crudo).decode()
    assert svc.decodificar(texto) == crudo == svc.decodificar("data:image/jpeg;base64," + texto)
    with pytest.raises(DatoInvalido):
        svc.decodificar("no-es-base64!!")


def test_subir_guarda_con_nombre_aleatorio_y_devuelve_la_ruta():
    conn = ConexionFalsa({"n": 0}, {"nombre": "a" * 32 + ".jpg", "ancho": 10, "alto": 10, "bytes": 600})
    r = correr(svc.subir(conn, 7, base64.b64encode(imagen(tam=(10, 10))).decode()))
    assert r["ruta"] == "/imagenes/subidas/" + "a" * 32 + ".jpg"
    params = conn.consultas[1][1]
    assert params["profesor"] == 7 and len(params["nombre"]) == 36 and params["nombre"].endswith(".jpg")


def test_tiene_un_maximo_por_profesor():
    conn = ConexionFalsa({"n": svc.POR_PROFESOR})
    with pytest.raises(Conflicto):
        correr(svc.subir(conn, 7, base64.b64encode(imagen(tam=(10, 10))).decode()))


def test_migracion_008_igual_al_esquema_y_solo_agrega():
    assert "CREATE TABLE imagenes (" in ESQUEMA and "CREATE TABLE IF NOT EXISTS imagenes (" in M008
    assert "BEGIN;" in M008 and "COMMIT;" in M008
    assert "DROP " not in M008 and "DELETE FROM" not in M008.upper()
    assert "GRANT SELECT, INSERT ON imagenes TO lente_app" in M008
    pglast.parse_sql(M008.replace("\\set ON_ERROR_STOP on", ""))


def test_solo_el_profesor_sube(cliente):
    r = cliente.post("/momentos/imagenes", json={"datos_base64": "x" * 20}, headers=cabeceras("estudiante", 4))
    assert r.status_code == 403


def test_ver_rechaza_nombres_que_no_son_de_lente(cliente):
    assert cliente.get("/imagenes/..%2Fetc%2Fpasswd").status_code == 404
    assert cliente.get("/imagenes/hola.png").status_code == 404


def test_ver_devuelve_jpg_con_cache_larga(cliente, monkeypatch):
    async def falso(conn, nombre):
        return b"\xff\xd8jpg"

    monkeypatch.setattr(svc, "leer", falso)
    r = cliente.get("/imagenes/" + "b" * 32 + ".jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert "immutable" in r.headers["cache-control"] and r.content == b"\xff\xd8jpg"
