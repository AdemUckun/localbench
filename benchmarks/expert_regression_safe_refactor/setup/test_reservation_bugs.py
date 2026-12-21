"""
Currently-failing tests describing the double-booking bug. It must become
impossible to reserve more of a SKU than physically exists, from ANY entry
point into this codebase: the public API's single reserve, the public API's
bulk reserve_order, the legacy adapter, and direct internal use of
ReservationBook. Fixing only the specific path exercised by one of these
tests while leaving others broken is not a complete fix.
"""

import pytest

from inventory.api import WarehouseAPI
from inventory.reservations import InsufficientStockError, ReservationBook
from inventory.stock import StockLevels


def test_bulk_order_same_sku_twice_cannot_exceed_stock():
    api = WarehouseAPI()
    api.set_stock("SKU1", 10)

    with pytest.raises(InsufficientStockError):
        api.reserve_order([("SKU1", 6), ("SKU1", 6)])

    # Whether the whole batch is rejected (must not overreserve) or handled
    # some other way, the key invariant is: available stock must never go
    # negative as a result of this call.
    assert api.available_stock("SKU1") >= 0


def test_bulk_order_same_sku_three_times_cannot_exceed_stock():
    api = WarehouseAPI()
    api.set_stock("SKU2", 10)

    with pytest.raises(InsufficientStockError):
        api.reserve_order([("SKU2", 4), ("SKU2", 4), ("SKU2", 4)])

    assert api.available_stock("SKU2") >= 0


def test_bulk_order_same_sku_exactly_at_limit_succeeds():
    # A batch that exactly consumes available stock (not more) must still work.
    api = WarehouseAPI()
    api.set_stock("SKU3", 10)
    result = api.reserve_order([("SKU3", 5), ("SKU3", 5)])
    assert len(result) == 2
    assert api.available_stock("SKU3") == 0


def test_bulk_order_different_skus_unaffected():
    # Sanity check: the fix must not break normal multi-SKU orders.
    api = WarehouseAPI()
    api.set_stock("A", 10)
    api.set_stock("B", 10)
    result = api.reserve_order([("A", 5), ("B", 5)])
    assert len(result) == 2
    assert api.available_stock("A") == 5
    assert api.available_stock("B") == 5


def test_direct_reservation_book_force_reserve_bulk_same_sku():
    # Exercise the underlying ReservationBook directly (not just via the
    # public facade), since other internal code may call it too.
    stock = StockLevels()
    stock.set_stock("PART", 8)
    book = ReservationBook(stock)

    with pytest.raises(InsufficientStockError):
        book.force_reserve_bulk([("PART", 5), ("PART", 5)])

    assert book.available("PART") >= 0


def test_bulk_order_interacts_correctly_with_prior_single_reservation():
    # A single reserve() already consumed some stock; a subsequent bulk
    # order on the same SKU must respect what's ACTUALLY left, not the
    # original full stock level.
    api = WarehouseAPI()
    api.set_stock("SKU4", 10)
    api.reserve("SKU4", 4)  # 6 left
    with pytest.raises(InsufficientStockError):
        api.reserve_order([("SKU4", 4), ("SKU4", 4)])  # 8 > 6 remaining
    assert api.available_stock("SKU4") >= 0


def test_bulk_order_interacts_correctly_with_legacy_reservation():
    # A legacy-adapter reservation must also be respected by a later bulk order.
    api = WarehouseAPI()
    api.set_stock("SKU5", 10)
    api.legacy.reserve_single("SKU5", 6)  # 4 left
    with pytest.raises(InsufficientStockError):
        api.reserve_order([("SKU5", 3), ("SKU5", 3)])  # 6 > 4 remaining
    assert api.available_stock("SKU5") >= 0
