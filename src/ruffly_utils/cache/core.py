"""Core caching functionality for ruffly CLI tools.

Provides file-based caching with TTL expiration to reduce API calls
for frequently accessed, relatively static data.

Usage:
    from ruffly_utils.cache import Cache

    cache = Cache("linear")

    # Check cache first
    teams = cache.get("teams")
    if teams is None:
        teams = fetch_teams_from_api()
        cache.set("teams", teams, ttl=86400)  # 24 hours

    # Individual entities
    issue = cache.get("issues/TEAM-123")
    if issue is None:
        issue = fetch_issue("TEAM-123")
        cache.set("issues/TEAM-123", issue, ttl=300)  # 5 minutes

    # Invalidate on mutation
    cache.invalidate("issues/TEAM-123")

    # Clear all cache for service
    cache.clear()
"""

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

# Cache storage location
CACHE_DIR = Path.home() / ".ruffly" / "cache"


@dataclass
class CacheConfig:
    """Configuration for cache TTLs by data type."""

    # Static data that rarely changes (teams, pipelines, categories)
    STATIC_TTL: int = 86400  # 24 hours

    # Semi-static data (users, projects, forms)
    SEMI_STATIC_TTL: int = 3600  # 1 hour

    # Recent lookups (individual entities fetched by ID)
    ENTITY_TTL: int = 900  # 15 minutes

    # Search results (short or disabled)
    SEARCH_TTL: int = 300  # 5 minutes


class CacheEntry:
    """A cached value with metadata."""

    def __init__(self, value: Any, expires: float, cached_at: float):
        self.value = value
        self.expires = expires
        self.cached_at = cached_at

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires

    @property
    def age_seconds(self) -> float:
        return time.time() - self.cached_at

    @property
    def ttl_remaining(self) -> float:
        return max(0, self.expires - time.time())

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "expires": self.expires,
            "cached_at": self.cached_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CacheEntry":
        return cls(
            value=data["value"],
            expires=data["expires"],
            cached_at=data["cached_at"],
        )


class Cache:
    """File-based cache with TTL expiration for a specific service.

    Each service (linear, hubspot, zendesk, etc.) has its own cache
    namespace stored in ~/.ruffly/cache/<service>/

    Attributes:
        service: Name of the service (used as directory name)
        dir: Path to the service's cache directory
    """

    def __init__(self, service: str):
        """Initialize cache for a service.

        Args:
            service: Service name (e.g., "linear", "hubspot")
        """
        self.service = service
        self.dir = CACHE_DIR / service

    def _path(self, key: str) -> Path:
        """Get file path for a cache key.

        Keys can include slashes for namespacing:
        - "teams" -> ~/.ruffly/cache/linear/teams.json
        - "issues/TEAM-123" -> ~/.ruffly/cache/linear/issues/TEAM-123.json
        """
        # Normalize key and add .json extension
        safe_key = key.replace("/", "_")
        return self.dir / f"{safe_key}.json"

    def get(self, key: str) -> Optional[Any]:
        """Get cached value if not expired.

        Args:
            key: Cache key (e.g., "teams", "issues/TEAM-123")

        Returns:
            Cached value if present and not expired, None otherwise.
        """
        path = self._path(key)
        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text())
            entry = CacheEntry.from_dict(data)

            if entry.is_expired:
                path.unlink()  # Clean up expired entry
                return None

            return entry.value
        except (json.JSONDecodeError, KeyError, OSError):
            # Corrupted cache entry, remove it
            try:
                path.unlink()
            except OSError:
                pass
            return None

    def get_entry(self, key: str) -> Optional[CacheEntry]:
        """Get full cache entry with metadata.

        Args:
            key: Cache key

        Returns:
            CacheEntry if present and not expired, None otherwise.
        """
        path = self._path(key)
        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text())
            entry = CacheEntry.from_dict(data)

            if entry.is_expired:
                path.unlink()
                return None

            return entry
        except (json.JSONDecodeError, KeyError, OSError):
            try:
                path.unlink()
            except OSError:
                pass
            return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        """Cache a value with TTL.

        Args:
            key: Cache key
            value: Value to cache (must be JSON-serializable)
            ttl: Time-to-live in seconds
        """
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)

        entry = CacheEntry(
            value=value,
            expires=time.time() + ttl,
            cached_at=time.time(),
        )

        try:
            path.write_text(json.dumps(entry.to_dict(), default=str))
        except (OSError, TypeError) as e:
            # Cache write failure is non-fatal
            pass

    def invalidate(self, key: str) -> bool:
        """Remove a specific cache entry.

        Args:
            key: Cache key to invalidate

        Returns:
            True if entry was removed, False if it didn't exist.
        """
        path = self._path(key)
        if path.exists():
            try:
                path.unlink()
                return True
            except OSError:
                pass
        return False

    def invalidate_pattern(self, prefix: str) -> int:
        """Invalidate all cache entries matching a prefix.

        Args:
            prefix: Key prefix (e.g., "issues" to clear all issues)

        Returns:
            Number of entries invalidated.
        """
        if not self.dir.exists():
            return 0

        count = 0
        safe_prefix = prefix.replace("/", "_")
        for path in self.dir.glob(f"{safe_prefix}*.json"):
            try:
                path.unlink()
                count += 1
            except OSError:
                pass

        return count

    def clear(self) -> int:
        """Clear all cache for this service.

        Returns:
            Number of entries cleared.
        """
        if not self.dir.exists():
            return 0

        count = 0
        for path in self.dir.glob("*.json"):
            try:
                path.unlink()
                count += 1
            except OSError:
                pass

        # Remove directory if empty
        try:
            self.dir.rmdir()
        except OSError:
            pass

        return count

    def stats(self) -> dict:
        """Get cache statistics.

        Returns:
            Dict with entry count, total size, oldest/newest entries.
        """
        if not self.dir.exists():
            return {
                "service": self.service,
                "entries": 0,
                "size_bytes": 0,
                "expired": 0,
            }

        entries = []
        total_size = 0
        expired_count = 0

        for path in self.dir.glob("*.json"):
            try:
                stat = path.stat()
                total_size += stat.st_size

                data = json.loads(path.read_text())
                entry = CacheEntry.from_dict(data)

                if entry.is_expired:
                    expired_count += 1
                else:
                    entries.append({
                        "key": path.stem,
                        "age_seconds": round(entry.age_seconds),
                        "ttl_remaining": round(entry.ttl_remaining),
                        "size_bytes": stat.st_size,
                    })
            except (OSError, json.JSONDecodeError, KeyError):
                expired_count += 1

        # Sort by TTL remaining (soonest to expire first)
        entries.sort(key=lambda x: x["ttl_remaining"])

        return {
            "service": self.service,
            "entries": len(entries),
            "expired": expired_count,
            "size_bytes": total_size,
            "cache_dir": str(self.dir),
            "items": entries[:20],  # Show up to 20 entries
        }

    def cleanup(self) -> int:
        """Remove all expired entries.

        Returns:
            Number of expired entries removed.
        """
        if not self.dir.exists():
            return 0

        count = 0
        for path in self.dir.glob("*.json"):
            try:
                data = json.loads(path.read_text())
                entry = CacheEntry.from_dict(data)

                if entry.is_expired:
                    path.unlink()
                    count += 1
            except (OSError, json.JSONDecodeError, KeyError):
                # Corrupted entry, remove it
                try:
                    path.unlink()
                    count += 1
                except OSError:
                    pass

        return count


def clear_all_caches() -> dict:
    """Clear all service caches.

    Returns:
        Dict mapping service names to number of entries cleared.
    """
    if not CACHE_DIR.exists():
        return {}

    results = {}
    for service_dir in CACHE_DIR.iterdir():
        if service_dir.is_dir():
            cache = Cache(service_dir.name)
            results[service_dir.name] = cache.clear()

    return results


def get_all_cache_stats() -> dict:
    """Get statistics for all service caches.

    Returns:
        Dict with global stats and per-service breakdown.
    """
    if not CACHE_DIR.exists():
        return {
            "total_entries": 0,
            "total_size_bytes": 0,
            "services": {},
        }

    services = {}
    total_entries = 0
    total_size = 0

    for service_dir in CACHE_DIR.iterdir():
        if service_dir.is_dir():
            cache = Cache(service_dir.name)
            stats = cache.stats()
            services[service_dir.name] = stats
            total_entries += stats["entries"]
            total_size += stats["size_bytes"]

    return {
        "cache_dir": str(CACHE_DIR),
        "total_entries": total_entries,
        "total_size_bytes": total_size,
        "services": services,
    }
