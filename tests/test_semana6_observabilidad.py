import json
import logging

import httpx
from fastapi import FastAPI, Request
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from nucleo.telemetria import FormatoJson, instrumentar


async def test_log_lleva_trace_id_y_el_contexto_se_propaga():
    exp = InMemorySpanExporter()
    app = FastAPI()
    prov = instrumentar(app, "tutorhub-demo")
    prov.add_span_processor(SimpleSpanProcessor(exp))
    capturado = {}

    @app.get("/x")
    async def x(request: Request):
        rec = logging.LogRecord("t", logging.INFO, "", 0, "consulta tutores", None, None)
        capturado["log"] = json.loads(FormatoJson().format(rec))
        return {}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        await c.get(
            "/x",
            headers={
                "traceparent": "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
            },
        )
    assert capturado["log"]["trace_id"] == "0af7651916cd43dd8448eb211c80319c"
    assert capturado["log"]["span_id"] is not None
