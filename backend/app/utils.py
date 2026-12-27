from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return a naive UTC datetime (consistent with SQLite DateTime storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
