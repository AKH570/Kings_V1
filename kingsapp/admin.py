from django.contrib import admin
from .models import kingsSale, kingsArchvSummary, kingsProfit, kingsSalesArchv

# Customizing the SaleData admin view
class SaleDataAdmin(admin.ModelAdmin):
    list_display = ( 'create_date', 'FMP_sale', 'foodpanda', 'total_sale')
    list_filter = ('create_date',)
    search_fields = ('entity',)
    date_hierarchy = 'create_date'
    ordering = ('-create_date',)
    list_per_page = 31

class kingsSalesArchvAdmin(admin.ModelAdmin):
    list_display = ( 'create_date', 'FMP_sale', 'foodpanda', 'total_sale')
    list_filter = ('create_date',)
    search_fields = ('entity',)
    date_hierarchy = 'create_date'
    ordering = ('-create_date',)
    list_per_page = 10

# Customizing the ArchivedSaleSummary admin view
class kingsArchvSummaryAdmin(admin.ModelAdmin):
    list_display = ('month', 'grand_total_sale', 'net_total_sale', 'average_daily_sale')
    ordering = ('-month',)


# Register your models here.
admin.site.register(kingsSale, SaleDataAdmin)
admin.site.register(kingsSalesArchv, kingsSalesArchvAdmin)
admin.site.register(kingsArchvSummary, kingsArchvSummaryAdmin)

@admin.register(kingsProfit)
class KingsProfitDataAdmin(admin.ModelAdmin):
    list_display = ('month', 'remarks', 'totalProfitAmount', 'distributionAmount', 'profit_per_share', 'disburseDate', 'status')
    readonly_fields = ('profit_per_share',)
    list_filter = ('status', 'month')
    date_hierarchy = 'month'

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and hasattr(obj, 'monthly_accounts'))

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and not (obj and hasattr(obj, 'monthly_accounts'))

    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if queryset.filter(monthly_accounts__isnull=False).exists():
            raise PermissionDenied('Linked profit records cannot be deleted.')
        super().delete_queryset(request, queryset)


from .models import AccountsCategory

@admin.register(AccountsCategory)
class AccountsCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'transaction_type', 'role', 'active')
    list_filter = ('transaction_type', 'active')

    def has_delete_permission(self, request, obj=None):
        return False
