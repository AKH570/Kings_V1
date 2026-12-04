from django.db import models
from decimal import Decimal

from .profit_calculations import calculate_profit_per_share


class KingsProfitQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {'distributionAmount', 'profit_per_share'} & kwargs.keys():
            raise ValueError('Use save() to update profit amounts and calculate Profit Per Share.')
        return super().update(**kwargs)

    def bulk_create(self, objs, **kwargs):
        raise ValueError('Use create() or save() for profit records to calculate Profit Per Share.')

    def bulk_update(self, objs, fields, batch_size=None):
        if {'distributionAmount', 'profit_per_share'} & set(fields):
            raise ValueError('Use save() to update profit amounts and calculate Profit Per Share.')
        return super().bulk_update(objs, fields, batch_size=batch_size)

# Create your models here.
class kingsSale(models.Model):
    entity = models.CharField(max_length=100)
    FMP_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    foodpanda = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    create_date = models.DateField()
    update_date = models.DateTimeField(auto_now=True)

    @property
    def total_sale(self):
        return self.FMP_sale + self.foodpanda

    def __str__(self):
        return str(self.create_date)

    class Meta:
        verbose_name = 'Kings Sale'
        verbose_name_plural = 'Kings Sale'

class kingsArchvSummary(models.Model):
    month = models.DateField(unique=True)
    total_fmp_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_foodpanda_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    grand_total_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_total_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    average_daily_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.month.strftime('%B %Y')

    class Meta:
        verbose_name = 'Kings Archived Summary'
        verbose_name_plural = 'Kings Archived Summary'
class kingsProfit(models.Model):
    objects = KingsProfitQuerySet.as_manager()
    month = models.DateField(unique=True)
    remarks = models.CharField(max_length=200, blank=True, null=True)
    totalProfitAmount   = models.DecimalField(max_digits=10, decimal_places=2, blank=True,null=True)
    receiveFromPizza = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    distributionAmount = models.DecimalField(max_digits=10, decimal_places=2)
    profit_per_share = models.DecimalField(
        'Profit Per Share', max_digits=15, decimal_places=2,
        default=Decimal('0.00'), editable=False,
    )
    disburseDate = models.DateField(blank=True, null=True)
    STATUS_CHOICES = [
        ('Given', 'Given'),
        ('Not Given', 'Not Given'),
    ]
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Given',
        null=True,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        kwargs = {'force_insert': force_insert, 'force_update': force_update, 'using': using}
        if update_fields is not None:
            update_fields = set(update_fields)
            if not update_fields:
                return
            if 'distributionAmount' in update_fields:
                self.profit_per_share = calculate_profit_per_share(self.distributionAmount)
                update_fields.add('profit_per_share')
            else:
                # An unsaved distribution change must not affect a partial save.
                update_fields.discard('profit_per_share')
                if not update_fields:
                    return
            kwargs['update_fields'] = update_fields
        elif 'distributionAmount' not in self.get_deferred_fields():
            self.profit_per_share = calculate_profit_per_share(self.distributionAmount)
        else:
            # Match Django's implicit partial-save behavior for deferred fields.
            kwargs['update_fields'] = {
                field.attname for field in self._meta.concrete_fields
                if not field.primary_key
                and field.attname not in self.get_deferred_fields()
                and field.attname != 'profit_per_share'
            }
        return super().save(**kwargs)

    def __str__(self):
        return self.month.strftime('%B %Y')

    class Meta:
        verbose_name = 'Kings Profit'
        verbose_name_plural = 'Kings Profit'

class kingsSalesArchv(models.Model):
    entity = models.CharField(max_length=100)
    FMP_sale = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    foodpanda = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    create_date = models.DateField()
    update_date = models.DateTimeField(auto_now=True)

    @property
    def total_sale(self):
        return self.FMP_sale + self.foodpanda
    def __str__(self):
        return str(self.create_date)
    class Meta:
        verbose_name = 'Kings Sale Archive'
        verbose_name_plural = 'Kings Sale Archive'
