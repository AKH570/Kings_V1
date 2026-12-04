from decimal import Decimal, ROUND_HALF_UP

from django.db import migrations
from kingsapp.profit_calculations import TOTAL_SHARES


def backfill_profit_per_share(apps, schema_editor):
    Profit = apps.get_model('kingsapp', 'kingsProfit')
    records = Profit.objects.using(schema_editor.connection.alias)
    batch = []
    for profit in records.all().iterator(chunk_size=500):
        profit.profit_per_share = (profit.distributionAmount / TOTAL_SHARES).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
        batch.append(profit)
        if len(batch) == 500:
            records.bulk_update(batch, ['profit_per_share'], batch_size=500)
            batch = []
    if batch:
        records.bulk_update(batch, ['profit_per_share'], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [('kingsapp', '0007_kingsprofit_profit_per_share')]
    operations = [migrations.RunPython(backfill_profit_per_share, migrations.RunPython.noop)]
