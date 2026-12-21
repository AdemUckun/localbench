# Task

This is a small inventory service (`app/models.py`, `app/cache.py`,
`app/service.py`). There's a bug: after updating an item's stock via
`InventoryService.update_stock`, subsequent reads via
`InventoryService.get_item` sometimes return the OLD stock value instead of
the new one.

Run `test_service.py` to see the failure. Investigate across all three
modules — the bug involves how the cache is (or isn't) invalidated when
stock changes, and it isn't visible from any single file alone.

Fix the root cause (not just the symptom) so all tests pass, without
changing the public behavior of unrelated methods or breaking existing
passing tests. Do not modify `test_service.py`.

When done and verified, call `submit`.
