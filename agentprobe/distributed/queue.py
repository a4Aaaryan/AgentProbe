"""Redis Streams carries stable task references; PostgreSQL owns task payloads."""

from redis.exceptions import ResponseError


class RedisQueue:
    group = "workers-v1"

    def __init__(self, client, namespace):
        self.client, self.namespace = client, namespace
        self.stream = f"agentprobe:{namespace}:tasks"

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

    async def close(self):
        await self.client.aclose()
