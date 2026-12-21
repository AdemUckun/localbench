from dataclasses import dataclass

from .stock import StockLevels


class InsufficientStockError(Exception):
    pass


@dataclass
class Reservation:
    id: int
    sku: str
    quantity: int
    active: bool = True


class ReservationBook:
    """Tracks active reservations against a StockLevels instance.

    "Available stock" for a SKU should always mean:
        physical_stock(sku) - sum(quantity of ACTIVE reservations for sku)

    That invariant is the single source of truth this class exists to
    protect. It has TWO entry points that are each meant to enforce it:
    `reserve()` (the normal path) and `force_reserve_bulk()` (a bulk path
    used by fulfillment.py for multi-line orders). They must never allow
    total active reservations for a SKU to exceed physical stock.
    """

    def __init__(self, stock: StockLevels):
        self.stock = stock
        self._reservations: dict[int, Reservation] = {}
        self._next_id = 1

    def _active_reserved_quantity(self, sku: str) -> int:
        return sum(
            r.quantity for r in self._reservations.values()
            if r.sku == sku and r.active
        )

    def available(self, sku: str) -> int:
        return self.stock.get_stock(sku) - self._active_reserved_quantity(sku)

    def reserve(self, sku: str, quantity: int) -> Reservation:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        if quantity > self.available(sku):
            raise InsufficientStockError(
                f"cannot reserve {quantity} of {sku}, only {self.available(sku)} available"
            )
        res = Reservation(id=self._next_id, sku=sku, quantity=quantity)
        self._reservations[res.id] = res
        self._next_id += 1
        return res

    def force_reserve_bulk(self, items: list[tuple[str, int]]) -> list[Reservation]:
        """Reserve several (sku, quantity) pairs as one unit, used by
        fulfillment.py when processing a multi-line order.

        BUG: for consistency, this snapshots `available()` for every distinct
        SKU in the batch UP FRONT, before recording ANY reservation, then
        validates each line against that snapshot as it goes. The intent was
        "read a consistent view of stock for the whole batch" — but the
        effect is that if the same SKU appears on more than one line (which
        happens in practice: an order split across shipments, or duplicate
        lines from an upstream system), each line is checked against the
        SAME stale "available before this batch" number instead of against
        what's actually still available after earlier lines in this same
        batch already reserved some of it. Two lines that each individually
        "fit" against the original availability can together reserve more
        than physically exists.
        """
        needed_skus = {sku for sku, _ in items}
        available_snapshot = {sku: self.available(sku) for sku in needed_skus}

        results = []
        for sku, quantity in items:
            if quantity <= 0:
                raise ValueError("quantity must be positive")
            if quantity > available_snapshot[sku]:
                raise InsufficientStockError(
                    f"cannot reserve {quantity} of {sku}, only {available_snapshot[sku]} available"
                )
            res = Reservation(id=self._next_id, sku=sku, quantity=quantity)
            self._reservations[res.id] = res
            self._next_id += 1
            results.append(res)
        return results

    def cancel(self, reservation_id: int) -> None:
        if reservation_id in self._reservations:
            self._reservations[reservation_id].active = False

    def get(self, reservation_id: int) -> Reservation:
        return self._reservations[reservation_id]
