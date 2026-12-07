import httpx
import pytest

import bff_estudiante.main as bff
from nucleo.resiliencia import Breaker
from nucleo.seguridad import fijar_proveedor_clave
from sesiones_service.main import app as sesiones
from tests.helpers import CLAVE, token
from tutores_service.main import app as tutores

fijar_proveedor_clave(lambda kid: CLAVE.public_key())


def asgi(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://x"
    )


def caido():
    def h(req):
        raise httpx.ConnectError("caido")

    return httpx.AsyncClient(transport=httpx.MockTransport(h), base_url="http://x")


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(bff, "br_tutores", Breaker("tutores"))
    monkeypatch.setattr(bff, "br_sesiones", Breaker("sesiones"))


async def llamar(ruta="/v1/panel"):
    async with asgi(bff.app) as c:
        return await c.get(ruta, headers={"Authorization": f"Bearer {token()}"})


async def test_panel_completo(monkeypatch):
    async with tutores.router.lifespan_context(tutores):
        async with sesiones.router.lifespan_context(sesiones):
            monkeypatch.setattr(bff, "http_tutores", asgi(tutores))
            monkeypatch.setattr(bff, "http_sesiones", asgi(sesiones))
            r = await llamar()
            assert r.status_code == 200
            datos = r.json()
            assert datos["degradado"] is False
            assert len(datos["tutores"]) >= 4


async def test_degradacion_parcial_si_cae_sesiones(monkeypatch):
    async with tutores.router.lifespan_context(tutores):
        monkeypatch.setattr(bff, "http_tutores", asgi(tutores))
        monkeypatch.setattr(bff, "http_sesiones", caido())
        r = await llamar()
        assert r.status_code == 200
        assert r.json()["degradado"] is True
        assert r.headers["X-Degradado"] == "sesiones"
        assert r.json()["sesiones"] is None


async def test_503_si_cae_fuente_critica_tutores(monkeypatch):
    monkeypatch.setattr(bff, "http_tutores", caido())
    monkeypatch.setattr(bff, "http_sesiones", asgi(sesiones))
    assert (await llamar()).status_code == 503


async def test_v0_declara_deprecacion():
    r = await llamar("/v0/panel")
    assert r.headers["Deprecation"] == "true"
    assert "Sunset" in r.headers
    assert "successor-version" in r.headers["Link"]
