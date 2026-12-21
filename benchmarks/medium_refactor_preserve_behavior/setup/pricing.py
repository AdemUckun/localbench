def calculate_price(base_price, customer_type, quantity, is_holiday):
    # base_price: float, price per unit
    # customer_type: "regular" | "member" | "vip"
    # quantity: int
    # is_holiday: bool
    total = 0
    if customer_type == "regular":
        if quantity >= 10:
            total = base_price * quantity * 0.95
        else:
            total = base_price * quantity
        if is_holiday:
            total = total * 0.98
    else:
        if customer_type == "member":
            if quantity >= 10:
                total = base_price * quantity * 0.90
            else:
                total = base_price * quantity * 0.97
            if is_holiday:
                total = total * 0.98
        else:
            if customer_type == "vip":
                if quantity >= 10:
                    total = base_price * quantity * 0.80
                else:
                    total = base_price * quantity * 0.90
                if is_holiday:
                    # HIDDEN RULE: VIP customers get an EXTRA holiday discount
                    # of 5% (i.e. 0.95 multiplier), not the standard 2% (0.98)
                    # that regular/member customers get. This is easy to miss
                    # or "clean up" into a shared holiday discount constant.
                    total = total * 0.95
                    if quantity >= 20:
                        # And a further-buried rule: VIP + holiday + bulk (20+)
                        # stacks an additional flat $10 courtesy discount,
                        # but never brings the total below 0.
                        total = max(0, total - 10)
            else:
                raise ValueError(f"unknown customer_type: {customer_type}")
    return round(total, 2)
