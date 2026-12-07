import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from nucleo.config import Ajustes
from nucleo.salud import router_salud
from tutores_service.main import app as tutores


def test_config_desde_entorno_y_secreto_oculto(monkeypatch):
    monkeypatch.setenv("TH_ENTORNO", "prod")
    monkeypatch.setenv("TH_DATABASE_URL", "postgresql://u:s3creto_db@host/neondb")
    a = Ajustes(_env_file=None)
    assert a.entorno == "prod"
    assert "s3creto_db" not in repr(a)
    with pytest.raises(Exception):
        a.entorno = "dev"  # type: ignore[misc]


def test_config_falla_con_tipo_invalido(monkeypatch):
    monkeypatch.setenv("TH_TIMEOUT_CONEXION_MS", "no_es_entero")
    with pytest.raises(ValidationError):
        Ajustes(_env_file=None)


async def test_tres_sondas_tutores():
    async with tutores.router.lifespan_context(tutores):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=tutores),
            base_url="http://t",
        ) as c:
            assert (await c.get("/health/live")).status_code == 200
            assert (await c.get("/health/ready")).json()["dependencias"] == {"datos": True}


async def test_ready_falla_si_cae_la_base_propia():
    async def bd_caida() -> bool:
        raise ConnectionError("base caída")

    app = FastAPI()
    app.include_router(router_salud({"datos": bd_caida}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
    ) as c:
        assert (await c.get("/health/live")).status_code == 200
        assert (await c.get("/health/ready")).status_code == 503
