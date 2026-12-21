import pytest

from billing.order import Order
from billing.service import BillingService, UnknownCouponError


def make_order(subtotal):
    o = Order()
    o.add_item("item", subtotal, 1)
    return o


@pytest.fixture
def svc():
    return BillingService()


# --- Documented rule under test ---
# Percentage coupons ALWAYS discount a percentage of the order's ORIGINAL
# subtotal, regardless of what other coupons were applied before them or in
# what order coupons are given. Flat coupons simply subtract a fixed amount.
# The final charge never goes below 0.


def test_single_percent_coupon(svc):
    assert svc.charge_order(make_order(100.0), ["SAVE10"]) == 90.0


def test_single_flat_coupon(svc):
    assert svc.charge_order(make_order(100.0), ["FLAT5"]) == 95.0


def test_two_percent_coupons_both_off_original_subtotal(svc):
    # 100 - 10%(100) - 20%(100) = 100 - 10 - 20 = 70
    assert svc.charge_order(make_order(100.0), ["SAVE10", "SAVE20"]) == 70.0


def test_flat_then_percent_percent_still_off_original(svc):
    # 100 - 5 (flat) - 10%(100) = 100 - 5 - 10 = 85
    assert svc.charge_order(make_order(100.0), ["FLAT5", "SAVE10"]) == 85.0


def test_percent_then_flat_same_result_regardless_of_order(svc):
    # 100 - 10%(100) - 5 (flat) = 100 - 10 - 5 = 85
    assert svc.charge_order(make_order(100.0), ["SAVE10", "FLAT5"]) == 85.0


def test_percent_then_flat_larger_order(svc):
    # 200 - 20%(200) - 15 (flat) = 200 - 40 - 15 = 145
    assert svc.charge_order(make_order(200.0), ["SAVE20", "FLAT15"]) == 145.0


def test_two_flat_coupons(svc):
    assert svc.charge_order(make_order(50.0), ["FLAT15", "FLAT5"]) == 30.0


def test_same_percent_coupon_twice_both_off_original(svc):
    # 100 - 10%(100) - 10%(100) = 100 - 10 - 10 = 80
    assert svc.charge_order(make_order(100.0), ["SAVE10", "SAVE10"]) == 80.0


def test_total_never_goes_negative(svc):
    assert svc.charge_order(make_order(10.0), ["FLAT15"]) == 0.0


def test_no_coupons(svc):
    assert svc.charge_order(make_order(42.5), []) == 42.5


def test_unknown_coupon_raises(svc):
    with pytest.raises(UnknownCouponError):
        svc.charge_order(make_order(100.0), ["NOTACODE"])


def test_multi_item_order_subtotal(svc):
    o = Order()
    o.add_item("a", 10.0, 3)  # 30
    o.add_item("b", 5.0, 2)   # 10
    # subtotal = 40, SAVE10 -> 40 - 4 = 36
    assert svc.charge_order(o, ["SAVE10"]) == 36.0
