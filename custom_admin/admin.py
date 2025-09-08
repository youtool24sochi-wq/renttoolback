from django.contrib import admin
from django.contrib.admin import AdminSite
from django.utils.html import format_html
from django.urls import path
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.conf import settings
from django.utils import timezone
from django.contrib import messages
from docx import Document
from docx.shared import Inches
from io import BytesIO
import os
from datetime import datetime, date, time
import csv
import logging

# Импорт сервисов
from services.order_service import OrderService
from services.document_service import DocumentService

# Импорт views
from .views import (
    manual_contract, manual_legal_contract, analytics_dashboard,
    get_user_data, get_tool_data, export_analytics_excel, refresh_analytics,
    process_passport_ocr
)

# Импорт моделей
from tool.models import Tool, Category
from account.models import UserProfile, LegalProfile, Cart, CartItem
from order.models import Order, OrderItem, OrderStatusLog, Review, Location
from document.models import Contract, DocumentTemplate
from payment.models import Payment, Deposit
# from analytics.models import DailyMetrics
from .forms import ManualContractForm, ManualLegalContractForm
from django.contrib.auth import get_user_model
# Все админки
from tool.admin import ToolAdmin
from order.admin import OrderAdmin
User = get_user_model()


# Переопределяем только нужные методы


# Настройка админки
admin.site.site_header = "RentToolSpeed - Админ панель"
admin.site.site_title = "RentTools"
admin.site.index_title = "Управление арендой инструментов"

class CustomAdminSite(AdminSite):
    site_header = "RentToolSpeed - Админ панель"
    site_title = "RentTools"
    index_title = "Управление арендой инструментов"
    
    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label)
        
        # Добавляем кастомные views в меню
        custom_app = {
            'name': 'Кастомные функции',
            'app_label': 'custom_functions',
            'app_url': '/admin/custom_functions/',
            'has_module_perms': True,
            'models': [
                {
                    'name': 'Аналитика',
                    'object_name': 'analytics',
                    'admin_url': '/admin/analytics/',
                    'view_only': True,
                },
                {
                    'name': 'Управление договорами',
                    'object_name': 'document_generation',
                    'admin_url': '/admin/document_generation/',
                    'view_only': True,
                },
                {
                    'name': 'Ручная генерация договора',
                    'object_name': 'manual_contract',
                    'admin_url': '/admin/manual_contract/',
                    'view_only': True,
                },
                {
                    'name': 'Ручная генерация договора (юр. лицо)',
                    'object_name': 'manual_legal_contract',
                    'admin_url': '/admin/manual_legal_contract/',
                    'view_only': True,
                },
                {
                    'name': 'Справка',
                    'object_name': 'help',
                    'admin_url': '/admin/help/',
                    'view_only': True,
                },
            ]
        }
        
        # Вставляем кастомные функции в начало списка
        app_list.insert(0, custom_app)
        return app_list
    
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('analytics/', self.admin_view(analytics_dashboard), name='analytics_dashboard'),
            path('export_analytics_excel/', self.admin_view(export_analytics_excel), name='export_analytics_excel'),
            path('refresh_analytics/', self.admin_view(refresh_analytics), name='refresh_analytics'),
            path('document_settings/', self.admin_view(self.document_settings), name='document_settings'),
            path('manual_contract/', self.admin_view(manual_contract), name='manual_contract'),
            path('manual_legal_contract/', self.admin_view(manual_legal_contract), name='manual_legal_contract'),
            path('download_template/', self.admin_view(self.download_template), name='download_template'),
            path('download_acceptance_template/', self.admin_view(self.download_acceptance_template), name='download_acceptance_template'),
            path('test_generation/', self.admin_view(self.test_generation), name='test_generation'),
            path('ajax/get_user_data/<int:user_id>/', self.admin_view(get_user_data), name='get_user_data'),
            path('ajax/get_user_data/<int:user_id>/<str:contract_type>/', self.admin_view(get_user_data), name='get_user_data_with_type'),
            path('ajax/get_tool_data/<int:tool_id>/', self.admin_view(get_tool_data), name='get_tool_data'),
            path('ajax/process_passport_ocr/', self.admin_view(process_passport_ocr), name='process_passport_ocr'),
            path('document_generation/', self.admin_view(self.document_generation), name='document_generation'),
            path('generate_contract/<int:order_id>/', self.admin_view(self.generate_contract), name='generate_contract'),
            path('generate_contract_bulk/', self.admin_view(self.generate_contract_bulk), name='generate_contract_bulk'),
            path('download_contract_file/<int:contract_id>/', self.admin_view(self.download_contract_file), name='download_contract_file'),
            path('manual_contract_generation/', self.admin_view(self.manual_contract_generation), name='manual_contract_generation'),
            path('document_export/', self.admin_view(self.document_export), name='document_export'),
            path('view_edit_contract/<int:contract_id>/', self.admin_view(self.view_edit_contract), name='view_edit_contract'),
            path('save_contract_changes/<int:contract_id>/', self.admin_view(self.save_contract_changes), name='save_contract_changes'),
            path('order_contract_change/<int:contract_id>/', self.admin_view(self.order_contract_change), name='order_contract_change'),
            path('order_order_change/<int:order_id>/', self.admin_view(self.order_order_change), name='order_order_change'),
            path('ajax/user_search/', self.admin_view(self.user_search), name='user_search'),
            path('help/', self.admin_view(self.admin_help_index), name='help_index'),
            path('help/<str:page_name>/', self.admin_view(self.admin_help_page), name='help_page'),
        ]
        return custom_urls + urls
    

    def document_settings(self, request):
        templates = DocumentTemplate.objects.all()
        template_exists = templates.filter(template_type='contract', is_active=True).exists()
        template_path = 'documents/template.docx'
        
        # Статистика генерации
        from django.utils import timezone
        from datetime import timedelta
        today = timezone.now().date()
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)
        
        contracts_today = Contract.objects.filter(created_at__date=today).count()
        contracts_week = Contract.objects.filter(created_at__date__gte=week_ago).count()
        contracts_month = Contract.objects.filter(created_at__date__gte=month_ago).count()
        
        return render(request, 'admin/document_settings.html', {
            'templates': templates, 
            'title': 'Шаблоны документов',
            'template_exists': template_exists,
            'template_path': template_path,
            'contracts_today': contracts_today,
            'contracts_week': contracts_week,
            'contracts_month': contracts_month,
            'acts_today': 0,
            'acts_week': 0,
            'acts_month': 0
        })

    def download_template(self, request):
        """Скачать шаблон договора"""
        from django.http import FileResponse
        import os
        template_path = os.path.join(settings.MEDIA_ROOT, 'documents', 'template.docx')
        if os.path.exists(template_path):
            return FileResponse(open(template_path, 'rb'), as_attachment=True, filename='template.docx')
        return HttpResponse("Шаблон не найден", status=404)

    def download_acceptance_template(self, request):
        """Скачать шаблон акта"""
        from django.http import FileResponse
        import os
        template_path = os.path.join(settings.MEDIA_ROOT, 'documents', 'acceptance_template.docx')
        if os.path.exists(template_path):
            return FileResponse(open(template_path, 'rb'), as_attachment=True, filename='acceptance_template.docx')
        return HttpResponse("Шаблон не найден", status=404)

    def test_generation(self, request):
        """Тестовая генерация документа"""
        try:
            # Создаем тестовый заказ
            from order.models import Order
            test_order = Order.objects.first()
            if test_order:
                from services.document_service import DocumentService
                contract = DocumentService.generate_contract_for_order(test_order)
                return HttpResponse(f"Тестовая генерация успешна! Договор: {contract.contract_number}")
            else:
                return HttpResponse("Нет заказов для тестирования")
        except Exception as e:
            return HttpResponse(f"Ошибка тестовой генерации: {e}")

    def document_generation(self, request):
        """Страница генерации документов"""
        from order.models import Order
        from document.models import Contract
        
        # Статистика
        total_orders = Order.objects.count()
        total_rentals = Order.objects.filter(order_type='rental').count()
        pending_documents = Order.objects.filter(contracts__isnull=True).count()
        generated_today = Contract.objects.filter(created_at__date=timezone.now().date()).count()
        
        # Последние заказы
        recent_orders = Order.objects.select_related('user').order_by('-created_at')[:10]
        
        # Сгенерированные договоры
        generated_contracts = Contract.objects.select_related('order').order_by('-created_at')[:10]
        
        return render(request, 'admin/document_generation_changelist.html', {
            'title': 'Генерация документов',
            'total_orders': total_orders,
            'total_rentals': total_rentals,
            'pending_documents': pending_documents,
            'generated_today': generated_today,
            'recent_orders': recent_orders,
            'generated_contracts': generated_contracts,
        })

    def generate_contract(self, request, order_id):
        """Генерация договора для конкретного заказа"""
        try:
            from services.document_service import DocumentService
            from order.models import Order
            
            order = Order.objects.get(id=order_id)
            
            # Определяем тип клиента и вызываем соответствующую функцию генерации
            if order.customer_data_type == 'legal':
                contract = DocumentService.generate_contract_for_legal_order(order)
            else:
                contract = DocumentService.generate_contract_for_order(order)
            
            if contract:
                messages.success(request, f'Договор №{contract.contract_number} для заказа {order_id} успешно сгенерирован')
            else:
                messages.error(request, f'Ошибка генерации договора для заказа {order_id}')
        except Order.DoesNotExist:
            messages.error(request, f'Заказ {order_id} не найден')
        except Exception as e:
            messages.error(request, f'Ошибка генерации договора: {e}')
        
        return redirect('admin:document_generation')

    def generate_contract_bulk(self, request):
        """Массовая генерация договоров"""
        try:
            from services.document_service import DocumentService
            from order.models import Order
            
            # Получаем заказы без договоров
            orders_without_contracts = Order.objects.filter(
                contracts__isnull=True,
                status__in=['active', 'completed']
            )
            
            generated_count = 0
            for order in orders_without_contracts:
                # Определяем тип клиента и вызываем соответствующую функцию генерации
                if order.customer_data_type == 'legal':
                    contract = DocumentService.generate_contract_for_legal_order(order)
                else:
                    contract = DocumentService.generate_contract_for_order(order)
                    
                if contract:
                    generated_count += 1
            
            messages.success(request, f'Массовая генерация выполнена. Создано {generated_count} договоров')
        except Exception as e:
            messages.error(request, f'Ошибка массовой генерации: {e}')
        
        return redirect('admin:document_generation')

    def download_contract_file(self, request, contract_id):
        """Скачивание файла договора"""
        try:
            from document.models import Contract
            
            contract = Contract.objects.get(id=contract_id)
            if contract.contract_file and contract.contract_file.storage.exists(contract.contract_file.name):
                response = HttpResponse(
                    contract.contract_file.read(), 
                    content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                )
                response['Content-Disposition'] = f'attachment; filename="contract_{contract.contract_number}.docx"'
                return response
            else:
                messages.error(request, 'Файл договора не найден')
        except Contract.DoesNotExist:
            messages.error(request, f'Договор {contract_id} не найден')
        except Exception as e:
            messages.error(request, f'Ошибка скачивания: {e}')
        
        return redirect('admin:document_generation')

    def manual_contract_generation(self, request):
        """Ручная генерация договора"""
        from order.models import Order
        
        if request.method == 'POST':
            order_id = request.POST.get('order_id')
            try:
                order = Order.objects.get(id=order_id)
                from services.document_service import DocumentService
                
                # Определяем тип клиента и вызываем соответствующую функцию генерации
                if order.customer_data_type == 'legal':
                    contract = DocumentService.generate_contract_for_legal_order(order)
                else:
                    contract = DocumentService.generate_contract_for_order(order)
                
                if contract:
                    messages.success(request, f'Договор №{contract.contract_number} успешно сгенерирован')
                else:
                    messages.error(request, 'Ошибка генерации договора')
            except Order.DoesNotExist:
                messages.error(request, f'Заказ {order_id} не найден')
            except Exception as e:
                messages.error(request, f'Ошибка: {e}')
            
            return redirect('admin:document_generation')
        
        # Получаем заказы без договоров
        orders_without_contracts = Order.objects.filter(
            contracts__isnull=True,
            status__in=['active', 'completed']
        ).select_related('user')
        
        return render(request, 'admin/manual_contract_generation.html', {
            'title': 'Ручная генерация договора',
            'orders': orders_without_contracts
        })

    def document_export(self, request):
        """Экспорт статистики документов"""
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="document_statistics.csv"'
        
        writer = csv.writer(response)
        writer.writerow(['Дата', 'Количество договоров', 'Сумма'])
        
        # Логика экспорта статистики
        contracts = Contract.objects.all()
        for contract in contracts:
            writer.writerow([
                contract.created_at.strftime("%d.%m.%Y"),
                1,
                contract.order.total_price if contract.order else 0
            ])
        
        return response

    def view_edit_contract(self, request, contract_id):
        """Просмотр и редактирование договора В РАЗРАБОТКЕ!"""
        try:
            from document.models import Contract
            from services.document_service import DocumentService
            
            contract = Contract.objects.get(id=contract_id)
            
            if request.method == 'POST':
                # Обработка изменений
                content = request.POST.get('content', '')
                # Здесь будет логика сохранения изменений в Word файл
                messages.success(request, 'Договор успешно обновлен')
                return redirect('admin:document_generation')
            
            # Чтение содержимого Word файла
            if contract.contract_file and contract.contract_file.storage.exists(contract.contract_file.name):
                try:
                    doc = Document(contract.contract_file.path)
                    content = '\n'.join([paragraph.text for paragraph in doc.paragraphs])
                except Exception as e:
                    content = f"Ошибка чтения файла: {e}"
            else:
                content = "Файл договора не найден"
            
            return render(request, 'admin/contract_editor.html', {
                'contract': contract,
                'content': content,
                'title': f'Редактирование договора №{contract.contract_number}'
            })
        except Contract.DoesNotExist:
            messages.error(request, f'Договор {contract_id} не найден')
            return redirect('admin:document_generation')
        except Exception as e:
            messages.error(request, f'Ошибка: {e}')
            return redirect('admin:document_generation')

    def save_contract_changes(self, request, contract_id):
        """Сохранение изменений в договоре"""
        try:
            contract = Contract.objects.get(id=contract_id)
            content = request.POST.get('content', '')
            
            # Создание нового Word документа
            doc = Document()
            for paragraph_text in content.split('\n'):
                if paragraph_text.strip():
                    doc.add_paragraph(paragraph_text)
            
            # Сохранение файла
            from django.core.files.base import ContentFile
            buffer = BytesIO()
            doc.save(buffer)
            buffer.seek(0)
            
            # Обновление файла в модели
            contract.contract_file.save(
                f'contract_{contract.contract_number}_updated.docx',
                ContentFile(buffer.getvalue())
            )
            
            messages.success(request, 'Договор успешно обновлен')
            
        except Exception as e:
            messages.error(request, f'Ошибка сохранения: {e}')
        
        return redirect('admin:view_edit_contract', contract_id=contract_id)

    def order_contract_change(self, request, contract_id):
        """Перенаправление на страницу редактирования договора в админке"""
        try:
            from document.models import Contract
            contract = Contract.objects.get(id=contract_id)
            
            # Перенаправляем на стандартную страницу редактирования договора в админке
            return redirect(f'/admin/document/contract/{contract_id}/change/')
            
        except Contract.DoesNotExist:
            messages.error(request, f'Договор {contract_id} не найден')
            return redirect('admin:document_generation')
        except Exception as e:
            messages.error(request, f'Ошибка: {e}')
            return redirect('admin:document_generation')

    def order_order_change(self, request, order_id):
        """Перенаправление на страницу редактирования заказа в админке"""
        try:
            from order.models import Order
            order = Order.objects.get(id=order_id)
            
            # Перенаправляем на стандартную страницу редактирования заказа в админке
            return redirect(f'/admin/order/order/{order_id}/change/')
            
        except Order.DoesNotExist:
            messages.error(request, f'Заказ {order_id} не найден')
            return redirect('admin:document_generation')
        except Exception as e:
            messages.error(request, f'Ошибка: {e}')
            return redirect('admin:document_generation')
    
    def user_search(self, request):
        """AJAX поиск пользователей по ФИО"""
        query = request.GET.get('q', '')
        if len(query) < 2:
            return JsonResponse({'results': []})
        
        from django.db.models import Q
        from account.models import UserProfile
        
        # Поиск по username, first_name, last_name
        users = User.objects.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query)
        )[:10]
        
        # Поиск по UserProfile
        profiles = UserProfile.objects.filter(
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(middle_name__icontains=query)
        )[:10]
        
        results = []
        
        # Добавляем пользователей
        for user in users:
            display_name = f"{user.first_name} {user.last_name}".strip() or user.username
            results.append({
                'id': user.id,
                'text': f"{display_name} ({user.username})"
            })
        
        # Добавляем профили
        for profile in profiles:
            if profile.user_id not in [r['id'] for r in results]:  # Избегаем дублирования
                display_name = profile.get_full_name() or profile.user.username
                results.append({
                    'id': profile.user_id,
                    'text': f"{display_name} ({profile.user.username})"
                })
        
        return JsonResponse({'results': results})

    def admin_help_index(self, request):
        """Главная страница справки для админ панели"""
        from home.views import admin_help_page
        return admin_help_page(request, 'index')
    
    def admin_help_page(self, request, page_name):
        """Страница справки для админ панели"""
        from home.views import admin_help_page
        return admin_help_page(request, page_name)

# Кастомные админки для моделей
class ContractAdmin(admin.ModelAdmin):
    list_display = ['contract_number', 'order', 'get_client_name', 'get_tools', 'get_total_amount', 'status', 'get_start_date', 'get_end_date', 'print_contract']
    list_filter = ['status', 'created_at']
    search_fields = [
        'contract_number', 'order__user__username', 'order__user__profile__first_name',
        'order__user__profile__last_name', 'order__user__profile__middle_name',  # Поиск по полному ФИО
        'order__user__profile__phone',  # Поиск по телефону
        'order__user__email'  # Поиск по email
    ]
    readonly_fields = ['contract_number', 'created_at', 'updated_at']
    
    class Meta:
        verbose_name = 'Договор'
        verbose_name_plural = 'Договоры'
    
    def get_client_name(self, obj):
        return obj.client_name
    get_client_name.short_description = 'Клиент'
    
    def get_tools(self, obj):
        return obj.tool_names
    get_tools.short_description = 'Инструменты'
    
    def get_total_amount(self, obj):
        return f"{obj.order.total_price} ₽"
    get_total_amount.short_description = 'Сумма'

    def get_start_date(self, obj):
        """Дата начала заказа"""
        return obj.order.start_date if obj.order.start_date else '-'
    get_start_date.short_description = 'Дата начала заказа'

    def get_end_date(self, obj):
        """Дата окончания заказа"""
        return obj.order.end_date if obj.order.end_date else '-'
    get_end_date.short_description = 'Дата окончания заказа'

    def print_contract(self, obj):
        """Кнопка печати договора"""
        from django.utils.html import format_html
        from django.conf import settings
        
        if obj.contract_file:
            file_url = f"{settings.MEDIA_URL}{obj.contract_file}"
            return format_html(
                '<a href="{}" target="_blank" onclick="window.print();" class="button" style="background: #79aec8; color: white; padding: 5px 10px; border-radius: 3px; text-decoration: none;">🖨️ Печать</a>',
                file_url
            )
        else:
            return format_html(
                '<span style="color: #999;">Файл не создан</span>'
            )
    print_contract.short_description = 'Печать договора'
    print_contract.allow_tags = True
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'contract_number': 'Номер договора',
            'order': 'Заказ',
            'client_name': 'Имя клиента',
            'tool_names': 'Названия инструментов',
            'status': 'Статус',
            'created_at': 'Дата создания договора',
            'updated_at': 'Дата обновления договора',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form

# Создание кастомного админ сайта
custom_admin_site = CustomAdminSite(name='custom_admin')

# Inline для позиций заказа
class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 1  # Одна пустая строка для добавления
    fields = ['tool', 'quantity', 'price', 'get_total_price']
    readonly_fields = ['get_total_price']
    autocomplete_fields = ['tool']  # Автокомплит для выбора инструмента
    
    def get_total_price(self, obj):
        """Показать общую стоимость позиции"""
        if obj.quantity and obj.price:
            return f"{obj.quantity * obj.price:.2f} ₽"
        return "0.00 ₽"
    get_total_price.short_description = 'Сумма позиции'
    
    def get_queryset(self, request):
        """Оптимизация запросов"""
        qs = super().get_queryset(request)
        return qs.select_related('tool')


# OrderAdmin теперь наследуется от стандартной админки

class PaymentAdmin(admin.ModelAdmin):
    list_display = ['payment_id', 'order', 'user', 'amount', 'payment_method', 'status', 'created_at']
    list_filter = ['status', 'payment_method', 'created_at']
    search_fields = [
        'user__username', 'user__email',
        'user__profile__first_name', 'user__profile__last_name', 'user__profile__middle_name',  # Поиск по ФИО
        'user__profile__phone'  # Поиск по телефону
    ]
    readonly_fields = ['created_at', 'completed_at']
    
    class Meta:
        verbose_name = 'Платеж'
        verbose_name_plural = 'Платежи'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'payment_id': 'ID платежа',
            'order': 'Заказ',
            'user': 'Пользователь',
            'amount': 'Сумма',
            'payment_method': 'Способ оплаты',
            'status': 'Статус',
            'created_at': 'Дата создания',
            'completed_at': 'Дата завершения',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form

class DepositAdmin(admin.ModelAdmin):
    list_display = ['id', 'get_user_name', 'amount', 'operation_type', 'balance_after', 'created_at']
    list_filter = ['operation_type', 'created_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'user__profile__first_name', 'user__profile__last_name']
    readonly_fields = ['created_at', 'balance_after']
    
    class Meta:
        verbose_name = 'Депозит'
        verbose_name_plural = 'Депозиты'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'user': 'Пользователь',
            'amount': 'Сумма',
            'operation_type': 'Тип операции',
            'balance_after': 'Баланс после операции',
            'created_at': 'Дата создания',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form
    
    def get_user_name(self, obj):
        """Получить полное имя пользователя"""
        if hasattr(obj.user, 'profile') and obj.user.profile:
            profile = obj.user.profile
            if profile.first_name and profile.last_name:
                return f"{profile.first_name} {profile.last_name}"
        
        if obj.user.first_name and obj.user.last_name:
            return f"{obj.user.first_name} {obj.user.last_name}"
        
        return obj.user.username
    get_user_name.short_description = 'Пользователь'


class LegalProfileInline(admin.StackedInline):
    model = LegalProfile
    can_delete = False
    verbose_name_plural = 'Данные юридического лица'
    fields = ('organization_type', 'company_name', 'legal_address', 'inn', 'kpp', 'bank_account',
              'director_full_name', 'director_passport_scan')
    fk_name = 'user_profile'
    
    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        form = formset.form
        
        # Русификация полей
        form.base_fields['organization_type'].label = 'Тип организации'
        form.base_fields['company_name'].label = 'Название компании'
        form.base_fields['legal_address'].label = 'Юридический адрес'
        form.base_fields['inn'].label = 'ИНН'
        form.base_fields['kpp'].label = 'КПП'
        form.base_fields['bank_account'].label = 'Расчетный счет'
        form.base_fields['director_full_name'].label = 'ФИО директора/ИП'
        form.base_fields['director_passport_scan'].label = 'Скан паспорта директора'
        
        return formset


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Профиль пользователя'
    fields = ('phone', 'first_name', 'middle_name', 'last_name', 'address', 'inn', 
              'birth_date', 'birth_place',
              'passport_series', 'passport_number', 'passport_issued_by', 
              'passport_issued_date', 'passport_department', 'avatar', 'email_verified')
    
    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        form = formset.form
        
        # Полные русские переводы всех полей
        form.base_fields['phone'].label = 'Телефон'
        form.base_fields['first_name'].label = 'Имя'
        form.base_fields['middle_name'].label = 'Отчество'
        form.base_fields['last_name'].label = 'Фамилия'
        form.base_fields['address'].label = 'Адрес'
        form.base_fields['inn'].label = 'ИНН'
        form.base_fields['birth_date'].label = 'Дата рождения'
        form.base_fields['birth_place'].label = 'Место рождения'
        form.base_fields['passport_series'].label = 'Серия паспорта'
        form.base_fields['passport_number'].label = 'Номер паспорта'
        form.base_fields['passport_issued_by'].label = 'Кем выдан паспорт'
        form.base_fields['passport_issued_date'].label = 'Дата выдачи паспорта'
        form.base_fields['passport_department'].label = 'Код подразделения'
        form.base_fields['avatar'].label = 'Аватар'
        form.base_fields['email_verified'].label = 'Электронная почта подтверждена'
        
        # Добавляем недостающие переводы для системных полей
        if 'user' in form.base_fields:
            form.base_fields['user'].label = 'Пользователь'
        if 'created_at' in form.base_fields:
            form.base_fields['created_at'].label = 'Дата создания'
        if 'updated_at' in form.base_fields:
            form.base_fields['updated_at'].label = 'Дата обновления'
        
        return formset

class UserProfileAdmin(admin.ModelAdmin):
    inlines = [LegalProfileInline]
    list_display = ['user', 'phone', 'first_name', 'last_name', 'email_verified', 'has_individual', 'has_legal', 'get_full_name']
    list_filter = ['email_verified', 'created_at']
    search_fields = [
        'user__username', 'user__email', 'phone', 
        'first_name', 'middle_name', 'last_name', 'inn',
        'user__first_name', 'user__last_name'  # Поиск по ФИО в User модели
    ]
    readonly_fields = ['created_at', 'updated_at', 'get_full_name']
    
    class Meta:
        verbose_name = 'Профиль пользователя'
        verbose_name_plural = 'Профили пользователей'
    
    def get_full_name(self, obj):
        """Полное ФИО пользователя"""
        parts = []
        if obj.last_name:
            parts.append(obj.last_name)
        if obj.first_name:
            parts.append(obj.first_name)
        if obj.middle_name:
            parts.append(obj.middle_name)
        
        if parts:
            return ' '.join(parts)
        return 'ФИО не указано'
    get_full_name.short_description = 'Полное ФИО'
    
    def has_individual(self, obj):
        return '✅' if obj.is_complete() else '❌'
    has_individual.short_description = 'Физ. лицо'
    
    def has_legal(self, obj):
        return '✅' if hasattr(obj, 'legal_profile') and obj.legal_profile else '❌'
    has_legal.short_description = 'Юр. лицо'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'user': 'Пользователь',
            'phone': 'Телефон',
            'first_name': 'Имя',
            'middle_name': 'Отчество',
            'last_name': 'Фамилия',
            'address': 'Адрес',
            'inn': 'ИНН',
            'birth_date': 'Дата рождения',
            'birth_place': 'Место рождения',
            'passport_series': 'Серия паспорта',
            'passport_number': 'Номер паспорта',
            'passport_issued_by': 'Кем выдан паспорт',
            'passport_issued_date': 'Дата выдачи паспорта',
            'passport_department': 'Код подразделения',
            'avatar': 'Аватар',
            'email_verified': 'Электронная почта подтверждена',
            'created_at': 'Дата создания',
            'updated_at': 'Дата обновления',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form
    
    def save_model(self, request, obj, form, change):
        """Сохранение профиля пользователя без обязательных требований к юридическому профилю"""
        super().save_model(request, obj, form, change)
    
    def save_formset(self, request, form, formset, change):
        """Обработка сохранения inline формсетов"""
        instances = formset.save(commit=False)
        
        for instance in instances:
            if isinstance(instance, LegalProfile):
                # Сохраняем юридический профиль только если он был изменен
                if instance.pk or any(formset.cleaned_data[i].get('DELETE', False) for i in range(len(formset.cleaned_data))):
                    instance.save()
            else:
                instance.save()
        
        # Удаляем отмеченные для удаления
        for obj in formset.deleted_objects:
            obj.delete()
        
        formset.save_m2m()

class UserAdmin(admin.ModelAdmin):
    list_display = ['username', 'get_full_name', 'get_email', 'is_active', 'is_superuser', 'get_email_verified', 'get_profile_link']
    list_filter = ['is_active', 'is_staff', 'is_superuser', 'date_joined']
    search_fields = [
        'username', 'email', 'first_name', 'last_name',
        'profile__first_name', 'profile__middle_name', 'profile__last_name',  # Поиск по ФИО в профиле
        'profile__phone'  # Поиск по телефону в профиле
    ]
    readonly_fields = ['date_joined', 'last_login', 'get_email_verified']
    
    class Meta:
        verbose_name = 'Системный пользователь'
        verbose_name_plural = 'Системные пользователи'
    
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Личная информация', {'fields': ('first_name', 'last_name', 'email')}),
        ('Важные даты', {'fields': ('last_login', 'date_joined')}),
        ('Разрешения', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'user_permissions'),
        }),
    )
    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'password1', 'password2'),
        }),
    )
    
    def get_profile_link(self, obj):
        """Ссылка на профиль пользователя"""
        if hasattr(obj, 'profile') and obj.profile:
            return format_html(
                '<a href="/admin/account/userprofile/{}/change/" class="button" style="background: #007cba; color: white; padding: 5px 10px; text-decoration: none; border-radius: 3px;">'
                'открыть</a>',
                obj.profile.id
            )
        else:
            return format_html(
                '<span style="color: #999;">Профиль не создан</span>'
            )
    get_profile_link.short_description = 'Профиль'
    
    def save_formset(self, request, form, formset, change):
        """Обработка сохранения формсетов с автоматическим созданием профилей"""
        instances = formset.save(commit=False)
        
        for instance in instances:
            if isinstance(instance, UserProfile):
                # Проверяем, не существует ли уже профиль для этого пользователя
                if not hasattr(instance.user, 'profile') or not instance.user.profile:
                    # Сохраняем профиль пользователя
                    instance.save()
            else:
                instance.save()
        
        # Удаляем отмеченные для удаления
        for obj in formset.deleted_objects:
            obj.delete()
        
        formset.save_m2m()
    
    def save_model(self, request, obj, form, change):
        """Автоматическое создание профилей при сохранении пользователя"""
        # НЕ ХЕШИРУЕМ ПАРОЛЬ ПОВТОРНО - Django Admin уже это делает правильно
        super().save_model(request, obj, form, change)
        
        # Если нет профиля, создаем только UserProfile
        if not hasattr(obj, 'profile') or not obj.profile:
            UserProfile.objects.create(user=obj)
    
    def delete_model(self, request, obj):
        """Правильное удаление пользователя с профилем"""
        # Удаляем профиль пользователя
        if hasattr(obj, 'profile') and obj.profile and obj.profile.pk:
            obj.profile.delete()
        # Удаляем пользователя
        super().delete_model(request, obj)
    
    def delete_queryset(self, request, queryset):
        """Правильное удаление нескольких пользователей"""
        for obj in queryset:
            if hasattr(obj, 'profile') and obj.profile and obj.profile.pk:
                obj.profile.delete()
        super().delete_queryset(request, queryset)
    
    def get_full_name(self, obj):
        """Получить полное имя с отчеством из профиля"""
        if hasattr(obj, 'profile') and obj.profile:
            return obj.profile.get_full_name()
        return obj.username
    get_full_name.short_description = 'ФИО'
    
    def get_email(self, obj):
        """Получить email пользователя"""
        return obj.email if obj.email else '-'
    get_email.short_description = 'Электронная почта'
    
    def get_email_verified(self, obj):
        if hasattr(obj, 'profile'):
            return '✅' if obj.profile.email_verified else '❌'
        return '❌'
    get_email_verified.short_description = 'Электронная почта подтверждена'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'username': 'Имя пользователя',
            'password': 'Пароль',
            'first_name': 'Имя',
            'last_name': 'Фамилия',
            'email': 'Электронная почта',
            'is_active': 'Активен',
            'is_staff': 'Персонал',
            'is_superuser': 'Суперпользователь',
            'user_permissions': 'Разрешения пользователя',
            'date_joined': 'Дата регистрации',
            'last_login': 'Последний вход',
            'created_at': 'Дата создания',
            'updated_at': 'Дата обновления',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form
    



class LegalProfileAdmin(admin.ModelAdmin):
    list_display = ['get_user', 'get_organization_type_display', 'get_company_name_display', 'get_legal_address', 'get_bank_account', 'get_phone', 'get_email']
    list_filter = ['organization_type', 'created_at', 'updated_at']
    search_fields = [
        'user_profile__user__username', 'user_profile__user__email', 'company_name', 'inn',
        'user_profile__first_name', 'user_profile__middle_name', 'user_profile__last_name',  # Поиск по ФИО
        'user_profile__phone',  # Поиск по телефону
        'director_full_name'  # Поиск по ФИО директора
    ]
    readonly_fields = ['created_at', 'updated_at']
    
    class Meta:
        verbose_name = 'Юридический профиль'
        verbose_name_plural = 'Юридические профили'
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('user_profile', 'organization_type', 'company_name', 'legal_address', 'inn', 'kpp', 'bank_account')
        }),
        ('Руководитель', {
            'fields': ('director_full_name', 'director_passport_scan'),
        }),
        ('Система', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_user(self, obj):
        return obj.user_profile.user.username if obj.user_profile and obj.user_profile.user else 'Не указан'
    get_user.short_description = 'Пользователь'
    
    def get_organization_type_display(self, obj):
        if obj.organization_type:
            return obj.get_organization_type_display()
        return 'Не указан'
    get_organization_type_display.short_description = 'Тип организации'
    
    def get_company_name_display(self, obj):
        """Корректно отображаем название компании"""
        if obj.organization_type == 'IP':
            director_name = obj.director_full_name or 'Не указано'
            return f"ИП {director_name}"
        elif obj.organization_type == 'LLC':
            return obj.company_name or 'Не указано'
        else:
            return 'Не указано'
    get_company_name_display.short_description = 'Название компании'
    
    def get_phone(self, obj):
        if obj.user_profile and obj.user_profile.phone:
            return obj.user_profile.phone
        return 'Не указан'
    get_phone.short_description = 'Телефон'
    
    def get_email(self, obj):
        return obj.user_profile.user.email if obj.user_profile and obj.user_profile.user else 'Не указан'
    get_email.short_description = 'Электронная почта'
    
    def get_legal_address(self, obj):
        return obj.legal_address or 'Не указан'
    get_legal_address.short_description = 'Юридический адрес'
    
    def get_bank_account(self, obj):
        return obj.bank_account or 'Не указан'
    get_bank_account.short_description = 'Расчетный счет'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык и снятие обязательности полей только в админке"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'user_profile': 'Профиль пользователя',
            'organization_type': 'Тип организации',
            'company_name': 'Название компании',
            'legal_address': 'Юридический адрес',
            'inn': 'ИНН',
            'kpp': 'КПП',
            'bank_account': 'Расчетный счет',
            'director_full_name': 'ФИО директора/ИП',
            'director_passport_scan': 'Скан паспорта директора',
            'created_at': 'Дата создания',
            'updated_at': 'Дата обновления',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        # Делаем поля необязательными только в админке
        optional_fields = [
            'organization_type', 'company_name', 'legal_address',
            'inn', 'kpp', 'bank_account', 'director_full_name',
            'director_passport_scan',
        ]
        for name in optional_fields:
            if name in form.base_fields:
                form.base_fields[name].required = False
        
        return form



# Регистрация моделей в кастомной админке

custom_admin_site.register(Tool, ToolAdmin)
custom_admin_site.register(Category)
custom_admin_site.register(User, UserAdmin)
# Переименование User в админке
User._meta.verbose_name = 'Системный пользователь'
User._meta.verbose_name_plural = 'Системные пользователи'
custom_admin_site.register(UserProfile, UserProfileAdmin)
custom_admin_site.register(Order, OrderAdmin)
custom_admin_site.register(Review)
custom_admin_site.register(Location)
custom_admin_site.register(Payment, PaymentAdmin)
# Убираем DailyMetrics из админки - они не нужны
# custom_admin_site.register(DailyMetrics, DailyMetricsAdmin)
custom_admin_site.register(Contract, ContractAdmin)
custom_admin_site.register(LegalProfile, LegalProfileAdmin)