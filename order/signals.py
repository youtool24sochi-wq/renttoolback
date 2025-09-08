from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.core.cache import cache
from .models import Order
from .tasks import send_order_confirmation_notification, send_order_completed_notification, send_order_created_notification, send_order_verification_notification, send_order_cash_payment_notification
import logging

logger = logging.getLogger(__name__)

def _should_send_notification(order_id, notification_type):
    """Проверяет, нужно ли отправлять уведомление (защита от дублирования)"""
    try:
        cache_key = f"notification_sent_{order_id}_{notification_type}"
        
        # Проверяем, не отправляли ли мы уже это уведомление в последние 5 минут
        if cache.get(cache_key):
            logger.info(f"DEBUG: Уведомление {notification_type} для заказа {order_id} уже отправлялось недавно")
            return False
        
        # Устанавливаем блокировку на 5 минут
        cache.set(cache_key, True, timeout=300)
        return True
    except Exception as e:
        # Если кэш недоступен, разрешаем отправку (fallback)
        logger.warning(f"Кэш недоступен для уведомления {notification_type} заказа {order_id}: {e}")
        return True

@receiver(pre_save, sender=Order)
def store_old_status(sender, instance, **kwargs):
    """Сохраняем старый статус перед изменением"""
    if instance.pk and not instance._state.adding:
        try:
            old_instance = Order.objects.get(pk=instance.pk)
            instance._old_status = old_instance.status
            logger.info(f"DEBUG: pre_save для заказа {instance.pk}, сохраняем старый статус: {old_instance.status}")
        except Order.DoesNotExist:
            logger.warning(f"DEBUG: pre_save для заказа {instance.pk}, заказ не найден в БД")
            pass

@receiver(post_save, sender=Order)
def order_status_changed(sender, instance, created, **kwargs):
    """Отправка уведомлений при изменении статуса заказа"""
    
    # Если это новый заказ, не отправляем уведомления
    if created:
        return
    
    try:
        # Проверяем, изменился ли статус
        if hasattr(instance, '_old_status') and instance._old_status != instance.status:
            new_status = instance.status
            
            # Отправляем уведомление в зависимости от нового статуса
            if new_status == Order.Status.PAID:
                send_order_confirmation_notification.delay(instance.id)
            elif new_status == Order.Status.WAITING_PAYMENT:
                send_order_cash_payment_notification.delay(instance.id)
            elif new_status == Order.Status.WAITING_CONFIRM:
                send_order_verification_notification.delay(instance.id)
            elif new_status == Order.Status.COMPLETED:
                send_order_completed_notification.delay(instance.id)
                
    except Exception as e:
        logger.error(f"Ошибка в сигнале order_status_changed: {e}")

@receiver(post_save, sender=Order)
def order_created_notification(sender, instance, created, **kwargs):
    """Отправка уведомлений при создании нового заказа"""
    
    if created:
        try:
            # Отправляем уведомление о создании заказа только если это черновик
            # Если заказ сразу в финальном статусе, уведомление отправит order_status_changed
            if instance.status == Order.Status.DRAFT:
                send_order_created_notification.delay(instance.id)
        except Exception as e:
            logger.error(f"Ошибка отправки уведомления о создании заказа {instance.id}: {e}")

