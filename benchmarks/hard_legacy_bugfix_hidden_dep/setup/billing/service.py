from .coupons import COUPON_CATALOG
from .ledger import round_currency
from .order import Order


class UnknownCouponError(Exception):
    pass


class BillingService:
    def charge_order(self, order: Order, coupon_codes: list[str]) -> float:
        subtotal = order.subtotal()
        running_total = subtotal

        for code in coupon_codes:
            coupon = COUPON_CATALOG.get(code)
            if coupon is None:
                raise UnknownCouponError(f"unknown coupon code: {code}")
            # BUG: passes `running_total` as the "original_subtotal" argument
            # instead of the true, unmodified `subtotal`. For a single coupon
            # this is harmless (running_total == subtotal on the first call),
            # which is why simple one-coupon test cases and many "lucky"
            # multi-coupon amounts still come out looking right after
            # rounding. But once more than one PercentCoupon is stacked, or a
            # FlatCoupon runs before a PercentCoupon, each percentage coupon
            # ends up discounting a percentage of an already-discounted
            # amount instead of the original subtotal, undercharging the
            # customer relative to the documented "X% off your order" rule.
            running_total = coupon.apply(running_total, running_total)

        running_total = max(0.0, running_total)
        return round_currency(running_total)
