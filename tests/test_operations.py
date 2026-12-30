"""V5.7 运维测试。使用内存缓存替身和 OpenTelemetry 本地收集器，验证范围隔离和追踪。"""

from unittest.mock import AsyncMock
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from backend.core.cache import Cache
from backend.observability.tracing import provider


class KeyValue:
    """只模拟 Redis 已用到的两个结果缓存命令。"""

    def __init__(self):
        """每个测试单独保存键值。"""
        self.values = {}

    async def get(self, key):
        """命中返回先前的 JSON。"""
        return self.values.get(key)

    async def setex(self, key, ttl, content):
        """检查缓存最长时间，保存当前写入。"""
        assert ttl == 60
        self.values[key] = content


@pytest.mark.asyncio
async def test_cache():
    """相同用户重复问题命中，权限或日期变化必须重新执行。"""
    cache = Cache("")
    cache.redis = KeyValue()
    load = AsyncMock(return_value={"status": "ok", "count": 3})
    for who, scope, date in [("a", "DE", 1), ("a", "DE", 1), ("a", "IT", 1), ("b", "IT", 1), ("b", "IT", 2)]:
        assert (await cache.standard([who, scope, date], load))["count"] == 3
    assert load.await_count == 4
    fail = AsyncMock(return_value={"status": "uncovered"})
    await cache.standard(["unknown"], fail)
    await cache.standard(["unknown"], fail)
    assert fail.await_count == 2


@pytest.mark.asyncio
async def test_limit(monkeypatch):
    """模拟两名用户和两个时间段，不依赖系统时钟。"""
    cache = Cache("")
    monkeypatch.setattr("backend.core.cache.time", lambda: 120)
    assert await cache.allowed("one", 1)
    assert not await cache.allowed("one", 1)
    assert await cache.allowed("another", 1)
    monkeypatch.setattr("backend.core.cache.time", lambda: 180)
    assert await cache.allowed("one", 1)


def test_tracing():
    """确认默认追踪只需本地收集器，父子 span 使用相同追踪标识。"""
    trace = provider(SimpleNamespace(trace_url=""))
    sink = InMemorySpanExporter()
    trace.add_span_processor(SimpleSpanProcessor(sink))
    tracer = trace.get_tracer("atlas")
    with tracer.start_as_current_span("agent.run"):
        with tracer.start_as_current_span("query.count") as span:
            span.set_attribute("cache.hit", True)
    child, parent = sink.get_finished_spans()
    assert child.parent.span_id == parent.context.span_id
    assert child.attributes["cache.hit"]
    trace.shutdown()
