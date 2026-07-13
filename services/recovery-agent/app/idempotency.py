from threading import Lock


class IdempotencyStore:
    def __init__(self, max_entries: int = 1000) -> None:
        self.max_entries = max_entries
        self._entries: dict[str, dict[str, object]] = {}
        self._lock = Lock()

    def get(self, key: str) -> dict[str, object] | None:
        with self._lock:
            value = self._entries.get(key)
            return dict(value) if value is not None else None

    def put(self, key: str, value: dict[str, object]) -> None:
        with self._lock:
            if len(self._entries) >= self.max_entries:
                oldest = next(iter(self._entries))
                self._entries.pop(oldest)
            self._entries[key] = dict(value)
