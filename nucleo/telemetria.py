"""S6 — Logs estructurados en JSON con trace_id/span_id y trazas W3C OpenTelemetry."""

import json
import logging
import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


class FormatoJson(logging.Formatter):
    """Formatea los registros de log en JSON incluyendo trace_id y span_id activos."""

    def format(self, r: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        return json.dumps(
            {
                "nivel": r.levelname,
                "msg": r.getMessage(),
                "logger": r.name,
                "trace_id": format(ctx.trace_id, "032x")
                if ctx.is_valid
                else None,
                "span_id": format(ctx.span_id, "016x")
                if ctx.is_valid
                else None,
            },
            ensure_ascii=False,
        )


def configurar_logs() -> None:
    h = logging.StreamHandler()
    h.setFormatter(FormatoJson())
    raiz = logging.getLogger()
    raiz.handlers[:] = [h]
    raiz.setLevel(logging.INFO)


def instrumentar(app, servicio: str, exportador=None) -> TracerProvider:
    """Instrumenta FastAPI y httpx para propagar cabeceras W3C `traceparent`."""
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    prov = TracerProvider(resource=Resource.create({"service.name": servicio}))
    if exportador is None and os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
            OTLPSpanExporter,
        )

        exportador = OTLPSpanExporter()
    if exportador is not None:
        prov.add_span_processor(BatchSpanProcessor(exportador))
    FastAPIInstrumentor.instrument_app(app, tracer_provider=prov)
    HTTPXClientInstrumentor().instrument(tracer_provider=prov)
    return prov
