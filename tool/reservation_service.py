import logging
from django.utils import timezone
from .models import Tool
from order.models import OrderItem

logger = logging.getLogger(__name__)


class ToolReservationService:
    """Сервис для управления бронированием инструментов"""
    
    # Статусы заказов, при которых инструмент считается забронированным
    # ВАЖНО: Инструменты бронируются только после оплаты заказа
    # Статус 'pending' (ожидание оплаты) НЕ бронирует инструмент
    RESERVED_ORDER_STATUSES = [
        'paid',             # Оплачен
        'active'            # В работе
    ]
    
    @staticmethod
    def get_tool_reservation_status(tool, start_date, end_date):
        """Получить статус бронирования инструмента на период"""
        try:
            # Получаем все заказы на этот период через OrderItem
            rented_items = OrderItem.objects.filter(
                tool=tool,
                start_date__lt=end_date,
                end_date__gt=start_date,
                order__order_type='rental',
                order__status__in=ToolReservationService.RESERVED_ORDER_STATUSES
            ).select_related('order')
            
            # Считаем общее количество забронированных единиц
            reserved_quantity = sum(item.quantity for item in rented_items)
            available_quantity = max(0, tool.stock_quantity - reserved_quantity)
            
            logger.info(f"Инструмент {tool.tool_id}: забронировано {reserved_quantity} из {tool.stock_quantity} единиц на период {start_date} - {end_date}")
            
            return {
                'available': available_quantity > 0,
                'available_quantity': available_quantity,
                'reserved_quantity': reserved_quantity,
                'total_quantity': tool.stock_quantity
            }
            
        except Exception as e:
            logger.error(f"Ошибка получения статуса бронирования инструмента {tool.tool_id}: {e}")
            return None
    
    @staticmethod
    def update_tool_status(tool):
        """Обновить статус инструмента на основе текущих бронирований"""
        try:
            # Получаем количество забронированных единиц через OrderItem
            rented_items = OrderItem.objects.filter(
                tool=tool,
                order__order_type='rental',
                order__status__in=ToolReservationService.RESERVED_ORDER_STATUSES
            ).select_related('order')
            
            reserved_quantity = sum(item.quantity for item in rented_items)
            
            # Определяем новый статус
            new_status = Tool.Status.UNAVAILABLE if reserved_quantity >= tool.stock_quantity else Tool.Status.AVAILABLE
            
            # Обновляем только если статус изменился
            if tool.status != new_status:
                tool.status = new_status
                tool.save(update_fields=['status'])
                logger.info(f"Статус инструмента {tool.tool_id} изменен на {new_status}")
            
            return new_status
            
        except Exception as e:
            logger.error(f"Ошибка обновления статуса инструмента {tool.tool_id}: {e}")
            return tool.status