from decimal import Decimal
from django.conf import settings
# from kingsapp.utils import calculate_foodpanda_commission, calculate_net_total_sale


def to_decimal(value):
    return Decimal(str(value or 0))


def calculate_foodpanda_commission(gross_amount):
    rate = Decimal(str(getattr(settings, "FOODPANDA_COMMISSION_RATE", 0.22)))
    return to_decimal(gross_amount) * rate


def calculate_foodpanda_net(gross_amount):
    return to_decimal(gross_amount) - calculate_foodpanda_commission(gross_amount)


def calculate_net_total_sale(fmp_sale, foodpanda_sale):
    return to_decimal(fmp_sale) + calculate_foodpanda_net(foodpanda_sale)