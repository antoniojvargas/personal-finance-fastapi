"""Redis-backed session management with sliding TTL and per-user session tracking."""

from __future__ import annotations

import hashlib
import json
import secrets
from uuid import UUID

import redis.asyncio as redis

from finance.core.clock import Clock, get_clock
from finance.core.config import get_settings


class SessionManager:
    """Manages user sessions in Redis with sliding TTL."""

    def __init__(
        self,
        redis_client: redis.Redis | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.settings = get_settings()
        self._redis = redis_client
        self.clock = clock or get_clock()
        self._ttl_seconds = self.settings.session_ttl_days * 24 * 60 * 60

    @property
    def redis(self) -> redis.Redis:
        """Lazy initialization of Redis client."""
        if self._redis is None:
            self._redis = redis.from_url(  # type: ignore[no-untyped-call]
                self.settings.resolved_redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._redis

    @staticmethod
    def _session_key(session_hash: str) -> str:
        """Redis key for a session: session:{sha256}."""
        return f"session:{session_hash}"

    @staticmethod
    def _user_sessions_key(user_id: UUID | str) -> str:
        """Redis key for user's session set: user_sessions:{user_id}."""
        return f"user_sessions:{user_id}"

    @staticmethod
    def generate_session_id() -> str:
        """Generate a cryptographically secure session ID (32 bytes = 256 bits)."""
        return secrets.token_hex(32)

    @staticmethod
    def hash_session_id(session_id: str) -> str:
        """Hash a session ID for storage in Redis (SHA-256 hex)."""
        return hashlib.sha256(session_id.encode()).hexdigest()

    async def create_session(
        self,
        user_id: UUID,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> str:
        """
        Create a new session for a user.

        Returns the plain session ID (to be set in HttpOnly cookie).
        Stores in Redis: session:{hash} -> {user_id, created_at, user_agent, ip_address}
        Adds session hash to user's session set for revocation tracking.
        """
        session_id = self.generate_session_id()
        session_hash = self.hash_session_id(session_id)

        session_data = {
            "user_id": str(user_id),
            "created_at": self.clock.now().isoformat(),
            "user_agent": user_agent,
            "ip_address": ip_address,
        }

        pipe = self.redis.pipeline()
        pipe.set(
            self._session_key(session_hash),
            json.dumps(session_data),
            ex=self._ttl_seconds,
        )
        pipe.sadd(self._user_sessions_key(user_id), session_hash)
        await pipe.execute()

        return session_id

    async def validate_session(self, session_id: str) -> UUID | None:
        """
        Validate a session and refresh its TTL (sliding expiration).

        Returns user_id if valid, None otherwise.
        """
        session_hash = self.hash_session_id(session_id)
        key = self._session_key(session_hash)

        # Get and refresh in one atomic operation using GETEX (Redis 6.2+)
        # GETEX gets the value and sets a new expiry
        session_json = await self.redis.getex(key, ex=self._ttl_seconds)

        if session_json is None:
            return None

        try:
            session_data = json.loads(session_json)
            return UUID(session_data["user_id"])
        except (json.JSONDecodeError, KeyError, ValueError):
            # Corrupted session data - delete it
            await self.redis.delete(key)
            return None

    async def revoke_session(self, session_id: str) -> bool:
        """
        Revoke a specific session.

        Returns True if session existed and was revoked.
        """
        session_hash = self.hash_session_id(session_id)
        key = self._session_key(session_hash)

        # Get user_id before deleting to remove from user's set
        session_json = await self.redis.get(key)
        if session_json is None:
            return False

        try:
            session_data = json.loads(session_json)
            user_id = UUID(session_data["user_id"])
        except (json.JSONDecodeError, KeyError, ValueError):
            user_id = None

        pipe = self.redis.pipeline()
        pipe.delete(key)
        if user_id:
            pipe.srem(self._user_sessions_key(user_id), session_hash)
        await pipe.execute()

        return True

    async def revoke_all_user_sessions(self, user_id: UUID) -> int:
        """
        Revoke all sessions for a user.

        Returns the number of sessions revoked.
        """
        key = self._user_sessions_key(user_id)
        session_hashes: set[str] = await self.redis.smembers(key)  # type: ignore[misc]

        if not session_hashes:
            return 0

        pipe = self.redis.pipeline()
        for session_hash in session_hashes:
            pipe.delete(self._session_key(session_hash))
        pipe.delete(key)
        await pipe.execute()

        return len(session_hashes)

    async def get_session_info(self, session_id: str) -> dict[str, str] | None:
        """Get session metadata without refreshing TTL (for debugging/admin)."""
        session_hash = self.hash_session_id(session_id)
        session_json = await self.redis.get(self._session_key(session_hash))

        if session_json is None:
            return None

        try:
            return json.loads(session_json)  # type: ignore[no-any-return]
        except json.JSONDecodeError:
            return None

    async def list_user_sessions(self, user_id: UUID) -> list[dict[str, str]]:
        """List all active sessions for a user with their metadata."""
        key = self._user_sessions_key(user_id)
        session_hashes: set[str] = await self.redis.smembers(key)  # type: ignore[misc]

        sessions: list[dict[str, str]] = []
        for session_hash in session_hashes:
            session_json = await self.redis.get(self._session_key(session_hash))
            if session_json:
                try:
                    data: dict[str, str] = json.loads(session_json)
                    data["session_hash"] = session_hash
                    sessions.append(data)
                except json.JSONDecodeError:
                    pass

        return sessions

    async def cleanup_expired(self) -> int:
        """
        Clean up expired sessions from user session sets.

        Note: Redis automatically expires session keys, but the user_sessions
        sets may contain stale hashes. This method scans and removes them.
        """
        # This is a maintenance operation - in production, consider running
        # periodically via a background job rather than on every request
        # We'd need SCAN to find all user_sessions:* keys
        # For now, this is a placeholder for a proper cleanup job
        return 0

    async def close(self) -> None:
        """Close the Redis connection."""
        if self._redis:
            await self._redis.aclose()
            self._redis = None


# Global session manager instance (initialized at startup)
_session_manager: SessionManager | None = None


def get_session_manager() -> SessionManager:
    """Get the global session manager instance."""
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager


def set_session_manager(manager: SessionManager) -> None:
    """Set the global session manager (for testing)."""
    global _session_manager
    _session_manager = manager


async def close_session_manager() -> None:
    """Close the global session manager (for shutdown)."""
    global _session_manager
    if _session_manager:
        await _session_manager.close()
        _session_manager = None
