# Task

This is a small legacy billing engine:

- `billing/order.py` — order line items
- `billing/coupons.py` — coupon types and how they apply to a subtotal
- `billing/ledger.py` — a currency-rounding helper used when recording charges
- `billing/service.py` — `BillingService.charge_order(order, coupon_codes)`,
  which applies a list of coupons in sequence and returns the final amount

Run `test_billing.py`. There are failing tests around **stacking multiple
coupons** on the same order. The bug reproduces only for certain coupon
orderings/amounts — many simple cases happen to come out correct due to
rounding, which is part of why it has stayed hidden.

The codebase also contains at least one deprecated code path and at least
one helper that looks relevant to the bug but is not actually used in the
buggy flow — don't assume everything you find is relevant.

Find the actual root cause of the stacking bug and fix it so all tests
pass, without changing the intended, documented behavior of coupons that
already work correctly. Do not modify `test_billing.py`.

When done and verified, call `submit`.
