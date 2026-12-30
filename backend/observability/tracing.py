"""应用追踪。默认仅本地审计，可显式接入 Langfuse 的 OTLP HTTP traces 端点。"""

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider


def provider(cfg):
    """仅导出匿名 span 与数值，不包含聊天原文、用户邮箱或密钥。"""
    trace = TracerProvider(resource=Resource.create({"service.name": "dealer-atlas-v5"}))
    if cfg.trace_url:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        headers = {"Authorization": cfg.trace_auth} if cfg.trace_auth else {}
        trace.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=cfg.trace_url, headers=headers))
        )
    return trace
