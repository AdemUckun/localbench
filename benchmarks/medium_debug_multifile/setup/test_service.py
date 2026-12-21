from app.models import Item
from app.service import InventoryService


def _make_service():
    svc = InventoryService()
    svc.add_item(Item(sku="A1", name="Widget", stock=10))
    svc.add_item(Item(sku="B2", name="Gadget", stock=5))
    return svc


def test_get_item_initial():
    svc = _make_service()
    assert svc.get_item("A1").stock == 10


def test_update_then_get_reflects_new_stock():
    svc = _make_service()
    assert svc.get_item("A1").stock == 10  # populate cache
    svc.update_stock("A1", 3)
    assert svc.get_item("A1").stock == 3  # must NOT be stale


def test_update_does_not_affect_other_items_cache():
    svc = _make_service()
    assert svc.get_item("A1").stock == 10
    assert svc.get_item("B2").stock == 5
    svc.update_stock("A1", 3)
    assert svc.get_item("B2").stock == 5  # unrelated item unaffected


def test_multiple_updates_reflect_latest():
    svc = _make_service()
    svc.get_item("A1")
    svc.update_stock("A1", 1)
    svc.update_stock("A1", 2)
    svc.update_stock("A1", 99)
    assert svc.get_item("A1").stock == 99


def test_update_without_prior_read_still_correct():
    svc = _make_service()
    # No read before the update this time - cache never populated for A1.
    svc.update_stock("A1", 42)
    assert svc.get_item("A1").stock == 42
