"""Cuentas de estudiantes, Fase 1 (migración 003): sesión, permisos y cuentas.

Sin PostgreSQL: el login y las cuentas se prueban con ConexionFalsa, y los permisos
recorriendo TODAS las rutas de la API con un token de estudiante.
"""

import asyncio
import re

import jwt
import pytest

from app.core import deps
from app.core.config import get_settings
from app.core.errores import Conflicto, NoEncontrado
from app.core.security import crear_token, usuario_actual
from app.main import app
from app.schemas.auth import UsuarioSesion
from app.services import auth_service, cursos_service, estudiantes_service
from tests.conftest import ConexionFalsa

ESTUDIANTE = UsuarioSesion(id=50, rol="estudiante", nombre="Ana Duque", estudiante_id=9)


def _token(u: UsuarioSesion) -> dict:
    return {"Authorization": f"Bearer {crear_token(u)}"}


def _decodificar(token: str) -> dict:
    s = get_settings()
    return jwt.decode(token, s.jwt_secreto, algorithms=[s.jwt_algoritmo])


# ---------------------------------------------------------------- inicio de sesión

def test_login_de_estudiante_trae_su_estudiante_id():
    fila = {"id": 50, "rol": "estudiante", "nombre": "Ana Duque", "debe_cambiar_clave": False, "estudiante_id": 9}
    u = asyncio.run(auth_service.iniciar_sesion(ConexionFalsa(fila), "ana.duque", "rana-nube-47"))
    assert u == ESTUDIANTE


def test_login_de_profesor_sigue_igual():
    fila = {"id": 7, "rol": "profesor", "nombre": "Profe", "debe_cambiar_clave": False, "estudiante_id": None}
    u = asyncio.run(auth_service.iniciar_sesion(ConexionFalsa(fila), "profe", "x"))
    assert u.rol == "profesor" and u.estudiante_id is None


def test_login_incorrecto_da_el_mismo_mensaje_para_todos(cliente, monkeypatch):
    async def nadie(*a):
        return None
    monkeypatch.setattr(auth_service, "iniciar_sesion", nadie)
    r = cliente.post("/auth/login", json={"usuario": "ana.duque", "clave": "mala"})
    assert r.status_code == 401 and r.json()["detail"] == "Usuario o clave incorrectos"


def test_login_correcto_de_estudiante_devuelve_token(cliente, monkeypatch):
    async def ok(*a):
        return ESTUDIANTE
    monkeypatch.setattr(auth_service, "iniciar_sesion", ok)
    r = cliente.post("/auth/login", json={"usuario": "ana.duque", "clave": "rana-nube-47"})
    assert r.status_code == 200
    assert r.json()["usuario"] == ESTUDIANTE.model_dump()
    assert _decodificar(r.json()["access_token"])["estudiante_id"] == 9


# ---------------------------------------------------------------- token

def test_token_de_estudiante_dura_dos_horas_y_el_del_profesor_ocho():
    s = get_settings()
    est = _decodificar(crear_token(ESTUDIANTE))
    prof = _decodificar(crear_token(UsuarioSesion(id=7, rol="profesor", nombre="P")))
    assert est["exp"] - est["iat"] == s.jwt_minutos_estudiante * 60 == 7200
    assert prof["exp"] - prof["iat"] == s.jwt_minutos * 60
    assert "estudiante_id" not in prof


def test_el_token_se_lee_con_su_estudiante_id():
    from fastapi.security import HTTPAuthorizationCredentials
    cred = HTTPAuthorizationCredentials(scheme="Bearer", credentials=crear_token(ESTUDIANTE))
    assert usuario_actual(cred) == ESTUDIANTE


# ---------------------------------------------------------------- dependencia Estudiante

def test_estudiante_activo_pasa():
    conn = ConexionFalsa({"id": 9})
    assert asyncio.run(deps.estudiante_actual(ESTUDIANTE, conn)) == ESTUDIANTE
    sql, params = conn.consultas[0]
    assert sql == estudiantes_service.SQL_ESTUDIANTE_ACTIVO and params == {"usuario": 50, "estudiante": 9}


def test_estudiante_retirado_pierde_el_acceso_aunque_el_token_no_haya_vencido():
    with pytest.raises(deps.HTTPException) as e:
        asyncio.run(deps.estudiante_actual(ESTUDIANTE, ConexionFalsa(None)))
    assert e.value.status_code == 401


@pytest.mark.parametrize("u", [UsuarioSesion(id=7, rol="profesor", nombre="P"),
                               UsuarioSesion(id=1, rol="administrador", nombre="A"),
                               UsuarioSesion(id=50, rol="estudiante", nombre="Sin id")])
def test_otros_roles_no_pasan_por_la_dependencia_de_estudiante(u):
    with pytest.raises(deps.HTTPException) as e:
        asyncio.run(deps.estudiante_actual(u, ConexionFalsa({"id": 9})))
    assert e.value.status_code == 403


# ---------------------------------------------------------------- permisos en TODAS las rutas

ABIERTAS = {("POST", "/auth/login"), ("GET", "/auth/yo"), ("POST", "/auth/cambiar-clave"),
            ("GET", "/salud"), ("GET", "/"),
            # Imágenes de la teoría: el estudiante las ve en <img>, que no envía el token.
            # El nombre es aleatorio (128 bits) y no se puede adivinar.
            ("GET", "/imagenes/{nombre}")}
# Desde el contrato OpenAPI: en FastAPI 0.163 los routers incluidos no aparecen uno a uno en app.routes
# Fase 2: el estudiante con su cuenta usa sus actividades y su perfil (con control de dueño,
# probado en test_estudiante_actividades.py); todo lo demás le está prohibido.
DEL_ESTUDIANTE = ("/actividades", "/estudiantes/yo")
RUTAS = sorted({(m.upper(), ruta) for ruta, ops in app.openapi()["paths"].items() for m in ops
                if not ruta.startswith(DEL_ESTUDIANTE)} - ABIERTAS)


def test_el_inventario_cubre_las_rutas_de_profesor_y_administrador():
    assert len(RUTAS) >= 50


@pytest.mark.parametrize(("metodo", "ruta"), RUTAS, ids=[f"{m} {r}" for m, r in RUTAS])
def test_un_estudiante_no_entra_a_rutas_de_profesor_ni_de_administrador(cliente, metodo, ruta):
    url = re.sub(r"\{[^}]+\}", "1", ruta)
    r = cliente.request(metodo, url, headers=_token(ESTUDIANTE), json={} if metodo in ("POST", "PUT", "PATCH") else None)
    assert r.status_code == 403, (metodo, ruta, r.status_code, r.text[:200])


# ---------------------------------------------------------------- cuentas (profesor)

def test_usuario_corto_para_que_un_nino_lo_escriba():
    assert estudiantes_service.proponer_usuario_estudiante("Ana María Duque Pérez") == "ana.duque"
    assert estudiantes_service.proponer_usuario_estudiante("Juan Pérez") == "juan.perez"
    assert estudiantes_service.proponer_usuario_estudiante("Sofía") == "sofia"
    assert estudiantes_service.proponer_usuario_estudiante("Al") == "al.est"
    for nombre in ("María José Ñañez Gómez", "  Valentina   Ríos  ", "Paula"):
        assert re.fullmatch(r"[a-z0-9._-]{3,40}", estudiantes_service.proponer_usuario_estudiante(nombre))


def test_clave_temporal_facil_de_leer():
    for _ in range(200):
        clave = estudiantes_service.generar_clave_estudiante()
        a, b, n = clave.split("-")
        assert a != b and a.isalpha() and b.isalpha() and len(n) == 2
        assert not set(n) & {"0", "1"} and len(clave) >= 8


def test_crear_cuenta_muestra_la_clave_una_vez_y_no_obliga_a_cambiarla():
    conn = ConexionFalsa({"id": 9, "nombre": "Ana María Duque Pérez", "activo": True, "usuario_id": None, "usuario": None},
                         [],                       # nadie usa «ana.duque»
                         {"usuario_id": 50})       # lente.crear_cuenta_estudiante
    cuenta = asyncio.run(estudiantes_service.crear_cuenta(conn, 7, 9))
    assert cuenta["usuario"] == "ana.duque" and cuenta["estudiante_id"] == 9
    sql = [s for s, _ in conn.consultas]
    assert sql[0] == estudiantes_service.SQL_CUENTA_DE_ESTUDIANTE and conn.consultas[0][1] == {"id": 9, "profesor": 7}
    assert sql[2] == estudiantes_service.SQL_CREAR_CUENTA
    assert conn.consultas[2][1]["clave"] == cuenta["clave_temporal"]
    assert sql[3] == estudiantes_service.SQL_SIN_CAMBIO_OBLIGATORIO and conn.consultas[3][1] == {"usuario": 50}


def test_crear_cuenta_de_estudiante_ajeno_es_404_y_repetida_es_409():
    with pytest.raises(NoEncontrado):
        asyncio.run(estudiantes_service.crear_cuenta(ConexionFalsa(None), 7, 9))
    ya = {"id": 9, "nombre": "Ana", "activo": True, "usuario_id": 50, "usuario": "ana"}
    with pytest.raises(Conflicto):
        asyncio.run(estudiantes_service.crear_cuenta(ConexionFalsa(ya), 7, 9))


def test_restablecer_clave_desbloquea_y_da_clave_nueva():
    conn = ConexionFalsa({"id": 9, "nombre": "Ana", "activo": True, "usuario_id": 50, "usuario": "ana.duque"},
                         {"usuario": "ana.duque"})
    cuenta = asyncio.run(estudiantes_service.restablecer_clave(conn, 7, 9))
    sql, params = conn.consultas[1]
    assert sql == estudiantes_service.SQL_RESTABLECER_CLAVE and "intentos_fallidos = 0" in sql
    assert params == {"id": 9, "profesor": 7, "clave": cuenta["clave_temporal"]}


def test_restablecer_sin_cuenta_es_409():
    sin = {"id": 9, "nombre": "Ana", "activo": True, "usuario_id": None, "usuario": None}
    with pytest.raises(Conflicto):
        asyncio.run(estudiantes_service.restablecer_clave(ConexionFalsa(sin), 7, 9))


def test_rutas_de_cuenta_son_del_profesor(cliente, monkeypatch):
    from tests.conftest import cabeceras

    async def falsa(conn, profesor, estudiante):
        return {"estudiante_id": estudiante, "nombre": "Ana", "usuario": "ana.duque", "clave_temporal": "rana-nube-47"}
    monkeypatch.setattr(estudiantes_service, "crear_cuenta", falsa)
    monkeypatch.setattr(estudiantes_service, "restablecer_clave", falsa)
    assert cliente.post("/estudiantes/9/cuenta", headers=cabeceras("profesor", 7)).status_code == 201
    assert cliente.post("/estudiantes/9/clave", headers=cabeceras("profesor", 7)).json()["usuario"] == "ana.duque"
    assert cliente.post("/estudiantes/9/cuenta", headers=_token(ESTUDIANTE)).status_code == 403


# ---------------------------------------------------------------- nombre de la cuenta

def test_al_corregir_el_nombre_tambien_cambia_el_de_su_cuenta():
    sql = cursos_service.SQL_ACTUALIZAR_ESTUDIANTE
    assert "UPDATE lente.usuarios" in sql and "editado.usuario_id" in sql
