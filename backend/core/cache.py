"""可选 Redis 缓存和限流，应用与工作流共用。默认使用进程内限流。"""

import hashlib
import json
from collections import Counter
from time import time


class Cache:
    """缓存只存结构化查询的结果，按身份、权限、快照与条件隔离。"""

    def __init__(self, url):
        """连接由管理员指定的 Redis。"""
        from redis.asyncio import Redis

        self.redis = Redis.from_url(url, socket_timeout=3) if url else None
        self.hits = Counter()
        self.minute = 0

    async def allowed(self, actor, limit):
        """按分钟限制提交次数。"""
        period = int(time() / 60)
        key = "atlas:v5:limit:" + str(period) + ":" + hashlib.sha256(actor.encode()).hexdigest()
        if self.redis:
            async with self.redis.pipeline() as pipeline:
                count, _ = await pipeline.incr(key).expire(key, 90).execute()
                return count <= limit
        if self.minute != period:
            self.hits.clear()
            self.minute = period
        self.hits[key] += 1
        return self.hits[key] <= limit

    async def standard(self, args, execute):
        """仅对不可变快照的标准查询短时缓存。"""
        if not self.redis:
            return await execute()
        key = "atlas:v5:results:" + hashlib.sha256(json.dumps(args, sort_keys=True).encode()).hexdigest()
        if value := await self.redis.get(key):
            return json.loads(value)
        result = await execute()
        if result["status"] == "ok":
            await self.redis.setex(key, 60, json.dumps(result, default=str))
        return result
