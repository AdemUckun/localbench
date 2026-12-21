class StockLevels:
    """Tracks physical, on-hand stock per SKU. Knows nothing about
    reservations — that's a separate concern (see reservations.py)."""

    def __init__(self):
        self._stock: dict[str, int] = {}

    def set_stock(self, sku: str, quantity: int) -> None:
        if quantity < 0:
            raise ValueError("quantity must be >= 0")
        self._stock[sku] = quantity

    def get_stock(self, sku: str) -> int:
        return self._stock.get(sku, 0)

    def decrement(self, sku: str, quantity: int) -> None:
        current = self.get_stock(sku)
        if quantity > current:
            raise ValueError(f"cannot decrement {sku} below zero")
        self._stock[sku] = current - quantity
