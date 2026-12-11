"""Worker de IA sin Ollama ni base: modelo siempre cargado y tono de la revisión."""

from types import SimpleNamespace

from worker import ia_worker, prompts
from worker.modelos import RevisionIdea


class _ConexionAjustes:
    """Responde a SELECT ajuste(...) con el valor indicado (None = sin definir)."""

    def __init__(self, valor=None):
        self.valor = valor

    def execute(self, sql, params=None):
        return SimpleNamespace(fetchone=lambda: {"valor": self.valor})


def test_revision_le_habla_al_estudiante():
    mensajes = prompts.mensajes_revisar_idea("Texto.", "Idea.", ["a"], "secundaria", "Mi idea.")
    pedido = mensajes[-1]["content"]
    assert "segunda persona" in pedido and "Nunca escribas «el estudiante»" in pedido
    assert "máximo 8 palabras" in pedido
    assert pedido.endswith("Mi idea.")          # la respuesta va al final (caché de prefijo)


def test_preguntar_usa_el_keep_alive_indicado(monkeypatch):
    llamadas = []

    def chat(**kw):
        llamadas.append(kw)
        return SimpleNamespace(message=SimpleNamespace(content=RevisionIdea(
            veredicto="coincide", faltantes="", explicacion="Bien.", cita="x").model_dump_json()))

    monkeypatch.setattr(ia_worker.cliente_revision, "chat", chat)
    ia_worker.preguntar("m", [], RevisionIdea, 10, keep_alive="-1m")
    ia_worker.preguntar("m", [], RevisionIdea, 10)
    assert llamadas[0]["keep_alive"] == "-1m"
    assert llamadas[1]["keep_alive"] == ia_worker.settings.ollama_keep_alive


def test_precalentar_carga_el_modelo_de_validacion(monkeypatch):
    pedidos = []
    monkeypatch.setattr(ia_worker.cliente_revision, "generate", lambda **kw: pedidos.append(kw))
    assert ia_worker.precalentar(_ConexionAjustes()) is True
    assert pedidos == [{"model": ia_worker.settings.ollama_modelo_validacion, "prompt": "",
                        "keep_alive": ia_worker.settings.ollama_keep_alive_validacion}]
    # Si el ajuste define otro modelo, se precarga ese
    ia_worker.precalentar(_ConexionAjustes("otro:1b"))
    assert pedidos[-1]["model"] == "otro:1b"


def test_precalentar_no_detiene_el_worker_si_ollama_falla(monkeypatch):
    def falla(**kw):
        raise ConnectionError("Ollama apagado")

    monkeypatch.setattr(ia_worker.cliente_revision, "generate", falla)
    assert ia_worker.precalentar(_ConexionAjustes()) is False


def test_faltantes_cortados_quedan_en_el_ultimo_elemento_completo():
    cortado = "denuncia de los pescadores, la empresa niega la responsabilidad, la autoridad aN"
    assert len(cortado) == 80
    rev = RevisionIdea(veredicto="por_mejorar", faltantes=cortado, explicacion="x", cita="y")
    assert rev.faltantes == "denuncia de los pescadores, la empresa niega la responsabilidad"
    corto = RevisionIdea(veredicto="por_mejorar", faltantes=" la mina, los peces ", explicacion="x", cita="y")
    assert corto.faltantes == "la mina, los peces"


def test_animo_recibe_la_senal_de_abandono():
    terminada = prompts.mensajes_analizar_animo("idea", 1, 0.5, 0.5, 300)[-1]["content"]
    abandonada = prompts.mensajes_analizar_animo("idea", 0.5, None, None, 200, True, "super")[-1]["content"]
    assert "terminó la actividad" in terminada and "ABANDONÓ" not in terminada
    assert "ABANDONÓ" in abandonada and "las preguntas de organización" in abandonada


class _ConexionMantenimiento:
    def __init__(self, error=None, n=2):
        self.error, self.n = error, n

    def execute(self, sql, params=None):
        if self.error:
            raise self.error
        return SimpleNamespace(fetchone=lambda: {"n": self.n})


def test_mantenimiento_marca_abandonadas():
    assert ia_worker.mantenimiento(_ConexionMantenimiento(n=2)) == 2


def test_mantenimiento_no_detiene_el_worker_sin_migracion():
    import psycopg
    assert ia_worker.mantenimiento(_ConexionMantenimiento(psycopg.errors.UndefinedFunction("no existe"))) == 0
    assert ia_worker.mantenimiento(_ConexionMantenimiento(psycopg.OperationalError("caída"))) == 0


def test_validacion_queda_siempre_cargada_por_defecto():
    assert ia_worker.settings.ollama_keep_alive_validacion.startswith("-")


def test_animo_no_confunde_idea_sin_revisar_con_no_hecha():
    sin_revisar = prompts.mensajes_analizar_animo("mi idea", None, 1, 0.5, 300)[-1]["content"]
    assert "macro=sin revisar" in sin_revisar and "macro=None" not in sin_revisar
    abandonada = prompts.mensajes_analizar_animo(None, None, None, None, 60, True, "macro")[-1]["content"]
    assert "macro=None" in abandonada          # abandonó: vacío sí es «no lo hizo»


def test_reintentar_revisiones_no_detiene_el_worker():
    import psycopg
    assert ia_worker.reintentar_revisiones(_ConexionMantenimiento(n=3)) == 3
    assert ia_worker.reintentar_revisiones(_ConexionMantenimiento(psycopg.errors.UndefinedFunction("no existe"))) == 0
    assert ia_worker.reintentar_revisiones(_ConexionMantenimiento(psycopg.OperationalError("caída"))) == 0


# ---------------------------------------------------------------- momentos: respuestas abiertas

class _ConexionAbierta:
    """Devuelve la fila de ia_abiertas y guarda las llamadas a guardar_evaluacion_abierta."""

    def __init__(self, respuesta):
        self.fila = {"trabajo_id": 1, "pregunta": "¿Por qué analizar los discursos?", "teoria": "Van Dijk…",
                     "criterios": "Da un ejemplo.", "respuesta": respuesta, "nivel_escolar": "media"}
        self.guardado = None

    def execute(self, sql, params=None):
        if "guardar_evaluacion_abierta" in sql:
            self.guardado = params
        if "ajuste(" in sql:
            return SimpleNamespace(fetchone=lambda: {"valor": None})
        return SimpleNamespace(fetchone=lambda: self.fila)


def test_abierta_usa_el_prompt_socratico_y_guarda_la_evaluacion(monkeypatch):
    from worker.modelos import EvaluacionAbierta
    pedidos = []

    def falso(modelo, mensajes, esquema, num_predict, cliente=None, keep_alive=None):
        pedidos.append((mensajes, esquema))
        return EvaluacionAbierta(nivel="en_proceso", fortalezas="Das un ejemplo.",
                                 aspectos_a_mejorar="Falta la intención.", pregunta_guia="¿Quién gana con ese mensaje?")

    monkeypatch.setattr(ia_worker, "preguntar", falso)
    conn = _ConexionAbierta("Porque las noticias muestran solo una parte, como cuando un titular exagera.")
    ia_worker.evaluar_abierta(conn, 1)
    mensajes, esquema = pedidos[0]
    assert esquema is EvaluacionAbierta
    assert "No des la respuesta correcta" in mensajes[0]["content"]          # tono socrático
    assert mensajes[-1]["content"].endswith(conn.fila["respuesta"])          # la respuesta al final
    assert "TEORÍA DE ESTA PARTE" in mensajes[-1]["content"] and "CRITERIOS DEL DOCENTE" in mensajes[-1]["content"]
    assert conn.guardado[1:5] == ("en_proceso", "Das un ejemplo.", "Falta la intención.", "¿Quién gana con ese mensaje?")


def test_abierta_sin_sentido_no_gasta_la_ia(monkeypatch):
    monkeypatch.setattr(ia_worker, "preguntar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debía")))
    monkeypatch.setattr(ia_worker.revision, "tiene_sentido", lambda r: False)   # el detector se prueba aparte
    conn = _ConexionAbierta("asdfgh jklñ")
    ia_worker.evaluar_abierta(conn, 1)
    assert conn.guardado[1] == "por_mejorar"


def test_evaluacion_abierta_es_corta():
    from worker.modelos import EvaluacionAbierta
    esquema = EvaluacionAbierta.model_json_schema()["properties"]
    total = sum(esquema[c]["maxLength"] for c in ("fortalezas", "aspectos_a_mejorar", "pregunta_guia"))
    assert total <= 500                                       # ≈ 80 palabras en total
    assert "evaluar_abierta" in ia_worker.TAREAS
