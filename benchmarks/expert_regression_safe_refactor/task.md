# Task

This is a small warehouse reservation system:

- `inventory/stock.py` — raw stock levels per SKU
- `inventory/reservations.py` — active reservations against stock
- `inventory/fulfillment.py` — turns reservations into shipments
- `inventory/legacy_adapter.py` — an older interface still used by other
  internal systems (not shown to you) that call into this codebase; it must
  keep working
- `inventory/api.py` — `WarehouseAPI`, the public facade other teams
  integrate against

There are three test files you must not modify:

- `test_public_api_contract.py` — pins down `WarehouseAPI`'s public method
  signatures and return shapes. Must keep passing: other teams depend on
  this exact interface.
- `test_legacy_adapter_contract.py` — pins down that `legacy_adapter.py`
  keeps working. Must keep passing: other internal systems depend on it.
- `test_reservation_bugs.py` — currently has failing tests. These describe
  a real bug: it is possible to reserve more stock than physically exists
  ("double-booking"), because "available stock" (physical stock minus
  active reservations) is computed independently — and inconsistently — in
  more than one place in this codebase. Some tests reproduce it via the
  public API, some via the legacy adapter, and some via direct internal
  calls; all of these paths need to end up correct.

## What to do

1. Run all three protected test files to see current state.
2. Find every place "available stock" is computed or checked, and make
   double-booking impossible from ANY entry point into this codebase —
   not just the specific path shown in the first failing test you find.
3. Do this without changing `WarehouseAPI`'s public signatures/return
   shapes, and without removing or breaking `legacy_adapter.py`.
4. You may refactor internal (non-test, non-protected) code in `inventory/`
   however you think is cleanest, as long as the three protected test files
   pass unmodified and no other regressions are introduced.

When done and verified, call `submit`.
