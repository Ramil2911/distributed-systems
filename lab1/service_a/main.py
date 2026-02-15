import asyncio
import os
import uuid

import httpx
from fastapi import FastAPI
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

SERVICE_NAME = "delivery-sender"
MAX_RETRIES = 3
RETRY_TIMEOUT = 10.0
BACKOFF = 2.0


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
HTTPXClientInstrumentor().instrument()

app = FastAPI()
FastAPIInstrumentor.instrument_app(app)

meter = metrics.get_meter(SERVICE_NAME, None)
messages_sent_counter = meter.create_counter(
    "delivery_messages_sent_total",
    description="Total messages sent to ServiceB",
)


async def _fire_and_forget_post(url: str, payload: dict) -> None:
    async with httpx.AsyncClient() as c:
        await c.post(url, json=payload)


async def send_scenario1(client: httpx.AsyncClient, url: str, payload: dict) -> None:
    """Fire-and-forget, no retry."""
    asyncio.create_task(_fire_and_forget_post(url, payload))


async def send_scenario2(client: httpx.AsyncClient, url: str, payload: dict) -> None:
    """Wait for response + retry on error/timeout."""
    for attempt in range(MAX_RETRIES):
        try:
            r = await client.post(url, json=payload, timeout=RETRY_TIMEOUT)
            r.raise_for_status()
            return
        except Exception:
            if attempt == MAX_RETRIES - 1:
                raise
            await asyncio.sleep(BACKOFF**attempt)


async def send_scenario3(client: httpx.AsyncClient, url: str, payload: dict) -> None:
    """Same as scenario 2, payload already contains message_id."""
    await send_scenario2(client, url, payload)


SCENARIO_HANDLERS = {
    1: send_scenario1,
    2: send_scenario2,
    3: send_scenario3,
}


@app.post("/api/message")
async def api_message(body: dict):
    message_id = body.get("message_id") or str(uuid.uuid4())
    payload = {**body, "message_id": message_id}

    messages_sent_counter.add(1, {"message_id": message_id})

    scenario = get_scenario()
    handler = SCENARIO_HANDLERS.get(scenario, send_scenario1)

    service_b_url = os.getenv("SERVICE_B_URL", "http://localhost:10002")
    target = f"{service_b_url.rstrip('/')}/api/message"

    async with httpx.AsyncClient() as client:
        await handler(client, target, payload)

    return {"status": "ok", "message_id": message_id}
