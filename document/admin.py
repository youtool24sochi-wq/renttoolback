from django.contrib import admin
from django.utils.html import format_html
from django.urls import path, reverse
from django.shortcuts import redirect
from django.contrib import messages
from django.utils import timezone
from django.http import HttpResponse
from .models import Contract, DocumentTemplate
import logging
import os

logger = logging.getLogger(__name__)

class DocumentGenerationAdmin(admin.ModelAdmin):
    """Базовый класс для генерации документов"""
    
    def generate_contract_file(self, request, queryset):
        """Генерировать файл договора"""
        from services.document_service import DocumentService
        
        for contract in queryset:
            try:
                doc = DocumentService.generate_contract(contract.order)
                if doc:
                    # Сохранить файл
                    import os
                    from django.conf import settings
                    
                    filename = f"contract_{contract.contract_number}.docx"
                    filepath = os.path.join(settings.MEDIA_ROOT, 'contracts', filename)
                    
                    # Создать директорию если не существует
                    os.makedirs(os.path.dirname(filepath), exist_ok=True)
                    
                    doc.save(filepath)
                    contract.contract_file = f'contracts/{filename}'
                    contract.save()
                    
                    messages.success(request, f'Договор {contract.contract_number} сгенерирован')
                else:
                    messages.error(request, f'Ошибка генерации договора {contract.contract_number}')
            except Exception as e:
                logger.error(f"Ошибка генерации договора {contract.contract_number}: {e}")
                messages.error(request, f'Ошибка генерации договора {contract.contract_number}: {e}')
    
    generate_contract_file.short_description = "Генерировать файл договора"


@admin.register(Contract)
class ContractAdmin(DocumentGenerationAdmin):
    list_display = ['contract_number', 'order', 'get_client_name', 'get_tools', 'get_total_amount', 'status', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['contract_number', 'order__user__username', 'order__user__profile__first_name']
    readonly_fields = ['contract_number', 'created_at', 'updated_at']
    actions = ['generate_contract_file']
    
    def get_urls(self):
        """Добавляем кастомные URL для печати"""
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:contract_id>/print/',
                self.admin_site.admin_view(self.print_contract),
                name='contract-print',
            ),
        ]
        return custom_urls + urls

    
    fieldsets = (
        ('Основная информация', {
            'fields': ('order', 'status')
        }),
        ('Файлы', {
            'fields': ('contract_file', 'acceptance_act_file'),
            'classes': ('collapse',)
        }),
        ('Система', {
            'fields': ('contract_number', 'created_at', 'updated_at', 'signed_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_client_name(self, obj):
        """Получить имя клиента"""
        return obj.client_name
    get_client_name.short_description = 'Клиент'
    
    def get_tools(self, obj):
        """Получить инструменты"""
        return obj.tool_names
    get_tools.short_description = 'Инструменты'
    
    def get_total_amount(self, obj):
        """Получить общую сумму"""
        return f"{obj.order.total_price} ₽"
    get_total_amount.short_description = 'Сумма'
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('order__user__profile')

# Кастомная админка для аналитики (удалена - дублирует функционал из custom_admin)

