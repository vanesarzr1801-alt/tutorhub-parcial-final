import time

import httpx
import jwt
import pytest

from sqlalchemy import delete

from nucleo.seguridad import fijar_proveedor_clave
from sesiones_service.main import Sesion, app, db
from tests.helpers import CLAVE, OTRA, token

fijar_proveedor_clave(lambda kid: CLAVE.public_key())


def cli():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    )


def h(t: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(autouse=True)
async def limpiar_sesiones():
    await db.crear_tablas()
    async with db._fabrica() as s:
        await s.execute(delete(Sesion))
        await s.commit()


async def test_sin_token_401():
    async with cli() as c:
        assert (await c.get("/v1/sesiones/mias")).status_code in (401, 403)


async def test_token_valido_crea_y_lista():
    async with cli() as c:
        r = await c.post(
            "/v1/sesiones",
            json={
                "tutor_id": "TUT-01",
                "materia": "Arquitectura de Software",
                "duracion_min": 60,
                "modalidad": "virtual",
            },
            headers=h(token()),
        )
        assert r.status_code == 201 and r.json()["estudiante_id"] == "est-1"
        lista = (await c.get("/v1/sesiones/mias", headers=h(token()))).json()
        assert len(lista) == 1


@pytest.mark.parametrize(
    "t",
    [
        token(aud="otro-servicio"),
        token(iss="https://malo.example/realm"),
        token(exp_en=-3600),
        token(nbf_en=3600),
        token(clave=OTRA),
    ],
)
async def test_tokens_invalidos_401(t):
    async with cli() as c:
        assert (await c.get("/v1/sesiones/mias", headers=h(t))).status_code == 401


async def test_alg_none_rechazado():
    ahora = int(time.time())
    t = jwt.encode(
        {
            "sub": "est-x",
            "aud": "tutorhub-api",
            "iss": "https://auth.tutorhub.local/realms/th",
            "iat": ahora,
            "exp": ahora + 300,
            "scope": "sesiones:leer",
        },
        None,
        algorithm="none",
    )
    async with cli() as c:
        assert (await c.get("/v1/sesiones/mias", headers=h(t))).status_code == 401


async def test_scope_insuficiente_403():
    async with cli() as c:
        r = await c.post(
            "/v1/sesiones",
            json={
                "tutor_id": "TUT-01",
                "materia": "Arquitectura de Software",
                "duracion_min": 45,
                "modalidad": "presencial",
            },
            headers=h(token(scope="sesiones:leer")),
        )
        assert r.status_code == 403


async def test_bola_otro_usuario_recibe_404():
    async with cli() as c:
        sid = (
            await c.post(
                "/v1/sesiones",
                json={
                    "tutor_id": "TUT-02",
                    "materia": "Bases de Datos",
                    "duracion_min": 60,
                    "modalidad": "virtual",
                },
                headers=h(token(sub="ana")),
            )
        ).json()["id"]
        assert (
            await c.get(f"/v1/sesiones/{sid}", headers=h(token(sub="ana")))
        ).status_code == 200
        assert (
            await c.get(f"/v1/sesiones/{sid}", headers=h(token(sub="beto")))
        ).status_code == 404
        assert (
            await c.delete(f"/v1/sesiones/{sid}", headers=h(token(sub="beto")))
        ).status_code == 404
