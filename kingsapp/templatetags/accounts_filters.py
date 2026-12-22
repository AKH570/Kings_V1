import json
from decimal import Decimal, InvalidOperation
from django import template
register = template.Library()

@register.filter
def bdt(value):
    try:
        return format(Decimal(value), ',.2f')
    except (InvalidOperation, TypeError, ValueError):
        return '—'

@register.filter
def account_tabs(value):
    return [item.split(',', 1) for item in value.split(';')]

@register.filter
def audit_json(value):
    return json.dumps(value, indent=2, ensure_ascii=False)
