from django.urls import path, include
from kingsapp import views
from kingsapp import live_sales_views


from .smart_sales_views import parse_sales

urlpatterns = [
    path('monthly-accounts/', include('kingsapp.accounts_urls')),
    path('parse-sales-message/', parse_sales, name='parse_sales_message'),
    # path('live-sales/', live_sales_views.live_sales, name='kings_live_sales'),
    # path('live-sales/data/', live_sales_views.live_sales_data, name='kings_live_sales_data'),
	path('', views.welcome, name='welcome'),
    path('accounts/', views.showData, name='index'),
    path('entrypage/', views.dashBoard, name='entrypage'),
    path('showdata/', views.showData, name='showdata'),
	path('kdashboard/', views.dashBoard, name='kdashboard'),
    path('archive/', views.showArchive, name='show_archive'),
    path('month_rpt/<int:pk>/', views.month_view_sale, name='month_rpt'),
    path('addprofit/', views.profitDistribution, {'add_profit': True}, name='addprofit'),
    path('psd/', views.profitDistribution, name='psd'),
    path('psd/<int:pk>/edit/', views.update_profit_distribution, name='update_profit_distribution'),
    
]
