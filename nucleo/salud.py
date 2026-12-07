"""S4 — Tres sondas de salud independientes: live, startup y ready."""

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Response, status


def router_salud(
    dependencias_propias: dict[str, Callable[[], Awaitable[bool]]]
    | None = None,
) -> APIRouter:
    """`dependencias_propias` verifica SOLO recursos propios (BD/almacenamiento).

    Nunca consulta servicios vecinos ni proveedores externos para evitar
    convertir una degradación parcial en una caída en cascada.
    """
    r = APIRouter(tags=["operacion"])
    estado = {"arrancado": False}
    r.estado = estado  # type: ignore[attr-defined]

    @r.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @r.get("/health/startup")
    async def startup(resp: Response) -> dict[str, str]:
        if not estado["arrancado"]:
            resp.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "starting"}
        return {"status": "started"}

    @r.get("/health/ready")
    async def ready(resp: Response) -> dict[str, object]:
        detalle: dict[str, bool] = {}
        for nombre, sonda in (dependencias_propias or {}).items():
            try:
                detalle[nombre] = await sonda()
            except Exception:
                detalle[nombre] = False
        if not all(detalle.values()):
            resp.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "not_ready", "dependencias": detalle}
        return {"status": "ready", "dependencias": detalle}

    return r
