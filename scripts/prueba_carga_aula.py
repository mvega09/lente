"""Prueba de carga: N estudiantes con su cuenta haciendo la actividad A LA VEZ.

Simula una clase de la sala de sistemas contra la API REAL (mejor por la dirección
pública, como los estudiantes), la base REAL y Ollama REAL:

1. El profesor de prueba crea el curso «PRUEBA - Carga …», activa un texto ya
   aprobado y crea N estudiantes «PRUEBA - …» de 10.° con su cuenta (las claves solo
   quedan en la memoria de este programa).
2. Los N inician sesión en el mismo instante y hacen la actividad como la página:
   idea principal (consultando cada 2 s hasta la revisión o «Seguir sin la revisión»),
   organización, lenguaje, terminar y resultado.
3. Al final consulta la cola de la IA (solo lectura) y guarda todo en un JSON.

Modos de envío de la idea principal:
- rafaga:     los N envían en el mismo segundo (el peor caso).
- escalonado: grupos de 4 con 20 s de diferencia (lo que haría el profesor).
- realista:   cada uno lee a su ritmo (entre 30 y 120 s) antes de enviar.

ESCRIBE DATOS en la base: todo lleva «PRUEBA» y queda bajo el profesor de prueba.

    set -a; . ~/.lente_profesor_prueba; set +a
    PYTHONPATH=. .venv/bin/python -m scripts.prueba_carga_aula \\
        --api https://lente.interlabit.net/api --texto 6 --modo rafaga
"""

import argparse
import json
import os
import random
import statistics
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

NOMBRES = ["Ana", "Luis", "Sara", "Juan", "Laura", "Mateo", "Valeria", "Samuel", "Camila", "David",
           "Paula", "Tomás", "Isabel", "Andrés", "Lucía", "Diego", "Sofía", "Daniel", "Elena", "Pablo"]
SEGUNDOS_PARA_SEGUIR = 30


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def codigo() -> str:
    return str(uuid.uuid4())


class Registro:
    """Tiempos de cada petición, compartidos por todos los hilos."""

    def __init__(self, t0: float):
        self.t0 = t0
        self.peticiones: list[dict] = []
        self.candado = threading.Lock()

    def anotar(self, quien: str, ruta: str, estado: int, ms: float, inicio: float) -> None:
        with self.candado:
            self.peticiones.append({"quien": quien, "ruta": ruta, "estado": estado, "ms": round(ms, 1),
                                    "t": round(inicio - self.t0, 2)})


def ruta_generica(ruta: str) -> str:
    partes = ["{id}" if p.isdigit() else p for p in ruta.split("?")[0].split("/")]
    return "/".join(partes)


class Cliente:
    def __init__(self, api: str, quien: str, registro: Registro):
        self.http = httpx.Client(base_url=api, timeout=90)
        self.quien, self.registro = quien, registro

    def pedir(self, metodo: str, ruta: str, esperado: tuple[int, ...] = (200, 201, 204), **kw):
        inicio = time.perf_counter()
        try:
            r = self.http.request(metodo, ruta, **kw)
            estado = r.status_code
        except httpx.HTTPError as e:
            self.registro.anotar(self.quien, f"{metodo} {ruta_generica(ruta)}", 0, (time.perf_counter() - inicio) * 1000, inicio)
            raise RuntimeError(f"{metodo} {ruta}: {type(e).__name__}") from None
        self.registro.anotar(self.quien, f"{metodo} {ruta_generica(ruta)}", estado, (time.perf_counter() - inicio) * 1000, inicio)
        if estado not in esperado:
            raise RuntimeError(f"{metodo} {ruta} → HTTP {estado}: {r.text[:200]}")
        return r.json() if r.content else None

    def entrar(self, usuario: str, clave: str) -> None:
        token = self.pedir("POST", "/auth/login", json={"usuario": usuario, "clave": clave})["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"


def preparar(api: str, registro: Registro, texto_id: int, n: int, modo: str) -> tuple[dict, list[dict], dict]:
    profe = Cliente(api, "profesor", registro)
    profe.entrar(os.environ["LENTE_PRUEBA_USUARIO"], os.environ["LENTE_PRUEBA_CLAVE"])
    marca = datetime.now().strftime("%Y-%m-%d %H:%M")
    curso = profe.pedir("POST", "/cursos", json={"nombre": f"PRUEBA - Carga {n} {modo} {marca}"})
    texto = profe.pedir("GET", f"/textos/{texto_id}")
    if texto["estado"] != "aprobado":
        raise SystemExit(f"El texto {texto_id} está «{texto['estado']}»: se necesita uno aprobado")
    profe.pedir("POST", f"/cursos/{curso['id']}/textos", json={"texto_id": texto_id})
    cuentas = []
    for i in range(n):
        e = profe.pedir("POST", f"/cursos/{curso['id']}/estudiantes",
                        json={"nombre": f"PRUEBA - {NOMBRES[i % len(NOMBRES)]} Carga", "grado": 10})
        cuentas.append({"id": e["id"], "usuario": e["cuenta"]["usuario"], "clave": e["cuenta"]["clave_temporal"]})
    return curso, cuentas, texto


def idea_de(texto: dict, i: int) -> str:
    """Respuestas variadas como las de un curso: completas, a medias y flojas."""
    idea = texto.get("idea_principal") or texto["titulo"]
    palabras = idea.split()
    if i % 3 == 0:
        return f"Creo que la noticia dice que {idea[0].lower()}{idea[1:]}"
    if i % 3 == 1:
        return " ".join(palabras[: max(5, len(palabras) // 2)]) + "."
    return f"La noticia habla de {texto['titulo'].lower()} y de lo que pasó."


def estudiante(i: int, api: str, cuenta: dict, texto: dict, modo: str, registro: Registro,
               salida: list[dict], barrera_entrar: threading.Barrier, barrera_enviar: threading.Barrier) -> None:
    quien = f"E{i + 1:02d}"
    azar = random.Random(i)
    c = Cliente(api, quien, registro)
    res: dict = {"quien": quien, "error": None}
    try:
        barrera_entrar.wait()
        c.entrar(cuenta["usuario"], cuenta["clave"])
        c.pedir("GET", "/estudiantes/yo")
        lista = c.pedir("GET", "/estudiantes/yo/actividades")
        if not lista:
            raise RuntimeError("«Mis actividades» llegó vacío")
        act = c.pedir("POST", "/actividades", json={"texto_id": texto["id"]})
        aid = act["id"]
        res["ayuda_en_vista"] = bool(act.get("ayuda"))

        barrera_enviar.wait()                                   # todos «terminan de leer» a la vez
        if modo == "escalonado":
            time.sleep((i // 4) * 20)
        elif modo == "realista":
            time.sleep(azar.uniform(30, 120))

        t_envio = time.perf_counter()
        res["envio_s"] = round(t_envio - registro.t0, 1)
        c.pedir("POST", f"/actividades/{aid}/macro",
                json={"texto": idea_de(texto, i), "codigo_envio": codigo(), "enviada_en": ahora()})
        while True:                                             # como la página: cada 2 s
            time.sleep(2)
            m = c.pedir("GET", f"/actividades/{aid}/macro")
            espera = time.perf_counter() - t_envio
            if not m["analizando"]:
                res |= {"revision_s": round(espera, 1), "veredicto": m.get("veredicto"),
                        "sin_revisar": bool(m.get("sin_revisar")), "siguio_sin_revision": False}
                break
            if m.get("puede_seguir"):
                res |= {"siguio_sin_revision": True, "siguio_a_los_s": round(espera, 1)}
                break
            if espera > 300:
                raise RuntimeError("La idea siguió «analizando» 5 min sin ofrecer seguir")

        vista = c.pedir("GET", f"/actividades/{aid}")          # paso 2
        time.sleep(azar.uniform(10, 25))
        c.pedir("POST", f"/actividades/{aid}/super", json={"enviada_en": ahora(), "respuestas": [
            {"codigo_envio": codigo(), "pregunta_id": p["id"], "opcion_elegida": azar.randint(1, len(p["opciones"]))}
            for p in vista["preguntas"]]})

        c.pedir("GET", f"/actividades/{aid}")                   # paso 3
        time.sleep(azar.uniform(10, 25))
        tipos = ["adjetivo", "verbo", "expresion"]
        marcas = [{"codigo_envio": codigo(), "texto": p["palabra"], "inicio": p["inicio"], "fin": p["fin"],
                   "tipo_palabra": p["tipo"] if azar.random() < .6 else azar.choice(tipos)}
                  for p in azar.sample(texto["palabras"], k=min(len(texto["palabras"]), azar.randint(1, 3)))]
        c.pedir("POST", f"/actividades/{aid}/micro", json={"marcas": marcas, "enviada_en": ahora()})

        final = c.pedir("POST", f"/actividades/{aid}/terminar")
        c.pedir("GET", f"/actividades/{aid}/resultado")
        res["termino_s"] = round(time.perf_counter() - registro.t0, 1)
        res["puntos"] = final["puntos_ganados"]

        res["revision_antes_de_terminar"] = not final["macro"].get("sin_revisar")
        if final["macro"].get("sin_revisar"):                   # la revisión debe llegar después
            while time.perf_counter() - t_envio < 420:
                time.sleep(5)
                r = c.pedir("GET", f"/actividades/{aid}/resultado")
                if not r["macro"].get("sin_revisar"):
                    res["revision_tardia_s"] = round(time.perf_counter() - t_envio, 1)
                    res["veredicto"] = r["macro"].get("veredicto")
                    break
            else:
                res["revision_tardia_s"] = None
        res["actividad_id"] = aid
    except Exception as e:                                      # noqa: BLE001 - se informa al final
        res["error"] = str(e)
    salida.append(res)


def cola_ia(actividades: list[int]) -> list[dict]:
    """Tiempos de la cola de la IA de estas actividades (solo lectura)."""
    import psycopg

    from app.core.config import get_settings

    sql = """
      SELECT q.tarea, q.estado, q.intentos,
             extract(epoch FROM q.tomado_en - q.creada_en)     AS en_fila_s,
             extract(epoch FROM q.terminada_en - q.tomado_en)  AS generando_s,
             extract(epoch FROM q.terminada_en - q.creada_en)  AS total_s
        FROM lente.cola_ia q
        LEFT JOIN lente.respuestas r ON r.id = q.respuesta_id
       WHERE coalesce(q.actividad_id, r.actividad_id) = ANY(%(ids)s)
       ORDER BY q.creada_en"""
    with psycopg.connect(get_settings().conninfo_app) as conn:
        conn.read_only = True
        cur = conn.execute(sql, {"ids": actividades})
        nombres = [d.name for d in cur.description]
        return [{k: (round(float(v), 1) if isinstance(v, (int, float)) and k.endswith("_s") else v)
                 for k, v in zip(nombres, f)} for f in cur.fetchall()]


def resumen(valores: list[float]) -> str:
    if not valores:
        return "—"
    v = sorted(valores)
    p95 = v[min(len(v) - 1, round(.95 * (len(v) - 1)))]
    return f"mediana {statistics.median(v):.1f} · p95 {p95:.1f} · máx {v[-1]:.1f}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="https://lente.interlabit.net/api")
    ap.add_argument("--texto", type=int, required=True, help="Texto aprobado del profesor de prueba")
    ap.add_argument("--estudiantes", type=int, default=12)
    ap.add_argument("--modo", choices=["rafaga", "escalonado", "realista"], default="rafaga")
    ap.add_argument("--salida", default="/tmp/prueba_carga.json")
    args = ap.parse_args()
    if not os.getenv("LENTE_PRUEBA_USUARIO") or not os.getenv("LENTE_PRUEBA_CLAVE"):
        raise SystemExit("Faltan LENTE_PRUEBA_USUARIO y LENTE_PRUEBA_CLAVE")

    registro = Registro(time.perf_counter())
    curso, cuentas, texto = preparar(args.api, registro, args.texto, args.estudiantes, args.modo)
    print(f"Curso {curso['id']} con {len(cuentas)} estudiantes · texto {texto['id']} "
          f"({len(texto['cuerpo'] or '')} caracteres) · modo {args.modo}", flush=True)

    registro.peticiones.clear()
    registro.t0 = time.perf_counter()
    inicio = datetime.now(timezone.utc).isoformat()
    n = len(cuentas)
    barrera_entrar, barrera_enviar = threading.Barrier(n), threading.Barrier(n)
    resultados: list[dict] = []
    hilos = [threading.Thread(target=estudiante, args=(i, args.api, cuentas[i], texto, args.modo, registro,
                                                       resultados, barrera_entrar, barrera_enviar))
             for i in range(n)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    duracion = time.perf_counter() - registro.t0
    resultados.sort(key=lambda r: r["quien"])

    ids = [r["actividad_id"] for r in resultados if r.get("actividad_id")]
    cola = cola_ia(ids) if ids else []

    print(f"\n=== {args.modo}: {n} estudiantes, {duracion:.0f} s en total ===")
    for r in resultados:
        if r["error"]:
            print(f"{r['quien']}: ERROR {r['error']}")
            continue
        if r["siguio_sin_revision"] and r.get("revision_antes_de_terminar"):
            idea = f"siguió sin revisión a los {r['siguio_a_los_s']} s; la revisión llegó antes de terminar"
        elif r["siguio_sin_revision"]:
            tardia = r.get("revision_tardia_s")
            idea = (f"siguió sin revisión a los {r['siguio_a_los_s']} s; revisión tardía {tardia} s" if tardia
                    else f"siguió sin revisión a los {r['siguio_a_los_s']} s; ¡EL RESULTADO NUNCA SE COMPLETÓ!")
        else:
            idea = f"revisión en {r['revision_s']} s ({r['veredicto']})"
        print(f"{r['quien']}: envió en t={r['envio_s']} s · {idea} · terminó en t={r['termino_s']} s")

    errores = [p for p in registro.peticiones if p["estado"] >= 400 or p["estado"] == 0]
    print(f"\nPeticiones: {len(registro.peticiones)} · errores: {len(errores)}")
    por_ruta: dict[str, list[float]] = {}
    for p in registro.peticiones:
        por_ruta.setdefault(p["ruta"], []).append(p["ms"])
    for ruta, ms in sorted(por_ruta.items()):
        print(f"  {ruta:45s} {len(ms):4d} × ms: {resumen(ms)}")
    revisadas = [r["revision_s"] for r in resultados if r.get("revision_s") is not None]
    siguieron = [r for r in resultados if r.get("siguio_sin_revision")]
    tardias = [r["revision_tardia_s"] for r in siguieron if r.get("revision_tardia_s")]
    print(f"\nRevisión a tiempo (<{SEGUNDOS_PARA_SEGUIR} s): {len(revisadas)} · {resumen(revisadas)} s")
    print(f"Siguieron sin la revisión: {len(siguieron)} · revisión tardía {resumen(tardias)} s")
    perdidas = [r["quien"] for r in siguieron if not r.get("revision_antes_de_terminar") and not r.get("revision_tardia_s")]
    print(f"Resultados que nunca se completaron: {len(perdidas)} {perdidas}")
    for tarea in ("revisar_idea", "analizar_animo"):
        filas = [q for q in cola if q["tarea"] == tarea]
        if filas:
            print(f"Cola IA {tarea}: {len(filas)} · en fila {resumen([q['en_fila_s'] or 0 for q in filas])} s · "
                  f"generando {resumen([q['generando_s'] or 0 for q in filas])} s · "
                  f"estados {sorted({q['estado'] for q in filas})}")

    Path(args.salida).write_text(json.dumps({
        "modo": args.modo, "inicio": inicio, "duracion_s": round(duracion, 1), "curso_id": curso["id"],
        "texto_id": texto["id"], "caracteres": len(texto["cuerpo"] or ""), "estudiantes": resultados,
        "peticiones": registro.peticiones, "cola_ia": cola}, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    print(f"\nDetalle en {args.salida}")
    if any(r["error"] for r in resultados):
        sys.exit(1)


if __name__ == "__main__":
    main()
