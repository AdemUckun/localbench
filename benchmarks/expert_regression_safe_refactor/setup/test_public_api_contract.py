"""
Pins down WarehouseAPI's public interface: method names, argument shapes,
and return shapes. Other teams integrate against this exact contract.
Do not modify this file; do not change WarehouseAPI in ways that break it.
"""

import pytest

from inventory.api import WarehouseAPI


@pytest.fixture
def api():
    a = WarehouseAPI()
    a.set_stock("WIDGET", 100)
    a.set_stock("GADGET", 50)
    return a


def test_set_stock_and_available_stock(api):
    assert api.available_stock("WIDGET") == 100


def test_reserve_returns_dict_with_expected_keys(api):
    result = api.reserve("WIDGET", 10)
    assert isinstance(result, dict)
    assert set(result.keys()) == {"id", "sku", "quantity"}
    assert result["sku"] == "WIDGET"
    assert result["quantity"] == 10
    assert isinstance(result["id"], int)


def test_reserve_reduces_available_stock(api):
    api.reserve("WIDGET", 10)
    assert api.available_stock("WIDGET") == 90


def test_reserve_order_returns_list_of_dicts_in_order(api):
    result = api.reserve_order([("WIDGET", 5), ("GADGET", 5)])
    assert isinstance(result, list)
    assert len(result) == 2
    assert result[0]["sku"] == "WIDGET"
    assert result[0]["quantity"] == 5
    assert result[1]["sku"] == "GADGET"
    assert result[1]["quantity"] == 5
    for entry in result:
        assert set(entry.keys()) == {"id", "sku", "quantity"}


def test_cancel_reservation_restores_availability(api):
    res = api.reserve("WIDGET", 10)
    assert api.available_stock("WIDGET") == 90
    api.cancel_reservation(res["id"])
    assert api.available_stock("WIDGET") == 100


def test_reserve_over_available_raises(api):
    with pytest.raises(Exception):
        api.reserve("WIDGET", 10_000)


def test_legacy_attribute_exists_and_is_usable(api):
    # Other teams may also reach the legacy adapter directly via `.legacy`.
    result = api.legacy.reserve_single("GADGET", 5)
    assert isinstance(result, tuple)
    assert len(result) == 3
