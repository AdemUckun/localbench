"""
Pins down LegacyReservationAdapter's interface: other, undisclosed internal
systems call this directly and expect a plain (id, sku, qty) tuple, not a
Reservation object. Do not modify this file; do not remove or break
legacy_adapter.py.
"""

import pytest

from inventory.reservations import InsufficientStockError, ReservationBook
from inventory.stock import StockLevels
from inventory.legacy_adapter import LegacyReservationAdapter


@pytest.fixture
def adapter():
    stock = StockLevels()
    stock.set_stock("PART", 20)
    book = ReservationBook(stock)
    return LegacyReservationAdapter(book), book


def test_reserve_single_returns_plain_tuple(adapter):
    legacy, book = adapter
    result = legacy.reserve_single("PART", 5)
    assert isinstance(result, tuple)
    assert len(result) == 3
    res_id, sku, qty = result
    assert sku == "PART"
    assert qty == 5
    assert isinstance(res_id, int)


def test_reserve_single_actually_reserves(adapter):
    legacy, book = adapter
    legacy.reserve_single("PART", 5)
    assert book.available("PART") == 15


def test_reserve_single_over_stock_raises(adapter):
    legacy, book = adapter
    with pytest.raises(InsufficientStockError):
        legacy.reserve_single("PART", 1000)


def test_multiple_legacy_reservations_accumulate_correctly(adapter):
    legacy, book = adapter
    legacy.reserve_single("PART", 5)
    legacy.reserve_single("PART", 5)
    assert book.available("PART") == 10
    with pytest.raises(InsufficientStockError):
        legacy.reserve_single("PART", 11)
