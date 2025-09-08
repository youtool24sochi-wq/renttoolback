"""
URL configuration for DjangoRestApi project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from rest_framework import routers
from drf_yasg.views import get_schema_view
from drf_yasg import openapi
from rest_framework import permissions
from django.conf import settings
from django.conf.urls.static import static
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from custom_admin.admin import custom_admin_site

# Импорт ViewSet'ов
from tool.views import ToolViewSet, CatalogViewSet
from account.views import CartViewSet, AuthViewSet, UserViewSet, EmailVerificationView, PasswordResetView
#from order.views import OrderViewSet, ReviewViewSet, OrderCheckoutViewSet
from home.views import home_data, home_products_data, help_page, admin_help_page, ai_ask_tools, front_redirect
from account.oauth_views import OAuth2LoginView, OAuth2URLView, test_oauth_view
from order.views import CheckoutViewSet, ReviewViewSet
from analytics.views import CallbackView

# Создание роутера
router = routers.DefaultRouter()

# Регистрация ViewSet'ов
router.register(r'tools', ToolViewSet, basename='tool')
router.register(r'catalog', CatalogViewSet, basename='catalog')
router.register(r'auth', AuthViewSet, basename='auth')
router.register(r'users', UserViewSet, basename='user')
router.register(r'cart', CartViewSet, basename='cart')
#router.register(r'orders', OrderViewSet, basename='order')
router.register(r'reviews', ReviewViewSet, basename='review')
router.register(r'checkout', CheckoutViewSet, basename='checkout')

# Swagger документация
schema_view = get_schema_view(
    openapi.Info(
        title="RentTool API",
        default_version='v1',
        description="API для системы аренды инструментов",
        terms_of_service="https://www.renttool.ru/terms/",
        contact=openapi.Contact(email="you.tool24@mail.ru"),
        license=openapi.License(name="MIT License"),
    ),
    public=True,
    permission_classes=(permissions.IsAdminUser,),
)

urlpatterns = [
    path('', front_redirect),
    path('admin/', custom_admin_site.urls),  # admin на custom-admin  
    path('api/v1/', include(router.urls)),
    path('api/v1/home/', home_data, name='home'),
    path('api/v1/home/products', home_products_data, name='home_products'),
    path('api/v1/ai/ask-tools/', ai_ask_tools, name='ai_ask_tools'),
    
    # Админские страницы справки (только для персонала)
    path('admin/help/', admin_help_page, name='admin_help_index'),
    path('admin/help/<str:page_name>/', admin_help_page, name='admin_help_page'),
    path('api/v1/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Google API (ПЕРЕД DRF, чтобы не перехватывались)
    path('api/v1/auth/oauth2/google-oauth2/login/', OAuth2LoginView.as_view(), {'backend': 'google-oauth2'}, name='oauth2_login'),
    path('api/v1/auth/oauth2/google-oauth2/url/', OAuth2URLView.as_view(), {'backend': 'google-oauth2'}, name='oauth2_url'),
    
    # DRF URLs (после наших OAuth URL)
    path('api/v1/auth/', include('rest_framework.urls')),
    # Analytics callbacks (безопасный редирект с логированием)
    path('api/v1/callback/<str:source>/', CallbackView.as_view(), name='analytics_callback'),
    
    # Тестовый URL для проверки GET запросов
    
    # Прямые ссылки для email (без API)
    path('account/verify-email/<str:token>/', EmailVerificationView.as_view(), name='verify_email_direct'),
    path('account/reset-password/<str:token>/', PasswordResetView.as_view(), name='reset_password_direct'),
    path('reset-password/<str:token>/', PasswordResetView.as_view(), name='reset_password_direct_alt'),
    
    # Каталог
    
    # swagger документация
    path('swagger/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
]

# Добавление медиа файлов для разработки
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)