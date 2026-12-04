from decimal import Decimal, ROUND_HALF_UP


TOTAL_SHARES = 8


def calculate_profit_per_share(distribution_amount):
    # Distribution is required; do not silently turn missing amounts into zero.
    if distribution_amount is None:
        raise ValueError('Distribution amount is required.')
    return (Decimal(str(distribution_amount)) / TOTAL_SHARES).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
