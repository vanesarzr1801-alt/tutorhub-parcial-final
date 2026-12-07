import os
import uuid

import httpx
import pytest
from cryptography.hazmat.primitives import serialization

import bff_estudiante.main as bff
from nucleo.config import ajustes
from nucleo.db import BaseDatos, normalizar_url
from nucleo.resiliencia import Breaker
from nucleo.seguridad import fijar_proveedor_clave
from sesiones_service.main import BaseSesiones, app as sesiones
from tests.helpers import CLAVE, token
from tutores_service.main import BaseTutores, app as tutores


def h(t: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {t}"}


def test_normalizar_url_neon_asyncpg():
    url = "postgresql://u:clave@ep-demo.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    limpia, args = normalizar_url(url)
    assert limpia.startswith("postgresql+asyncpg://")
    assert "sslmode" not in limpia
    assert "channel_binding" not in limpia
    assert args["ssl"] is True
    assert args["timeout"] == 30


async def test_tutores_crear_conflicto_409_y_patch(monkeypatch):
    fijar_proveedor_clave(lambda kid: CLAVE.public_key())
    async with tutores.router.lifespan_context(tutores):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=tutores), base_url="http://t"
        ) as c:
            tid = f"TUT-{uuid.uuid4().hex[:6]}"
            cab = h(token(scope="tutores:escribir"))
            r1 = await c.post(
                "/v1/tutores",
                headers=cab,
                json={
                    "id": tid,
                    "nombre": "Prof. Prueba",
                    "materia": "Sistemas Distribuidos",
                    "cupos_disponibles": 5,
                },
            )
            assert r1.status_code == 201
            # Duplicado -> 409
            r_dup = await c.post(
                "/v1/tutores",
                headers=cab,
                json={
                    "id": tid,
                    "nombre": "Prof. Prueba",
                    "materia": "Sistemas Distribuidos",
                    "cupos_disponibles": 5,
                },
            )
            assert r_dup.status_code == 409
            # Patch cupos -> 200
            r_patch = await c.patch(
                f"/v1/tutores/{tid}",
                headers=cab,
                json={"cupos_disponibles": 2},
            )
            assert r_patch.status_code == 200
            assert r_patch.json()["cupos_disponibles"] == 2
            # Cuerpo inválido -> 422
            r_inv = await c.patch(
                f"/v1/tutores/{tid}",
                headers=cab,
                json={"cupos_disponibles": -1},
            )
            assert r_inv.status_code == 422
            # Sin scope -> 403
            r_forb = await c.post(
                "/v1/tutores",
                headers=h(token(scope="sesiones:leer")),
                json={
                    "id": "TUT-X",
                    "nombre": "X",
                    "materia": "Y",
                    "cupos_disponibles": 1,
                },
            )
            assert r_forb.status_code == 403


async def test_tutores_persiste_tras_reinicio(tmp_path, monkeypatch):
    fijar_proveedor_clave(lambda kid: CLAVE.public_key())
    url_real = os.environ.get("TH_DATABASE_URL", "")
    url_prueba = (
        url_real
        if url_real.startswith("postgresql")
        else f"sqlite+aiosqlite:///{tmp_path / 'tutores_persist.db'}"
    )
    import tutores_service.main as tm

    monkeypatch.setattr(tm, "db", BaseDatos(url_prueba, BaseTutores.metadata))
    monkeypatch.setattr(tm, "salud", tm.router_salud({"datos": tm.db.sonda}))

    tid = f"RE-{uuid.uuid4().hex[:6]}"
    async with tm.app.router.lifespan_context(tm.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=tm.app), base_url="http://t"
        ) as c:
            r = await c.post(
                "/v1/tutores",
                headers=h(token(scope="tutores:escribir")),
                json={
                    "id": tid,
                    "nombre": "Prof. Persistencia",
                    "materia": "Cloud",
                    "cupos_disponibles": 3,
                },
            )
            assert r.status_code == 201

    # Segundo arranque: el dato debe seguir en la base.
    monkeypatch.setattr(tm, "db", BaseDatos(url_prueba, BaseTutores.metadata))
    async with tm.app.router.lifespan_context(tm.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=tm.app), base_url="http://t"
        ) as c:
            ids = [t["id"] for t in (await c.get("/v1/tutores")).json()]
            assert tid in ids


async def test_sesiones_persiste_tras_reinicio(tmp_path, monkeypatch):
    fijar_proveedor_clave(lambda kid: CLAVE.public_key())
    url_real = os.environ.get("TH_DATABASE_URL", "")
    url_prueba = (
        url_real
        if url_real.startswith("postgresql")
        else f"sqlite+aiosqlite:///{tmp_path / 'sesiones_persist.db'}"
    )
    import sesiones_service.main as sm

    monkeypatch.setattr(sm, "db", BaseDatos(url_prueba, BaseSesiones.metadata))
    monkeypatch.setattr(sm, "salud", sm.router_salud({"datos": sm.db.sonda}))

    async with sm.app.router.lifespan_context(sm.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=sm.app), base_url="http://t"
        ) as c:
            r = await c.post(
                "/v1/sesiones",
                headers=h(token(sub="est-persist")),
                json={
                    "tutor_id": "TUT-01",
                    "materia": "Arquitectura",
                    "duracion_min": 60,
                    "modalidad": "virtual",
                },
            )
            assert r.status_code == 201
            sid = r.json()["id"]

    monkeypatch.setattr(sm, "db", BaseDatos(url_prueba, BaseSesiones.metadata))
    async with sm.app.router.lifespan_context(sm.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=sm.app), base_url="http://t"
        ) as c:
            r_get = await c.get(
                f"/v1/sesiones/{sid}",
                headers=h(token(sub="est-persist")),
            )
            assert r_get.status_code == 200
            assert r_get.json()["id"] == sid


async def test_bff_crea_y_cancela_sesion(monkeypatch):
    fijar_proveedor_clave(lambda kid: CLAVE.public_key())
    monkeypatch.setattr(bff, "br_sesiones", Breaker("sesiones"))
    async with sesiones.router.lifespan_context(sesiones):
        monkeypatch.setattr(
            bff,
            "http_sesiones",
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=sesiones), base_url="http://x"
            ),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=bff.app), base_url="http://x"
        ) as c:
            cab = h(token(sub="est-bff"))
            r = await c.post(
                "/v1/sesiones",
                headers=cab,
                json={
                    "tutor_id": "TUT-02",
                    "materia": "Bases de Datos",
                    "duracion_min": 45,
                    "modalidad": "presencial",
                },
            )
            assert r.status_code == 201
            sid = r.json()["id"]
            r_del = await c.delete(f"/v1/sesiones/{sid}", headers=cab)
            assert r_del.status_code == 204


async def test_jwt_desde_entorno_pem(monkeypatch):
    pub_pem = CLAVE.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8").strip().replace("\n", "\\n")
    fijar_proveedor_clave(None)
    monkeypatch.setenv("TH_JWT_PUBLIC_KEY", pub_pem)
    ajustes.cache_clear()
    try:
        async with sesiones.router.lifespan_context(sesiones):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=sesiones), base_url="http://t"
            ) as c:
                r = await c.get("/v1/sesiones/mias", headers=h(token(sub="est-pem")))
                assert r.status_code == 200
    finally:
        ajustes.cache_clear()
        fijar_proveedor_clave(lambda kid: CLAVE.public_key())
