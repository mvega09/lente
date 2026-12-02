"""Cuentas de estudiantes, Fase 2: el estudiante hace SUS actividades con su cuenta.

Reglas: solo llega a las suyas (404 para las demás), una vez por texto y en orden fijo,
y el modo aula del profesor sigue igual.
"""

import asyncio
from datetime import datetime, timezone

import pytest

from app.core import deps
from app.core.errores import Conflicto, NoEncontrado
from app.core.security import crear_token
from app.schemas.auth import Actor, UsuarioSesion
from app.services import actividades_service as act
from app.services import estudiantes_service as est
from tests.conftest import ConexionFalsa, cabeceras

ESTUDIANTE = UsuarioSesion(id=50, rol="estudiante", nombre="Ana Duque", estudiante_id=9)
TOKEN = {"Authorization": f"Bearer {crear_token(ESTUDIANTE)}"}
AHORA = datetime(2027, 3, 1, 8, tzinfo=timezone.utc)


# ---------------------------------------------------------------- dueño de la actividad

def test_cada_consulta_acepta_al_profesor_o_al_estudiante_propio():
    for sql in (act.SQL_ACTIVIDAD, act.SQL_EN_CURSO, act.SQL_ABRIR, act.SQL_MACRO):
        assert "(c.profesor_id = %(profesor)s::bigint OR s.id = %(propio)s::bigint)" in sql


def test_profesor_y_estudiante_mandan_parametros_distintos():
    assert act._dueno(7) == {"profesor": 7, "propio": None}
    assert act._dueno(Actor(profesor_id=7)) == {"profesor": 7, "propio": None}
    assert act._dueno(Actor(estudiante_id=9)) == {"profesor": None, "propio": 9}


def test_un_profesor_no_abre_actividades_a_estudiantes_ajenos():
    # «estudiante» (a quién se le abre) y «propio» (el de la sesión) son parámetros distintos:
    # el profesor nunca manda «propio», así que solo cuenta que el curso sea suyo.
    conn = ConexionFalsa(None, None)
    with pytest.raises(NoEncontrado):
        asyncio.run(act.abrir(conn, 7, 99, 3))
    assert conn.consultas[0][1] == {"texto": 3, "estudiante": 99, "profesor": 7, "propio": None}


def test_el_estudiante_solo_ve_sus_actividades():
    conn = ConexionFalsa(None)
    with pytest.raises(NoEncontrado):
        asyncio.run(act.ver(conn, Actor(estudiante_id=9), 123))
    assert conn.consultas[0][1] == {"actividad": 123, "profesor": None, "propio": 9}


def test_actor_segun_el_rol():
    assert asyncio.run(deps.actor_actividad(ESTUDIANTE, ConexionFalsa({"id": 9}))) == Actor(estudiante_id=9)
    profe = UsuarioSesion(id=7, rol="profesor", nombre="P")
    assert asyncio.run(deps.actor_actividad(profe, ConexionFalsa())) == Actor(profesor_id=7)


# ---------------------------------------------------------------- mis actividades

def _fila(texto, titulo, estado=None, terminada=None, puntos=0):
    return {"texto_id": texto, "titulo": titulo, "fuente": "La Patria", "tipo": "noticia", "activado_en": AHORA,
            "actividad_id": 100 + texto if estado else None, "estado": estado, "paso": "macro",
            "resultado_macro": 1, "resultado_super": 0.5, "resultado_micro": 0.75, "puntos_ganados": puntos,
            "actividad_terminada_id": terminada}


def test_orden_fijo_y_estados():
    filas = [_fila(1, "Uno", "terminada", terminada=101, puntos=40), _fila(2, "Dos", "en_curso"),
             _fila(3, "Tres"), _fila(4, "Cuatro", "abandonada")]
    lista = asyncio.run(est.mis_actividades(ConexionFalsa(filas), 9))
    assert [(a["estado"], a["bloqueada"]) for a in lista] == [
        ("terminada", False), ("en_curso", False), ("pendiente", True), ("pendiente", True)]
    assert lista[0]["resultado"] == {"macro": 1.0, "super": 0.5, "micro": 0.75, "puntos": 40}
    assert lista[0]["actividad_id"] == 101 and lista[1]["actividad_id"] == 102 and lista[2]["actividad_id"] is None


def test_la_primera_pendiente_no_esta_bloqueada():
    lista = asyncio.run(est.mis_actividades(ConexionFalsa([_fila(1, "Uno"), _fila(2, "Dos")]), 9))
    assert [a["bloqueada"] for a in lista] == [False, True]


def test_no_se_repite_una_actividad_terminada():
    filas = [_fila(1, "Uno", "terminada", terminada=101)]
    with pytest.raises(Conflicto, match="Ya terminaste"):
        asyncio.run(est.abrir_propia(ConexionFalsa(filas), Actor(estudiante_id=9), 1))


def test_no_se_salta_el_orden():
    filas = [_fila(1, "Uno"), _fila(2, "Dos")]
    with pytest.raises(Conflicto, match="Primero termina «Uno»"):
        asyncio.run(est.abrir_propia(ConexionFalsa(filas), Actor(estudiante_id=9), 2))


def test_texto_que_no_es_de_su_curso_es_404():
    with pytest.raises(NoEncontrado):
        asyncio.run(est.abrir_propia(ConexionFalsa([_fila(1, "Uno")]), Actor(estudiante_id=9), 77))


def test_abre_la_que_le_toca(monkeypatch):
    llamadas = []

    async def abrir(conn, quien, estudiante_id, texto_id):
        llamadas.append((quien, estudiante_id, texto_id))
        return {"id": 5}
    monkeypatch.setattr(act, "abrir", abrir)
    asyncio.run(est.abrir_propia(ConexionFalsa([_fila(1, "Uno", "terminada", terminada=101), _fila(2, "Dos")]),
                                 Actor(estudiante_id=9), 2))
    assert llamadas == [(Actor(estudiante_id=9), 9, 2)]


# ---------------------------------------------------------------- rutas

def test_estudiante_no_abre_actividades_de_otro(cliente, monkeypatch):
    async def activo(*a):
        return True
    monkeypatch.setattr(est, "sigue_activo", activo)
    r = cliente.post("/actividades", headers=TOKEN, json={"estudiante_id": 77, "texto_id": 1})
    assert r.status_code == 404


def test_profesor_debe_indicar_el_estudiante(cliente):
    r = cliente.post("/actividades", headers=cabeceras("profesor", 7), json={"texto_id": 1})
    assert r.status_code == 422


def test_rutas_yo_no_chocan_con_estudiantes_id(cliente, monkeypatch):
    async def activo(*a):
        return True

    async def perfil(conn, estudiante_id):
        return {"id": estudiante_id, "nombre": "Ana Duque", "curso": "10.° A", "grado": 10, "grado_texto": "10°",
                "nivel_escolar": "media", "puntos": 40, "nivel": 1, "racha": 1, "mejor_racha": 1}

    async def lista(conn, estudiante_id):
        return []
    monkeypatch.setattr(est, "sigue_activo", activo)
    monkeypatch.setattr(est, "mi_perfil", perfil)
    monkeypatch.setattr(est, "mis_actividades", lista)
    r = cliente.get("/estudiantes/yo", headers=TOKEN)
    assert r.status_code == 200 and r.json()["id"] == 9          # el id sale del token
    assert cliente.get("/estudiantes/yo/actividades", headers=TOKEN).json() == []
    assert cliente.get("/estudiantes/yo", headers=cabeceras("profesor", 7)).status_code == 403


def test_el_perfil_no_trae_animo_ni_alertas():
    from app.schemas.estudiantes import MiPerfil
    assert not {"animo", "alertas", "acompanamiento"} & set(MiPerfil.model_fields)
