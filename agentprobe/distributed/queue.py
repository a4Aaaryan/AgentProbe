"""Redis Streams carries stable task references; PostgreSQL owns task payloads."""

from redis.exceptions import ResponseError


class RedisQueue:
    group = "workers-v1"

    def __init__(self, client, namespace):
        self.client, self.namespace = client, namespace
        self.stream = f"agentprobe:{namespace}:tasks"
        self._reclaim_cursor = "0-0"
        self._cleanup_cursor = "-"

    async def initialize(self):
        try:
            await self.client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if not str(exc).startswith("BUSYGROUP"):
                raise

    async def publish(self, task_id):
        # Do not trim the stream: trimming can destroy unacknowledged work.
        return await self.client.xadd(self.stream, {"task_id": task_id})

    async def receive(self, consumer, block_ms=1000):
        response = await self.client.xreadgroup(self.group, consumer, {self.stream: ">"},
                                               count=1, block=block_ms)
        if not response:
            return None
        message_id, fields = response[0][1][0]
        return message_id, fields["task_id"]

    async def acknowledge(self, message_id):
        return await self.client.xack(self.stream, self.group, message_id)

    async def reclaim(self, consumer, idle_ms=1000):
        response = await self.client.xautoclaim(self.stream, self.group, consumer,
                                               idle_ms, self._reclaim_cursor, count=1)
        self._reclaim_cursor = response[0]
        if not response[1]:
            return None
        message_id, fields = response[1][0]
        return message_id, fields["task_id"]

    async def cleanup(self, store, limit=100):
        """Delete only immutable terminal tasks, including their duplicate PEL entries.

        No MAXLEN/XTRIM: neither stream age nor length establishes completion.
        This stream is owned exclusively by this one consumer group.
        """
        rows = await self.client.xrange(self.stream, min=self._cleanup_cursor, count=limit)
        self._cleanup_cursor = f"({rows[-1][0]}" if len(rows) == limit else "-"
        terminal = await store.terminal_ids(self.namespace, [fields["task_id"] for _, fields in rows])
        ids = [message_id for message_id, fields in rows if fields["task_id"] in terminal]
        if ids:
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.xack(self.stream, self.group, *ids)
                pipe.xdel(self.stream, *ids)
                await pipe.execute()
        return len(ids)

    async def close(self):
        await self.client.aclose()
