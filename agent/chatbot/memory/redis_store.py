"""Redis CAS transitions prevent append/close races across API and worker processes.

Unarchived transcripts deliberately have no TTL. Only a committed PostgreSQL archive
can authorize expiry. The due index is durable Redis data, not lossy Pub/Sub events.
"""

from importlib import import_module
from typing import Protocol, cast
from uuid import UUID

from agent.chatbot.memory.config import ChatMemorySettings
from agent.chatbot.memory.models import Conversation

# One Redis deployment (standalone or Sentinel primary). A future Cluster adapter must
# partition the due index and co-locate its keys; these multi-key scripts are intentional.
CAS = """
local old = redis.call('GET', KEYS[1])
if (old or '') ~= ARGV[1] then return 0 end
local active = redis.call('GET', KEYS[2])
if ARGV[4] == 'active' and active and active ~= ARGV[3] then return -1 end
redis.call('SET', KEYS[1], ARGV[2])
if ARGV[4] == 'active' then
  redis.call('SET', KEYS[2], ARGV[3])
else
  if active == ARGV[3] then redis.call('DEL', KEYS[2]) end
end
if ARGV[4] == 'archived' then
  redis.call('ZREM', KEYS[3], ARGV[5])
  redis.call('EXPIRE', KEYS[1], ARGV[7])
else
  redis.call('ZADD', KEYS[3], ARGV[6], ARGV[5])
end
return 1
"""


class RedisConnection(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def eval(self, script: str, numkeys: int, *args: object) -> object: ...
    async def zrangebyscore(
        self, name: str, minimum: str, maximum: float, *, start: int, num: int
    ) -> list[str]: ...
    async def aclose(self) -> None: ...


class ConversationConflict(Exception):
    """The caller must refresh; no exchange was silently overwritten."""


class ConversationMissing(Exception):
    """Missing, expired and foreign conversations have the same public result."""


class ConversationLimit(Exception):
    """Start a new conversation instead of truncating an existing transcript."""


class RedisConversations:
    due_key = "flow:chat:due"

    def __init__(self, connection: RedisConnection, settings: ChatMemorySettings) -> None:
        self.connection = connection
        self.settings = settings

    @classmethod
    def connect(cls, settings: ChatMemorySettings) -> RedisConversations:
        # Delay optional driver import: unrelated APIs and unit tests remain usable before
        # requirements installation. Storage requests fail explicitly if it is unavailable.
        module = import_module("redis.asyncio")
        connection = module.Redis.from_url(
            settings.redis_url.get_secret_value(),
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=3,
            health_check_interval=30,
        )
        return cls(cast(RedisConnection, connection), settings)

    @staticmethod
    def active_key(user_id: UUID) -> str:
        return f"flow:chat:{{{user_id}}}:active"

    @staticmethod
    def key(user_id: UUID, conversation_id: UUID) -> str:
        return f"flow:chat:{{{user_id}}}:session:{conversation_id}"

    async def load(self, user_id: UUID, conversation_id: UUID) -> tuple[Conversation, str] | None:
        raw = await self.connection.get(self.key(user_id, conversation_id))
        if raw is None:
            return None
        conversation = Conversation.model_validate_json(raw)
        if conversation.user_id != user_id or conversation.id != conversation_id:
            raise ConversationMissing
        return conversation, raw

    async def current(self, user_id: UUID) -> tuple[Conversation, str] | None:
        active = await self.connection.get(self.active_key(user_id))
        return await self.load(user_id, UUID(active)) if active else None

    async def save(self, conversation: Conversation, expected: str, *, due_at: float) -> None:
        raw = conversation.model_dump_json()
        if conversation.state == "active" and (
            len(conversation.exchanges) > self.settings.max_turns
            or len(raw.encode()) > self.settings.max_bytes
        ):
            raise ConversationLimit
        result = await self.connection.eval(
            CAS,
            3,
            self.key(conversation.user_id, conversation.id),
            self.active_key(conversation.user_id),
            self.due_key,
            expected,
            raw,
            str(conversation.id),
            conversation.state,
            f"{conversation.user_id}/{conversation.id}",
            str(due_at),
            str(self.settings.archive_grace_seconds),
        )
        if result != 1:
            raise ConversationConflict

    async def due(self, now: float, *, limit: int = 50) -> list[tuple[UUID, UUID]]:
        members = await self.connection.zrangebyscore(self.due_key, "-inf", now, start=0, num=limit)
        return [
            (UUID(owner), UUID(conversation))
            for owner, conversation in (member.split("/", 1) for member in members)
        ]
