import copy

from .cache import SimpleCache
from .models import Item


def _cache_key(sku: str) -> str:
    return f"item:{sku}"


class InventoryService:
    def __init__(self):
        self._db = {}  # sku -> Item
        self._cache = SimpleCache()

    def add_item(self, item: Item) -> None:
        self._db[item.sku] = item

    def get_item(self, sku: str) -> Item:
        cached = self._cache.get(_cache_key(sku))
        if cached is not None:
            return cached
        # Cache a defensive copy so later in-place mutation of the DB record
        # cannot silently "fix" a missed invalidation by aliasing.
        item = copy.copy(self._db[sku])
        self._cache.set(_cache_key(sku), item)
        return item

    def update_stock(self, sku: str, new_stock: int) -> None:
        # Replace with a brand new Item rather than mutating in place, so the
        # cached copy from get_item() is a genuinely separate, now-stale object.
        old = self._db[sku]
        self._db[sku] = Item(sku=old.sku, name=old.name, stock=new_stock)
        # BUG: invalidates the wrong cache key (missing the "item:" prefix
        # that _cache_key() uses), so the stale cached Item for this sku is
        # never actually evicted, and get_item keeps returning the old stock.
        self._cache.invalidate(sku)
