from django.urls import path
from . import accounts_views as views

urlpatterns = [
    path('', views.home, name='monthly_accounts_home'),
    path('new/', views.period_form, name='accounts_create'),
    path('<int:pk>/settings/', views.period_form, name='accounts_settings'),
    path('<int:period_pk>/transactions/add/', views.entry_form, name='accounts_entry_add'),
    path('<int:period_pk>/transactions/<int:pk>/edit/', views.entry_form, name='accounts_entry_edit'),
    path('transactions/<int:pk>/delete/', views.entry_delete, name='accounts_entry_delete'),
    path('<int:period_pk>/reserves/add/', views.reserve_form, name='accounts_reserve_add'),
    path('<int:period_pk>/reserves/<int:pk>/edit/', views.reserve_form, name='accounts_reserve_edit'),
    path('<int:pk>/workflow/', views.workflow, name='accounts_workflow'),
    path('<int:pk>/export/<str:format>/', views.export, name='accounts_export'),
    path('<str:section>/', views.home, name='monthly_accounts'),
]
