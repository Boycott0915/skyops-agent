"""OpenTelemetry 初始化、ASGI 插桩和 W3C Trace Context 传播。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter
from opentelemetry.trace import StatusCode

from skyops.core.config import Settings, get_settings


def build_provider(
    *, service_name: str = "skyops-agent", exporter: SpanExporter | None = None
) -> TracerProvider:
    # Resource 标明这是哪个服务；exporter 决定 Span 发往内存测试器
    # 或 OTLP Collector。这里只负责装配，不证明远端 Jaeger 已收到数据。
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider


def configure_telemetry(settings: Settings | None = None) -> TracerProvider:
    settings = settings or get_settings()
    exporter = (
        OTLPSpanExporter(endpoint=f"{settings.otel_exporter_endpoint}/v1/traces")
        if settings.otel_exporter_endpoint
        else None
    )
    provider = build_provider(service_name=settings.app_name, exporter=exporter)
    trace.set_tracer_provider(provider)
    return provider


def instrument_fastapi(app: FastAPI, provider: TracerProvider) -> None:
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)


def instrument_asgi(app: Any, provider: TracerProvider) -> Any:
    # MCP 不是 FastAPI 路由时，直接用 ASGI 中间件创建 SERVER Span。
    return OpenTelemetryMiddleware(app, tracer_provider=provider)


def current_trace_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    # 把当前 Span 的 trace_id/span_id 写成 W3C traceparent 请求头。
    # 服务端提取后，才能把 HTTP SERVER Span 接到同一条调用链。
    propagate.inject(headers)
    return headers


def mark_error(span: trace.Span, message: str) -> None:
    span.set_status(StatusCode.ERROR, message)
