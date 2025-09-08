import logging
from django.core.exceptions import ValidationError
from datetime import timedelta
from django.utils import timezone

logger = logging.getLogger(__name__)


class OrderService:
    """Сервис для работы с заказами"""
    
    @staticmethod
    def create_contract_for_order(order):
        """Создать договор для заказа"""
        try:
            from services.document_service import DocumentService
            
            if order.customer_data_type == 'individual':
                # Создаем договор для физического лица
                contract = DocumentService.generate_contract_for_order(order)
                logger.info(f"Создан договор для физического лица: {contract}")
            elif order.customer_data_type == 'legal':
                # Создаем договор для юридического лица
                contract = DocumentService.generate_contract_for_legal_order(order)
                logger.info(f"Создан договор для юридического лица: {contract}")
            else:
                logger.warning(f"Неизвестный тип данных заказчика: {order.customer_data_type}")
                return None
                
            return contract
            
        except Exception as e:
            logger.error(f"Ошибка создания договора для заказа {order.id}: {e}")
            return None
    
    @staticmethod
    def update_customer_data(order, customer_data):
        """Обновить данные заказчика в заказе
        
        Примечание: Этот метод НЕ обновляет профиль пользователя.
        Профиль должен быть обновлен заранее через API users/update_data для физических лиц
        или users/me_legal для юридических лиц.
        Здесь только устанавливается тип данных заказчика и связь с профилем.
        """
        if not order.can_be_edited():
            raise ValidationError("Можно редактировать только черновики")
        
        logger.info(f"Обновляем тип данных заказчика для заказа {order.id}: {customer_data}")
        
        # Устанавливаем тип данных заказчика
        order.customer_data_type = customer_data['customer_data_type']
        
        # Обновляем адрес использования, если передан
        if 'work_address' in customer_data:
            order.work_address = customer_data['work_address']
            logger.info(f"Обновлен адрес использования для заказа {order.id}: {order.work_address}")
        
        # Автоматически связываем заказ с профилем пользователя
        if not order.user_profile:
            order.auto_link_user_profile()
        
        if not order.user_profile:
            raise ValidationError("Не удалось связать профиль пользователя с заказом")
        
        logger.info(f"Заказ {order.id} связан с профилем {order.user_profile.id}, тип данных: {order.customer_data_type}")
        
        # Сохраняем изменения в заказе
        order.save(update_fields=['customer_data_type', 'work_address', 'user_profile'])
        
        # Создаем договор после успешного обновления
        try:
            contract = OrderService.create_contract_for_order(order)
            if contract:
                logger.info(f"Договор создан для заказа {order.id}")
            else:
                logger.warning(f"Не удалось создать договор для заказа {order.id}")
        except Exception as e:
            logger.error(f"Ошибка создания договора для заказа {order.id}: {e}")
        
        logger.info(f"Тип данных заказчика успешно обновлен для заказа {order.id}")
        
        return True
    
    @staticmethod
    def send_payment_details(payment):
        """Отправить реквизиты для оплаты"""
        try:
            # Здесь будет логика отправки реквизитов
            # Например, отправка email с реквизитами или SMS
            
            payment_details = {
                'payment_id': payment.payment_id,
                'amount': payment.amount,
                'order_id': payment.order.id,
                'bank_details': {
                    'account_number': '12345678901234567890',
                    'bank_name': 'ПАО Сбербанк',
                    'bik': '044525225',
                    'inn': '7707083893',
                    'kpp': '773601001',
                    'recipient': 'ООО РентТул',
                    'purpose': f'Оплата заказа #{payment.order.id}'
                },
                'payment_methods': [
                    {
                        'type': 'bank_transfer',
                        'description': 'Банковский перевод',
                        'instructions': 'Переведите сумму на указанные реквизиты'
                    },
                    {
                        'type': 'card',
                        'description': 'Оплата картой',
                        'instructions': 'Свяжитесь с менеджером для оплаты картой'
                    }
                ]
            }
            
            # TODO: Добавить реальную отправку email/SMS с реквизитами
            logger.info(f"Реквизиты для платежа {payment.payment_id} подготовлены")
            
            return payment_details
            
        except Exception as e:
            logger.error(f"Ошибка подготовки реквизитов для платежа {payment.payment_id}: {e}")
            return None


class DateCalculationService:
    """Сервис для расчета дат аренды"""
    
    @staticmethod
    def calculate_end_date(start_date, rental_days):
        """
        Рассчитать дату окончания аренды
        
        Args:
            start_date: Дата начала аренды
            rental_days: Количество дней аренды (например, 2 дня)
        
        Returns:
            Дата окончания аренды
            
        Пример:
            start_date = 2024-01-26, rental_days = 2
            Период аренды: 26-27 и 27-28 (2 суток)
            end_date = 2024-01-28
        """
        if not start_date or not rental_days or rental_days <= 0:
            return None
            
        # rental_days = количество суток аренды
        # Если rental_days = 2, то end_date = start_date + 2 дня
        end_date = start_date + timedelta(days=rental_days)
        
        logger.debug(f"Расчет end_date: start_date={start_date}, rental_days={rental_days}, end_date={end_date}")
        return end_date
    
    @staticmethod
    def calculate_rental_days(start_date, end_date):
        """
        Рассчитать количество дней аренды на основе дат
        
        Args:
            start_date: Дата начала аренды
            end_date: Дата окончания аренды
        
        Returns:
            Количество дней аренды
            
        Пример:
            start_date = 2024-01-26, end_date = 2024-01-28
            Период аренды: 26-27 и 27-28 (2 суток)
            rental_days = 2
        """
        if not start_date or not end_date:
            return None
            
        if start_date > end_date:
            logger.warning(f"Некорректные даты: start_date={start_date} > end_date={end_date}")
            return None
            
        # Вычисляем разность в днях (фактическое количество суток)
        # Приводим к date если это datetime объекты
        start_date_only = start_date.date() if hasattr(start_date, 'date') else start_date
        end_date_only = end_date.date() if hasattr(end_date, 'date') else end_date
        delta = end_date_only - start_date_only
        rental_days = delta.days
        
        # Минимум 1 день аренды
        rental_days = max(rental_days, 1)
        
        logger.debug(f"Расчет rental_days: start_date={start_date}, end_date={end_date}, rental_days={rental_days}")
        return rental_days
    
    @staticmethod
    def validate_rental_period(start_date, end_date, min_days=1, max_days=365):
        """
        Валидация периода аренды
        
        Args:
            start_date: Дата начала аренды
            end_date: Дата окончания аренды
            min_days: Минимальное количество дней
            max_days: Максимальное количество дней
        
        Returns:
            dict: Результат валидации с ошибками или None
        """
        if not start_date or not end_date:
            return {'error': 'Даты начала и окончания обязательны'}
            
        if start_date >= end_date:
            return {'error': 'Дата начала должна быть раньше даты окончания'}
            
        # Проверяем что даты не в прошлом
        now = timezone.now()
        if start_date.date() < now.date():
            return {'error': 'Дата начала не может быть в прошлом'}
            
        if end_date.date() < now.date():
            return {'error': 'Дата окончания не может быть в прошлом'}
            
        # Проверяем длительность периода
        rental_days = DateCalculationService.calculate_rental_days(start_date, end_date)
        if rental_days < min_days:
            return {'error': f'Минимальный период аренды: {min_days} дней'}
            
        if rental_days > max_days:
            return {'error': f'Максимальный период аренды: {max_days} дней'}
            
        return None
