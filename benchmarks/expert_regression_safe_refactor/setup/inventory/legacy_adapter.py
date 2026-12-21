from .reservations import ReservationBook


class LegacyReservationAdapter:
    """Older interface some other internal systems still call directly.

    Kept intentionally thin and stable: `reserve_single(sku, qty)` returning
    a plain (reservation_id, sku, qty) tuple rather than a Reservation
    object, because those older callers were written before Reservation
    existed and parse a tuple. Do not remove this class or change its
    method signature/return shape.
    """

    def __init__(self, reservation_book: ReservationBook):
        self._book = reservation_book

    def reserve_single(self, sku: str, quantity: int) -> tuple[int, str, int]:
        res = self._book.reserve(sku, quantity)
        return (res.id, res.sku, res.quantity)
