"""Los 3 momentos: servicio y rutas, sin base de datos (ConexionFalsa) ni IA."""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.core.errores import Conflicto, DatoInvalido, NoEncontrado
from app.services import momentos_service as svc
from tests.conftest import ConexionFalsa, cabeceras


def correr(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- validación de ejercicios

@pytest.mark.parametrize(("tipo", "datos", "clave"), [
    ("seleccion_unica", {"opciones": ["a"]}, None),                         # pocas opciones
    ("seleccion_unica", {"opciones": ["a", "b"]}, {"opcion": 3}),            # fuera de rango
    ("seleccion_multiple", {"opciones": ["a", "b"]}, {"opciones": []}),
    ("ordenar", {"items": ["a", "b", "c"]}, {"orden": [1, 1, 2]}),           # repite
    ("relacionar", {"izquierda": ["a", "b"], "derecha": ["x", "y"]}, {"pares": [1]}),
    ("completar_tabla", {"columnas": ["A", "B"], "filas": [["x"]]}, None),   # fila corta
])
def test_validar_ejercicio_rechaza_formas_malas(tipo, datos, clave):
    with pytest.raises(DatoInvalido):
        svc.validar_ejercicio(tipo, datos, clave)


def test_validar_ejercicio_acepta_clave_pendiente_y_formas_buenas():
    svc.validar_ejercicio("ordenar", {"items": ["a", "b", "c"]}, None)          # PENDIENTE
    svc.validar_ejercicio("ordenar", {"items": ["a", "b", "c"]}, {"orden": [3, 1, 2]})
    svc.validar_ejercicio("relacionar", {"izquierda": ["a", "b"], "derecha": ["x", "y"]}, {"pares": [2, 1]})
    svc.validar_ejercicio("seleccion_multiple", {"opciones": ["a", "b", "c"]}, {"opciones": [1, 3]})
    svc.validar_ejercicio("abierta_ia", {}, None)


# ---------------------------------------------------------------- contenido base (docx)

def test_contenido_base_tiene_los_dos_momentos_y_formas_validas():
    momentos = svc.contenido_base()
    assert [m["numero"] for m in momentos] == [1, 2]
    for m in momentos:
        assert len(m["partes"]) == 3
        for p in m["partes"]:
            assert p["contenido"].strip() and p["minutos_minimos"] == 10
            for j in p["ejercicios"]:
                svc.validar_ejercicio(j["tipo"], j["datos"], j["clave"])


def test_contenido_base_respeta_los_tipos_del_docx():
    m1, m2 = svc.contenido_base()
    tipos = lambda p: [j["tipo"] for j in p["ejercicios"]]
    assert tipos(m1["partes"][1]) == ["ordenar", "ordenar", "completar_tabla"]
    assert tipos(m1["partes"][2]) == ["abierta_corta", "lectura", "abierta_ia"]
    assert tipos(m2["partes"][0]) == ["seleccion_unica", "seleccion_unica", "ordenar"]
    assert tipos(m2["partes"][1])[0] == "relacionar"
    assert "seleccion_multiple" in tipos(m2["partes"][2]) and tipos(m2["partes"][2])[-1] == "abierta_ia"


def test_contenido_base_deja_pendientes_las_claves_que_no_trae_el_docx():
    m1, m2 = svc.contenido_base()
    cerrados = [j for m in (m1, m2) for p in m["partes"] for j in p["ejercicios"] if j["tipo"] in svc.CALIFICABLES]
    con_clave = [j for j in cerrados if j["clave"] is not None]
    assert [j["tipo"] for j in con_clave] == ["completar_tabla"]   # palabras clave del verde del docx
    assert len(cerrados) - len(con_clave) == 19    # 2 del Momento 1 y 17 del Momento 2


def test_contenido_base_no_lleva_notas_para_el_equipo():
    texto = str(svc.contenido_base())
    for nota in ("Actividad para desarrollar", "OBSERVACIONES", "Un ejemplo: Lo que está en negrilla"):
        assert nota not in texto


def test_cargar_base_no_toca_un_momento_que_ya_existe():
    momentos = svc.contenido_base()
    filas = [[{"numero": 1}]]                                       # ya tiene el Momento 1
    filas.append({"id": 50})                                        # crea el Momento 2
    for p in momentos[1]["partes"]:
        filas.append({"id": 60})                                    # cada parte
        filas.extend({"id": 70} for _ in p["ejercicios"])           # cada ejercicio
    conn = ConexionFalsa(*filas)
    r = correr(svc.cargar_base(conn, 7))
    assert r == {"cargados": [2], "omitidos": [1]}
    assert all(params.get("profesor", 7) == 7 for _, params in conn.consultas if isinstance(params, dict))


# ---------------------------------------------------------------- estado de las partes

def test_las_partes_se_desbloquean_en_orden():
    ahora = datetime.now(timezone.utc)
    partes = [
        {"id": 1, "orden": 1, "titulo": "a", "minutos_minimos": 10, "iniciada_en": ahora, "completada_en": ahora},
        {"id": 2, "orden": 2, "titulo": "b", "minutos_minimos": 10, "iniciada_en": ahora, "completada_en": None},
        {"id": 3, "orden": 3, "titulo": "c", "minutos_minimos": None, "iniciada_en": None, "completada_en": None},
    ]
    assert [p["estado"] for p in svc.estado_mis_partes(partes)] == ["completada", "en_curso", "bloqueada"]
    partes[1]["completada_en"] = ahora
    assert svc.estado_mis_partes(partes)[2]["estado"] == "disponible"


def test_listar_agrupa_y_cuenta_claves_pendientes():
    conn = ConexionFalsa(
        [{"id": 1, "numero": 1, "titulo": "Teoría", "descripcion": None}],
        [{"id": 10, "momento_id": 1, "orden": 1, "titulo": "P1", "contenido": "", "minutos_minimos": 10}],
        [{"id": 100, "parte_id": 10, "orden": 1, "tipo": "ordenar", "enunciado": "x", "datos": {}, "clave": None,
          "retroalimentacion": None, "criterios_ia": None, "max_intentos": 2, "respuestas": 0},
         {"id": 101, "parte_id": 10, "orden": 2, "tipo": "abierta_ia", "enunciado": "y", "datos": {}, "clave": None,
          "retroalimentacion": None, "criterios_ia": None, "max_intentos": 2, "respuestas": 0}])
    m = correr(svc.listar(conn, 7))[0]
    assert m["claves_pendientes"] == 1                       # la abierta no se califica con clave
    assert [j["clave_pendiente"] for j in m["partes"][0]["ejercicios"]] == [True, False]
    assert conn.consultas[0][1] == {"profesor": 7}


def test_no_se_habilita_un_momento_sin_contenido():
    conn = ConexionFalsa({"id": 3}, [], [], [])               # curso suyo; no tiene momentos
    with pytest.raises(Conflicto):
        correr(svc.habilitar(conn, 7, 3, 1, True))


def test_momentos_del_curso_de_otro_profesor_es_404():
    with pytest.raises(NoEncontrado):
        correr(svc.momentos_del_curso(ConexionFalsa(None), 7, 99))


def test_responder_no_duplica_un_envio_repetido():
    codigo = uuid4()
    fila = {"id": 5, "intento": 1, "contenido": {"opcion": 2}, "es_correcta": True, "retroalimentacion": "Bien",
            "estado_ia": None, "nivel_ia": None, "fortalezas_ia": None, "aspectos_ia": None, "pregunta_guia_ia": None}
    conn = ConexionFalsa({"id": 9, "parte_id": 3}, {"id": 5}, fila)   # ya existe ese codigo_envio
    r = correr(svc.responder(conn, 4, 9, {"codigo_envio": codigo, "contenido": {"opcion": 2},
                                          "segundos": 30, "enviada_en": datetime.now(timezone.utc)}))
    assert r["id"] == 5 and r["es_correcta"] is True
    assert not any("INSERT INTO lente.respuestas_ejercicio" in sql for sql, _ in conn.consultas)


def test_ejercicio_de_otro_profesor_es_404_para_el_estudiante():
    with pytest.raises(NoEncontrado):
        correr(svc.responder(ConexionFalsa(None), 4, 9, {"codigo_envio": uuid4(), "contenido": {},
                                                          "enviada_en": datetime.now(timezone.utc)}))


def test_mis_momentos_solo_los_habilitados_y_el_3_por_defecto():
    conn = ConexionFalsa(
        [{"id": 10, "momento_id": 1, "orden": 1, "titulo": "P1", "minutos_minimos": 10,
          "iniciada_en": None, "completada_en": None}],
        [{"id": 1, "numero": 1, "titulo": "Teoría", "descripcion": None, "habilitado": True},
         {"id": 2, "numero": 2, "titulo": "Práctica", "descripcion": None, "habilitado": None}],   # sin fila = bloqueado
        None)                                                                                   # Momento 3 sin fila
    r = correr(svc.mis_momentos(conn, 4))
    assert [m["numero"] for m in r] == [1, 3]
    assert r[0]["partes"][0]["estado"] == "disponible"


# ---------------------------------------------------------------- rutas y roles

def test_el_estudiante_no_maneja_el_contenido(cliente):
    assert cliente.get("/momentos", headers=cabeceras("estudiante", 4)).status_code == 403


def test_el_profesor_no_usa_las_rutas_del_estudiante(cliente):
    assert cliente.get("/estudiantes/yo/momentos", headers=cabeceras("profesor", 7)).status_code == 403


def test_ruta_habilitar_llama_al_servicio_con_su_profesor(cliente, monkeypatch):
    visto = {}

    async def falso(conn, profesor_id, curso_id, numero, habilitado):
        visto.update(profesor=profesor_id, curso=curso_id, numero=numero, habilitado=habilitado)
        return [{"numero": 1, "titulo": "Teoría", "habilitado": True, "tiene_contenido": True, "partes": 3}]

    monkeypatch.setattr(svc, "habilitar", falso)
    r = cliente.put("/cursos/3/momentos/1", json={"habilitado": True}, headers=cabeceras("profesor", 7))
    assert r.status_code == 200 and visto == {"profesor": 7, "curso": 3, "numero": 1, "habilitado": True}


def test_ruta_completar_devuelve_409_con_el_motivo(cliente, monkeypatch):
    async def falso(conn, estudiante_id, parte_id):
        raise Conflicto("Aún no se cumple el tiempo de esta parte: faltan 4 minutos para continuar.")

    monkeypatch.setattr(svc, "completar", falso)

    async def activo(conn, usuario_id, estudiante_id):
        return True

    from app.services import estudiantes_service
    monkeypatch.setattr(estudiantes_service, "sigue_activo", activo)
    from app.core.security import crear_token
    from app.schemas.auth import UsuarioSesion
    token = crear_token(UsuarioSesion(id=40, rol="estudiante", nombre="Ana", estudiante_id=4))
    r = cliente.post("/estudiantes/yo/partes/10/completar", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 409 and "faltan 4 minutos" in r.json()["detail"]


# ---------------------------------------------------------------- reiniciar (pedido de Julián)

def test_reiniciar_devuelve_cuantas_partes_y_404_si_es_ajeno():
    conn = ConexionFalsa({"n": 2})
    assert correr(svc.reiniciar(conn, 7, 4, 10, "Se fue la luz")) == 2
    sql, params = conn.consultas[0]
    assert "lente.reiniciar_partes" in sql
    assert params == {"profesor": 7, "estudiante": 4, "parte": 10, "motivo": "Se fue la luz"}
    with pytest.raises(NoEncontrado):                       # la función devuelve NULL si es de otro profesor
        correr(svc.reiniciar(ConexionFalsa({"n": None}), 7, 4, 10, None))


def test_seguimiento_no_cuenta_minutos_de_una_parte_en_curso():
    ahora = datetime.now(timezone.utc)
    fila = {"estudiante_id": 4, "nombre": "Sofía", "parte_id": 10, "momento": 1, "orden": 2, "titulo": "b",
            "iniciada_en": ahora, "completada_en": None, "minutos": None,
            "ejercicios": 3, "respondidos": 1, "correctas": 0, "calificables": 0}
    conn = ConexionFalsa({"id": 3}, [fila])
    parte = correr(svc.seguimiento(conn, 7, 3))[0]["partes"][0]
    assert parte["estado"] == "en_curso" and parte["minutos"] is None
    assert "coalesce(g.completada_en, now())" not in svc.SQL_SEGUIMIENTO


def test_ruta_reiniciar_llama_al_servicio_con_su_profesor(cliente, monkeypatch):
    visto = {}

    async def falso(conn, profesor_id, estudiante_id, parte_id, motivo):
        visto.update(profesor=profesor_id, estudiante=estudiante_id, parte=parte_id, motivo=motivo)
        return 3

    monkeypatch.setattr(svc, "reiniciar", falso)
    r = cliente.post("/estudiantes/4/momentos/reiniciar", json={"parte_id": 10, "motivo": "Sin internet"},
                     headers=cabeceras("profesor", 7))
    assert r.status_code == 200 and r.json() == {"partes_reiniciadas": 3}
    assert visto == {"profesor": 7, "estudiante": 4, "parte": 10, "motivo": "Sin internet"}


def test_el_estudiante_no_puede_reiniciarse_solo(cliente):
    r = cliente.post("/estudiantes/4/momentos/reiniciar", json={"parte_id": 10}, headers=cabeceras("estudiante", 4))
    assert r.status_code == 403
