"""Servicio COMPUESTO (BFF): punto de entrada único (/v1) que agrega tutores (crítico) y sesiones (opcional)."""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

from nucleo.config import ajustes
from nucleo.resiliencia import (
    Breaker,
    CircuitoAbierto,
    cliente_http,
    con_fallback,
    con_reintento,
)
from nucleo.salud import router_salud
from nucleo.telemetria import configurar_logs, instrumentar

configurar_logs()
log = logging.getLogger("bff")
cfg = ajustes()

# El BFF no tiene almacenamiento propio: su readiness no consulta a otros servicios.
salud = router_salud({})


@asynccontextmanager
async def lifespan(_: FastAPI):
    salud.estado["arrancado"] = True  # type: ignore[attr-defined]
    yield


app = FastAPI(title="bff-estudiante", version="2.0.0", lifespan=lifespan)
app.include_router(salud)
instrumentar(app, "bff-estudiante")

# Un pool (cliente HTTP) y un Circuit Breaker dedicado por cada dependencia.
http_tutores = cliente_http(
    cfg.url_tutores,
    cfg.timeout_conexion_ms,
    cfg.timeout_lectura_ms,
    max_keepalive=0,
)
http_sesiones = cliente_http(
    cfg.url_sesiones, cfg.timeout_conexion_ms, cfg.timeout_lectura_ms
)
br_tutores = Breaker("tutores")
br_sesiones = Breaker("sesiones")


def _cabeceras_reenvio(request: Request) -> dict[str, str]:
    """Retransmite autorización (token relay) y contexto de traza W3C."""
    return {
        k: v
        for k, v in request.headers.items()
        if k.lower() in ("authorization", "traceparent")
    }


async def _get(
    cli: httpx.AsyncClient, br: Breaker, ruta: str, cabeceras: dict
) -> tuple[object, str | None]:
    async def una_vez() -> tuple[object, str | None]:
        r = await cli.get(ruta, headers=cabeceras)
        r.raise_for_status()
        return r.json(), r.headers.get("X-Instancia")

    # Composición obligatoria: breaker( retry( llamada ) ).
    return await br.llamar(lambda: con_reintento(una_vez, intentos=2))


@app.get("/v1/panel")
async def panel(request: Request, resp: Response) -> dict:
    cab = _cabeceras_reenvio(request)

    # Fuente CRÍTICA: si falla, el BFF responde 503.
    crit = _get(http_tutores, br_tutores, "/v1/tutores", cab)
    # Fuente OPCIONAL: si falla, se degrada y se declara explícitamente.
    opc = con_fallback(
        lambda: _get(http_sesiones, br_sesiones, "/v1/sesiones/mias", cab),
        lambda exc: ({"disponible": False, "motivo": type(exc).__name__}, None),
    )

    res = await asyncio.gather(crit, opc, return_exceptions=True)
    if isinstance(res[0], Exception):
        log.warning("Fuente crítica tutores caída: %s", type(res[0]).__name__)
        resp.status_code = 503
        return {"error": "tutores no disponible"}

    tutores_data, instancia_tutores = res[0]
    if instancia_tutores:
        resp.headers["X-Instancia-Tutores"] = instancia_tutores

    sesiones_data, _ = res[1]
    degradado = (
        isinstance(sesiones_data, dict)
        and sesiones_data.get("disponible") is False
    )
    if degradado:
        resp.headers["X-Degradado"] = "sesiones"

    return {
        "tutores": tutores_data,
        "sesiones": None if degradado else sesiones_data,
        "degradado": degradado,
    }


@app.post("/v1/sesiones", status_code=201)
async def crear_sesion(request: Request) -> object:
    cab = _cabeceras_reenvio(request)
    cuerpo = await request.json()
    try:
        r = await br_sesiones.llamar(
            lambda: http_sesiones.post("/v1/sesiones", json=cuerpo, headers=cab)
        )
    except CircuitoAbierto as exc:
        raise HTTPException(503, "Servicio de sesiones no disponible") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Error comunicando con sesiones") from exc
    if r.status_code >= 400:
        detail = r.json().get("detail", r.text) if r.content else r.reason_phrase
        raise HTTPException(r.status_code, detail)
    return r.json()


@app.delete("/v1/sesiones/{sesion_id}", status_code=204)
async def cancelar_sesion(sesion_id: int, request: Request) -> None:
    cab = _cabeceras_reenvio(request)
    try:
        r = await br_sesiones.llamar(
            lambda: http_sesiones.delete(f"/v1/sesiones/{sesion_id}", headers=cab)
        )
    except CircuitoAbierto as exc:
        raise HTTPException(503, "Servicio de sesiones no disponible") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Error comunicando con sesiones") from exc
    if r.status_code >= 400:
        detail = r.json().get("detail", r.text) if r.content else r.reason_phrase
        raise HTTPException(r.status_code, detail)


@app.get("/v0/panel", deprecated=True)
async def panel_v0(resp: Response) -> dict:
    # Deprecación declarada mediante cabeceras estándar RFC 8594.
    resp.headers["Deprecation"] = "true"
    resp.headers["Sunset"] = "Wed, 31 Dec 2026 23:59:59 GMT"
    resp.headers["Link"] = '</v1/panel>; rel="successor-version"'
    return {"tutores": []}
