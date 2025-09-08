from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from encrypted_model_fields.fields import EncryptedCharField
from payment.models import Payment
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from tool.models import Tool
from datetime import timedelta
from decimal import Decimal
import logging

# Настройка логгера
logger = logging.getLogger(__name__)


# Локация хранения/выдачи инструмента
class Location(models.Model):
    name = models.CharField('Название', max_length=100)
    address = models.TextField('Адрес')
    phone = models.CharField('Телефон', max_length=20, blank=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'Локация'
        verbose_name_plural = 'Локации'

class Order(models.Model):
    class OrderType(models.TextChoices):
        RENTAL = 'rental', 'Аренда'
        PURCHASE = 'purchase', 'Покупка'
        # Для будущего расширения (продажи, покупки)

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Черновик'
        PENDING = 'pending', 'Ожидание подтверждения'
        WAITING_CONFIRM = 'waiting_confirm', 'На проверке'
        WAITING_PAYMENT = 'waiting_payment', 'Ожидание оплаты'
        PAID = 'paid', 'Оплачен'
        ACTIVE = 'active', 'В работе'
        COMPLETED = 'completed', 'Завершен'
        CANCELED = 'canceled', 'Отменен'
        OVERDUE = 'overdue', 'Просрочен'

    # Основные поля
    order_type = models.CharField('Тип заказа', max_length=20, choices=OrderType.choices, default=OrderType.RENTAL)
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='orders', verbose_name='Клиент')
    status = models.CharField('Статус', max_length=20, choices=Status.choices, default=Status.DRAFT)
    total_price = models.DecimalField('Сумма заказа', max_digits=10, decimal_places=0, validators=[MinValueValidator(0)], default=0)
    
    # Поле для финальной скидки
    final_discount = models.DecimalField(
        'Финальная скидка', 
        max_digits=5, 
        decimal_places=2, 
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Скидка в процентах, применяемая к итоговой сумме заказа (0-100%)'
    )
    
    # Поля для аренды
    start_date = models.DateTimeField('Дата начала аренды', null=True, blank=True)
    end_date = models.DateTimeField('Дата окончания аренды', null=True, blank=True)
    work_address = models.TextField('Адрес использования', blank=True)
    
    # Менеджер и локация
    manager = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, 
        related_name='manager_orders', verbose_name='Менеджер'
    )
    location = models.ForeignKey(
        'order.Location', on_delete=models.SET_NULL, null=True, blank=True, 
        related_name='orders', verbose_name='Локация'
    )
    
    # Согласие с офертой (для аренды)
    agreement_accepted = models.BooleanField('Согласие с офертой', default=False)
    agreement_accepted_at = models.DateTimeField('Время согласия', null=True, blank=True)
    agreement_ip = models.GenericIPAddressField('IP согласия', null=True, blank=True)
    
    # Согласие с договором (для аренды)
    contract_accepted = models.BooleanField('Согласие с договором', default=False)
    contract_accepted_at = models.DateTimeField('Время согласия с договором', null=True, blank=True)
    contract_ip = models.GenericIPAddressField('IP согласия с договором', null=True, blank=True)
    
    # Тип данных заказчика
    customer_data_type = models.CharField(
        'Тип данных заказчика',
        max_length=20,
        choices=[
            ('individual', 'Паспортные данные (физ. лицо)'),
            ('legal', 'Данные организации (юр. лицо)'),
        ],
        default='individual',
        help_text='Откуда брать данные заказчика'
    )
    
    # Способ оплаты (временно сохраняется в заказе, потом переносится в платеж)
    payment_method = models.CharField(
        'Способ оплаты',
        max_length=20,
        choices=[
            ('cash', 'Наличные'),
            ('online', 'Онлайн'),
        ],
        default='online',
        help_text='Способ оплаты заказа'
    )
    
    # Связь с профилем для получения данных заказчика
    user_profile = models.ForeignKey(
        'account.UserProfile', 
        on_delete=models.CASCADE, 
        related_name='orders',
        verbose_name='Профиль заказчика',
        help_text='Профиль с данными заказчика',
        null=True,
        blank=True
    )
    
    # Шаг checkout процесса
    checkout_step = models.CharField(
        'Шаг checkout',
        max_length=20,
        choices=[
            ('draft', 'Черновик'),
            ('customer_data', 'Данные заказчика'),
            ('finished', 'Завершен')
        ],
        default='draft',
        help_text='Текущий шаг checkout процесса'
    )
    
    # Системные поля
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)
    comment = models.TextField('Комментарий', blank=True)

    class Meta:
        verbose_name = 'Заказ'
        verbose_name_plural = 'Заказы'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order_type', 'status']),
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['user', 'status']),
            models.Index(fields=['start_date', 'end_date']),
            models.Index(fields=['manager', 'status']),
            models.Index(fields=['customer_data_type', 'status']),
            models.Index(fields=['user_profile', 'status']),
            # Индексы для улучшения поиска по профилю
            models.Index(fields=['user_profile']),
        ]

    def __str__(self):
        order_type_display = self.get_order_type_display()
        return f"Order #{self.pk} ({order_type_display}) — {self.user}"

    def auto_link_user_profile(self):
        """Автоматически связать профиль пользователя с заказом"""

        if not self.user_profile:
            try:
                from account.models import UserProfile
                logger.info(f"Пытаемся найти профиль для пользователя {self.user.username}")
                user_profile = UserProfile.objects.get(user=self.user)
                self.user_profile = user_profile
                self.save(update_fields=['user_profile'])
                logger.info(f"Профиль {user_profile.id} успешно связан с заказом {self.id}")
                return user_profile
            except UserProfile.DoesNotExist:
                logger.warning(f"Профиль для пользователя {self.user.username} не найден")
                return None
        else:
            logger.info(f"Профиль уже связан с заказом {self.id}")
        return self.user_profile
    
    def can_be_edited(self):
        """Проверить, можно ли редактировать заказ"""
        return self.status == Order.Status.DRAFT
    
    def can_be_cancelled(self):
        """Проверить, можно ли отменить заказ"""

        
        # Отмененный заказ нельзя отменить повторно
        if self.status == Order.Status.CANCELED:
            logger.debug(f"Order {self.id}: cannot be cancelled - already canceled")
            return False
        
        # Можно отменить заказы в статусах: черновик, ожидание подтверждения, на проверке, ожидание оплаты
        if self.status not in [Order.Status.DRAFT, Order.Status.PENDING, Order.Status.WAITING_CONFIRM, Order.Status.WAITING_PAYMENT]:
            logger.debug(f"Order {self.id}: cannot be cancelled - status {self.status} not allowed")
            return False
        
        # Проверяем, что нет завершенных платежей
        if self.payments.filter(status='completed').exists():
            logger.debug(f"Order {self.id}: cannot be cancelled - has completed payments")
            return False
        
        logger.debug(f"Order {self.id}: can be cancelled - status {self.status}, checkout_step {self.checkout_step}")
        return True
    
    def update_order_dates_from_items(self):
        """Обновить даты заказа на основе позиций"""
        from order.services import DateCalculationService
        
        if self.items.exists():
            # Находим максимальную дату окончания среди позиций
            max_end_date = None
            for item in self.items.all():
                if item.start_date and item.rental_days:
                    item_end_date = DateCalculationService.calculate_end_date(item.start_date, item.rental_days)
                    if item_end_date and (not max_end_date or item_end_date > max_end_date):
                        max_end_date = item_end_date
            
            if max_end_date:
                self.end_date = max_end_date
                self.save(update_fields=['end_date'])
                logger.info(f"Обновлена дата окончания заказа {self.id}: {self.end_date}")
    
    def get_client_name(self):
        """Получить имя клиента"""
        if self.user_profile:
            return self.user_profile.get_full_name()
        return self.user.get_full_name() or self.user.username
    
    def get_order_type_display(self):
        """Получить отображаемое название типа заказа"""
        return dict(Order.OrderType.choices)[self.order_type]
    
    def get_status_display(self):
        """Получить отображаемое название статуса"""
        return dict(Order.Status.choices)[self.status]
    
    def calculate_total_price(self):
        """Рассчитать общую стоимость заказа"""
        total = Decimal('0')
        for item in self.items.all():
            total += item.total_price
        
        logger.info(f"DEBUG: calculate_total_price вызван для заказа {self.id}")
        logger.info(f"DEBUG: базовая сумма без скидки = {total}")
        logger.info(f"DEBUG: final_discount = {self.final_discount}, тип = {type(self.final_discount)}")
        logger.info(f"DEBUG: final_discount > 0 = {self.final_discount > 0}")
        
        # Применяем финальную скидку в процентах
        if self.final_discount and self.final_discount > 0:
            # Убеждаемся что final_discount это Decimal
            discount_decimal = Decimal(str(self.final_discount))
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = discount_decimal / Decimal('100')
            discount_amount = total * discount_multiplier
            total -= discount_amount
            logger.info(f"DEBUG: скидка {discount_decimal}% = {discount_amount}, итоговая сумма = {total}")
        else:
            logger.info(f"DEBUG: скидка не применяется, итоговая сумма = {total}")
        
        # Округляем итоговую сумму до целых чисел для упрощения расчетов
        total = total.quantize(Decimal('1'))
        return max(Decimal('0'), total)  # Не может быть отрицательной
    
    def update_total_price(self):
        """Обновить общую стоимость заказа"""
        logger.info(f"DEBUG: update_total_price вызван для заказа {self.id if self.id else 'НЕ СОХРАНЕН'}")
        logger.info(f"DEBUG: Текущий final_discount = {self.final_discount}")
        logger.info(f"DEBUG: Текущий total_price = {self.total_price}")
        
        new_total = self.calculate_total_price()
        logger.info(f"DEBUG: calculate_total_price вернул = {new_total}")
        
        self.total_price = new_total
        self.save(update_fields=['total_price'])
        logger.info(f"DEBUG: total_price обновлен на {self.total_price}")
        
        return self.total_price
    
    def create_final_order(self):
        """Создать финальный заказ после checkout"""
        from payment.models import Payment
        
        # Обновляем статус заказа на "На проверке"
        self.status = Order.Status.WAITING_CONFIRM
        self.checkout_step = 'finished'
        self.save(update_fields=['status', 'checkout_step'])
        
        # Создаем платеж, если его нет
        payment = self.payments.first()
        if not payment:
            # Определяем статус платежа в зависимости от способа оплаты
            if self.payment_method == 'cash':
                # Для наличных - ожидание оплаты
                payment_status = Payment.Status.PENDING
            else:
                # Для безналичных - ожидание проверки чека
                payment_status = Payment.Status.PENDING_VERIFICATION
            
            payment = Payment.objects.create(
                order=self,
                user=self.user,
                amount=self.total_price,
                payment_method=self.payment_method,
                status=payment_status,
                description=f"Оплата заказа #{self.id}"
            )
        
        # Отправляем уведомление о том, что заказ отправлен на проверку
        from .tasks import send_order_verification_notification
        send_order_verification_notification.delay(self.id)

        return payment
    
    def get_customer_data(self):
        """Получить данные заказчика в зависимости от типа профиля"""
        
        # Автоматически связываем профиль, если он не связан
        if not self.user_profile:
            logger.info(f"Профиль не связан с заказом {self.id}, пытаемся автоматически связать")
            self.auto_link_user_profile()
        
        if not self.user_profile:
            logger.warning(f"Не удалось связать профиль с заказом {self.id}")
            return None
        
        logger.info(f"Получаем данные заказчика для заказа {self.id}, тип: {self.customer_data_type}")
        
        if self.customer_data_type == 'individual':
            customer_data = {
                'type': 'individual',
                'full_name': self.user_profile.get_full_name() if self.user_profile else 'Не указано',
                'phone': getattr(self.user_profile, 'phone', 'Не указано') if self.user_profile else 'Не указано',
                'address': getattr(self.user_profile, 'address', 'Не указан') if self.user_profile else 'Не указан',
                'inn': getattr(self.user_profile, 'inn', 'Не указан') if self.user_profile else 'Не указан',
                'passport_series': getattr(self.user_profile, 'passport_series', '') if self.user_profile else '',
                'passport_number': getattr(self.user_profile, 'passport_number', '') if self.user_profile else '',
                'passport_issued_by': getattr(self.user_profile, 'passport_issued_by', 'Не указано') if self.user_profile else 'Не указано',
                'passport_issued_date': getattr(self.user_profile, 'passport_issued_date', None) if self.user_profile else None,
                'passport_department': getattr(self.user_profile, 'passport_department', '') if self.user_profile else '',
                'birth_date': getattr(self.user_profile, 'birth_date', None) if self.user_profile else None,
                'birth_place': getattr(self.user_profile, 'birth_place', '') if self.user_profile else '',
            }
            logger.info(f"Данные физического лица для заказа {self.id}: {customer_data}")
            return customer_data
        elif self.customer_data_type == 'legal':
            # Данные юридического лица из LegalProfile
            if hasattr(self.user_profile, 'legal_profile') and self.user_profile.legal_profile:
                legal_profile = self.user_profile.legal_profile
                
                # Формируем название компании в зависимости от типа
                if legal_profile.organization_type == 'IP':
                    director_name = getattr(legal_profile, 'director_full_name', 'Не указано')
                    company_name = f"ИП {director_name}"
                else:
                    company_name = getattr(legal_profile, 'company_name', 'Не указано')
                
                customer_data = {
                    'type': 'legal',
                    'organization_type': legal_profile.get_organization_type_display() if legal_profile else 'Не указано',
                    'company_name': company_name,
                    'legal_address': getattr(legal_profile, 'legal_address', 'Не указан') if legal_profile else 'Не указан',
                    'inn': getattr(legal_profile, 'inn', 'Не указан') if legal_profile else 'Не указан',
                    'kpp': getattr(legal_profile, 'kpp', 'Не указан') if legal_profile else 'Не указан',
                    'bank_account': getattr(legal_profile, 'bank_account', 'Не указан') if legal_profile else 'Не указан',
                    'director_full_name': getattr(legal_profile, 'director_full_name', 'Не указано') if legal_profile else 'Не указано',
                    # Контактные данные из UserProfile
                    'contact_phone': getattr(self.user_profile, 'phone', 'Не указано') if self.user_profile else 'Не указано',
                    'contact_name': self.user_profile.get_full_name() if self.user_profile else 'Не указано',
                }
                logger.info(f"Данные юридического лица для заказа {self.id}: {customer_data}")
                return customer_data
            else:
                # Если LegalProfile не найден, возвращаем данные UserProfile
                customer_data = {
                    'type': 'individual',
                    'full_name': self.user_profile.get_full_name() if self.user_profile else 'Не указано',
                    'phone': getattr(self.user_profile, 'phone', 'Не указано') if self.user_profile else 'Не указано',
                    'address': getattr(self.user_profile, 'address', 'Не указан') if self.user_profile else 'Не указан',
                    'inn': getattr(self.user_profile, 'inn', 'Не указан') if self.user_profile else 'Не указан',
                    'note': 'LegalProfile не найден, показаны данные UserProfile'
                }
                logger.info(f"LegalProfile не найден для заказа {self.id}, возвращаем данные UserProfile: {customer_data}")
                return customer_data
        
        return None

    def get_customer_display_name(self):
        """Получить отображаемое имя заказчика"""
        if self.customer_data_type == 'legal' and hasattr(self.user_profile, 'legal_profile') and self.user_profile.legal_profile:
            legal_profile = self.user_profile.legal_profile
            
            # Для ИП возвращаем "ИП {ФИО}"
            if legal_profile.organization_type == 'IP':
                director_name = legal_profile.director_full_name or 'Не указано'
                return f"ИП {director_name}"
            else:
                return legal_profile.company_name
        return self.user_profile.get_full_name() if self.user_profile else self.user.username

    def get_final_price(self):
        """Получить финальную сумму заказа с учётом скидки"""
        base_price = self.calculate_total_price()
        if self.final_discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal(str(self.final_discount)) / Decimal('100')
            discount_amount = base_price * discount_multiplier
            final_price = max(Decimal('0'), base_price - discount_amount)
        else:
            final_price = base_price
        return final_price
    
    def get_discount_percentage(self):
        """Получить процент скидки от базовой суммы"""
        return self.final_discount
    
    def get_discount_amount(self):
        """Получить сумму скидки в рублях"""
        base_price = sum(item.total_price for item in self.items.all())
        if base_price > 0 and self.final_discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal(str(self.final_discount)) / Decimal('100')
            return base_price * discount_multiplier
        return Decimal('0')
    
    def get_order_period(self):
        """Получить общий период заказа (минимальная и максимальная дата)"""
        if not self.items.exists():
            return self.start_date, self.end_date
            
        start_dates = [item.start_date for item in self.items.all() if item.start_date]
        end_dates = [item.end_date for item in self.items.all() if item.end_date]
        
        if not start_dates or not end_dates:
            return self.start_date, self.end_date
            
        return min(start_dates), max(end_dates)
    
    def update_order_dates_from_items(self):
        """Обновить даты заказа на основе позиций"""
        if not self.items.exists():
            return
            
        # Берем start_date из Order (общий для всех)
        start_date = self.start_date
        
        # Находим максимальный end_date среди всех позиций
        max_end_date = None
        for item in self.items.all():
            if item.end_date and (max_end_date is None or item.end_date > max_end_date):
                max_end_date = item.end_date
        
        if start_date and max_end_date:
            self.end_date = max_end_date
            # Используем update() вместо save() чтобы избежать рекурсии
            Order.objects.filter(pk=self.pk).update(end_date=max_end_date)
    
    def update_status_from_payment(self):
        """Обновить статус заказа на основе платежа (устаревший метод)"""
        # Вся логика синхронизации статусов теперь в PaymentService.sync_order_status()
        # Этот метод оставлен для обратной совместимости
        from payment.payment_service import PaymentService
        PaymentService.sync_order_status(self)
    
    def save(self, *args, **kwargs):
        """Автоматическое логирование изменений статуса"""
        # Проверяем, новый ли это заказ
        is_new = self.pk is None
        
        # чтобы избежать рекурсии при обновлении end_date
        is_update_fields = 'update_fields' in kwargs
        
        # Сохраняем старый статус перед сохранением
        old_status = None
        if self.pk:
            try:
                old_instance = Order.objects.get(pk=self.pk)
                old_status = old_instance.status
            except Order.DoesNotExist:
                pass
        
        # Автоматически рассчитываем total_price с учётом скидки только для существующих заказов
        if not is_update_fields and self.pk:
            calculated_price = self.calculate_total_price()
            if calculated_price > 0:
                self.total_price = calculated_price
        
        # Сохраняем объект
        super().save(*args, **kwargs)
        
        # Обновляем end_date на основе позиций только если это не обновление только end_date
        if (self.order_type == self.OrderType.RENTAL and 
            self.start_date and 
            not is_update_fields):
            self.update_order_dates_from_items()
        
        # Отправляем уведомление для нового заказа
        if is_new:
            from .tasks import send_order_notification
            from django.db import transaction
            transaction.on_commit(lambda: send_order_notification.delay(self.pk))
        
        # Автоматически создаем платеж для новых заказов
        # Убираем это, так как total_price еще не рассчитан
        # if is_new and self.status == 'pending':
        #     from payment.models import Payment
        #     try:
        #         Payment.objects.create(
        #             order=self,
        #             user=self.user,
        #             amount=self.total_price,
        #             payment_method='manual',  # Заказ создан администратором
        #             status=Payment.Status.PENDING,
        #             description=f"Заказ создан администратором #{self.id}"
        #         )
        #         logger.info(f"Автоматически создан платеж для заказа {self.id}: {self.total_price} ₽")
        #     except Exception as e:
        #         logger.error(f"Ошибка создания платежа для заказа {self.id}: {e}")
        
        # Логируем изменение статуса только если статус изменился
        if old_status and old_status != self.status:
            # Получаем текущего пользователя из request
            User = get_user_model()
            
            # Пытаемся получить пользователя из текущего запроса
            changed_by = None
            try:
               
                # Получаем последнюю запись в логе админки для этого объекта
                content_type = ContentType.objects.get_for_model(self)
                log_entry = LogEntry.objects.filter(
                    content_type=content_type,
                    object_id=self.pk,
                    action_flag=2  # CHANGE
                ).order_by('-action_time').first()
                
                if log_entry:
                    changed_by = log_entry.user
            except:
                pass
            
            # Создаем запись в логе
            OrderStatusLog.objects.create(
                order=self,
                old_status=old_status,
                new_status=self.status,
                changed_by=changed_by,
                comment=f"Статус изменен с '{dict(Order.Status.choices)[old_status]}' на '{dict(Order.Status.choices)[self.status]}'"
            )

    def clean(self):
        # Проверка профиля пользователя только для существующих заказов
        if self.pk and self.user:
            profile = getattr(self.user, 'profile', None)
            if profile:
                required_fields = ['first_name', 'last_name', 'phone']
                missing_fields = []
                for field in required_fields:
                    if not getattr(profile, field, None):
                        missing_fields.append(field)
                
                if missing_fields:
                    raise ValidationError(f"Профиль пользователя должен содержать: {', '.join(missing_fields)}")
        
        # Проверка дат для аренды
        if self.order_type == self.OrderType.RENTAL:
            # Проверяем общие даты заказа
            if not self.start_date:
                raise ValidationError("Для аренды обязательна дата начала")
            
            # Проверка доступности инструмента только для существующих заказов
            # И только если изменяются не только служебные поля (статус, checkout_step и т.д.)
            if self.pk:  # Только для сохраненных заказов
                # Получаем список полей, которые изменились
                changed_fields = []
                try:
                    old_instance = Order.objects.get(pk=self.pk)
                    for field in Order._meta.fields:
                        if getattr(self, field.name) != getattr(old_instance, field.name):
                            changed_fields.append(field.name)
                except Order.DoesNotExist:
                    pass
                
                # Если изменяются только служебные поля, пропускаем валидацию пересечений
                service_fields = ['status', 'checkout_step', 'total_price', 'final_discount', 'manager', 'agreement_accepted', 'agreement_accepted_at', 'agreement_ip', 'contract_accepted', 'contract_accepted_at', 'contract_ip']
                only_service_changed = all(field in service_fields for field in changed_fields) if changed_fields else False
                
                if not only_service_changed:
                    # Проверяем, не отключена ли валидация через админку
                    if hasattr(self, '_skip_validation') and self._skip_validation:
                        logger.info(f"Заказ {self.id}: валидация пересечений отключена через админку")
                        return
                    
                    logger.info(f"Заказ {self.id}: запуск валидации пересечений, only_service_changed={only_service_changed}")
                    
                    # Проверяем пересечения по инструментам в OrderItem с индивидуальными датами
                    for item in self.items.all():
                        if item.start_date and item.end_date:
                            logger.info(f"Заказ {self.id}: проверка позиции {item.id}, инструмент {item.tool.name}, даты {item.start_date.date()} - {item.end_date.date()}")
                            
                            # Используем сервис для валидации периода
                            from order.services import DateCalculationService
                            validation_error = DateCalculationService.validate_rental_period(
                                item.start_date, item.end_date
                            )
                            if validation_error:
                                raise ValidationError(f"Инструмент {item.tool.name}: {validation_error['error']}")
                            
                            # Проверяем пересечения с ДРУГИМИ заказами для этого инструмента
                            # Исключаем текущий заказ и его позиции из проверки
                            # Учитываем только АКТИВНЫЕ заказы: waiting_payment, paid, active
                            overlapping = Order.objects.filter(
                                order_type=self.OrderType.RENTAL,
                                status__in=[self.Status.WAITING_PAYMENT, self.Status.PAID, self.Status.ACTIVE],  # Исключаем PENDING
                                items__tool=item.tool,
                                items__start_date__lt=item.end_date,
                                items__end_date__gt=item.start_date
                            ).exclude(pk=self.pk)  # Исключаем текущий заказ
                            
                            logger.info(f"Заказ {self.id}: найдено пересечений с активными заказами: {overlapping.count()}")
                            
                            if overlapping.exists():
                                overlapping_details = list(overlapping.values('id', 'status', 'user__username'))
                                logger.error(f"Заказ {self.id}: конфликт с заказами: {overlapping_details}")
                                raise ValidationError(f"Инструмент {item.tool.name} уже занят на выбранные даты ({item.start_date.date()} - {item.end_date.date()}) другими заказами")
                else:
                    logger.info(f"Заказ {self.id}: пропуск валидации пересечений (только служебные поля)")
    def can_be_edited(self):
        """Можно ли редактировать заказ"""
        return self.status == self.Status.DRAFT
    
    def can_be_finalized(self):
        """Можно ли завершить checkout"""
        if self.status != self.Status.DRAFT:
            return False
        
        # Проверяем обязательные поля
        required_fields = ['start_date', 'work_address', 'location']
        for field in required_fields:
            if not getattr(self, field):
                return False
        
        # Проверяем позиции
        if not self.items.exists():
            return False
        
        # Проверяем, что все позиции имеют корректные даты
        for item in self.items.all():
            if not item.start_date or not item.end_date:
                return False
        
        # Автоматически подтягиваем профиль если не связан
        if not self.user_profile:
            self.auto_link_user_profile()
        
        # Проверяем наличие данных заказчика
        if not self.user_profile:
            return False
        
        if self.customer_data_type == 'individual':
            # Проверяем паспортные данные для физ. лиц
            passport_fields = [
                'passport_series', 'passport_number', 'passport_issued_by',
                'passport_issued_date', 'passport_department'
            ]
            for field in passport_fields:
                if not getattr(self.user_profile, field):
                    return False
        elif self.customer_data_type == 'legal':
            # Проверяем данные юр. лица
            if not hasattr(self.user_profile, 'legal_profile') or not self.user_profile.legal_profile:
                return False
            
            legal_profile = self.user_profile.legal_profile
            legal_fields = ['company_name', 'legal_address', 'inn', 'bank_account', 'director_full_name']
            for field in legal_fields:
                if not getattr(legal_profile, field):
                    return False
        
        # Обновляем checkout_step только если он еще draft
        if self.checkout_step == 'draft':
            self.checkout_step = 'customer_data'
            self.save(update_fields=['checkout_step'])
        
        return True
    
    def update_checkout_step(self, new_step):
        """Обновить шаг checkout процесса"""
        if new_step in dict(self._meta.get_field('checkout_step').choices):
            self.checkout_step = new_step
            self.save(update_fields=['checkout_step'])
            logger.info(f"Обновлен checkout_step для заказа {self.id}: {new_step}")
            return True
        else:
            logger.warning(f"Некорректный checkout_step: {new_step}")
            return False
    
    def update_checkout_items(self, tool_items_data, start_date):
        """Обновить позиции checkout"""
        if not self.can_be_edited():
            raise ValidationError("Можно редактировать только черновики")
        
        # Удаляем существующие позиции
        self.items.all().delete()
        
        # Создаем новые позиции
        for item_data in tool_items_data:
            tool_id = item_data['tool_id']
            rental_days = item_data['rental_days']
            quantity = item_data['quantity']
            
            try:
                tool = Tool.objects.get(tool_id=tool_id)
            except Tool.DoesNotExist:
                raise ValidationError(f"Инструмент с ID {tool_id} не найден")
            
            # Создаем позицию
            OrderItem.objects.create(
                order=self,
                tool=tool,
                quantity=quantity,
                rental_days=rental_days,
                start_date=start_date
            )
        
        # Обновляем end_date заказа
        self.update_order_dates_from_items()
    
    def update_customer_data(self, customer_data):
        """Обновить данные заказчика в заказе
        
        Примечание: Этот метод НЕ обновляет профиль пользователя.
        Профиль должен быть обновлен заранее через API users/update_data для физических лиц
        или users/me_legal для юридических лиц.
        Здесь только устанавливается тип данных заказчика и связь с профилем.
        """
        
        if not self.can_be_edited():
            raise ValidationError("Можно редактировать только черновики")
        
        logger.info(f"Обновляем тип данных заказчика для заказа {self.id}: {customer_data}")
        
        # Устанавливаем тип данных заказчика
        self.customer_data_type = customer_data['customer_data_type']
        
        # Обновляем адрес использования, если передан
        if 'work_address' in customer_data:
            self.work_address = customer_data['work_address']
            logger.info(f"Обновлен адрес использования для заказа {self.id}: {self.work_address}")
        
        # Автоматически связываем заказ с профилем пользователя
        if not self.user_profile:
            self.auto_link_user_profile()
        
        if not self.user_profile:
            raise ValidationError("Не удалось связать профиль пользователя с заказом")
        
        logger.info(f"Заказ {self.id} связан с профилем {self.user_profile.id}, тип данных: {self.customer_data_type}")
        
        # Сохраняем изменения в заказе
        self.save(update_fields=['customer_data_type', 'work_address', 'user_profile'])
        
        logger.info(f"Тип данных заказчика успешно обновлен для заказа {self.id}")
        
        return True

class OrderItem(models.Model):
    order = models.ForeignKey('order.Order', on_delete=models.CASCADE, related_name='items', verbose_name='Заказ')
    tool = models.ForeignKey('tool.Tool', on_delete=models.CASCADE, verbose_name='Инструмент')
    quantity = models.PositiveIntegerField('Количество', default=1)
    rental_days = models.PositiveIntegerField('Количество дней аренды', null=True, blank=True)
    
    # Поля для индивидуального периода аренды
    rental_days = models.PositiveIntegerField('Количество дней аренды', null=True, blank=True)
    start_date = models.DateTimeField('Дата начала аренды', null=True, blank=True)  # Автоматически = order.start_date
    end_date = models.DateTimeField('Дата окончания аренды', null=True, blank=True)  # Автоматически = start_date + rental_days

    class Meta:
        verbose_name = 'Позиция заказа'
        verbose_name_plural = 'Позиции заказа'
        indexes = [
            models.Index(fields=['order', 'tool']),
            models.Index(fields=['tool', 'order']),
            models.Index(fields=['start_date', 'end_date']),
            models.Index(fields=['tool', 'start_date', 'end_date']),
        ]

    def __str__(self):
        return f"{self.tool} x{self.quantity} (Order #{self.order_id})"

    def save(self, *args, **kwargs):
        """Автоматически устанавливаем start_date, rental_days и end_date"""
        from order.services import DateCalculationService
        
        # Если даты заданы вручную - используем их и переопределяем даты в Order
        if self.start_date and self.end_date:
            # Рассчитываем rental_days на основе заданных дат
            self.rental_days = DateCalculationService.calculate_rental_days(self.start_date, self.end_date)
            
            # Переопределяем даты в Order если это новая позиция или даты изменились
            if self.order and (not self.pk or 'start_date' in kwargs.get('update_fields', [])):
                # Обновляем start_date заказа если текущая дата раньше
                if not self.order.start_date or self.start_date < self.order.start_date:
                    self.order.start_date = self.start_date
                    self.order.save(update_fields=['start_date'])
                
                # Обновляем end_date заказа если текущая дата позже
                if not self.order.end_date or self.end_date > self.order.end_date:
                    self.order.end_date = self.end_date
                    self.order.save(update_fields=['end_date'])
        else:
            # Автоматическое заполнение дат
            if self.order and self.order.start_date:
                self.start_date = self.order.start_date
                
            if not self.rental_days and self.order and self.order.start_date and self.order.end_date:
                self.rental_days = DateCalculationService.calculate_rental_days(
                    self.order.start_date, self.order.end_date
                )
                
            if not self.end_date and self.start_date and self.rental_days:
                self.end_date = DateCalculationService.calculate_end_date(self.start_date, self.rental_days)
        
        # Сохраняем позицию
        super().save(*args, **kwargs)
        
        # Пересчитываем total_price заказа после изменения позиции
        if self.order and 'update_fields' not in kwargs:
            self.order.update_total_price()
    
    def clean(self):
        """Валидация дат"""
        from django.core.exceptions import ValidationError
        from order.services import DateCalculationService
        
        super().clean()
        
        if self.start_date and self.end_date:
            logger.info(f"OrderItem {self.pk}: запуск валидации, инструмент {self.tool.name if self.tool else 'None'}, даты {self.start_date.date()} - {self.end_date.date()}")
            
            # Проверяем, не отключена ли валидация в родительском заказе
            if self.order and hasattr(self.order, '_skip_validation') and self.order._skip_validation:
                logger.info(f"OrderItem {self.pk}: валидация пересечений отключена через родительский заказ {self.order.id}")
                return
            
            # Используем сервис для валидации периода
            validation_error = DateCalculationService.validate_rental_period(
                self.start_date, self.end_date
            )
            if validation_error:
                raise ValidationError(validation_error['error'])
            
            # Проверка пересечений с другими заказами для этого инструмента
            if self.pk:  # Только для существующих записей
                # Проверяем пересечения только с АКТИВНЫМИ заказами
                # Исключаем: отмененные, pending, draft
                overlapping_orders = OrderItem.objects.filter(
                    tool=self.tool,
                    start_date__lt=self.end_date,
                    end_date__gt=self.start_date,
                    order__order_type='rental',
                    order__status__in=['waiting_payment', 'paid', 'active']  # Только активные статусы
                ).exclude(pk=self.pk).exclude(order=self.order)  # Исключаем текущую позицию И текущий заказ
                
                logger.info(f"OrderItem {self.pk}: найдено пересечений с активными заказами: {overlapping_orders.count()}")
                
                if overlapping_orders.exists():
                    overlapping_details = list(overlapping_orders.values('id', 'order_id', 'order__status', 'order__user__username'))
                    logger.error(f"OrderItem {self.pk}: конфликт с позициями: {overlapping_details}")
                    raise ValidationError("Инструмент уже занят в указанные даты другим заказом")

    @property
    def price(self):
        """Цена за единицу инструмента (использует final_price из Tool)"""
        if self.tool:
            return self.tool.final_price
        return Decimal('0')

    @property
    def price_per_day(self):
        """Цена за день (для совместимости с шаблонами, использует final_price)"""
        if self.tool:
            return self.tool.final_price
        return Decimal('0')

    @property
    def total_price(self):
        """Общая цена позиции с учетом количества и дней аренды"""
        # Базовая цена за единицу
        base_price = self.price * Decimal(str(self.quantity))
        
        # Учитываем количество дней аренды
        rental_days = self.rental_days or 1
        total_price = base_price * Decimal(str(rental_days))
        
        # Округляем до целых чисел для упрощения расчетов
        total_price = total_price.quantize(Decimal('1'))
        
        logger.info(f"DEBUG: OrderItem {self.id}: price={self.price}, quantity={self.quantity}, rental_days={rental_days}, total_price={total_price}")
        return total_price

    @property
    def rental_period_days(self):
        """Количество дней аренды"""
        return self.rental_days or 0

    def is_overlapping_with_other_orders(self):
        """Проверка пересечения с другими заказами"""
        if not self.start_date or not self.end_date:
            return False
            
        from order.models import Order
        overlapping = Order.objects.filter(
            order_type=Order.OrderType.RENTAL,
            status__in=[Order.Status.PENDING, Order.Status.WAITING_PAYMENT, Order.Status.PAID, Order.Status.ACTIVE],
            items__tool=self.tool,
            items__start_date__lt=self.end_date,
            items__end_date__gt=self.start_date
        ).exclude(pk=self.order.pk)
        
        return overlapping.exists()

    @classmethod
    def check_tool_availability(cls, tool_id, start_date, end_date, exclude_order_id=None, requested_quantity=1):
        """Проверить доступность инструмента на указанные даты с учетом количества"""
        from tool.models import Tool
        from tool.reservation_service import ToolReservationService
        
        # Получаем инструмент
        try:
            tool = Tool.objects.get(tool_id=tool_id)
        except Tool.DoesNotExist:
            return {'error': 'Инструмент не найден'}
        
        # Используем сервис для проверки доступности
        reservation_status = ToolReservationService.get_tool_reservation_status(tool, start_date, end_date)
        
        if reservation_status is None:
            return {'error': 'Ошибка проверки доступности'}
        
        # Проверяем, достаточно ли доступных единиц
        if reservation_status['available_quantity'] >= requested_quantity:
            return {
                'available': True,
                'available_quantity': reservation_status['available_quantity'],
                'total_quantity': reservation_status['total_quantity'],
                'rented_quantity': reservation_status['reserved_quantity']
            }
        else:
            # Получаем детали конфликтов для информации
            rented_items = cls.objects.filter(
                tool_id=tool_id,
                start_date__lt=end_date,
                end_date__gt=start_date,
                order__order_type=Order.OrderType.RENTAL,
                order__status__in=ToolReservationService.RESERVED_ORDER_STATUSES
            )
            
            if exclude_order_id:
                rented_items = rented_items.exclude(order_id=exclude_order_id)
            
            conflicts = rented_items.select_related('order').values(
                'start_date', 'end_date', 'order_id', 'order__user__username', 'quantity'
            )[:5]
            
            return {
                'available': False,
                'available_quantity': reservation_status['available_quantity'],
                'total_quantity': reservation_status['total_quantity'],
                'rented_quantity': reservation_status['reserved_quantity'],
                'requested_quantity': requested_quantity,
                'conflicts': list(conflicts),
                'message': f"Доступно только {reservation_status['available_quantity']} из {reservation_status['total_quantity']} единиц. Забронировано: {reservation_status['reserved_quantity']}"
            }

# История смены статусов заказа (для аудита и прозрачности)
class OrderStatusLog(models.Model):
    order = models.ForeignKey('order.Order', on_delete=models.CASCADE, related_name='status_logs', verbose_name='Заказ')
    old_status = models.CharField('Старый статус', max_length=20, choices=Order.Status.choices)
    new_status = models.CharField('Новый статус', max_length=20, choices=Order.Status.choices)
    changed_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Кто изменил'
    )
    changed_at = models.DateTimeField('Когда изменено', default=timezone.now)
    comment = models.TextField('Комментарий', blank=True)

    class Meta:
        verbose_name = 'История статусов заказа'
        verbose_name_plural = 'Истории статусов заказов'
        ordering = ['-changed_at']
        indexes = [
            models.Index(fields=['order', 'changed_at']),
            models.Index(fields=['changed_by', 'changed_at']),
        ]

    def __str__(self):
        return f"[{self.changed_at}] {self.old_status} → {self.new_status} (Order #{self.order.pk})"

class Review(models.Model):
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='reviews', verbose_name='Клиент')
    tool = models.ForeignKey('tool.Tool', on_delete=models.CASCADE, related_name='reviews', verbose_name='Инструмент')
    order = models.ForeignKey('order.Order', on_delete=models.CASCADE, related_name='reviews', null=True, blank=True)
    rating = models.PositiveIntegerField('Оценка', validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField('Комментарий', blank=True)
    created_at = models.DateTimeField('Создано', auto_now_add=True)

    class Meta:
        verbose_name = 'Отзыв'
        verbose_name_plural = 'Отзывы'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['tool', 'rating']),
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        return f"Review #{self.pk} — {self.tool} ({self.rating})"
