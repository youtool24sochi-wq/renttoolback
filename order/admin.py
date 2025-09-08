from django.contrib import admin
from django.utils.html import format_html
from django.urls import path, reverse
from django.shortcuts import redirect
from django.contrib import messages
from django.utils import timezone
from django import forms
from .models import Order, OrderItem, OrderStatusLog, Review, Location
from document.models import Contract
from payment.models import Payment
import logging


logger = logging.getLogger(__name__)

class OrderItemForm(forms.ModelForm):
    """Кастомная форма для OrderItem"""
    
    class Meta:
        model = OrderItem
        fields = '__all__'
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Проверяем, есть ли у instance tool и существует ли он
        if self.instance and self.instance.pk and hasattr(self.instance, 'tool') and self.instance.tool:
            # Если у инструмента уже есть акт, показываем информацию о нем
            if self.instance.tool.acceptance_act_file:
                self.fields['tool'].help_text = f"Акт приема-передачи: {self.instance.tool.acceptance_act_file.name}"
            else:
                self.fields['tool'].help_text = "Акт приема-передачи не загружен"
        else:
            # Для новых записей или когда tool не установлен
            self.fields['tool'].help_text = "Выберите инструмент для просмотра акта приема-передачи"

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    form = OrderItemForm
    extra = 1
    fields = ['tool', 'quantity', 'rental_days', 'start_date', 'end_date', 'price_per_day', 'total_price', 'acceptance_act']
    readonly_fields = ['price_per_day', 'total_price', 'acceptance_act']
    
    verbose_name = 'Позиция заказа'
    verbose_name_plural = 'Позиции заказа'
    
    def price_per_day(self, obj):
        return obj.tool.price_per_day if obj.tool else '-'
    price_per_day.short_description = 'Цена за день'
    
    def total_price(self, obj):
        return f"{obj.total_price} ₽" if obj.total_price else '-'
    total_price.short_description = 'Общая цена'
    
    def acceptance_act(self, obj):
        """Отобразить акт приема передачи инструмента"""
        if not obj or not hasattr(obj, 'tool') or not obj.tool:
            return "Инструмент не выбран"
        
        if obj.tool.acceptance_act_file:
            return format_html('<a href="{}" target="_blank">📄 Акт приема-передачи</a>', obj.tool.acceptance_act_file.url)
        else:
            return "Акт не загружен"
    
    acceptance_act.short_description = 'Акт приема-передачи'

class OrderStatusLogInline(admin.TabularInline):
    model = OrderStatusLog
    extra = 0
    readonly_fields = ['changed_at', 'changed_by']
    fields = ['old_status', 'new_status', 'changed_at', 'changed_by', 'comment']
    classes = ['collapse']

class ContractInline(admin.TabularInline):
    model = Contract
    extra = 0
    readonly_fields = ['get_contract_number', 'status', 'created_at']
    fields = ['get_contract_number', 'status', 'created_at']
    
    def get_contract_number(self, obj):
        return format_html(
            '<a href="/admin/document/contract/{}/change/">{}</a>',
            obj.id,
            obj.contract_number
        )
    get_contract_number.short_description = 'Номер договора'

class PaymentInline(admin.TabularInline):
    """Вкладка для управления платежами заказа"""
    model = Payment
    extra = 1
    fields = ['user', 'amount', 'payment_method', 'status', 'description', 'transaction_id', 'receipt_upload', 'created_at']
    readonly_fields = ['created_at', 'completed_at']
    
    def get_queryset(self, request):
        """Получаем платежи, связанные с заказом"""
        qs = super().get_queryset(request)
        return qs.select_related('order', 'user')
    
    def get_formset(self, request, obj=None, **kwargs):
        """Переопределяем formset для автоматического заполнения user"""
        formset = super().get_formset(request, obj, **kwargs)
        
        class PaymentFormSet(formset):
            def save_new(self, form, commit=True):
                instance = form.save(commit=False)
                if not instance.user_id and self.instance:  # self.instance - это Order
                    instance.user = self.instance.user
                return super().save_new(form, commit)
        
        return PaymentFormSet
    
    def save_model(self, request, obj, form, change):
        """Сохранение платежа с синхронизацией статуса заказа"""
        super().save_model(request, obj, form, change)
        
        # Синхронизируем статус заказа при изменении платежа
        if obj.order:
            self.sync_order_status(obj.order)
    
    def sync_order_status(self, order):
        """Синхронизация статуса заказа на основе платежей"""
        from payment.models import Payment
        
        # Получаем все платежи заказа
        payments = Payment.objects.filter(order=order)
        
        if not payments.exists():
            # Если нет платежей, статус "Ожидание оплаты"
            if order.status != Order.Status.WAITING_PAYMENT:
                order.status = Order.Status.WAITING_PAYMENT
                order.save(update_fields=['status'])
        else:
            # Проверяем статус платежей
            total_paid = sum(p.amount for p in payments if p.status == 'completed')
            total_pending = sum(p.amount for p in payments if p.status == 'pending')
            
            if total_paid >= order.total_price:
                # Полностью оплачен
                if order.status != Order.Status.PAID:
                    order.status = Order.Status.PAID
                    order.save(update_fields=['status'])
            elif total_pending > 0 or total_paid > 0:
                # Частично оплачен или есть ожидающие платежи
                if order.status != Order.Status.WAITING_PAYMENT:
                    order.status = Order.Status.WAITING_PAYMENT
                    order.save(update_fields=['status'])

@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ['name', 'address', 'phone']
    search_fields = ['name', 'address']
    list_filter = ['name']
    
    class Meta:
        verbose_name = 'Местоположение'
        verbose_name_plural = 'Местоположения'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'name': 'Название',
            'address': 'Адрес',
            'phone': 'Телефон',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form

class OrderStatusManagementAdmin(admin.ModelAdmin):
    """Базовый класс для управления статусами заказов"""
    
    def change_status_to_pending(self, request, queryset):
        """Изменить статус на 'Ожидание подтверждения'"""
        updated = queryset.update(status=Order.Status.PENDING)
        self.log_status_change(request, queryset, Order.Status.PENDING)
        messages.success(request, f'Статус изменен на "Ожидание подтверждения" для {updated} заказов')
    change_status_to_pending.short_description = "Изменить статус на 'Ожидание подтверждения'"
    
    def change_status_to_waiting_confirm(self, request, queryset):
        """Изменить статус на 'На проверке'"""
        updated = queryset.update(status=Order.Status.WAITING_CONFIRM)
        self.log_status_change(request, queryset, Order.Status.WAITING_CONFIRM)
        messages.success(request, f'Статус изменен на "На проверке" для {updated} заказов')
    change_status_to_waiting_confirm.short_description = "Изменить статус на 'На проверке'"
    
    def change_status_to_waiting_payment(self, request, queryset):
        """Изменить статус на 'Ожидание оплаты'"""
        updated = queryset.update(status=Order.Status.WAITING_PAYMENT)
        self.log_status_change(request, queryset, Order.Status.WAITING_PAYMENT)
        messages.success(request, f'Статус изменен на "Ожидание оплаты" для {updated} заказов')
    change_status_to_waiting_payment.short_description = "Изменить статус на 'Ожидание оплаты'"
    
    def change_status_to_paid(self, request, queryset):
        """Изменить статус на 'Оплачен'"""
        updated = queryset.update(status=Order.Status.PAID)
        self.log_status_change(request, queryset, Order.Status.PAID)
        
        # Отправляем уведомления о подтверждении заказов
        try:
            from .tasks import send_order_confirmation_notification
            for order in queryset:
                logger.info(f"Заказ {order.id} переведен в статус PAID через массовое действие, отправляем уведомление")
                send_order_confirmation_notification.delay(order.id)
        except Exception as e:
            logger.error(f"Ошибка отправки уведомлений при массовом изменении статуса на PAID: {e}")
        
        messages.success(request, f'Статус изменен на "Оплачен" для {updated} заказов')
    change_status_to_paid.short_description = "Изменить статус на 'Оплачен'"
    
    def change_status_to_active(self, request, queryset):
        """Изменить статус на 'В обработке'"""
        updated = queryset.update(status=Order.Status.ACTIVE)
        self.log_status_change(request, queryset, Order.Status.ACTIVE)
        messages.success(request, f'Статус изменен на "В обработке" для {updated} заказов')
    change_status_to_active.short_description = "Изменить статус на 'В обработке'"
    
    def change_status_to_completed(self, request, queryset):
        """Изменить статус на 'Завершен'"""
        updated = queryset.update(status=Order.Status.COMPLETED)
        self.log_status_change(request, queryset, Order.Status.COMPLETED)
        
        # Отправляем уведомления о завершении заказов
        try:
            from .tasks import send_order_completed_notification
            for order in queryset:
                logger.info(f"Заказ {order.id} переведен в статус COMPLETED через массовое действие, отправляем уведомление")
                send_order_completed_notification.delay(order.id)
        except Exception as e:
            logger.error(f"Ошибка отправки уведомлений при массовом изменении статуса на COMPLETED: {e}")
        
        messages.success(request, f'Статус изменен на "Завершен" для {updated} заказов')
    change_status_to_completed.short_description = "Изменить статус на 'Завершен'"
    
    def change_status_to_canceled(self, request, queryset):
        """Изменить статус на 'Отменен'"""
        updated = queryset.update(status=Order.Status.CANCELED)
        self.log_status_change(request, queryset, Order.Status.CANCELED)
        
        # Синхронизируем статусы платежей для всех отмененных заказов
        for order in queryset:
            self.sync_payment_statuses(order)
        
        messages.success(request, f'Статус изменен на "Отменен" для {updated} заказов')
    change_status_to_canceled.short_description = "Изменить статус на 'Отменен'"
    
    def log_status_change(self, request, queryset, new_status):
        """Логировать изменение статуса"""
        for order in queryset:
            OrderStatusLog.objects.create(
                order=order,
                old_status=order.status,
                new_status=new_status,
                changed_by=request.user,
                comment=f"Изменено через админку пользователем {request.user}"
            )
            logger.info(f"Статус заказа {order.id} изменен с {order.status} на {new_status} пользователем {request.user}")

@admin.register(Order)
class OrderAdmin(OrderStatusManagementAdmin):
    list_display = ['id', 'order_type', 'get_client_name', 'get_customer_data_type_display', 'status', 'total_price', 'get_final_price_display', 'get_payments_display', 'created_at', 'get_tools_display']
    list_display_links = ['id']  # Включаем ссылки на редактирование
    list_filter = ['order_type', 'status', 'created_at', 'start_date', 'end_date']
    search_fields = [
        'user__username', 
        'user__first_name', 
        'user__last_name', 
        'user__email',
        'user_profile__first_name', 
        'user_profile__last_name', 
        'user_profile__phone',
        'user_profile__inn',
        'customer_data_type',
        'id',
        'work_address',
        'comment'
    ]
    readonly_fields = ['created_at', 'updated_at', 'agreement_accepted_at', 'get_customer_details', 'start_date', 'end_date']
    inlines = [OrderItemInline, OrderStatusLogInline, ContractInline, PaymentInline]
    
    class Meta:
        verbose_name = 'Заказ'
        verbose_name_plural = 'Заказы'
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('order_type', 'user', 'user_profile', 'customer_data_type', 'status', 'total_price', 'final_discount', 'get_customer_details')
        }),
        ('Общие даты аренды', {
            'fields': ('start_date', 'end_date'),
            'classes': ('collapse',),
            'description': 'Даты автоматически устанавливаются на основе позиций заказа. Для изменения используйте вкладку "Позиции заказа".'
        }),
        ('Дополнительно', {
            'fields': ('work_address', 'manager', 'location', 'comment')
        }),
        ('Согласие с офертой', {
            'fields': ('agreement_accepted', 'agreement_accepted_at', 'agreement_ip'),
            'classes': ('collapse',)
        }),
        ('Система', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    actions = [
        'change_status_to_pending',
        'change_status_to_waiting_confirm',
        'change_status_to_waiting_payment', 
        'change_status_to_paid',
        'change_status_to_active',
        'change_status_to_completed',
        'change_status_to_canceled',
        'recalculate_totals',
    ]
    
    def recalculate_totals(self, request, queryset):
        """Пересчитать суммы заказов"""
        updated = 0
        for order in queryset:
            new_total = order.calculate_total_price()
            if new_total != order.total_price:
                order.total_price = new_total
                order.save(update_fields=['total_price'])
        
        if updated:
            self.message_user(request, f'Пересчитано {updated} заказов')
        else:
            self.message_user(request, 'Все суммы актуальны')
    recalculate_totals.short_description = "Пересчитать суммы"
    
    def save_model(self, request, obj, form, change):
        """Сохранение модели с автоматическим пересчетом при изменении дат"""
        
        # Если изменяются только служебные поля (статус, checkout_step и т.д.), 
        # отключаем валидацию пересечений
        if change:
            changed_fields = form.changed_data
            service_fields = ['status', 'checkout_step', 'total_price', 'final_discount', 'manager', 
                            'agreement_accepted', 'agreement_accepted_at', 'agreement_ip', 
                            'contract_accepted', 'contract_accepted_at', 'contract_ip']
            
            only_service_changed = all(field in service_fields for field in changed_fields)
            
            if only_service_changed:
                # Отключаем валидацию пересечений для служебных изменений
                obj._skip_validation = True
                logger.info(f"Заказ {obj.id}: изменяются только служебные поля, валидация пересечений отключена")
        
        super().save_model(request, obj, form, change)
        
        # Если изменились даты аренды, пересчитываем дни аренды
        if change and obj.order_type == 'rental' and obj.start_date and obj.end_date:
            from datetime import timedelta
            
            # Рассчитываем количество дней аренды (фактическое количество суток)
            rental_days = max((obj.end_date - obj.start_date).days, 1)
            
            # Обновляем позиции заказа только если у них нет индивидуальных дат
            for item in obj.items.all():
                if not item.start_date or not item.end_date:  # Только для позиций без индивидуальных дат
                    if item.rental_days != rental_days:
                        item.rental_days = rental_days
                        item.save()
            
            # Пересчитываем общую сумму заказа
            obj.update_total_price()
        
        # Синхронизируем статусы платежей при изменении статуса заказа
        if change and 'status' in form.changed_data:
            self.sync_payment_statuses(obj)
            
            # Отправляем уведомления при изменении статуса
            try:
                from .tasks import send_order_confirmation_notification, send_order_completed_notification
                
                if obj.status == Order.Status.PAID:
                    logger.info(f"Заказ {obj.id} переведен в статус PAID через админку, отправляем уведомление")
                    send_order_confirmation_notification.delay(obj.id)
                elif obj.status == Order.Status.COMPLETED:
                    logger.info(f"Заказ {obj.id} переведен в статус COMPLETED через админку, отправляем уведомление")
                    send_order_completed_notification.delay(obj.id)
                    
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления при изменении статуса заказа {obj.id}: {e}")
        
        # Отправляем уведомления при создании нового заказа через админку
        if not change:  # Новый заказ
            try:
                from .tasks import send_order_created_notification
                
                logger.info(f"Новый заказ {obj.id} создан через админку, отправляем уведомление")
                send_order_created_notification.delay(obj.id)
                
                # Синхронизируем статусы платежей для нового заказа
                self.sync_payment_statuses(obj)
                
                # Если заказ сразу в статусе PAID, отправляем уведомление о подтверждении
                if obj.status == Order.Status.PAID:
                    logger.info(f"Заказ {obj.id} создан через админку в статусе PAID, отправляем уведомление о подтверждении")
                    send_order_confirmation_notification.delay(obj.id)
                
                # Если заказ сразу в статусе COMPLETED, отправляем уведомление о завершении
                elif obj.status == Order.Status.COMPLETED:
                    logger.info(f"Заказ {obj.id} создан через админку в статусе COMPLETED, отправляем уведомление о завершении")
                    send_order_confirmation_notification.delay(obj.id)
                    
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления при создании заказа через админку {obj.id}: {e}")
    
    def get_client_name(self, obj):
        """Получить имя клиента в зависимости от типа профиля"""
        return obj.get_customer_display_name()
    
    def changelist_view(self, request, extra_context=None):
        """Добавляем контекст для кнопки справки"""
        extra_context = extra_context or {}
        extra_context['show_help'] = True
        extra_context['help_url'] = '/help/orders/'
        return super().changelist_view(request, extra_context)
    get_client_name.short_description = 'Клиент'
    
    def get_customer_data_type_display(self, obj):
        """Отобразить тип данных заказчика с цветовой индикацией"""
        if obj.customer_data_type == 'individual':
            return format_html(
                '<span>👤 Физ. лицо</span>'
            )
        elif obj.customer_data_type == 'legal':
            return format_html(
                '<span>🏢 Юр. лицо</span>'
            )
        return obj.get_customer_data_type_display()
    get_customer_data_type_display.short_description = 'Тип заказчика'
    
    def get_customer_details(self, obj):
        """Отобразить детальную информацию о заказчике"""
        customer_data = obj.get_customer_data()
        if not customer_data:
            return 'Данные не найдены'
            
        if customer_data['type'] == 'individual':
            return format_html(
                '<strong>Физ. лицо:</strong><br>'
                'ФИО: {}<br>'
                'Телефон: {}<br>'
                'Адрес: {}<br>'
                'ИНН: {}<br>'
                'Паспорт: {} {} выдан {} {}<br>'
                'Код подразделения: {}<br>'
                'Дата рождения: {}<br>'
                'Место рождения: {}',
                customer_data.get('full_name', 'Не указано'),
                customer_data.get('phone', 'Не указано'),
                customer_data.get('address', 'Не указан'),
                customer_data.get('inn', 'Не указан'),
                customer_data.get('passport_series', ''),
                customer_data.get('passport_number', ''),
                customer_data.get('passport_issued_by', 'Не указано'),
                customer_data.get('passport_issued_date', 'Не указана'),
                customer_data.get('passport_department', 'Не указан'),
                customer_data.get('birth_date', 'Не указана'),
                customer_data.get('birth_place', 'Не указано')
            )
        elif customer_data['type'] == 'legal':
            return format_html(
                '<strong>Юр. лицо:</strong><br>'
                'Компания: {}<br>'
                'ИНН: {}<br>'
                'КПП: {}<br>'
                'Адрес: {}<br>'
                'Директор: {}',
                customer_data.get('company_name', 'Не указано'),
                customer_data.get('inn', 'Не указан'),
                customer_data.get('kpp', 'Не указан'),
                customer_data.get('legal_address', 'Не указан'),
                customer_data.get('director_full_name', 'Не указано')
            )
        
        return 'Неизвестный тип профиля'
    get_customer_details.short_description = 'Данные заказчика'
    
    def sync_payment_statuses(self, order):
        """Синхронизация статусов платежей на основе статуса заказа"""
        from payment.models import Payment
        
        # Получаем все платежи заказа
        payments = Payment.objects.filter(order=order)
        
        if not payments.exists():
            logger.info(f"Заказ {order.id}: нет платежей для синхронизации")
            return
        
        old_statuses = list(payments.values_list('status', flat=True))
        
        # Обновляем статусы платежей в зависимости от статуса заказа
        if order.status == Order.Status.PAID:
            # Если заказ оплачен, все платежи должны быть завершены
            payments.update(status='completed')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'completed'")
            
        elif order.status == Order.Status.WAITING_CONFIRM:
            # Если заказ на проверке, платежи должны быть в ожидании проверки
            payments.update(status='pending_verification')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'pending_verification'")
            
        elif order.status == Order.Status.WAITING_PAYMENT:
            # Если заказ ожидает оплаты, платежи должны быть в ожидании
            payments.update(status='pending')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'pending'")
            
        elif order.status == Order.Status.CANCELED:
            # Если заказ отменен, платежи должны быть отменены
            payments_count = payments.count()
            payments.update(status='cancelled')
            logger.info(f"Заказ {order.id}: {payments_count} платежей переведены в статус 'cancelled'")
            
            # Дополнительная логика для отмененных платежей
            for payment in payments:
                if payment.status == 'completed':
                    logger.warning(f"Заказ {order.id}: платеж {payment.payment_id} был в статусе 'completed', но заказ отменен")
                    # TODO: Здесь можно добавить логику возврата средств на депозит
                elif payment.status == 'pending':
                    logger.info(f"Заказ {order.id}: платеж {payment.payment_id} отменен (был в ожидании)")
                elif payment.status == 'pending_verification':
                    logger.info(f"Заказ {order.id}: платеж {payment.payment_id} отменен (был на проверке)")
            
        elif order.status == Order.Status.DRAFT:
            # Если заказ в черновике, платежи должны быть в ожидании
            payments.update(status='pending')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'pending'")
            
        elif order.status == Order.Status.PENDING:
            # Если заказ ожидает подтверждения, платежи должны быть в ожидании
            payments.update(status='pending')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'pending'")
            
        elif order.status == Order.Status.ACTIVE:
            # Если заказ в работе, платежи должны быть завершены
            payments.update(status='completed')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'completed'")
            
        elif order.status == Order.Status.COMPLETED:
            # Если заказ завершен, платежи должны быть завершены
            payments.update(status='completed')
            logger.info(f"Заказ {order.id}: платежи переведены в статус 'completed'")
            
        elif order.status == Order.Status.OVERDUE:
            # Если заказ просрочен, платежи остаются в текущем статусе
            logger.info(f"Заказ {order.id}: статус 'overdue', платежи не изменяются")
            
        # Логируем изменения
        new_statuses = list(payments.values_list('status', flat=True))
        if old_statuses != new_statuses:
            logger.info(f"Заказ {order.id}: синхронизация платежей завершена. "
                       f"Старые статусы: {old_statuses}, новые статусы: {new_statuses}")
        else:
            logger.info(f"Заказ {order.id}: статусы платежей не изменились")
    
    def get_tools_display(self, obj):
        """Отобразить инструменты в списке"""
        tools = [item.tool.name for item in obj.items.all()]
        return ", ".join(tools) if tools else "Нет инструментов"
    get_tools_display.short_description = 'Инструменты'
    
    def get_payments_display(self, obj):
        """Отобразить платежи заказа"""
        from django.utils.html import format_html
        from payment.models import Payment
        
        payments = Payment.objects.filter(order=obj)
        if not payments.exists():
            return format_html('<span style="color: #999;">Нет платежей</span>')
        
        payment_links = []
        total_paid = 0
        total_pending = 0
        
        for payment in payments:
            status_color = {
                'pending': '#ffc107',      # Желтый для ожидающих
                'completed': '#28a745',    # Зеленый для завершенных
                'failed': '#dc3545',       # Красный для неудачных
                'canceled': '#6c757d'      # Серый для отмененных
            }.get(payment.status, '#000')
            
            payment_links.append(
                f'<a href="/admin/payment/payment/{payment.payment_id}/change/" '
                f'style="color: {status_color}; font-weight: bold;">'
                f'{payment.amount} ₽ ({payment.get_status_display()})</a>'
            )
            
            if payment.status == 'completed':
                total_paid += payment.amount
            elif payment.status == 'pending':
                total_pending += payment.amount
        
        # Добавляем общую информацию
        summary = f'<br><small>Оплачено: {total_paid} ₽'
        if total_pending > 0:
            summary += f' | Ожидает: {total_pending} ₽'
        summary += '</small>'
        
        return format_html('; '.join(payment_links) + summary)
    get_payments_display.short_description = 'Платежи'
    
    def get_queryset(self, request):
        """Оптимизация запросов для поиска и отображения"""
        return super().get_queryset(request).select_related(
            'user', 
            'user_profile', 
            'manager', 
            'location'
        ).prefetch_related('items__tool')
    
    def get_search_results(self, request, queryset, search_term):
        """Улучшенный поиск с поддержкой кириллицы"""
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        
        if search_term:
            # Дополнительный поиск по связанным полям
            from django.db.models import Q
            
            search_terms = search_term.split()
            q_objects = Q()
            
            for term in search_terms:
                term_q = Q()
                term_q |= Q(user__username__icontains=term)
                term_q |= Q(user__first_name__icontains=term)
                term_q |= Q(user__last_name__icontains=term)
                term_q |= Q(user__email__icontains=term)
                term_q |= Q(user_profile__first_name__icontains=term)
                term_q |= Q(user_profile__last_name__icontains=term)
                term_q |= Q(user_profile__phone__icontains=term)
                term_q |= Q(user_profile__inn__icontains=term)
                term_q |= Q(customer_data_type__icontains=term)
                term_q |= Q(work_address__icontains=term)
                term_q |= Q(comment__icontains=term)
                term_q |= Q(id__icontains=term)
                
                # Поиск по инструментам в заказе
                term_q |= Q(items__tool__name__icontains=term)
                
                q_objects &= term_q
            
            queryset = queryset.filter(q_objects).distinct()
        
        return queryset, use_distinct
    def get_client_name(self, obj):
        """Получить имя клиента из UserProfile"""
        if hasattr(obj.user, 'profile') and obj.user.profile:
            return obj.user.profile.get_full_name()
        return obj.user.username
    get_client_name.short_description = 'Клиент'
    
    def get_final_price_display(self, obj):
        """Отобразить финальную цену с учётом скидки"""
        if hasattr(obj, 'final_discount') and obj.final_discount > 0:
            # Скидка уже учтена в final_price, просто показываем её
            discount_amount = obj.total_price * (obj.final_discount / 100)
            return format_html(
                '<small style="color: #fd7e14;">{} ₽ ({}%)</small>',
                round(discount_amount, 2),
                obj.final_discount
            )
        return f"{obj.total_price} ₽"
    get_final_price_display.short_description = 'Скидка'
    
    def get_tools_display(self, obj):
        """Отобразить инструменты в списке"""
        tools = [item.tool.name for item in obj.items.all()]
        return ", ".join(tools) if tools else "Нет инструментов"
    get_tools_display.short_description = 'Инструменты'
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'order_type': 'Тип заказа',
            'user': 'Пользователь',
            'user_profile': 'Профиль пользователя',
            'customer_data_type': 'Тип данных заказчика',
            'status': 'Статус',
            'total_price': 'Общая цена',
            'final_discount': 'Финальная скидка (%)',
            'start_date': 'Дата начала',
            'end_date': 'Дата окончания',
            'work_address': 'Рабочий адрес',
            'manager': 'Менеджер',
            'location': 'Местоположение',
            'comment': 'Комментарий',
            'agreement_accepted': 'Согласие с офертой принято',
            'agreement_accepted_at': 'Дата принятия оферты',
            'agreement_ip': 'IP адрес принятия оферты',
            'contract_accepted': 'Договор принят',
            'contract_accepted_at': 'Дата принятия договора',
            'contract_ip': 'IP адрес принятия договора',
            'created_at': 'Дата создания',
            'updated_at': 'Дата обновления',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form
    

@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'tool', 'rating', 'order', 'created_at']
    list_filter = ['rating', 'created_at']
    search_fields = ['user__username', 'tool__name', 'comment']
    readonly_fields = ['created_at']
    
    class Meta:
        verbose_name = 'Отзыв'
        verbose_name_plural = 'Отзывы'
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('user', 'tool', 'order', 'rating', 'comment')
        }),
        ('Система', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
    
    def get_form(self, request, obj=None, **kwargs):
        """Перевод полей формы на русский язык"""
        form = super().get_form(request, obj, **kwargs)
        
        # Переводим все поля на русский
        field_labels = {
            'user': 'Пользователь',
            'tool': 'Инструмент',
            'order': 'Заказ',
            'rating': 'Оценка',
            'comment': 'Комментарий',
            'created_at': 'Дата создания',
        }
        
        for field_name, label in field_labels.items():
            if field_name in form.base_fields:
                form.base_fields[field_name].label = label
        
        return form
