import httpx
import pytest

from nucleo.resiliencia import Breaker, CircuitoAbierto, con_fallback, con_reintento


async def test_reintento_con_jitter_acotado():
    esperas, n = [], {"i": 0}

    async def dormir(s):
        esperas.append(s)

    async def f():
        n["i"] += 1
        if n["i"] < 3:
            raise httpx.ConnectError("x")
        return "ok"

    assert await con_reintento(f, intentos=3, dormir=dormir) == "ok"
    assert len(esperas) == 2 and esperas[0] <= 0.1 and esperas[1] <= 0.2


async def test_no_se_reintenta_un_4xx():
    n = {"i": 0}

    async def f():
        n["i"] += 1
        raise httpx.HTTPStatusError(
            "400",
            request=httpx.Request("GET", "http://x"),
            response=httpx.Response(400),
        )

    with pytest.raises(httpx.HTTPStatusError):
        await con_reintento(f)
    assert n["i"] == 1


async def test_breaker_abre_semiabre_y_cierra():
    t = {"v": 0.0}
    b = Breaker(
        "dep",
        minimo=4,
        reposo_s=10,
        pruebas=2,
        reloj=lambda: t["v"],
    )

    async def mal():
        raise httpx.ConnectError("x")

    async def bien():
        return 1

    for _ in range(4):
        with pytest.raises(httpx.ConnectError):
            await b.llamar(mal)
    assert b.estado == "OPEN"
    with pytest.raises(CircuitoAbierto):
        await b.llamar(bien)
    t["v"] = 11.0
    await b.llamar(bien)
    assert b.estado == "HALF_OPEN"
    await b.llamar(bien)
    assert b.estado == "CLOSED"


async def test_4xx_no_abre_el_circuito():
    b = Breaker("dep", minimo=2)

    async def c404():
        raise httpx.HTTPStatusError(
            "404",
            request=httpx.Request("GET", "http://x"),
            response=httpx.Response(404),
        )

    for _ in range(5):
        with pytest.raises(httpx.HTTPStatusError):
            await b.llamar(c404)
    assert b.estado == "CLOSED"


async def test_fallback_no_inventa_datos():
    async def f():
        raise httpx.ConnectError("x")

    r = await con_fallback(f, lambda e: {"disponible": False})
    assert r == {"disponible": False}
