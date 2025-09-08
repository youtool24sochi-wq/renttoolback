from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from .models import Tool
from services.price_service import PriceCalculationService
import logging

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Tool)
def update_tool_final_price_on_save(sender, instance, created, **kwargs):
    """
    Автоматически обновлять финальную цену инструмента при сохранении
    
    Срабатывает при:
    - Создании нового инструмента
    - Изменении price_per_day или discount
    """
    try:
        # Обновляем финальную цену через сервис
        PriceCalculationService.update_tool_final_price(instance)
        
        # Если цена изменилась и это не новый инструмент, сохраняем изменения
        if not created and instance.pk:
            # Проверяем, нужно ли сохранить изменения
            from django.db import transaction
            with transaction.atomic():
                # Получаем актуальную версию из БД
                db_tool = Tool.objects.get(pk=instance.pk)
                if db_tool.final_price != instance.final_price:
                    # Сохраняем только если цена действительно изменилась
                    instance.save(update_fields=['final_price'])
                    logger.info(f"Tool {instance.tool_id}: final_price auto-saved as {instance.final_price}")
                    
    except Exception as e:
        logger.error(f"Error in update_tool_final_price_on_save for tool {instance.tool_id}: {e}")


@receiver(post_save, sender=Tool)
def update_tool_status_on_save(sender, instance, created, **kwargs):
    """
    Обновлять статус доступности инструмента при изменении stock_quantity
    """
    if created:
        return
        
    try:
        # Проверяем, изменилось ли количество на складе
        old_instance = Tool.objects.get(pk=instance.pk)
        old_stock = old_instance.stock_quantity
        
        if instance.stock_quantity != old_stock:
            # Автоматически обновляем статус
            if instance.stock_quantity > 0 and instance.status == Tool.Status.UNAVAILABLE:
                instance.status = Tool.Status.AVAILABLE
                instance.save(update_fields=['status'])
                logger.info(f"Tool {instance.tool_id}: status auto-updated to AVAILABLE (stock: {instance.stock_quantity})")
            elif instance.stock_quantity == 0 and instance.status == Tool.Status.AVAILABLE:
                instance.status = Tool.Status.UNAVAILABLE
                instance.save(update_fields=['status'])
                logger.info(f"Tool {instance.tool_id}: status auto-updated to UNAVAILABLE (stock: {instance.stock_quantity})")
                
    except Tool.DoesNotExist:
        # Инструмент еще не сохранен в БД
        pass
    except Exception as e:
        logger.error(f"Error updating tool status for tool {instance.tool_id}: {e}")


@receiver(post_delete, sender=Tool)
def cleanup_tool_data_on_delete(sender, instance, **kwargs):
    """
    Очистка связанных данных при удалении инструмента
    """
    try:
        logger.info(f"Tool {instance.tool_id} deleted, cleaning up related data")
        
        # Здесь можно добавить логику очистки связанных данных
        # Например, удаление изображений, отзывов и т.д.
        
    except Exception as e:
        logger.error(f"Error cleaning up data for deleted tool {instance.tool_id}: {e}")
