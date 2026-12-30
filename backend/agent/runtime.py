"""任务级工具注册与调用预算，绑定来自认证层的权限。供图节点和报告循环使用。"""

import asyncio
from time import perf_counter

from backend.database.connection import owner
from backend.database.models import Event
from backend.warehouse import Scope


class Runtime:
    """每个请求新建一份执行上下文，不将连接、密钥和模型写入检查点。"""

    def __init__(self, app, user, run_id, queue):
        """把预算、身份与本轮进度流绑定。"""
        self.app, self.user, self.run_id, self.queue = app, user, run_id, queue
        self.scope = Scope(tenant_id=user.tenant, countries=user.markets, brands=user.brands)
        self.metrics = {"tokens": 0, "calls": 0, "tools": 0, "cache_hits": 0}
        self.steps = []
        self.started = perf_counter()
        self.tracer = app.trace.get_tracer("atlas")
        self.index_scope = dict(user=user.id, tenant=user.tenant)

    def step(self, label):
        """发送可公开的进度，不暴露模型内部推理。"""
        self.steps.append(label)
        self.queue.put_nowait({"type": "step", "text": label})

    async def ask(self, prompt, data, schema, name):
        """对模型调用记录时长和使用量，不记录正文。"""
        with self.tracer.start_as_current_span(
            name, record_exception=False, set_status_on_exception=False
        ) as span:
            result = await self.app.model.ask(prompt, data, schema, name, self.metrics)
            span.set_attribute("atlas.tokens.cumulative", self.metrics["tokens"])
            return result

    async def fixed(self, query):
        """标准查询共享范围控制，报告循环逐次检查预算。"""
        self.metrics["tools"] += 1
        if self.metrics["tools"] > 24:
            raise ValueError("超过查询预算")

        cached = True

        async def execute():
            """缓存未命中时读取固定快照。"""
            nonlocal cached
            cached = False
            return await asyncio.to_thread(self.app.wh.run, query, self.scope)

        key = [self.user.id, self.scope.model_dump(), query.model_dump(), self.app.wh.as_of]
        with self.tracer.start_as_current_span(
            "query." + query.action, record_exception=False, set_status_on_exception=False
        ) as span:
            data = await self.app.cache.standard(key, execute)
            self.metrics["cache_hits"] += int(cached)
            span.set_attribute("cache.hit", cached)
        self.audit(query.action, data)
        return data

    def audit(self, tool, result):
        """保存 SQL 结构与结果规模。"""
        info = {"status": result["status"], "rows": len(result.get("rows", [])), "sql": result.get("sql")}
        with self.app.db.begin() as db:
            db.add(Event(**owner(self.user), run_id=self.run_id, tool=tool, detail=info))
