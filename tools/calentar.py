"""Script de calentamiento previo a la sustentación (despierta servicios dormidos en Render).

No ejecutar en bucle ni con cron: agotaría la bolsa mensual de 750 horas.
"""

from __future__ import annotations

import sys
import time

import httpx


def calentar(urls: list[str]) -> int:
    fallos = 0
    for base in urls:
        base = base.rstrip("/")
        ruta = "/health/live" if "bff" in base else "/health/ready"
        inicio = time.monotonic()
        try:
            r = httpx.get(f"{base}{ruta}", timeout=90.0)
            duracion = time.monotonic() - inicio
            print(f"{base}{ruta}: {r.status_code} en {duracion:.1f} s")
            if r.status_code >= 400:
                fallos += 1
        except Exception as exc:
            duracion = time.monotonic() - inicio
            print(f"{base}{ruta}: ERROR ({type(exc).__name__}) en {duracion:.1f} s")
            fallos += 1
    return fallos


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python tools/calentar.py <url_tutores> <url_sesiones> <url_bff>")
        raise SystemExit(1)
    raise SystemExit(calentar(sys.argv[1:]))
