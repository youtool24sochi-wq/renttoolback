from django.db import models
from django.utils import timezone
from encrypted_model_fields.fields import EncryptedCharField, EncryptedTextField


class DocumentTemplate(models.Model):
    """Шаблоны документов"""
    name = models.CharField('Название шаблона', max_length=100)
    template_type = models.CharField('Тип документа', max_length=50, choices=[
        ('contract', 'Договор аренды'),
        ('acceptance_act', 'Акт приема-передачи'),
        ('invoice', 'Счет'),
    ])
    file = models.FileField('Файл шаблона', upload_to='document_templates/')
    is_active = models.BooleanField('Активный', default=True)
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлен', auto_now=True)
    
    class Meta:
        verbose_name = 'Шаблон документа'
        verbose_name_plural = 'Шаблоны документов'
    
    def __str__(self):
        return f"{self.name} ({self.get_template_type_display()})"


class Contract(models.Model):
    """Договоры аренды"""
    contract_number = models.CharField('Номер договора', max_length=50, unique=True)
    order = models.ForeignKey('order.Order', on_delete=models.CASCADE, related_name='contracts', verbose_name='Заказ')
    
    # Файлы
    contract_file = models.FileField('Файл договора', upload_to='contracts/', blank=True)
    acceptance_act_file = models.FileField('Акт приема-передачи', upload_to='acceptance_acts/', blank=True)
    
    # Статус
    status = models.CharField('Статус', max_length=20, choices=[
        ('draft', 'Черновик'),
        ('signed', 'Подписан'),
        ('active', 'Активен'),
        ('completed', 'Завершен'),
        ('cancelled', 'Отменен'),
    ], default='draft')
    
    # Системные поля
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлен', auto_now=True)
    signed_at = models.DateTimeField('Подписан', null=True, blank=True)
    
    class Meta:
        verbose_name = 'Договор'
        verbose_name_plural = 'Договоры'
        ordering = ['-created_at']
    
    def __str__(self):
        return f"Договор №{self.contract_number} - {self.order}"
    
    def save(self, *args, **kwargs):
        # Номер договора генерируется в DocumentService
        # Убираем дублирующую логику
        super().save(*args, **kwargs)
    
    @property
    def client_name(self):
        """Получить ФИО клиента из профиля"""
        if self.order.user.profile:
            return f"{self.order.user.profile.first_name} {self.order.user.profile.last_name}"
        return self.order.user.username
    
    @property
    def client_phone(self):
        """Получить телефон клиента из профиля"""
        if self.order.user.profile:
            return self.order.user.profile.phone
        return ""
    
    @property
    def tool_names(self):
        """Получить названия инструментов"""
        return ", ".join([item.tool.name for item in self.order.items.all()])
    
    @property
    def rental_period(self):
        """Получить период аренды"""
        if self.order.order_type == 'rental' and self.order.start_date and self.order.end_date:
            return f"{self.order.start_date.strftime('%d.%m.%Y')} - {self.order.end_date.strftime('%d.%m.%Y')}"
        return ""