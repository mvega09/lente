"""Fase 6: ayudas «¿Qué es esto?». Solo repiten la teoría de la clase (validez del estudio)."""

import re
import unicodedata
from pathlib import Path

import pytest

from app.core.ayudas import AYUDAS, ayuda
from app.services import actividades_service as svc
from tests.conftest import cabeceras
from tests.test_actividades import act

DOCS = Path(__file__).resolve().parent.parent / "docs"
FUENTE = (DOCS / "teoria-van-dijk.md").read_text(encoding="utf-8")
PAGINA = (DOCS / "ayudas-teoricas.md").read_text(encoding="utf-8")
PASOS = ("macro", "super", "micro")


def _plano(t: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", t)).strip()


@pytest.mark.parametrize("nivel", ["primaria", "secundaria", "media"])
def test_cada_nivel_tiene_los_tres_pasos(nivel):
    for paso in PASOS:
        a = AYUDAS[nivel][paso]
        assert a["titulo"] and a["que_es"] and len(a["preguntas"]) >= 3
        assert all(p.startswith("¿") and p.endswith("?") for p in a["preguntas"])


@pytest.mark.parametrize("paso", PASOS)
def test_preguntas_de_media_son_las_del_documento(paso):
    # Validez del estudio: el grupo del piloto (10.°) ve las preguntas tal como están en el texto fuente.
    for pregunta in AYUDAS["media"][paso]["preguntas"]:
        assert _plano(pregunta) in _plano(FUENTE), f"No está en docs/teoria-van-dijk.md: {pregunta}"


@pytest.mark.parametrize("paso,termino", [("macro", "macroestructura"), ("super", "superestructura"),
                                          ("micro", "microestructura")])
def test_media_usa_el_termino_de_van_dijk(paso, termino):
    assert termino in AYUDAS["media"][paso]["que_es"].lower()
    assert termino in FUENTE.lower()


def test_la_pagina_de_revision_esta_al_dia():
    # docs/ayudas-teoricas.md es lo que revisan Julián y Paula: debe mostrar los textos reales.
    for nivel in AYUDAS.values():
        for a in nivel.values():
            for texto in [a["titulo"], a["que_es"], *a["preguntas"]]:
                assert _plano(texto) in _plano(PAGINA), f"Falta en docs/ayudas-teoricas.md: {texto}"


def test_sin_grado_usa_media_y_el_resultado_no_tiene_ayuda():
    assert ayuda(None, "macro")["que_es"] == AYUDAS["media"]["macro"]["que_es"]
    assert ayuda("primaria", "resultado") is None
    assert ayuda("primaria", "micro")["fuente"]


def test_la_ayuda_cambia_con_el_grado():
    assert ayuda("primaria", "super")["que_es"] != ayuda("media", "super")["que_es"]


def test_la_vista_trae_la_ayuda_del_paso(cliente, monkeypatch):
    async def falso(conn, quien, actividad_id):
        return svc._vista(act(paso="micro", grado=10, nivel_escolar="media"))

    monkeypatch.setattr(svc, "ver", falso)
    r = cliente.get("/actividades/10", headers=cabeceras())
    assert r.status_code == 200
    a = r.json()["ayuda"]
    assert a["titulo"] == AYUDAS["media"]["micro"]["titulo"]
    assert a["preguntas"] == AYUDAS["media"]["micro"]["preguntas"]
