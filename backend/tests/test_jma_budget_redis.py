"""Optional real Redis checks; use an isolated local Redis instance."""
import asyncio
import os
import unittest
import uuid

import redis.asyncio as redis

from services.port_forecasts import JMA_BUDGET_SCRIPT


@unittest.skipUnless(os.getenv('JMA_TEST_REDIS_URL'), 'isolated Redis URL required')
class JmaBudgetRedisTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cache = redis.from_url(os.environ['JMA_TEST_REDIS_URL'], max_connections=200)
        self.prefix = 'test:jma:' + uuid.uuid4().hex + ':'

    async def asyncTearDown(self):
        keys = [key async for key in self.cache.scan_iter(self.prefix + '*')]
        if keys:
            await self.cache.delete(*keys)
        await self.cache.aclose()

    def keys(self, port):
        return [self.prefix + port] + [self.prefix + p for p in ('minute', 'hour', 'day', 'month', 'sequence')]

    async def reserve(self, port):
        return await self.cache.eval(JMA_BUDGET_SCRIPT, 6, *self.keys(port))

    async def test_concurrent_refreshes_share_one_reservation(self):
        results = await asyncio.gather(*(self.reserve('port') for _ in range(30)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(await self.cache.zcard(self.keys('port')[1]), 1)

    async def test_minute_budget_blocks_before_upstream_limit(self):
        results = await asyncio.gather(*(self.reserve(str(i)) for i in range(150)))
        self.assertEqual(sum(results), 120)

    async def test_all_windows_block_and_expired_entries_are_pruned(self):
        now = int((await self.cache.time())[0])
        for index, limit in enumerate((120, 1500, 8000, 240000), 1):
            keys = self.keys('port' + str(index))
            await self.cache.zadd(keys[index], {str(i): now for i in range(limit)})
            self.assertEqual(await self.reserve('port' + str(index)), 0)
            await self.cache.delete(keys[index])
        await self.cache.zadd(self.keys('last')[1], {'expired': now - 61})
        self.assertEqual(await self.reserve('last'), 1)
        self.assertEqual(await self.cache.zcard(self.keys('last')[1]), 1)
