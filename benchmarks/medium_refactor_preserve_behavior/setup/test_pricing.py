import pytest
from pricing import calculate_price


CASES = [
    (10.0, 'regular', 1, False, 10.0),
    (19.99, 'regular', 1, False, 19.99),
    (10.0, 'regular', 1, True, 9.8),
    (19.99, 'regular', 1, True, 19.59),
    (10.0, 'regular', 5, False, 50.0),
    (19.99, 'regular', 5, False, 99.95),
    (10.0, 'regular', 5, True, 49.0),
    (19.99, 'regular', 5, True, 97.95),
    (10.0, 'regular', 9, False, 90.0),
    (19.99, 'regular', 9, False, 179.91),
    (10.0, 'regular', 9, True, 88.2),
    (19.99, 'regular', 9, True, 176.31),
    (10.0, 'regular', 10, False, 95.0),
    (19.99, 'regular', 10, False, 189.9),
    (10.0, 'regular', 10, True, 93.1),
    (19.99, 'regular', 10, True, 186.11),
    (10.0, 'regular', 15, False, 142.5),
    (19.99, 'regular', 15, False, 284.86),
    (10.0, 'regular', 15, True, 139.65),
    (19.99, 'regular', 15, True, 279.16),
    (10.0, 'regular', 19, False, 180.5),
    (19.99, 'regular', 19, False, 360.82),
    (10.0, 'regular', 19, True, 176.89),
    (19.99, 'regular', 19, True, 353.6),
    (10.0, 'regular', 20, False, 190.0),
    (19.99, 'regular', 20, False, 379.81),
    (10.0, 'regular', 20, True, 186.2),
    (19.99, 'regular', 20, True, 372.21),
    (10.0, 'regular', 25, False, 237.5),
    (19.99, 'regular', 25, False, 474.76),
    (10.0, 'regular', 25, True, 232.75),
    (19.99, 'regular', 25, True, 465.27),
    (10.0, 'member', 1, False, 9.7),
    (19.99, 'member', 1, False, 19.39),
    (10.0, 'member', 1, True, 9.51),
    (19.99, 'member', 1, True, 19.0),
    (10.0, 'member', 5, False, 48.5),
    (19.99, 'member', 5, False, 96.95),
    (10.0, 'member', 5, True, 47.53),
    (19.99, 'member', 5, True, 95.01),
    (10.0, 'member', 9, False, 87.3),
    (19.99, 'member', 9, False, 174.51),
    (10.0, 'member', 9, True, 85.55),
    (19.99, 'member', 9, True, 171.02),
    (10.0, 'member', 10, False, 90.0),
    (19.99, 'member', 10, False, 179.91),
    (10.0, 'member', 10, True, 88.2),
    (19.99, 'member', 10, True, 176.31),
    (10.0, 'member', 15, False, 135.0),
    (19.99, 'member', 15, False, 269.86),
    (10.0, 'member', 15, True, 132.3),
    (19.99, 'member', 15, True, 264.47),
    (10.0, 'member', 19, False, 171.0),
    (19.99, 'member', 19, False, 341.83),
    (10.0, 'member', 19, True, 167.58),
    (19.99, 'member', 19, True, 334.99),
    (10.0, 'member', 20, False, 180.0),
    (19.99, 'member', 20, False, 359.82),
    (10.0, 'member', 20, True, 176.4),
    (19.99, 'member', 20, True, 352.62),
    (10.0, 'member', 25, False, 225.0),
    (19.99, 'member', 25, False, 449.77),
    (10.0, 'member', 25, True, 220.5),
    (19.99, 'member', 25, True, 440.78),
    (10.0, 'vip', 1, False, 9.0),
    (19.99, 'vip', 1, False, 17.99),
    (10.0, 'vip', 1, True, 8.55),
    (19.99, 'vip', 1, True, 17.09),
    (10.0, 'vip', 5, False, 45.0),
    (19.99, 'vip', 5, False, 89.95),
    (10.0, 'vip', 5, True, 42.75),
    (19.99, 'vip', 5, True, 85.46),
    (10.0, 'vip', 9, False, 81.0),
    (19.99, 'vip', 9, False, 161.92),
    (10.0, 'vip', 9, True, 76.95),
    (19.99, 'vip', 9, True, 153.82),
    (10.0, 'vip', 10, False, 80.0),
    (19.99, 'vip', 10, False, 159.92),
    (10.0, 'vip', 10, True, 76.0),
    (19.99, 'vip', 10, True, 151.92),
    (10.0, 'vip', 15, False, 120.0),
    (19.99, 'vip', 15, False, 239.88),
    (10.0, 'vip', 15, True, 114.0),
    (19.99, 'vip', 15, True, 227.89),
    (10.0, 'vip', 19, False, 152.0),
    (19.99, 'vip', 19, False, 303.85),
    (10.0, 'vip', 19, True, 144.4),
    (19.99, 'vip', 19, True, 288.66),
    (10.0, 'vip', 20, False, 160.0),
    (19.99, 'vip', 20, False, 319.84),
    (10.0, 'vip', 20, True, 142.0),
    (19.99, 'vip', 20, True, 293.85),
    (10.0, 'vip', 25, False, 200.0),
    (19.99, 'vip', 25, False, 399.8),
    (10.0, 'vip', 25, True, 180.0),
    (19.99, 'vip', 25, True, 369.81),
]


@pytest.mark.parametrize("base_price,customer_type,quantity,is_holiday,expected", CASES)
def test_calculate_price_matches_reference(base_price, customer_type, quantity, is_holiday, expected):
    assert calculate_price(base_price, customer_type, quantity, is_holiday) == expected


def test_unknown_customer_type_raises():
    with pytest.raises(ValueError):
        calculate_price(10.0, "unknown", 5, False)


def test_vip_holiday_bulk_courtesy_discount_applied():
    # VIP + holiday + qty>=20 stacks a flat $10 discount on top of the
    # 5% VIP holiday rate -- this is the easy-to-lose rule.
    price = calculate_price(10.0, "vip", 20, True)
    assert price == 142.0


def test_vip_holiday_discount_is_5_percent_not_2_percent():
    # VIP holiday discount rate differs from regular/member (0.95 vs 0.98)
    price = calculate_price(100.0, "vip", 1, True)
    # base after vip non-bulk multiplier 0.90 -> 90, holiday extra 0.95 -> 85.5
    assert price == 85.5
