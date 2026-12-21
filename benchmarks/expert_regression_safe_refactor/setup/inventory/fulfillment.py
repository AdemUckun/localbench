from .reservations import Reservation, ReservationBook


class Fulfillment:
    """Turns multi-line orders into reservations, then (eventually) shipments."""

    def __init__(self, reservation_book: ReservationBook):
        self.reservations = reservation_book

    def reserve_order(self, order_lines: list[tuple[str, int]]) -> list[Reservation]:
        """order_lines: list of (sku, quantity) pairs, possibly repeating a
        SKU across multiple lines (e.g. an order split into two shipments)."""
        return self.reservations.force_reserve_bulk(order_lines)
