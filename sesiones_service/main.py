"""Servicio CORE: sesiones de tutoría (PostgreSQL propio). Protegido con JWT, scopes y anti-BOLA."""

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Security
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from nucleo.config import ajustes
from nucleo.db import BaseDatos
from nucleo.salud import router_salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar

configurar_logs()
log = logging.getLogger("sesiones")
cfg = ajustes()


class BaseSesiones(DeclarativeBase):
    pass


class Sesion(BaseSesiones):
    __tablename__ = "sesiones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tutor_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    materia: Mapped[str] = mapped_column(String(80), nullable=False)
    duracion_min: Mapped[int] = mapped_column(Integer, nullable=False)
    modalidad: Mapped[str] = mapped_column(String(20), nullable=False)
    estudiante_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    creado: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class NuevaSesion(BaseModel):
    tutor_id: str = Field(min_length=2, max_length=20)
    materia: str = Field(min_length=2, max_length=80)
    duracion_min: int = Field(ge=30, le=120)
    modalidad: Literal["virtual", "presencial"] = "virtual"


def _salida(f: Sesion) -> dict:
    return {
        "id": f.id,
        "tutor_id": f.tutor_id,
        "materia": f.materia,
        "duracion_min": f.duracion_min,
        "modalidad": f.modalidad,
        "estudiante_id": f.estudiante_id,
        "creado": f.creado.isoformat(),
    }


db = BaseDatos(cfg.database_url.get_secret_value(), BaseSesiones.metadata)
salud = router_salud({"datos": db.sonda})


async def get_sesion():
    async for s in db.sesion():
        yield s


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.crear_tablas()
    salud.estado["arrancado"] = True  # type: ignore[attr-defined]
    yield
    await db.cerrar()


app = FastAPI(title="sesiones-service", version="2.0.0", lifespan=lifespan)
app.include_router(salud)
instrumentar(app, "sesiones-service")


@app.post("/v1/sesiones", status_code=201)
async def crear(
    s_in: NuevaSesion,
    yo: Identidad = Security(identidad_actual, scopes=["sesiones:escribir"]),
    s: AsyncSession = Depends(get_sesion),
) -> dict:
    # El dueño (estudiante_id) sale del TOKEN, jamás del cuerpo (anti mass assignment).
    fila = Sesion(
        tutor_id=s_in.tutor_id,
        materia=s_in.materia,
        duracion_min=s_in.duracion_min,
        modalidad=s_in.modalidad,
        estudiante_id=yo.sub,
    )
    s.add(fila)
    await s.commit()
    await s.refresh(fila)
    log.info("Sesión %d agendada", fila.id)
    return _salida(fila)


@app.get("/v1/sesiones/mias")
async def mios(
    yo: Identidad = Security(identidad_actual, scopes=["sesiones:leer"]),
    s: AsyncSession = Depends(get_sesion),
) -> list[dict]:
    q = (
        select(Sesion)
        .where(Sesion.estudiante_id == yo.sub)
        .order_by(Sesion.id)
    )
    filas = (await s.execute(q)).scalars().all()
    return [_salida(f) for f in filas]


@app.get("/v1/sesiones/{sesion_id}")
async def obtener(
    sesion_id: int,
    yo: Identidad = Security(identidad_actual, scopes=["sesiones:leer"]),
    s: AsyncSession = Depends(get_sesion),
) -> dict:
    fila = await s.get(Sesion, sesion_id)
    # Anti-BOLA: si pertenece a otro estudiante, responde 404 (no 403) para no filtrar existencia.
    if fila is None or fila.estudiante_id != yo.sub:
        raise HTTPException(404, "Sesión no encontrada")
    return _salida(fila)


@app.delete("/v1/sesiones/{sesion_id}", status_code=204)
async def cancelar(
    sesion_id: int,
    yo: Identidad = Security(identidad_actual, scopes=["sesiones:escribir"]),
    s: AsyncSession = Depends(get_sesion),
) -> None:
    fila = await s.get(Sesion, sesion_id)
    if fila is None or fila.estudiante_id != yo.sub:
        raise HTTPException(404, "Sesión no encontrada")
    await s.delete(fila)
    await s.commit()
