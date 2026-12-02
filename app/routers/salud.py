from fastapi import APIRouter

from app.core.deps import Conn

router = APIRouter(tags=["salud"])


@router.get("/salud", summary="Comprueba que la API y la base de datos respondan")
async def salud(conn: Conn) -> dict:
    # Pública en internet: no dice la versión de PostgreSQL ni el usuario de la base
    async with conn.cursor() as cur:
        await cur.execute("SELECT 1")
        await cur.fetchone()
    return {"api": "ok", "base_de_datos": "ok"}
