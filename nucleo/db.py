"""Persistencia asíncrona con SQLAlchemy, tolerante a bases gratuitas en reposo (Neon)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import MetaData, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Clase base declarativa para los modelos ORM de cada servicio."""


def normalizar_url(url: str) -> tuple[str, dict[str, Any]]:
    """Adapta cadenas PostgreSQL estándar (Neon) a asyncpg sin perder TLS."""
    u = make_url(url)
    if u.get_backend_name() not in ("postgresql", "postgres"):
        return url, {}
    q = dict(u.query)
    sslmode = q.pop("sslmode", None)
    q.pop("channel_binding", None)
    conectar: dict[str, Any] = {"timeout": 30}  # Tolera el despertar de Neon.
    if sslmode in ("require", "verify-ca", "verify-full"):
        conectar["ssl"] = True
    nueva = u.set(drivername="postgresql+asyncpg", query=q)
    return nueva.render_as_string(hide_password=False), conectar


class BaseDatos:
    """Encapsula el motor asíncrono, pool tolerante y sonda de readiness."""

    def __init__(self, url: str, metadata: MetaData) -> None:
        url_final, connect_args = normalizar_url(url)
        es_pg = make_url(url_final).get_backend_name() == "postgresql"
        opciones: dict[str, Any] = {"connect_args": connect_args}
        if es_pg:
            opciones.update(
                pool_pre_ping=True,
                pool_recycle=240,
                pool_size=3,
                max_overflow=2,
            )
        self.engine = create_async_engine(url_final, **opciones)
        self._fabrica = async_sessionmaker(self.engine, expire_on_commit=False)
        self.metadata = metadata

    async def crear_tablas(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(self.metadata.create_all)

    async def sesion(self) -> AsyncIterator[AsyncSession]:
        async with self._fabrica() as s:
            yield s

    async def sonda(self) -> bool:
        """Sonda de readiness: consulta exclusivamente su propia base de datos."""
        async with self.engine.connect() as c:
            await c.execute(text("SELECT 1"))
        return True

    async def cerrar(self) -> None:
        await self.engine.dispose()
