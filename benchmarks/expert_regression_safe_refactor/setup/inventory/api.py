from .fulfillment import Fulfillment
from .legacy_adapter import LegacyReservationAdapter
from .reservations import ReservationBook
from .stock import StockLevels


class WarehouseAPI:
    """Public facade. Other teams integrate against this exact interface —
    method names, argument order, and return shapes are covered by
    test_public_api_contract.py and must not change.
    """

    def __init__(self):
        self._stock = StockLevels()
        self._book = ReservationBook(self._stock)
        self._fulfillment = Fulfillment(self._book)
        self.legacy = LegacyReservationAdapter(self._book)

    def set_stock(self, sku: str, quantity: int) -> None:
        self._stock.set_stock(sku, quantity)

    def available_stock(self, sku: str) -> int:
        return self._book.available(sku)

    def reserve(self, sku: str, quantity: int) -> dict:
        """Returns {"id": int, "sku": str, "quantity": int}."""
        res = self._book.reserve(sku, quantity)
        return {"id": res.id, "sku": res.sku, "quantity": res.quantity}

    def reserve_order(self, order_lines: list[tuple[str, int]]) -> list[dict]:
        """order_lines: list of (sku, quantity). Returns a list of
        {"id": int, "sku": str, "quantity": int} dicts, one per line, in
        the same order as order_lines."""
        reservations = self._fulfillment.reserve_order(order_lines)
        return [{"id": r.id, "sku": r.sku, "quantity": r.quantity} for r in reservations]

    def cancel_reservation(self, reservation_id: int) -> None:
        self._book.cancel(reservation_id)
