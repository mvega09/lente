"""Punto de entrada de la API de LENTE.

Desarrollo:  uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
Documentación interactiva: http://<ip>:8000/docs (se apaga con DOCS_PUBLICAS=false)
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core import errores
from app.core.db import abrir_pool, cerrar_pool
from app.routers import actividades, admin, auth, cursos, estudiantes, imagenes, momentos, salud, seguimiento, textos


@asynccontextmanager
async def lifespan(_: FastAPI):
    await abrir_pool()
    yield
    await cerrar_pool()


settings = get_settings()


def opciones_docs(publicas: bool) -> dict:
    """Documentación interactiva: en producción (internet) se apaga con DOCS_PUBLICAS=false."""
    return {"docs_url": "/docs" if publicas else None, "redoc_url": "/redoc" if publicas else None,
            "openapi_url": "/openapi.json" if publicas else None}


app = FastAPI(
    title=settings.app_nombre,
    version="0.1.0",
    description="Backend de LENTE: análisis crítico del discurso (Van Dijk) asistido por IA.",
    lifespan=lifespan,
    **opciones_docs(settings.docs_publicas),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origenes,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

errores.registrar(app)

app.include_router(salud.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(estudiantes.router)   # antes que cursos: /estudiantes/yo
app.include_router(cursos.router)
app.include_router(textos.router)
app.include_router(actividades.router)
app.include_router(seguimiento.router)
app.include_router(momentos.router)   # después de estudiantes: /estudiantes/yo va primero
app.include_router(imagenes.router)


@app.get("/", tags=["salud"], summary="Información básica de la API")
def raiz() -> dict:
    info = {"app": settings.app_nombre, "version": app.version}
    return info | {"docs": "/docs"} if settings.docs_publicas else info
