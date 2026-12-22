from django.db import migrations


def seed(apps, schema_editor):
    Category = apps.get_model('kingsapp', 'AccountsCategory')
    rows = [
        ("King's monthly income", 'in', 'ordinary'), ('Pizza income', 'in', 'ordinary'),
        ('House rent received', 'in', 'ordinary'), ('Loan received', 'in', 'loan_received'),
        ('Other income', 'in', 'ordinary'), ('House rent paid', 'out', 'ordinary'),
        ('Electricity bill paid', 'out', 'ordinary'), ('Maintenance expense', 'out', 'ordinary'),
        ('Loan repayment', 'out', 'loan_repayment'), ('Other expenses', 'out', 'other_expenses'),
        ('Service charge payment', 'out', 'service'), ('Profit distribution payment', 'out', 'profit'),
    ]
    for name, direction, role in rows:
        Category.objects.using(schema_editor.connection.alias).get_or_create(name=name,
            defaults={'transaction_type': direction, 'role': role})


class Migration(migrations.Migration):
    dependencies = [('kingsapp', '0009_accountscategory_kingsprofit_total_shares_and_more')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
