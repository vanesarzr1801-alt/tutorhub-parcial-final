"""S6 — Resiliencia: timeouts por dependencia, retry con jitter, Circuit Breaker y fallback.

Composición obligatoria: breaker( retry( llamada ) ).
Los reintentos ocurren en una sola capa (BFF) para evitar amplificación de carga.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

TRANSITORIOS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.PoolTimeout,
)


def cliente_http(
    base_url: str,
    conexion_ms: int,
    lectura_ms: int,
    max_conexiones: int = 20,
    max_keepalive: int | None = None,
) -> httpx.AsyncClient:
    """Crea un cliente HTTP (pool = bulkhead) dedicado por dependencia."""
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(
            connect=conexion_ms / 1000,
            read=lectura_ms / 1000,
            write=10.0,
            pool=5.0,
        ),
        limits=httpx.Limits(
            max_connections=max_conexiones,
            max_keepalive_connections=(
                max_conexiones if max_keepalive is None else max_keepalive
            ),
        ),
    )


async def con_reintento(
    llamada: Callable[[], Awaitable[Any]],
    intentos: int = 3,
    base_s: float = 0.1,
    tope_s: float = 1.0,
    dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Any:
    """Backoff exponencial con jitter completo, solo para fallos transitorios."""
    for n in range(intentos):
        try:
            return await llamada()
        except TRANSITORIOS:
            if n == intentos - 1:
                raise
            await dormir(random.uniform(0, min(tope_s, base_s * 2**n)))


class CircuitoAbierto(RuntimeError):
    """Se lanza cuando el Circuit Breaker está en estado OPEN."""


def culpa_del_llamador(exc: BaseException) -> bool:
    """Un 4xx es error del cliente, no fallo de la dependencia."""
    return (
        isinstance(exc, httpx.HTTPStatusError)
        and 400 <= exc.response.status_code < 500
    )


class Breaker:
    """Circuit Breaker de tres estados: CLOSED -> OPEN -> HALF_OPEN -> CLOSED."""

    def __init__(
        self,
        nombre: str,
        umbral: float = 0.5,
        minimo: int = 10,
        ventana_s: float = 30.0,
        reposo_s: float = 15.0,
        pruebas: int = 2,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self.nombre = nombre
        self.umbral = umbral
        self.minimo = minimo
        self.ventana_s = ventana_s
        self.reposo_s = reposo_s
        self.pruebas = pruebas
        self.estado = "CLOSED"
        self._eventos: deque[tuple[float, bool]] = deque()
        self._desde = 0.0
        self._ok = 0
        self._reloj = reloj

    def _tasa(self) -> tuple[int, float]:
        corte = self._reloj() - self.ventana_s
        while self._eventos and self._eventos[0][0] < corte:
            self._eventos.popleft()
        n = len(self._eventos)
        if n == 0:
            return 0, 0.0
        fallos = sum(1 for _, ok in self._eventos if not ok)
        return n, fallos / n

    def _registrar(self, ok: bool) -> None:
        self._eventos.append((self._reloj(), ok))
        if ok:
            if self.estado == "HALF_OPEN":
                self._ok += 1
                if self._ok >= self.pruebas:
                    self.estado, self._ok = "CLOSED", 0
                    self._eventos.clear()
            return
        n, tasa = self._tasa()
        if self.estado == "HALF_OPEN" or (
            n >= self.minimo and tasa >= self.umbral
        ):
            self.estado, self._desde, self._ok = "OPEN", self._reloj(), 0

    async def llamar(self, f: Callable[[], Awaitable[Any]]) -> Any:
        if self.estado == "OPEN":
            if self._reloj() - self._desde < self.reposo_s:
                raise CircuitoAbierto(self.nombre)
            self.estado, self._ok = "HALF_OPEN", 0
        try:
            r = await f()
        except Exception as exc:
            self._registrar(culpa_del_llamador(exc))
            raise
        self._registrar(True)
        return r


async def con_fallback(
    llamada: Callable[[], Awaitable[Any]],
    fallback: Callable[[Exception], Any],
) -> Any:
    """Degradación elegante: el fallback nunca inventa datos."""
    try:
        return await llamada()
    except (CircuitoAbierto, httpx.HTTPError) as exc:
        return fallback(exc)
