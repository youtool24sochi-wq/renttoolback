from rest_framework import serializers
from .models import UserProfile, Cart, CartItem, AuthToken, LegalProfile
from django.contrib.auth import get_user_model
from tool.serializers import ToolListSerializer
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .services import UserService
from decimal import Decimal
import logging
import re
import socket

User = get_user_model()
logger = logging.getLogger('account.serializers')


def is_temp_email(email: str) -> bool:
    """Возвращает True, если email является временным (для регистрации по телефону)."""
    try:
        return bool(email) and email.startswith('phone_') and email.endswith('@temp.local')
    except Exception:
        return False

def validate_email_domain(email):
    """Проверка существования домена email через MX-запись"""
    try:
        domain = email.split('@')[1]
        
        # Проверяем формат домена
        if not re.match(r'^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', domain):
            return False
            
        # Проверяем MX-запись домена
        socket.gethostbyname(domain)
        return True
    except (IndexError, socket.gaierror):
        return False

def validate_email_comprehensive(email):
    """Комплексная проверка email"""
    try:
        # Базовая проверка формата
        if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
            return False
            
        domain = email.split('@')[1]
        
        # Проверяем домен
        if not validate_email_domain(email):
            return False
            
        # Дополнительные проверки
        if len(email) > 254:  # RFC 5321
            return False
            
        if len(email.split('@')[0]) > 64:  # RFC 5321
            return False
            
        return True
    except Exception:
        return False

def normalize_phone(phone):
    """Нормализация российского телефона к формату +7XXXXXXXXXX"""

    
    if not phone or not phone.strip():
        logger.debug(f"Пустой телефон: {phone}")
        return None
        
    try:
        # Очищаем номер от символов
        cleaned_phone = re.sub(r'[\s\-\(\)]', '', phone)
        logger.debug(f"Очищенный телефон: {cleaned_phone}")
        
        # Поддерживаем разные форматы российских номеров:
        # +79991234567 (12 символов)
        # 89991234567 (11 символов) 
        # 79991234567 (11 символов)
        # 9991234567 (10 символов - добавляем +7)
        
        # Проверяем различные форматы
        if re.match(r'^\+7[0-9]{10}$', cleaned_phone):
            # +79991234567
            result = cleaned_phone
        elif re.match(r'^8[0-9]{10}$', cleaned_phone):
            # 89991234567 -> +79991234567
            result = '+7' + cleaned_phone[1:]
        elif re.match(r'^7[0-9]{10}$', cleaned_phone):
            # 79991234567 -> +79991234567
            result = '+' + cleaned_phone
        elif re.match(r'^[0-9]{10}$', cleaned_phone):
            # 9991234567 -> +79991234567
            result = '+7' + cleaned_phone
        else:
            logger.warning(f"Неподдерживаемый формат телефона: {phone} (очищенный: {cleaned_phone})")
            return None
        
        logger.debug(f"Нормализованный телефон: {phone} -> {result}")
        return result
        
    except Exception as e:
        logger.error(f"Ошибка нормализации телефона {phone}: {e}")
        return None

def get_phone_search_variants(phone):
    """Получить все возможные варианты записи телефона для поиска"""
    import logging
    logger = logging.getLogger('account.phone_search')
    
    normalized = normalize_phone(phone)
    if not normalized:
        logger.warning(f"Не удалось нормализовать телефон для поиска: {phone}")
        return []
    
    # +79991234567 -> ['+79991234567', '89991234567', '79991234567', '9991234567']
    variants = [normalized]  # +7 формат
    variants.append('8' + normalized[2:])  # 8 формат
    variants.append(normalized[1:])  # 7 формат (без +)
    variants.append(normalized[2:])  # 10-значный формат (без +7)
    
    logger.debug(f"Варианты поиска для {phone}: {variants}")
    return variants


class AuthResponseSerializer(serializers.ModelSerializer):
    """Сериализатор для ответов аутентификации с минимальной информацией о пользователе"""
    # Базовые поля из UserProfile
    phone_number = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    
    # Вычисляемые поля
    name = serializers.SerializerMethodField()
    
    class Meta:
        model = User
        fields = [
            'id', 'email', 'phone_number', 'name', 'avatar'
        ]
        read_only_fields = ['id']
    
    def get_phone_number(self, obj):
        try:
            return obj.profile.phone
        except UserProfile.DoesNotExist:
            return None
    
    def get_avatar(self, obj):
        try:
            return obj.profile.avatar.url if obj.profile.avatar else None
        except UserProfile.DoesNotExist:
            return None
    
    def get_email(self, obj):
        # Прячем временный email от фронтенда и выводим маркер
        return "Временный email" if is_temp_email(getattr(obj, 'email', '')) else obj.email
    
    def get_name(self, obj):
        """Получить полное имя пользователя из профиля или username"""
        try:
            if obj.profile.first_name and obj.profile.last_name:
                full_name = f"{obj.profile.first_name} {obj.profile.last_name}"
                if obj.profile.middle_name:
                    full_name += f" {obj.profile.middle_name}"
                return full_name
            elif obj.profile.first_name:
                return obj.profile.first_name
            elif obj.profile.last_name:
                return obj.profile.last_name
            else:
                return obj.username
        except UserProfile.DoesNotExist:
            return obj.username

class UserRegistrationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    first_name = serializers.CharField(max_length=20)
    last_name = serializers.CharField(max_length=20)
    middle_name = serializers.CharField(max_length=20, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True)
    
    class Meta:
        model = User
        fields = ['id', 'email', 'phone', 'first_name', 'last_name', 'middle_name', 'password', 'password_confirm']
        extra_kwargs = {
            'password': {'write_only': True},
            'password_confirm': {'write_only': True}
        }
    
    def validate_email(self, value):
        """Валидация email с проверкой домена"""
        # Если email пустой, пропускаем валидацию (будет создан фиктивный)
        if not value or not value.strip():
            return value
        
        # Если это фиктивный email для телефонной регистрации, пропускаем валидацию
        if value.startswith('phone_') and value.endswith('@temp.local'):
            return value.lower()
            
        # Проверяем существование домена
        if not validate_email_comprehensive(value):
            raise serializers.ValidationError("Некорректный email. Проверьте правильность написания.")
        return value.lower()
    
    def validate_phone(self, value):
        """Валидация российского телефона"""
        # Если телефон не указан (регистрация только по email), пропускаем валидацию
        if not value or not value.strip():
            return value

        # Используем утилиту нормализации
        normalized_phone = normalize_phone(value)
        if not normalized_phone:
            raise serializers.ValidationError('Неверный формат российского телефона. Используйте +7XXXXXXXXXX, 8XXXXXXXXXX или 7XXXXXXXXXX')
        
        return normalized_phone
    
    def validate_first_name(self, value):
        """Валидация имени (кириллица и латиница, максимум 20 символов)"""
        if len(value) > 20:
            raise serializers.ValidationError('Имя не может быть длиннее 20 символов')
        
        # Проверяем, что имя содержит только буквы, пробелы и дефисы
        if not re.match(r'^[а-яёА-ЯЁa-zA-Z\s-]+$', value):
            raise serializers.ValidationError('Имя должно содержать только буквы, пробелы и дефисы')
        
        return value.strip()
    
    def validate_last_name(self, value):
        """Валидация фамилии (кириллица и латиница, максимум 20 символов)"""
        if len(value) > 20:
            raise serializers.ValidationError('Фамилия не может быть длиннее 20 символов')
        
        # Проверяем, что фамилия содержит только буквы, пробелы и дефисы
        if not re.match(r'^[а-яёА-ЯЁa-zA-Z\s-]+$', value):
            raise serializers.ValidationError('Фамилия должна содержать только буквы, пробелы и дефисы')
        
        return value.strip()
    
    def validate_middle_name(self, value):
        """Валидация отчества (кириллица и латиница, максимум 20 символов)"""
        if value and len(value) > 20:
            raise serializers.ValidationError('Отчество не может быть длиннее 20 символов')
        
        if value:
            # Проверяем, что отчество содержит только буквы, пробелы и дефисы
            if not re.match(r'^[а-яёА-ЯЁa-zA-Z\s-]+$', value):
                raise serializers.ValidationError('Отчество должно содержать только буквы, пробелы и дефисы')
            return value.strip()
        
        return value
    
    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            logger.warning(f"Попытка регистрации с несовпадающими паролями: {attrs.get('email', attrs.get('phone'))}")
            raise serializers.ValidationError("Пароли не совпадают")
        
        try:
            validate_password(attrs['password'])
        except ValidationError as e:
            logger.warning(f"Невалидный пароль при регистрации: {attrs.get('email', attrs.get('phone'))}")
            raise serializers.ValidationError({'password': e.messages})
        
        # Определяем тип регистрации
        email = attrs.get('email', '').strip()
        phone = attrs.get('phone', '').strip()
        
        # Валидация: должен быть передан либо phone, либо email
        if not phone and not email:
            raise serializers.ValidationError({'phone': 'Необходимо указать телефон или email для регистрации'})
        
        # Если передан email, проверяем его валидность и уникальность
        if email:
            # Проверяем уникальность email
            if User.objects.filter(email=email).exists():
                raise serializers.ValidationError({'email': 'Пользователь с таким email уже существует'})
        else:
            # Для регистрации только по телефону создаем фиктивный email
            # Создаем его здесь, чтобы он не проходил через validate_email()
            phone_clean = phone.replace('+', '').replace('-', '').replace(' ', '')
            attrs['email'] = f"phone_{phone_clean}@temp.local"
        
        # Проверяем уникальность телефона (только если телефон указан)
        if phone:
            profiles = UserProfile.objects.exclude(phone__isnull=True).exclude(phone='')
            for profile in profiles:
                if profile.phone == phone:
                    raise serializers.ValidationError({'phone': 'Пользователь с таким телефоном уже существует'})
        
        # Нормализуем email в нижний регистр перед созданием
        if 'email' in attrs and attrs['email']:
            attrs['email'] = attrs['email'].lower()
        return attrs
    
    def create(self, validated_data):
        # Извлекаем данные для профиля
        phone = validated_data.pop('phone', '')
        first_name = validated_data.pop('first_name')
        last_name = validated_data.pop('last_name')
        middle_name = validated_data.pop('middle_name', '')
        email = validated_data.get('email', '')
        validated_data.pop('password_confirm', None)
        
        # Определяем тип регистрации
        is_phone_only_registration = email.startswith('phone_') and email.endswith('@temp.local')
        
        # Формируем username
        if phone:
            # Если есть телефон: ФамилияИмяТелефон (без +)
            phone_clean = phone.replace('+', '').replace('-', '').replace(' ', '')
            username = f"{last_name}{first_name}{phone_clean}"
            
            # Проверяем длину username (Django ограничивает 150 символов)
            if len(username) > 150:
                # Если слишком длинный, обрезаем
                max_name_length = (150 - len(phone_clean)) // 2
                username = f"{last_name[:max_name_length]}{first_name[:max_name_length]}{phone_clean}"
        else:
            # Если нет телефона: ФамилияИмяEmail
            email_local = email.split('@')[0] if email else 'user'
            username = f"{last_name}{first_name}{email_local}"
            
            # Проверяем длину username
            if len(username) > 150:
                max_name_length = (150 - len(email_local)) // 2
                username = f"{last_name[:max_name_length]}{first_name[:max_name_length]}{email_local}"
        
        # Проверяем уникальность username
        base_username = username
        counter = 1
        while User.objects.filter(username=username).exists():
            username = f"{base_username}{counter}"
            counter += 1
        
        # Создаем пользователя (ФИО НЕ передаем в User модель)
        password = validated_data.pop('password')
        user = User(
            username=username,
            email=email,
            first_name="",  # Пустое, ФИО храним только в UserProfile
            last_name="",   # Пустое, ФИО храним только в UserProfile
        )
        user.set_password(password)
        
        # Всегда активируем пользователя при создании
        user.is_active = True
        
        if is_phone_only_registration:
            logger.info(f"Пользователь зарегистрирован по телефону: {user.id} ({phone}) с username: {username}")
        else:
            logger.info(f"Пользователь зарегистрирован с email: {user.id} ({email}) с username: {username}")
        
        user.save()
        
        # Создаем профиль с ФИО (используем get_or_create для избежания дублирования)
        profile_defaults = {
            'first_name': first_name,
            'last_name': last_name,
            'middle_name': middle_name,
            'email_verified': is_phone_only_registration,  # True для телефона, False для email
        }
        
        # Добавляем телефон только если он есть
        if phone:
            profile_defaults['phone'] = phone
            
        profile, created = UserProfile.objects.get_or_create(
            user=user,
            defaults=profile_defaults
        )
        
        if created:
            logger.info(f"UserProfile создан через serializer для пользователя {user.username}")
        else:
            # Профиль уже существует (создан сигналом), обновляем его данными
            for key, value in profile_defaults.items():
                setattr(profile, key, value)
            profile.save()
            logger.info(f"UserProfile обновлен через serializer для пользователя {user.username}")
        
        return user

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'is_active', 'date_joined']
        read_only_fields = ['id', 'is_active', 'date_joined']

class UserProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    full_name = serializers.SerializerMethodField()
    is_complete = serializers.SerializerMethodField()
    
    class Meta:
        model = UserProfile
        fields = [
            'id', 'user', 'phone', 'first_name', 'middle_name', 'last_name', 
            'address', 'inn', 'passport_series', 'passport_number', 
            'passport_issued_by', 'passport_issued_date', 'passport_department',
            'birth_date', 'birth_place', 'avatar', 'email_verified', 'full_name', 'is_complete'
        ]
        read_only_fields = ['id', 'email_verified', 'full_name', 'is_complete']
    
    def get_full_name(self, obj):
        return obj.get_full_name()
    
    def get_is_complete(self, obj):
        return obj.is_complete()
    
    def validate_phone(self, value):
        """Валидация российского телефона"""
        # Если телефон не указан, пропускаем валидацию
        if not value or not value.strip():
            return value

        # Используем утилиту нормализации
        normalized_phone = normalize_phone(value)
        if not normalized_phone:
            raise serializers.ValidationError('Неверный формат российского телефона. Используйте +7XXXXXXXXXX, 8XXXXXXXXXX или 7XXXXXXXXXX')
        
        # Проверяем уникальность телефона (только если это новый телефон для пользователя)
        request = self.context.get('request')
        if request and hasattr(request, 'user'):
            current_user_profile = request.user.profile
            
            # Если у текущего пользователя уже есть этот телефон, то это OK
            if current_user_profile.phone == normalized_phone:
                return normalized_phone
            
            # Проверяем, что телефон не используется другим пользователем
            existing_profiles = UserProfile.objects.exclude(user=request.user).exclude(phone__isnull=True).exclude(phone='')
            for profile in existing_profiles:
                if profile.phone == normalized_phone:
                    raise serializers.ValidationError('Пользователь с таким телефоном уже существует')
        
        return normalized_phone
    
    def validate_inn(self, value):
        """Валидация ИНН"""
        if value:
            if not value.isdigit():
                raise serializers.ValidationError('ИНН должен содержать только цифры')
            
            # 12 для физ. лиц, 10 для юр. лиц)
            if len(value) not in [10, 12]:
                raise serializers.ValidationError('ИНН должен содержать 10 или 12 цифр')
        return value
    
    def validate_passport_series(self, value):
        """Валидация серии паспорта"""
        if value and len(value) != 4:
            raise serializers.ValidationError('Серия паспорта должна содержать 4 цифры')
        return value
    
    def validate_passport_number(self, value):
        """Валидация номера паспорта"""
        if value and len(value) != 6:
            raise serializers.ValidationError('Номер паспорта должен содержать 6 цифр')
        return value
    
    def validate_passport_department(self, value):
        """Валидация кода подразделения"""
        if value and not re.match(r'^\d{3}-\d{3}$', value):
            raise serializers.ValidationError('Код подразделения должен быть в формате XXX-XXX')
        return value
    
    def validate_birth_date(self, value):
        """Валидация даты рождения"""
        if value:
            from django.utils import timezone
            if value > timezone.now().date():
                raise serializers.ValidationError('Дата рождения не может быть в будущем')
        return value
    
    def validate_birth_place(self, value):
        """Валидация места рождения"""
        if value and len(value.strip()) < 2:
            raise serializers.ValidationError('Место рождения должно содержать минимум 2 символа')
        return value
    
    def validate_avatar(self, value):
        """Валидация аватара"""
        if value is not None:
            # Проверяем размер файла (максимум 5MB)
            if value.size > 5 * 1024 * 1024:
                raise serializers.ValidationError('Размер файла не должен превышать 5MB')
            
            # Проверяем тип файла
            allowed_types = ['image/jpeg', 'image/jpg', 'image/png', 'image/gif']
            if value.content_type not in allowed_types:
                raise serializers.ValidationError('Поддерживаются только изображения в форматах JPEG, PNG и GIF')
            
            # Проверяем расширение файла
            allowed_extensions = ['.jpg', '.jpeg', '.png', '.gif']
            file_extension = value.name.lower()
            if not any(file_extension.endswith(ext) for ext in allowed_extensions):
                raise serializers.ValidationError('Неподдерживаемое расширение файла')
        
        return value
    
    def update(self, instance, validated_data):
        logger.info(f"Обновление профиля пользователя: {instance.user.id}")
        
        # Проверяем, нужно ли удалить аватар
        if 'avatar' in validated_data and validated_data['avatar'] is None:
            logger.info(f"Удаление аватара для пользователя {instance.user.id}")
            
            # Если у пользователя уже есть аватар, удаляем файл
            if instance.avatar:
                try:
                    # Удаляем физический файл
                    instance.avatar.delete(save=False)
                    logger.info(f"Файл аватара удален для пользователя {instance.user.id}")
                except Exception as e:
                    logger.warning(f"Ошибка при удалении файла аватара: {e}")
            
            # Устанавливаем аватар в None
            validated_data['avatar'] = None
        
        return super().update(instance, validated_data)

class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField()
    
    def validate_email(self, value):
        # Блокируем сброс для временных email
        if is_temp_email(value):
            raise serializers.ValidationError("Сброс пароля недоступен для временного email")
        # Разрешаем дубликаты email, но проверяем, что такой email есть в системе
        qs = User.objects.filter(email__iexact=value)
        if not qs.exists():
            logger.warning(f"Попытка сброса пароля для несуществующего email: {value}")
            raise serializers.ValidationError("Пользователь с таким email не найден")
        return value

class PasswordResetConfirmSerializer(serializers.Serializer):
    pin_code = serializers.CharField(max_length=6, min_length=6)
    new_password = serializers.CharField(min_length=8)
    new_password_confirm = serializers.CharField(min_length=8)
    
    def validate_pin_code(self, value):
        """Проверка формата PIN-кода"""
        if not value.isdigit() or len(value) != 6:
            raise serializers.ValidationError("PIN-код должен состоять из 6 цифр")
        return value
    
    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError("Пароли не совпадают")
        
        try:
            validate_password(attrs['new_password'])
        except ValidationError as e:
            raise serializers.ValidationError({'new_password': e.messages})
        
        return attrs

class EmailVerificationSerializer(serializers.Serializer):
    token = serializers.CharField()

class AuthTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthToken
        fields = ['token', 'token_type', 'expires_at', 'used', 'created_at']
        read_only_fields = ['token', 'token_type', 'expires_at', 'used', 'created_at']

class CartItemSerializer(serializers.ModelSerializer):
    tool = ToolListSerializer(read_only=True)
    total_price = serializers.SerializerMethodField()
    price_per_day = serializers.SerializerMethodField()
    discount_amount = serializers.SerializerMethodField()
    
    class Meta:
        model = CartItem
        fields = ['id', 'tool', 'days', 'total_price', 'price_per_day', 'discount_amount', 'added_at']
    
    def get_total_price(self, obj):
        if obj.tool.discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal('1') - (Decimal(str(obj.tool.discount)) / Decimal('100'))
            price_per_day = obj.tool.price_per_day * discount_multiplier
        else:
            price_per_day = obj.tool.price_per_day
        return price_per_day * obj.days
    
    def get_price_per_day(self, obj):
        if obj.tool.discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal('1') - (Decimal(str(obj.tool.discount)) / Decimal('100'))
            return obj.tool.price_per_day * discount_multiplier
        return obj.tool.price_per_day
    
    def get_discount_amount(self, obj):
        if obj.tool.discount > 0:
            # Используем Decimal для всех вычислений, избегая float
            discount_multiplier = Decimal(str(obj.tool.discount)) / Decimal('100')
            return obj.tool.price_per_day * discount_multiplier
        return Decimal('0')

class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    total_items = serializers.SerializerMethodField()
    total_price = serializers.SerializerMethodField()
    total_discount = serializers.SerializerMethodField()
    total_original_price = serializers.SerializerMethodField()
    
    class Meta:
        model = Cart
        fields = ['id', 'items', 'total_items', 'total_price', 'total_discount', 'total_original_price']
    
    def get_total_items(self, obj):
        return obj.items.count()
    
    def get_total_price(self, obj):
        total = Decimal('0')
        for item in obj.items.all():
            if item.tool.discount > 0:
                # Используем Decimal для всех вычислений, избегая float
                discount_multiplier = Decimal('1') - (Decimal(str(item.tool.discount)) / Decimal('100'))
                price_per_day = item.tool.price_per_day * discount_multiplier
            else:
                price_per_day = item.tool.price_per_day
            total += price_per_day * item.days
        return total
    
    def get_total_discount(self, obj):
        total = Decimal('0')
        for item in obj.items.all():
            if item.tool.discount > 0:
                # Используем Decimal для всех вычислений, избегая float
                discount_multiplier = Decimal(str(item.tool.discount)) / Decimal('100')
                discount_per_day = item.tool.price_per_day * discount_multiplier
                total += discount_per_day * item.days
        return total
    
    def get_total_original_price(self, obj):
        total = Decimal('0')
        for item in obj.items.all():
            total += item.tool.price_per_day * item.days
        return total

class AddToCartSerializer(serializers.Serializer):
    tool_id = serializers.IntegerField()
    days = serializers.IntegerField(min_value=1, default=1)

class UserDetailSerializer(serializers.ModelSerializer):
    """Сериализатор для полной информации о пользователе (User + UserProfile)"""
    email = serializers.SerializerMethodField()
    
    # Поля из UserProfile
    
    # Вычисляемые поля
    name = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    is_complete = serializers.SerializerMethodField()
    
    # Поля из UserProfile (как SerializerMethodField)
    phone_number = serializers.SerializerMethodField()
    middle_name = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    inn = serializers.SerializerMethodField()
    passport_series = serializers.SerializerMethodField()
    passport_number = serializers.SerializerMethodField()
    passport_issued_by = serializers.SerializerMethodField()
    passport_issued_date = serializers.SerializerMethodField()
    passport_department = serializers.SerializerMethodField()
    birth_date = serializers.SerializerMethodField()
    birth_place = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()
    

    
    class Meta:
        model = User
        fields = [
            # Базовые поля User
            'id', 'username', 'email', 
            'is_active', 'date_joined',
            # Поля из UserProfile (как SerializerMethodField)
            'first_name', 'last_name', 'middle_name', 'phone_number', 'address', 'inn', 
            'passport_series', 'passport_number', 'passport_issued_by',
            'passport_issued_date', 'passport_department', 'birth_date', 'birth_place', 'avatar', 'email_verified',
            # Вычисляемые поля
            'name', 'full_name', 'is_complete'
        ]
        read_only_fields = ['id', 'is_active', 'date_joined', 'email_verified', 
                           'full_name', 'is_complete']

    def get_email(self, obj):
        # Прячем временный email от фронтенда и выводим маркер
        return "Временный email" if is_temp_email(getattr(obj, 'email', '')) else obj.email
    
    def get_phone_number(self, obj):
        try:
            return obj.profile.phone
        except UserProfile.DoesNotExist:
            return None
    
    def get_middle_name(self, obj):
        try:
            return obj.profile.middle_name
        except UserProfile.DoesNotExist:
            return None
    
    def get_address(self, obj):
        try:
            return obj.profile.address
        except UserProfile.DoesNotExist:
            return None
    
    def get_inn(self, obj):
        try:
            return obj.profile.inn
        except UserProfile.DoesNotExist:
            return None
    
    def get_passport_series(self, obj):
        try:
            return obj.profile.passport_series
        except UserProfile.DoesNotExist:
            return None
    
    def get_passport_number(self, obj):
        try:
            return obj.profile.passport_number
        except UserProfile.DoesNotExist:
            return None
    
    def get_passport_issued_by(self, obj):
        try:
            return obj.profile.passport_issued_by
        except UserProfile.DoesNotExist:
            return None
    
    def get_passport_issued_date(self, obj):
        try:
            return obj.profile.passport_issued_date
        except UserProfile.DoesNotExist:
            return None
    
    def get_passport_department(self, obj):
        try:
            return obj.profile.passport_department
        except UserProfile.DoesNotExist:
            return None
    
    def get_birth_date(self, obj):
        try:
            return obj.profile.birth_date
        except UserProfile.DoesNotExist:
            return None
    
    def get_birth_place(self, obj):
        try:
            return obj.profile.birth_place
        except UserProfile.DoesNotExist:
            return None
    
    def get_avatar(self, obj):
        try:
            return obj.profile.avatar.url if obj.profile.avatar else None
        except UserProfile.DoesNotExist:
            return None
    
    def get_email_verified(self, obj):
        try:
            return obj.profile.email_verified
        except UserProfile.DoesNotExist:
            return False
    
    def get_first_name(self, obj):
        """Получить имя из профиля"""
        try:
            return obj.profile.first_name
        except UserProfile.DoesNotExist:
            return None
    
    def get_last_name(self, obj):
        """Получить фамилию из профиля"""
        try:
            return obj.profile.last_name
        except UserProfile.DoesNotExist:
            return None
    
    def get_name(self, obj):
        """Получить полное имя пользователя из профиля или username"""
        try:
            if obj.profile.first_name and obj.profile.last_name:
                full_name = f"{obj.profile.first_name} {obj.profile.last_name}"
                if obj.profile.middle_name:
                    full_name += f" {obj.profile.middle_name}"
                return full_name
            elif obj.profile.first_name:
                return obj.profile.first_name
            elif obj.profile.last_name:
                return obj.profile.last_name
            else:
                return obj.username
        except UserProfile.DoesNotExist:
            return obj.username
    
    def get_full_name(self, obj):
        try:
            return obj.profile.get_full_name()
        except UserProfile.DoesNotExist:
            return obj.username
    

    
    def get_is_complete(self, obj):
        try:
            return obj.profile.is_complete()
        except UserProfile.DoesNotExist:
            return False

class LoginSerializer(serializers.Serializer):
    """Сериализатор для входа в систему"""
    login = serializers.CharField(help_text="Email или телефон пользователя")
    password = serializers.CharField(write_only=True, help_text="Пароль пользователя")
    
    def validate_login(self, value):
        """Валидация login (email или телефон)"""
        if not value:
            raise serializers.ValidationError("Поле login обязательно для заполнения")
        return value.strip()
    
    def validate_password(self, value):
        """Валидация пароля"""
        if not value:
            raise serializers.ValidationError("Пароль обязателен для заполнения")
        return value

class LegalProfileSerializer(serializers.ModelSerializer):
    """Сериализатор для профиля юридического лица"""
    user = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    is_complete = serializers.SerializerMethodField()
    
    class Meta:
        model = LegalProfile
        fields = [
            'id', 'user', 'phone', 'email', 'organization_type', 'company_name', 
            'legal_address', 'inn', 'kpp', 'bank_account', 'director_full_name',
            'director_passport_scan', 'is_complete', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'is_complete', 'created_at', 'updated_at']
    
    def get_user(self, obj):
        """Получить ID пользователя"""
        return obj.user_profile.user.id
    
    def get_phone(self, obj):
        """Получить телефон из профиля пользователя"""
        return obj.user_profile.phone
    
    def get_email(self, obj):
        # Прячем временный email от фронтенда и выводим маркер
        email = obj.user_profile.user.email
        return "Временный email" if is_temp_email(email) else email
    
    def get_is_complete(self, obj):
        """Проверить, заполнен ли профиль юридического лица полностью"""
        return obj.is_complete()
    
    def validate_inn(self, value):
        """Валидация ИНН"""
        if value and len(value) != 10 and len(value) != 12:
            raise serializers.ValidationError("ИНН должен содержать 10 или 12 цифр")
        if value and not value.isdigit():
            raise serializers.ValidationError("ИНН должен содержать только цифры")
        return value
    
    def validate_kpp(self, value):
        """Валидация КПП"""
        if value and len(value) != 9:
            raise serializers.ValidationError("КПП должен содержать 9 цифр")
        if value and not value.isdigit():
            raise serializers.ValidationError("КПП должен содержать только цифры")
        return value
    
    def validate_bank_account(self, value):
        """Валидация расчетного счета"""
        if value and len(value) != 20:
            raise serializers.ValidationError("Расчетный счет должен содержать 20 цифр")
        if value and not value.isdigit():
            raise serializers.ValidationError("Расчетный счет должен содержать только цифры")
        return value
    
    def validate_phone(self, value):
        """Валидация российского телефона"""
        # Если телефон не указан, пропускаем валидацию
        if not value or not value.strip():
            return value

        # Используем утилиту нормализации
        normalized_phone = normalize_phone(value)
        if not normalized_phone:
            raise serializers.ValidationError('Неверный формат российского телефона. Используйте +7XXXXXXXXXX, 8XXXXXXXXXX или 7XXXXXXXXXX')
        
        # Проверяем уникальность телефона (только если это новый телефон для пользователя)
        request = self.context.get('request')
        if request and hasattr(request, 'user'):
            current_user_profile = request.user.profile
            
            # Если у текущего пользователя уже есть этот телефон, то это OK
            if current_user_profile.phone == normalized_phone:
                return normalized_phone
            
            # Проверяем, что телефон не используется другим пользователем
            existing_profiles = UserProfile.objects.exclude(user=request.user).exclude(phone__isnull=True).exclude(phone='')
            for profile in existing_profiles:
                if profile.phone == normalized_phone:
                    raise serializers.ValidationError('Пользователь с таким телефоном уже существует')
        
        return normalized_phone
    
    def validate(self, attrs):
        """Дополнительная валидация"""
        # Проверяем, что для ИП не заполнен КПП
        if attrs.get('organization_type') == 'IP' and attrs.get('kpp'):
            raise serializers.ValidationError("КПП не заполняется для ИП")
        
        return attrs
    
    def create(self, validated_data):
        """Создание профиля юридического лица"""
        user_profile = self.context['request'].user.profile
        
        # Извлекаем телефон из validated_data, чтобы обновить его в UserProfile
        phone = validated_data.pop('phone', None)
        
        validated_data['user_profile'] = user_profile
        
        # Создаем профиль юридического лица
        legal_profile = super().create(validated_data)
        
        # Обновляем телефон в UserProfile если он передан и у пользователя еще нет телефона
        if phone is not None:
            # Если у пользователя нет телефона или телефон пустой, обновляем его
            if not user_profile.phone or user_profile.phone.strip() == '':
                user_profile.phone = phone
                user_profile.save(update_fields=['phone'])
                logger.info(f"Телефон добавлен в профиль пользователя {user_profile.user.id}: {phone}")
            else:
                # Если телефон уже есть и он отличается от переданного, логируем предупреждение
                if user_profile.phone != phone:
                    logger.warning(f"Попытка изменить существующий телефон пользователя {user_profile.user.id}: {user_profile.phone} -> {phone}")
        
        return legal_profile
    
    def update(self, instance, validated_data):
        """Обновление профиля юридического лица"""
        # Извлекаем телефон из validated_data, чтобы обновить его в UserProfile
        phone = validated_data.pop('phone', None)
        
        # Обновляем профиль юридического лица
        updated_instance = super().update(instance, validated_data)
        
        # Обновляем телефон в UserProfile если он передан и у пользователя еще нет телефона
        if phone is not None:
            user_profile = instance.user_profile
            
            # Если у пользователя нет телефона или телефон пустой, обновляем его
            if not user_profile.phone or user_profile.phone.strip() == '':
                user_profile.phone = phone
                user_profile.save(update_fields=['phone'])
                logger.info(f"Телефон обновлен в профиле пользователя {user_profile.user.id}: {phone}")
            else:
                # Если телефон уже есть и он отличается от переданного, логируем предупреждение
                if user_profile.phone != phone:
                    logger.warning(f"Попытка изменить существующий телефон пользователя {user_profile.user.id}: {user_profile.phone} -> {phone}")
        
        return updated_instance
