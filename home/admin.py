from django.contrib import admin
from django.contrib.admin import AdminSite
from django.urls import path
from . import views

class HomeAdminSite(AdminSite):
    """Кастомный админ сайт для приложения home"""
    site_header = "RentTool - Справка"
    site_title = "Справка"
    index_title = "Документация и справка"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('help/', self.admin_view(views.admin_help_page), name='help_index'),
            path('help/<str:page_name>/', self.admin_view(views.admin_help_page), name='help_page'),
        ]
        return custom_urls + urls

# Создаем экземпляр кастомного админ сайта
home_admin_site = HomeAdminSite(name='home_admin')

# Добавляем ссылку на справку в стандартную админ панель
def add_help_to_admin():
    """Добавляет ссылки на справку в стандартную админ панель Django"""
    from django.contrib.admin import site
    from django.contrib.admin.models import LogEntry
    
    # Создаем кастомный ModelAdmin для LogEntry (чтобы добавить ссылку на справку)
    class HelpLogEntryAdmin(admin.ModelAdmin):
        def changelist_view(self, request, extra_context=None):
            extra_context = extra_context or {}
            extra_context['help_url'] = '/admin/help/'
            return super().changelist_view(request, extra_context)
    
    # Регистрируем в стандартной админ панели
    site.register(LogEntry, HelpLogEntryAdmin)

# Вызываем функцию при импорте модуля
add_help_to_admin()
