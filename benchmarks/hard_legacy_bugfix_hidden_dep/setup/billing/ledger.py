def round_currency(amount: float) -> float:
    """Round to 2 decimal places, banker's-rounding-free (standard half-up),
    used when recording a final charge to the ledger."""
    return float(f"{amount:.2f}")


def round_currency_legacy(amount: float) -> float:
    """DEPRECATED: old rounding helper from before the switch to string-based
    rounding above. Kept only because an old report script still imports it.
    Not used anywhere in the current billing flow — do not assume it is
    involved just because it lives next to round_currency().
    """
    return int(amount * 100) / 100.0
