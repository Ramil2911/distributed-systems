import os
import uuid
from typing import Any

from fastapi import FastAPI
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

SERVICE_NAME = "delivery-receiver"

_idempotent_cache: dict[str, dict[str, Any]] = {}


def get_scenario() -> int:
    return int(os.getenv("SCENARIO", "1"))


def setup_telemetry() -> None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317").rstrip("/")
    resource = Resource.create({"service.name": SERVICE_NAME})
    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=endpoint, insecure=True),
        export_interval_millis=1000,
    )
    provider = MeterProvider(resource=resource, metric_readers=[reader])
    metrics.set_meter_provider(provider)


setup_telemetry()

app = FastAPI()
FastAPIInstrumentor.instrument_app(app)

meter = metrics.get_meter(SERVICE_NAME, None)
messages_received_counter = meter.create_counter(
    "delivery_messages_received_total",
    description="Total messages received and processed",
)


def _do_business_logic(body: dict) -> dict:
    """Placeholder business logic."""
    return {"processed": True, "payload": body}


def handle_message_scenario_12(message_id: str, body: dict) -> dict:
    result = _do_business_logic(body)
    messages_received_counter.add(1, {"message_id": message_id})
    return result


def handle_message_scenario_3(message_id: str, body: dict) -> dict:
    if message_id in _idempotent_cache:
        return _idempotent_cache[message_id]
    result = _do_business_logic(body)
    _idempotent_cache[message_id] = result
    messages_received_counter.add(1, {"message_id": message_id})
    return result


HANDLERS = {
    1: handle_message_scenario_12,
    2: handle_message_scenario_12,
    3: handle_message_scenario_3,
}


@app.post("/api/message")
async def api_message(body: dict):
    message_id = body.get("message_id") or str(uuid.uuid4())
    scenario = get_scenario()
    handler = HANDLERS.get(scenario, handle_message_scenario_12)
    result = handler(message_id, body)
    return result
