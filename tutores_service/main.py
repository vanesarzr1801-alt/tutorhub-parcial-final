"""Servicio CORE: catálogo de tutores y disponibilidad académica (PostgreSQL propio)."""

import logging
import socket
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Response, Security
from pydantic import BaseModel, Field
from sqlalchemy import Integer, String, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from nucleo.config import ajustes
from nucleo.db import BaseDatos
from nucleo.salud import router_salud
from nucleo.seguridad import Identidad, identidad_actual
from nucleo.telemetria import configurar_logs, instrumentar

configurar_logs()
log = logging.getLogger("tutores")
cfg = ajustes()


class BaseTutores(DeclarativeBase):
    pass


class Tutor(BaseTutores):
    __tablename__ = "tutores"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    materia: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    cupos_disponibles: Mapped[int] = mapped_column(Integer, nullable=False)


SEMILLA = [
    ("TUT-01", "Profa. Laura Gómez", "Arquitectura de Software", 3),
    ("TUT-02", "Prof. Carlos Méndez", "Bases de Datos", 2),
    ("TUT-03", "Profa. Sofía Ruiz", "Redes y Seguridad", 0),
    ("TUT-04", "Prof. Andrés Torres", "Cálculo Diferencial", 4),
]


class TutorIn(BaseModel):
    id: str = Field(min_length=2, max_length=20)
    nombre: str = Field(min_length=2, max_length=80)
    materia: str = Field(min_length=2, max_length=80)
    cupos_disponibles: int = Field(ge=0, le=50)


class TutorPatch(BaseModel):
    cupos_disponibles: int = Field(ge=0, le=50)


def _salida(t: Tutor) -> dict:
    return {
        "id": t.id,
        "nombre": t.nombre,
        "materia": t.materia,
        "cupos_disponibles": t.cupos_disponibles,
    }


db = BaseDatos(cfg.database_url.get_secret_value(), BaseTutores.metadata)
salud = router_salud({"datos": db.sonda})


async def get_sesion():
    async for s in db.sesion():
        yield s


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.crear_tablas()
    async with db._fabrica() as s:
        if (await s.execute(select(Tutor).limit(1))).first() is None:
            s.add_all(
                [
                    Tutor(id=tid, nombre=nom, materia=mat, cupos_disponibles=cup)
                    for tid, nom, mat, cup in SEMILLA
                ]
            )
            await s.commit()
    salud.estado["arrancado"] = True  # type: ignore[attr-defined]
    yield
    await db.cerrar()


app = FastAPI(title="tutores-service", version="2.0.0", lifespan=lifespan)
app.include_router(salud)
instrumentar(app, "tutores-service")


@app.get("/v1/tutores")
async def listar(
    resp: Response, s: AsyncSession = Depends(get_sesion)
) -> list[dict]:
    resp.headers["X-Instancia"] = socket.gethostname()
    filas = (await s.execute(select(Tutor).order_by(Tutor.id))).scalars().all()
    log.info("Listando %d tutores", len(filas))
    return [_salida(t) for t in filas]


@app.get("/v1/tutores/{tutor_id}")
async def obtener(
    tutor_id: str, resp: Response, s: AsyncSession = Depends(get_sesion)
) -> dict:
    resp.headers["X-Instancia"] = socket.gethostname()
    t = await s.get(Tutor, tutor_id)
    if t is None:
        raise HTTPException(404, "Tutor no encontrado")
    return _salida(t)


@app.post("/v1/tutores", status_code=201)
async def crear(
    nuevo: TutorIn,
    _: Identidad = Security(identidad_actual, scopes=["tutores:escribir"]),
    s: AsyncSession = Depends(get_sesion),
) -> dict:
    if await s.get(Tutor, nuevo.id) is not None:
        raise HTTPException(409, "El tutor ya existe")
    t = Tutor(**nuevo.model_dump())
    s.add(t)
    await s.commit()
    log.info("Tutor %s creado", t.id)
    return _salida(t)


@app.patch("/v1/tutores/{tutor_id}")
async def actualizar_cupos(
    tutor_id: str,
    cambio: TutorPatch,
    _: Identidad = Security(identidad_actual, scopes=["tutores:escribir"]),
    s: AsyncSession = Depends(get_sesion),
) -> dict:
    t = await s.get(Tutor, tutor_id)
    if t is None:
        raise HTTPException(404, "Tutor no encontrado")
    t.cupos_disponibles = cambio.cupos_disponibles
    await s.commit()
    log.info("Tutor %s actualizado a %d cupos", t.id, t.cupos_disponibles)
    return _salida(t)
