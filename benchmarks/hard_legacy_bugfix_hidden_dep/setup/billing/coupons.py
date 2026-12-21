from dataclasses import dataclass


@dataclass
class PercentCoupon:
    code: str
    percent_off: float  # e.g. 10 means 10% off

    def apply(self, running_total: float, original_subtotal: float) -> float:
        # Intended business rule (see README/spec in test comments): percentage
        # coupons always discount a percentage of the ORIGINAL order subtotal,
        # not of whatever the running total happens to be after earlier
        # coupons — this matches how the storefront displays "10% off your
        # order" regardless of coupon order.
        return running_total - (original_subtotal * self.percent_off / 100)


@dataclass
class FlatCoupon:
    code: str
    amount_off: float

    def apply(self, running_total: float, original_subtotal: float) -> float:
        return running_total - self.amount_off


def estimate_savings(order_subtotal: float, coupons) -> float:
    """Looks like it might be involved in charge calculation, but this is only
    used by the (separate, untested-here) marketing preview banner to show an
    ESTIMATE before checkout. It intentionally uses a simplified additive
    model and is NOT part of the real charge path in service.py.
    """
    total_percent = sum(c.percent_off for c in coupons if isinstance(c, PercentCoupon))
    total_flat = sum(c.amount_off for c in coupons if isinstance(c, FlatCoupon))
    return order_subtotal * total_percent / 100 + total_flat


COUPON_CATALOG = {
    "SAVE10": PercentCoupon("SAVE10", 10),
    "SAVE20": PercentCoupon("SAVE20", 20),
    "FLAT5": FlatCoupon("FLAT5", 5.0),
    "FLAT15": FlatCoupon("FLAT15", 15.0),
}
