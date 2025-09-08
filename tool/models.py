from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from datetime import datetime, timedelta
from decimal import Decimal
import logging

logger = logging.getLogger(__name__)

# категории инструментов
class Category(models.Model):
    category_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100, help_text='Название категории инструментов (например: Электроинструменты, Ручные инструменты, Садовые инструменты)')
    description = models.TextField(blank=True, help_text='Подробное описание категории и какие инструменты в неё входят')

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'Категория'
        verbose_name_plural = 'Категории'

# Инструменты
class Tool(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = 'available', 'Доступен'
        UNAVAILABLE = 'unavailable', 'Недоступен'

    tool_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100, help_text='Название инструмента')
    description = models.TextField(blank=True, help_text='Подробное описание инструмента, его назначение и особенности')
    category = models.ForeignKey('tool.Category', on_delete=models.SET_NULL, null=True, help_text='Выберите категорию, к которой относится инструмент')
    brand = models.CharField(max_length=100, blank=True, help_text='Производитель инструмента (например: Bosch, Вихрь, DeWalt)')
    price_per_day = models.DecimalField(max_digits=10, decimal_places=0, help_text='Стоимость аренды за день в рублях')
    views_count = models.PositiveIntegerField(default=0, help_text='Количество просмотров страницы инструмента')
    stock_quantity = models.PositiveIntegerField(default=1, help_text='Количество доступных единиц инструмента')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AVAILABLE, help_text='Текущий статус инструмента')
    created_at = models.DateTimeField(default=timezone.now, help_text='Дата добавления инструмента в каталог')
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text='Скидка в процентах, например 10.00 = 10%')
    appraisal_value = models.DecimalField('Оценочная стоимость', max_digits=12, decimal_places=2, default=0, help_text='Стоимость инструмента при покупке (для страховки)')
    specs = models.JSONField(default=dict, blank=True, null=True, help_text='Технические характеристики в формате JSON. Пример: {"Мощность": "1200 Вт", "Вес": "2.5 кг", "Длина кабеля": "3 м"}')
    badge = models.CharField(max_length=12, blank=True, help_text='Плашка/бейдж для инструмента (до 12 символов)')
    final_price = models.DecimalField(max_digits=10, decimal_places=0, default=0, help_text='Цена за инструмент с учетом скидки')

    # Изображения инструмента
    main_image = models.ImageField(
        upload_to='tool_images/', 
        blank=True, 
        null=True,
        help_text='Главное изображение инструмента'
    )
    image_2 = models.ImageField(
        upload_to='tool_images/', 
        blank=True, 
        null=True,
        help_text='Дополнительное изображение 2'
    )
    image_3 = models.ImageField(
        upload_to='tool_images/', 
        blank=True, 
        null=True,
        help_text='Дополнительное изображение 3'
    )
    image_4 = models.ImageField(
        upload_to='tool_images/', 
        blank=True, 
        null=True,
        help_text='Дополнительное изображение 4'
    )
    image_5 = models.ImageField(
        upload_to='tool_images/', 
        blank=True, 
        null=True,
        help_text='Дополнительное изображение 5'
    )

    # Документы
    acceptance_act_file = models.FileField(
        'Акт приема-передачи',
        upload_to='acceptance_acts/',
        blank=True,
        null=True,
        help_text='Файл акта приема-передачи инструмента'
    )

    class Meta:
        verbose_name = 'Инструмент'
        verbose_name_plural = 'Инструменты'
        ordering = ['name']
        indexes = [
            models.Index(fields=['status', 'category']),
            models.Index(fields=['price_per_day', 'discount']),
            models.Index(fields=['final_price']),
            models.Index(fields=['stock_quantity', 'status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return self.name

    def get_main_image(self):
        """Получить главное изображение"""
        if self.main_image:
            return self.main_image.url
        return None

    def _get_order_model(self):
        """Helper method to get Order model to avoid circular imports"""
        from order.models import Order
        return Order

    def get_images_list(self):
        """Получить список всех изображений"""
        image_fields = [self.main_image, self.image_2, self.image_3, self.image_4, self.image_5]
        return [img.url for img in image_fields if img]

    def is_available_for_dates(self, start_date, end_date):
        """Проверить доступность инструмента на указанные даты"""
        
        # Сначала проверяем статус инструмента
        if self.status != Tool.Status.AVAILABLE:
            return False
        
        # Проверяем количество на складе
        if self.stock_quantity <= 0:
            return False

        overlapping_orders = self._get_order_model().objects.filter(
            order_type='rental',
            status__in=['pending', 'waiting_payment', 'paid', 'active'],
            start_date__lt=end_date,
            end_date__gt=start_date,
            items__tool=self
        )
        
        # Подсчитываем количество занятых единиц
        total_rented = sum(
            item.quantity for order in overlapping_orders 
            for item in order.items.filter(tool=self)
        )
        
        return total_rented < self.stock_quantity

    def get_discounted_price(self):
        """Получить цену за день с учетом скидки"""
        if self.discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal('1') - (Decimal(str(self.discount)) / Decimal('100'))
            return self.price_per_day * discount_multiplier
        return self.price_per_day
    
    def get_rounded_final_price(self):
        """Получить округленную финальную цену инструмента"""
        # Округляем final_price до целых чисел
        # Это обеспечивает консистентность с фронтендом и упрощает расчеты
        return self.final_price.quantize(Decimal('1'))
    
    def get_availability_calendar(self, start_date=None, end_date=None, days=30):
        """Получить календарь доступности инструмента"""
        if not start_date:
            start_date = timezone.now().date()
        if not end_date:
            end_date = start_date + timedelta(days=days)
        
        # Сначала проверяем статус инструмента
        if self.status != Tool.Status.AVAILABLE:
            # Если инструмент недоступен, возвращаем календарь с нулевой доступностью
            calendar = []
            current_date = start_date
            while current_date <= end_date:
                calendar.append({
                    'date': current_date.isoformat(),
                    'available_quantity': 0,
                    'total_quantity': self.stock_quantity,
                    'is_available': False
                })
                current_date += timedelta(days=1)
            return calendar
        
        # Проверяем количество на складе
        if self.stock_quantity <= 0:
            # Если нет на складе, возвращаем календарь с нулевой доступностью
            calendar = []
            current_date = start_date
            while current_date <= end_date:
                calendar.append({
                    'date': current_date.isoformat(),
                    'available_quantity': 0,
                    'total_quantity': self.stock_quantity,
                    'is_available': False
                })
                current_date += timedelta(days=1)
            return calendar
        
        # Получаем все активные заказы для этого инструмента
        active_orders = self._get_order_model().objects.filter(
            order_type='rental',
            status__in=['pending', 'waiting_payment', 'paid', 'active'],
            start_date__lt=end_date,
            end_date__gt=start_date,
            items__tool=self
        )
        
        calendar = []
        current_date = start_date
        
        while current_date <= end_date:
            # Подсчитываем количество занятых единиц на эту дату
            rented_quantity = 0
            for order in active_orders:
                if order.start_date.date() <= current_date <= order.end_date.date():
                    for item in order.items.filter(tool=self):
                        rented_quantity += item.quantity
            
            available_quantity = max(0, self.stock_quantity - rented_quantity)
            
            calendar.append({
                'date': current_date.isoformat(),
                'available_quantity': available_quantity,
                'total_quantity': self.stock_quantity,
                'is_available': available_quantity > 0
            })
            
            current_date += timedelta(days=1)
        
        return calendar

    def get_rental_periods(self):
        """Получить периоды аренды инструмента"""
        
        active_orders = self._get_order_model().objects.filter(
            order_type='rental',
            status__in=['pending', 'waiting_payment', 'paid', 'active'],
            items__tool=self
        ).order_by('start_date')
        
        periods = []
        for order in active_orders:
            for item in order.items.filter(tool=self):
                periods.append({
                    'order_id': order.id,
                    'start_date': order.start_date,
                    'end_date': order.end_date,
                    'quantity': item.quantity,
                    'status': order.status
                })
        
        return periods

    def get_available_quantity_for_dates(self, start_date, end_date):
        """Получить количество доступных единиц на указанные даты"""
        
        # Сначала проверяем статус инструмента
        if self.status != Tool.Status.AVAILABLE:
            return 0
        
        # Проверяем количество на складе
        if self.stock_quantity <= 0:
            return 0
        
        # Подсчитываем занятые единицы
        overlapping_orders = self._get_order_model().objects.filter(
            order_type='rental',
            status__in=['pending', 'waiting_payment', 'paid', 'active'],
            start_date__lt=end_date,
            end_date__gt=start_date,
            items__tool=self
        )
        
        total_rented = sum(
            item.quantity for order in overlapping_orders 
            for item in order.items.filter(tool=self)
        )
        
        return max(0, self.stock_quantity - total_rented)

    def update_status_based_on_availability(self):
        """Обновить статус инструмента на основе доступности"""
    
        # Проверяем активные заказы
        active_orders = self._get_order_model().objects.filter(
            order_type='rental',
            status__in=['pending', 'waiting_payment', 'paid', 'active'],
            items__tool=self
        )
        
        total_rented = sum(
            item.quantity for order in active_orders 
            for item in order.items.filter(tool=self)
        )
        
        # НЕ меняем статус на UNAVAILABLE при полной занятости
        # Статус UNAVAILABLE должен устанавливаться только вручную администратором
        # для технических причин (обслуживание, поломка и т.д.)
        
        # Если инструмент был установлен как UNAVAILABLE вручную, оставляем его
        if self.status == self.Status.UNAVAILABLE:
            logger.info(f"Tool {self.tool_id}: keeping UNAVAILABLE status (manually set)")
            return
        
        # Если статус AVAILABLE, оставляем его (даже при полной занятости)
        # Календарь доступности покажет реальную ситуацию
        if self.status == self.Status.AVAILABLE:
            logger.info(f"Tool {self.tool_id}: keeping AVAILABLE status (rented: {total_rented}/{self.stock_quantity})")
            return

    def reserve_quantity(self, quantity, start_date, end_date):
        """Зарезервировать количество единиц на период"""
        # Сначала проверяем статус инструмента
        if self.status != Tool.Status.AVAILABLE:
            return False
        
        # Проверяем количество на складе
        if self.stock_quantity <= 0:
            return False
        
        available = self.get_available_quantity_for_dates(start_date, end_date)
        if available >= quantity:
            return True
        return False

    def release_quantity(self, quantity):
        """Освободить количество единиц (при отмене заказа)"""
        # Здесь можно добавить логику для освобождения
        self.update_status_based_on_availability()
        return True

    class Meta:
        verbose_name = 'Инструмент'
        verbose_name_plural = 'Инструменты'
