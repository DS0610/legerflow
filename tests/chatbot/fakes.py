"""In-memory implementation of the Redis CAS contract for lifecycle tests.

The actual Lua adapter is separately tested by opt-in Redis integration tests.
"""

from unittest.mock import AsyncMock

from agent.chatbot.memory.config import ChatMemorySettings
from agent.chatbot.memory.redis_store import RedisConversations


class MemoryRedis:
    def __init__(self):
        self.values = {}
        self.scores = {}
        self.expiry = {}
        self.aclose = AsyncMock()
        self.fail = False

    async def get(self, key):
        if self.fail:
            raise OSError("synthetic storage outage")
        return self.values.get(key)

    async def eval(self, script, numkeys, *args):
        if self.fail:
            raise OSError("synthetic storage outage")
        key, active_key, due_key, expected, raw, cid, state, member, due_at, grace = args
        if self.values.get(key, "") != expected:
            return 0
        active = self.values.get(active_key)
        if state == "active" and active and active != cid:
            return -1
        self.values[key] = raw
        if state == "active":
            self.values[active_key] = cid
        elif active == cid:
            self.values.pop(active_key, None)
        if state == "archived":
            self.scores.pop(member, None)
            self.expiry[key] = int(grace)
        else:
            self.scores[member] = float(due_at)
        return 1

    async def zrangebyscore(self, name, minimum, maximum, *, start, num):
        return sorted(key for key, score in self.scores.items() if score <= maximum)[
            start : start + num
        ]


def memory_store(**settings):
    return RedisConversations(MemoryRedis(), ChatMemorySettings(_env_file=None, **settings))
