from django.db import models
from django.contrib.auth import get_user_model
from encrypted_model_fields.fields import EncryptedCharField, EncryptedEmailField, EncryptedTextField, EncryptedDateField
from django.utils import timezone

User = get_user_model()

class UserProfile(models.Model):
    """Профиль пользователя - только личные данные"""
    
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    phone = models.CharField(max_length=20, blank=True, null=True, db_index=True)
    first_name = EncryptedCharField(max_length=50)
    middle_name = EncryptedCharField(max_length=50, blank=True)
    last_name = EncryptedCharField(max_length=50)
    address = EncryptedTextField(blank=True)
    inn = EncryptedCharField(max_length=12, blank=True)
    passport_series = EncryptedCharField(max_length=4, blank=True)
    passport_number = EncryptedCharField(max_length=6, blank=True)
    passport_issued_by = EncryptedTextField(blank=True)
    passport_issued_date = EncryptedDateField(null=True, blank=True)
    passport_department = EncryptedCharField(max_length=10, blank=True)
    birth_date = EncryptedDateField(null=True, blank=True, verbose_name='Дата рождения')
    birth_place = EncryptedTextField(blank=True, verbose_name='Место рождения')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    email_verified = models.BooleanField(default=False)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Профиль {self.user.username}"
    
    def get_full_name(self):
        """Получить полное имя пользователя"""
        parts = [self.first_name, self.middle_name, self.last_name]
        return ' '.join(filter(None, parts)) or self.user.username
    
    def get_short_name(self):
        """Получить короткое имя пользователя"""
        return self.first_name or self.user.username
    
    def is_complete(self):
        """Проверить, заполнен ли профиль полностью"""
        # Базовые обязательные поля (телефон теперь необязательный)
        basic_fields = [self.first_name, self.last_name]
        
        # Паспортные данные (все должны быть заполнены)
        passport_fields = [
            self.passport_series, 
            self.passport_number, 
            self.passport_issued_by, 
            self.passport_issued_date, 
            self.passport_department
        ]
        
        # Проверяем базовые поля
        basic_complete = all(field for field in basic_fields)
        
        # Проверяем паспортные данные
        passport_complete = all(field for field in passport_fields)
        
        # Профиль считается полным, если заполнены и базовые поля, и паспортные данные
        return basic_complete and passport_complete
    
    def is_basic_complete(self):
        """Проверить базовую готовность профиля (без паспортных данных)"""
        # Базовые обязательные поля (телефон теперь необязательный)
        basic_fields = [self.first_name, self.last_name]
        return all(field for field in basic_fields)
    
    def sync_to_user(self):
        """Синхронизировать данные профиля в User модель"""
        if self.first_name and self.first_name != self.user.first_name:
            self.user.first_name = self.first_name
        if self.last_name and self.last_name != self.user.last_name:
            self.user.last_name = self.last_name
        self.user.save(update_fields=['first_name', 'last_name'])
    
    def sync_from_user(self):
        """Синхронизировать данные из User модели в профиль"""
        if self.user.first_name and self.user.first_name != self.first_name:
            self.first_name = self.user.first_name
        if self.user.last_name and self.user.last_name != self.last_name:
            self.last_name = self.user.last_name
        self.save(update_fields=['first_name', 'last_name'])
    
    def save(self, *args, **kwargs):
        """Автоматическая синхронизация при сохранении"""
        super().save(*args, **kwargs)
        # Синхронизируем в User модель
        self.sync_to_user()

    class Meta:
        verbose_name = 'Профиль пользователя'
        verbose_name_plural = 'Профили пользователей'
        indexes = [
            models.Index(fields=['first_name', 'last_name']),
            models.Index(fields=['phone']),
            models.Index(fields=['inn']),
        ]


class LegalProfile(models.Model):
    """Дополнительные данные для юридических лиц"""
    ORGANIZATION_TYPES = [
        ('LLC', 'ООО'),
        ('IP', 'ИП'),
    ]
    
    user_profile = models.OneToOneField(UserProfile, on_delete=models.CASCADE, related_name='legal_profile')
    
    # Данные организации
    organization_type = models.CharField(max_length=3, choices=ORGANIZATION_TYPES, verbose_name='Тип организации', default='LLC')
    company_name = EncryptedCharField(max_length=255, verbose_name='Название компании', default='')
    legal_address = EncryptedTextField(verbose_name='Юридический адрес', default='')
    inn = EncryptedCharField(max_length=12, verbose_name='ИНН', default='')
    kpp = EncryptedCharField(max_length=9, blank=True, verbose_name='КПП')
    bank_account = EncryptedCharField(max_length=20, verbose_name='Расчетный счет', default='')
    
    # Паспортные данные директора/ИП
    director_full_name = EncryptedCharField(max_length=255, verbose_name='ФИО директора/ИП', default='')

    
    director_passport_scan = models.FileField(upload_to='director_docs/', blank=True, null=True, verbose_name='Скан паспорта')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.get_organization_type_display()}: {self.company_name}"
    
    def is_complete(self):
        """Проверить, заполнен ли профиль юридического лица полностью"""
        required_fields = [
            self.organization_type, self.company_name, self.legal_address,
            self.inn, self.bank_account, self.director_full_name
        ]
        
        # Проверяем что поля не пустые (не пустая строка)
        def is_field_filled(value):
            return value and str(value).strip() != ''
        
        # Для ИП не требуется КПП
        if self.organization_type == 'IP':
            return all(is_field_filled(field) for field in required_fields)
        else:
            # Для ООО и других требуется КПП
            return all(is_field_filled(field) for field in required_fields + [self.kpp])

    class Meta:
        verbose_name = 'Профиль юридического лица'
        verbose_name_plural = 'Профили юридических лиц'


class AuthToken(models.Model):
    """Модель для токенов аутентификации"""
    TOKEN_TYPES = [
        ('email_verify', 'Подтверждение email'),
        ('password_reset', 'Сброс пароля'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='auth_tokens')
    token_type = models.CharField(max_length=20, choices=TOKEN_TYPES)
    token = models.CharField(max_length=64, unique=True)
    pin_code = models.CharField(max_length=6, blank=True, null=True)  # PIN-код для сброса пароля
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['token']),
            models.Index(fields=['pin_code']),
            models.Index(fields=['user', 'token_type']),
            models.Index(fields=['expires_at']),
        ]
    
    def __str__(self):
        return f"{self.get_token_type_display()} для {self.user.username}"
    
    def is_expired(self):
        return timezone.now() > self.expires_at
    
    def is_valid(self):
        return not self.used and not self.is_expired()

class Cart(models.Model):
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, verbose_name='Пользователь')
    session_key = models.CharField(max_length=40, null=True, blank=True, verbose_name='Ключ сессии')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создана')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлена')

    def __str__(self):
        if self.user:
            return f"Корзина пользователя {self.user.username}"
        return f"Корзина сессии {self.session_key}"

    class Meta:
        verbose_name = 'Корзина'
        verbose_name_plural = 'Корзины'

class CartItem(models.Model):
    cart = models.ForeignKey(Cart, related_name='items', on_delete=models.CASCADE, verbose_name='Корзина')
    tool = models.ForeignKey('tool.Tool', on_delete=models.CASCADE, verbose_name='Инструмент')
    days = models.PositiveIntegerField(default=1, verbose_name='Дней аренды')
    added_at = models.DateTimeField(auto_now_add=True, verbose_name='Добавлено')

    def __str__(self):
        return f"{self.tool.name} x {self.days} дн."

    class Meta:
        verbose_name = 'Позиция корзины'
        verbose_name_plural = 'Позиции корзины'

class Favorite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='favorites', verbose_name='Пользователь')
    tool = models.ForeignKey('tool.Tool', on_delete=models.CASCADE, verbose_name='Инструмент')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Добавлено в избранное')

    class Meta:
        verbose_name = 'Избранное'
        verbose_name_plural = 'Избранное'
        unique_together = ['user', 'tool']
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} - {self.tool.name}"


class PassportOCRLog(models.Model):
    """Логирование OCR запросов для паспортов"""
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ocr_logs', verbose_name='Пользователь')
    
    # Результат обработки
    success = models.BooleanField(verbose_name='Успешно')
    confidence = models.FloatField(null=True, blank=True, verbose_name='Уверенность распознавания (%)')
    error_message = models.TextField(blank=True, verbose_name='Сообщение об ошибке')
    
    # Извлеченные данные (для анализа качества)
    extracted_data = models.JSONField(default=dict, blank=True, verbose_name='Извлеченные данные')
    
    # Метаинформация
    file_size = models.PositiveIntegerField(null=True, blank=True, verbose_name='Размер файла (байт)')
    processing_time = models.FloatField(null=True, blank=True, verbose_name='Время обработки (сек)')
    
    # Аудит
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP адрес')
    user_agent = models.TextField(blank=True, verbose_name='User Agent')
    
    class Meta:
        verbose_name = 'Лог OCR паспорта'
        verbose_name_plural = 'Логи OCR паспортов'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['success', '-created_at']),
            models.Index(fields=['-created_at']),
        ]
    
    def __str__(self):
        status = "Успешно" if self.success else "Ошибка"
        return f"OCR {self.user.username} - {status} ({self.created_at.strftime('%d.%m.%Y %H:%M')})"