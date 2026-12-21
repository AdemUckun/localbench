# Task

`pricing.py` contains a `calculate_price(base_price, customer_type, quantity, is_holiday)`
function that has grown messy over time: deep nesting, duplicated arithmetic,
and unclear magic numbers.

`test_pricing.py` is a characterization test suite that pins down its exact
current behavior across many input combinations, including some non-obvious
edge cases.

Refactor `calculate_price` (and split it into smaller well-named helpers if
that helps) to be clean, readable, and maintainable — **without changing its
observable behavior for any input**. All existing tests must continue to
pass, unmodified. Do not modify `test_pricing.py`.

Be careful: at least one branch encodes a rule that is easy to overlook or
"simplify away" if you don't read the whole function carefully before
rewriting it.

When done and verified, call `submit`.
