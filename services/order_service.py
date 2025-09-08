from order.models import Order, OrderStatusLog
from django.utils import timezone
import logging

logger = logging.getLogger(__name__)

class OrderService:
    """Сервис для работы с заказами"""
    
    @staticmethod
    def change_order_status(order, new_status, changed_by, comment=""):
        """Изменить статус заказа"""
        try:
            old_status = order.status
            order.status = new_status
            order.save()
            
            # Логировать изменение статуса
            OrderStatusLog.objects.create(
                order=order,
                old_status=old_status,
                new_status=new_status,
                changed_by=changed_by,
                comment=comment
            )
            
            logger.info(f"Статус заказа #{order.id} изменен с {old_status} на {new_status}")
            return True, f"Статус заказа #{order.id} изменен с {old_status} на {new_status}"
        except Exception as e:
            logger.error(f"Ошибка изменения статуса заказа #{order.id}: {e}")
            return False, f"Ошибка изменения статуса: {e}"
    
    @staticmethod
    def get_order_status_logs(order):
        """Получить историю изменений статуса заказа"""
        try:
            return OrderStatusLog.objects.filter(order=order).order_by('-changed_at')
        except Exception as e:
            logger.error(f"Ошибка получения логов статуса заказа #{order.id}: {e}")
            return []
    
    @staticmethod
    def get_order_by_id(order_id):
        """Получить заказ по ID"""
        try:
            return Order.objects.get(id=order_id)
        except Order.DoesNotExist:
            logger.error(f"Заказ #{order_id} не найден")
            return None 