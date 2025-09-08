from django.urls import path
from . import views

app_name = 'home'

urlpatterns = [
    # API endpoints
    path('api/v1/home/', views.home_data, name='home_data'),
    path('api/v1/home/products/', views.home_products_data, name='home_products_data'),
    
    # Admin help pages (только для персонала)
    path('admin/help/', views.admin_help_page, name='help_index'),
    path('admin/help/<str:page_name>/', views.admin_help_page, name='help_page'),
]
