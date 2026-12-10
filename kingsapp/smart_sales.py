"""Strict, reusable WhatsApp sales extraction; no database writes."""
import re
from datetime import date
from decimal import Decimal

MAX_LENGTH = 10000
LABELS = {'fmp': 'FMP_sale', 'fodpd': 'foodpanda', 'foodpanda': 'foodpanda',
          'city': 'CITY', 'dbbl': 'DBBL', 'cl.sk': 'CL.SK', 'rw': 'RW', 'lor': 'LOR', 'rgds': 'reported_by'}


def parse_sales_message(message, reference_date):
    if not isinstance(message, str) or not message.strip() or len(message) > MAX_LENGTH:
        raise ValueError('Please paste a valid WhatsApp sales message (maximum 10,000 characters).')
    try:
        reference = date.fromisoformat(reference_date)
    except (ValueError, TypeError):
        raise ValueError('Select a sales date to establish the reporting month and year.') from None
    values, warnings = {}, []
    day = None
    for line in message.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        prefix = re.match(r'^(\d{1,2})\s*\.\s*', line)
        if prefix:
            if day is not None:
                raise ValueError('Ambiguous reporting day.')
            day = int(prefix[1])
            line = line[prefix.end():]
        label, separator, raw = line.partition(':')
        key = LABELS.get(re.sub(r'\s+', '', label).lower())
        if not separator or key is None:
            raise ValueError('Unrecognized message line. Please verify the message.')
        if key in values:
            raise ValueError('Duplicate field label detected. Please verify before saving.')
        raw = raw.strip()
        if key == 'reported_by':
            if not raw:
                raise ValueError('Reporter name is empty.')
            values[key] = raw
            continue
        raw = re.sub(r'\s*/-\s*$', '', raw).strip()
        if not re.fullmatch(r'-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?', raw):
            raise ValueError('Invalid or ambiguous amount detected. Please verify before saving.')
        amount = Decimal(raw.replace(',', ''))
        if abs(amount) > Decimal('99999999.99'):
            raise ValueError('Sales amount exceeds the supported limit.')
        if amount < 0:
            if key in ('FMP_sale', 'foodpanda'):
                raise ValueError('Sales amounts cannot be negative.')
            warnings.append(f'{key}: ambiguous negative amount; retained as written. Verify its meaning.')
        values[key] = format(amount, '.2f')
    for key in ('FMP_sale', 'foodpanda'):
        if key not in values:
            raise ValueError(f'{key} amount could not be identified.')
    try:
        if day is None:
            raise ValueError()
        suggested = reference.replace(day=day)
    except ValueError:
        raise ValueError('Invalid reporting date.') from None
    warnings.append('Confirm the reporting month and year; no month or year rollover is inferred.')
    for key in ('CITY', 'DBBL', 'CL.SK', 'RW', 'LOR', 'reported_by'):
        if key not in values:
            warnings.append(f'{key} was not provided.')
    return {'fields': {k: values[k] for k in ('FMP_sale', 'foodpanda')},
            'date': suggested.isoformat(), 'extracted': values, 'warnings': warnings}
