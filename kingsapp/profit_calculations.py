from decimal import Decimal, ROUND_HALF_UP


TOTAL_SHARES = 8


def calculate_profit_per_share(distribution_amount, total_shares=TOTAL_SHARES):
    # Distribution is required; do not silently turn missing amounts into zero.
    if distribution_amount is None:
        raise ValueError('Distribution amount is required.')
    if total_shares <= 0:
        raise ValueError('Total shares must be positive.')
    return (Decimal(str(distribution_amount)) / total_shares).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
