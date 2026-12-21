class SimpleCache:
    """A tiny in-memory cache keyed by string."""

    def __init__(self):
        self._store = {}

    def get(self, key):
        return self._store.get(key)

    def set(self, key, value):
        self._store[key] = value

    def invalidate(self, key):
        self._store.pop(key, None)

    def keys(self):
        return list(self._store.keys())
