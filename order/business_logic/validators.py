from rest_framework import serializers
import os
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.conf import settings
import logging

logger = logging.getLogger(__name__)

class ToolValidator:
    @staticmethod
    def validate_tool_ids(value):
        """Валидация списка инструментов"""
        if not value:
            raise serializers.ValidationError("Должен быть выбран хотя бы один инструмент")
        
        # Проверяем структуру каждого элемента
        for item in value:
            required_fields = ['tool_id', 'end_date', 'quantity']
            for field in required_fields:
                if field not in item:
                    raise serializers.ValidationError(f"Поле {field} обязательно для каждого инструмента")
            
            # Проверяем типы данных
            if not isinstance(item['tool_id'], int):
                raise serializers.ValidationError("tool_id должен быть числом")
            if not isinstance(item['end_date'], int):
                raise serializers.ValidationError("end_date должен быть числом")
            if not isinstance(item['quantity'], int):
                raise serializers.ValidationError("quantity должен быть числом")
            
            # Проверяем диапазоны
            if item['end_date'] < 1 or item['end_date'] > 365:
                raise serializers.ValidationError("end_date должен быть от 1 до 365 дней")
            if item['quantity'] < 1 or item['quantity'] > 10:
                raise serializers.ValidationError("quantity должен быть от 1 до 10")
        
        # Проверяем на дублирование инструментов
        tool_ids = [item['tool_id'] for item in value]
        if len(tool_ids) != len(set(tool_ids)):
            raise serializers.ValidationError("Нельзя добавлять один и тот же инструмент несколько раз")
        
        return value
    
    @staticmethod
    def validate_start_date(value):
        """Валидация даты начала"""
        from django.utils import timezone
        if value < timezone.now().date():
            raise serializers.ValidationError("Дата начала не может быть в прошлом")
        return value

class CustomerDataValidator:
    @staticmethod
    def validate_individual_data(data):
        """Валидация данных физического лица"""
        required_fields = ['first_name', 'last_name']
        for field in required_fields:
            if not data.get(field):
                raise serializers.ValidationError(f"Поле {field} обязательно для физических лиц")
        
        passport_fields = [
            'passport_series', 'passport_number', 'passport_issued_by', 
            'passport_issued_date', 'passport_department'
        ]
        if not all(data.get(field) for field in passport_fields):
            raise serializers.ValidationError("Все паспортные данные должны быть заполнены")
        
        return data
    
    @staticmethod
    def validate_legal_data(data):
        """Валидация данных юридического лица"""
        required_fields = ['company_name', 'legal_address', 'legal_inn', 'bank_account', 'director_full_name']
        for field in required_fields:
            if not data.get(field):
                raise serializers.ValidationError(f"Поле {field} обязательно для юридических лиц")
        
        return data
    

class OrderFinalValidator:
    @staticmethod
    def validate_finalization(data):
        """Валидация финализации заказа"""
        if not data.get('agreement_accepted'):
            raise serializers.ValidationError("Необходимо принять согласие с офертой")
        
        if not data.get('contract_accepted'):
            raise serializers.ValidationError("Необходимо принять условия договора")
        
        return data

class FileValidator:
    """Валидатор для загрузки файлов"""
    
    ALLOWED_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.pdf']
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
    
    @classmethod
    def validate_receipt_upload(cls, file: UploadedFile) -> UploadedFile:
        """Валидировать загруженный чек об оплате"""
        
        # Проверяем расширение файла
        file_extension = os.path.splitext(file.name)[1].lower()
        if file_extension not in cls.ALLOWED_EXTENSIONS:
            raise ValidationError(
                f"Неподдерживаемый формат файла. Разрешены: {', '.join(cls.ALLOWED_EXTENSIONS)}"
            )
        
        # Проверяем размер файла
        if file.size > cls.MAX_FILE_SIZE:
            raise ValidationError(
                f"Файл слишком большой. Максимальный размер: {cls.MAX_FILE_SIZE // (1024 * 1024)} MB"
            )
        
        # Проверяем, что файл не пустой
        if file.size == 0:
            raise ValidationError("Файл не может быть пустым")
        
        logger.info(f"Файл {file.name} успешно валидирован")
        return file
    
    @classmethod
    def validate_contract_file(cls, file: UploadedFile) -> UploadedFile:
        """Валидировать загруженный файл договора"""
        
        # Проверяем расширение файла
        file_extension = os.path.splitext(file.name)[1].lower()
        if file_extension not in ['.pdf', '.doc', '.docx']:
            raise ValidationError(
                "Неподдерживаемый формат файла. Разрешены: .pdf, .doc, .docx"
            )
        
        # Проверяем размер файла
        if file.size > cls.MAX_FILE_SIZE:
            raise ValidationError(
                f"Файл слишком большой. Максимальный размер: {cls.MAX_FILE_SIZE // (1024 * 1024)} MB"
            )
        
        logger.info(f"Файл договора {file.name} успешно валидирован")
        return file


class FinalOrderCreateValidator:
    @staticmethod
    def validate_final_order(order):
        """Валидация готовности заказа к созданию"""
        if not order.can_be_finalized():
            raise serializers.ValidationError("Заказ не готов к финализации")
        
        return True


class CheckoutDataValidator:
    @staticmethod
    def validate_customer_data_type(data, order):
        """Валидация типа данных заказчика для checkout"""
        customer_data_type = data.get('customer_data_type')
        
        if not customer_data_type:
            raise serializers.ValidationError("Тип данных заказчика обязателен")
        
        # Проверяем, что профиль пользователя связан с заказом
        if not order.user_profile:
            logger.error(f"Профиль пользователя не связан с заказом {order.id}")
            raise serializers.ValidationError("Профиль пользователя не связан с заказом")
        
        logger.info(f"Профиль {order.user_profile.id} связан с заказом {order.id}")
        
        # Проверяем готовность профиля в зависимости от типа данных заказчика
        if customer_data_type == 'individual':
            # Для физических лиц проверяем полную готовность профиля (включая паспортные данные)
            if not order.user_profile.is_complete():
                logger.warning(f"Профиль {order.user_profile.id} не заполнен полностью для заказа {order.id}")
                raise serializers.ValidationError("Профиль пользователя не заполнен полностью. Сначала заполните профиль через /users/me/")
            
            logger.info(f"Профиль {order.user_profile.id} заполнен полностью для заказа {order.id}")
            
        elif customer_data_type == 'legal':
            user = order.user
            if not user.email:
                logger.warning(f"Базовые данные пользователя {user.id} не заполнены для заказа {order.id}")
                raise serializers.ValidationError("Заполните базовые данные: имя, фамилию и email")
            
            # Проверяем наличие legal_profile
            if not hasattr(order.user_profile, 'legal_profile') or not order.user_profile.legal_profile:
                raise serializers.ValidationError("Профиль юридического лица не найден. Сначала создайте его через PATCH /users/me_legal/")
            
            # Проверяем готовность юридического профиля
            if not order.user_profile.legal_profile.is_complete():
                raise serializers.ValidationError("Профиль юридического лица не заполнен полностью")
            
            logger.info(f"Юридический профиль {order.user_profile.legal_profile.id} заполнен полностью для заказа {order.id}")
        
        # Проверяем что заказ в правильном статусе
        if order.status != 'draft':
            raise serializers.ValidationError("Заказ должен быть в статусе черновика")
        
        return data


class CheckoutPendingOrdersValidator:
    """Валидатор для проверки отсутствия заказов в статусе pending у пользователя"""
    
    @staticmethod
    def validate_no_pending_orders(user):
        """
        Проверяет, что у пользователя нет заказов в статусе 'pending' (ожидающие подтверждения)
        
        Args:
            user: Пользователь Django
            
        Raises:
            serializers.ValidationError: Если у пользователя есть заказы в статусе pending
        """
        from order.models import Order
        
        # Проверяем наличие заказов в статусе pending
        pending_orders = Order.objects.filter(
            user=user,
            status=Order.Status.PENDING
        ).exists()
        
        if pending_orders:
            logger.warning(f"Пользователь {user.id} пытается создать checkout при наличии заказов в статусе pending")
            raise serializers.ValidationError(
                "У вас есть заказы, ожидающие подтверждения. Сначала завершите их или дождитесь подтверждения менеджера."
            )
        
        logger.info(f"Пользователь {user.id} прошел валидацию: нет заказов в статусе pending")
        return True