from celery import shared_task
from django.core.mail import send_mail, EmailMultiAlternatives
from django.contrib.auth import get_user_model
from django.conf import settings
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from .models import Order
import logging

logger = logging.getLogger(__name__)
User = get_user_model()

@shared_task
def send_order_notification(order_id):
    """Отправить уведомление о новом заказе на почту суперпользователей"""
    logger.info(f"Попытка отправить уведомление для заказа {order_id}")
    
    try:
        # Проверяем существование заказа
        order_exists = Order.objects.filter(id=order_id).exists()
        logger.info(f"Заказ {order_id} существует в БД: {order_exists}")
        
        order = Order.objects.get(id=order_id)
        
        # Получаем всех суперпользователей
        superusers = User.objects.filter(is_superuser=True, is_active=True)
        
        if not superusers.exists():
            logger.warning("Нет активных суперпользователей для отправки уведомлений")
            return
        
        # Формируем сообщение
        subject = f"Новый заказ #{order.id}"
        
        message = f"""
Новый заказ #{order.id}

Клиент: {order.get_client_name()}
Email: {order.user.email}
Телефон: {order.user.profile.phone if hasattr(order.user, 'profile') and order.user.profile else 'Не указан'}
Сумма: {order.total_price} ₽
Дата создания: {order.created_at.strftime('%d.%m.%Y %H:%M')}
Статус: {order.get_status_display()}
Способ оплаты: {order.get_payment_method_display()}

Товары:
"""
        
        # Добавляем информацию о платеже, если оплата онлайн
        if order.payment_method == 'online':
            # Получаем первый платеж для заказа
            payment = order.payments.first()
            if payment:
                message += f"\nПроверьте чек платежа №: {payment.payment_id}"
        
        for item in order.items.all():
            message += f"• {item.tool.name} x{item.quantity} - {item.total_price} ₽ ({item.rental_days} дней)\n"
        
        if order.work_address:
            message += f"\nАдрес использования: {order.work_address}"
        
        if order.comment:
            message += f"\nКомментарий: {order.comment}"
        
        # Отправляем email всем суперпользователям
        for superuser in superusers:
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[superuser.email],
                fail_silently=False,
            )
        
        logger.info(f"Уведомления о заказе #{order.id} отправлены {superusers.count()} суперпользователям")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления: {e}")


@shared_task
def send_order_created_notification(order_id):
    """Отправить красивое HTML-уведомление клиенту о создании заказа или готовности к финализации"""
    logger.info(f"Попытка отправить HTML-уведомление для заказа {order_id}")
    
    try:
        # Проверяем существование заказа
        order_exists = Order.objects.filter(id=order_id).exists()
        logger.info(f"Заказ {order_id} существует в БД: {order_exists}")
        
        order = Order.objects.get(id=order_id)
        
        # Проверяем, не отправляли ли мы уже уведомление для этого этапа
        notification_key = f"order_notification_{order.id}_{order.checkout_step}"
        
        # Определяем тип уведомления в зависимости от checkout_step
        if order.checkout_step == 'finished':
            subject = f"Заказ #{order.id} ожидает проверки менеджера 📋"
            template_context = 'order_finalized'
            notification_type = 'finalized'
        elif order.checkout_step == 'customer_data':
            subject = f"Заказ #{order.id} готов к финализации! 📋"
            template_context = 'order_created'
            notification_type = 'customer_data'
        elif order.checkout_step == 'draft':
            subject = f"Заказ #{order.id} создан! 📋"
            template_context = 'order_created'
            notification_type = 'draft'
        else:
            logger.warning(f"Неизвестный checkout_step {order.checkout_step} для заказа {order.id}")
            return
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(f'order/email/{template_context}.html', {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"HTML-уведомление '{notification_type}' для заказа #{order.id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки HTML-уведомления: {e}")


@shared_task
def update_order_status(order_id, new_status):
    """Обновить статус заказа"""
    logger.info(f"Попытка обновить статус заказа {order_id} на {new_status}")
    
    try:
        # Проверяем существование заказа
        order_exists = Order.objects.filter(id=order_id).exists()
        logger.info(f"Заказ {order_id} существует в БД: {order_exists}")
        
        order = Order.objects.get(id=order_id)
        order.status = new_status
        order.save()
        
        # Отправить уведомление клиенту
        # Временно отключаем для диагностики
        # send_client_notification(order, new_status)
        logger.info(f"Статус заказа {order_id} обновлен на {new_status}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка обновления статуса заказа {order_id}: {e}")


@shared_task
def send_order_confirmation_notification(order_id):
    """Отправить уведомление о подтверждении заказа (статус PAID)"""
    logger.info(f"Отправка уведомления о подтверждении заказа {order_id}")
    
    try:
        order = Order.objects.get(id=order_id)
        
        # Определяем тип уведомления в зависимости от способа оплаты
        if order.payment_method == 'cash':
            subject = f"💳 Заказ #{order.id} готов к оплате наличными"
            template_name = 'order/email/order_cash_payment.html'
        else:
            subject = f"🎉 Заказ #{order.id} подтвержден и готов к выдаче!"
            template_name = 'order/email/order_confirmed.html'
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(template_name, {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"Уведомление для заказа #{order.id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления: {e}")


@shared_task
def send_rental_ending_notification(order_id):
    """Отправить уведомление о завершении срока аренды"""
    logger.info(f"Отправка уведомления о завершении срока аренды для заказа {order_id}")
    
    try:
        order = Order.objects.get(id=order_id)
        
        subject = f"⚠️ Срок аренды заказа #{order.id} заканчивается"
        template_name = 'order/email/rental_ending.html'
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(template_name, {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"Уведомление о завершении срока аренды для заказа #{order.id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления о завершении срока аренды: {e}")


@shared_task
def send_order_completed_notification(order_id):
    """Отправить уведомление о завершении заказа"""
    logger.info(f"Отправка уведомления о завершении заказа {order_id}")
    
    try:
        order = Order.objects.get(id=order_id)
        
        subject = f" Заказ #{order.id} завершен! Спасибо, что выбрали нас!"
        template_name = 'order/email/order_completed.html'
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(template_name, {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"Уведомление о завершении заказа #{order.id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления о завершении заказа: {e}")


@shared_task
def check_rental_end_dates():
    """Проверить заказы, у которых заканчивается срок аренды (запускается ежедневно)"""
    logger.info("Запуск проверки заказов с заканчивающимся сроком аренды")
    
    try:
        from django.utils import timezone
        from datetime import timedelta
        
        today = timezone.now().date()
        tomorrow = today + timedelta(days=1)
        
        # Находим заказы, у которых завтра заканчивается аренда
        ending_rentals = Order.objects.filter(
            status__in=[Order.Status.ACTIVE, Order.Status.PAID],
            order_type=Order.OrderType.RENTAL,
            end_date__date=tomorrow,
            items__end_date__date=tomorrow
        ).distinct()
        
        logger.info(f"Найдено {ending_rentals.count()} заказов с заканчивающимся сроком аренды")
        
        for order in ending_rentals:
            # Отправляем уведомление о завершении срока аренды
            send_rental_ending_notification.delay(order.id)
            logger.info(f"Отправлено уведомление о завершении срока аренды для заказа #{order.id}")
        
        return {
            'status': 'success',
            'message': f'Проверка завершена. Обработано заказов: {ending_rentals.count()}',
            'processed_orders': ending_rentals.count()
        }
        
    except Exception as e:
        logger.error(f"Ошибка проверки заказов с заканчивающимся сроком аренды: {e}")
        return {
            'status': 'error',
            'message': str(e)
        }


@shared_task
def auto_complete_expired_rentals():
    """Автоматически завершить заказы с истекшим сроком аренды (запускается ежедневно)"""
    logger.info("Запуск автоматического завершения истекших заказов аренды")
    
    try:
        from django.utils import timezone
        
        today = timezone.now().date()
        
        # Находим заказы с истекшим сроком аренды
        expired_rentals = Order.objects.filter(
            status__in=[Order.Status.ACTIVE, Order.Status.PAID],
            order_type=Order.OrderType.RENTAL,
            end_date__date__lt=today,
            items__end_date__date__lt=today
        ).distinct()
        
        logger.info(f"Найдено {expired_rentals.count()} заказов с истекшим сроком аренды")
        
        completed_count = 0
        for order in expired_rentals:
            try:
                # Меняем статус на завершенный
                order.status = Order.Status.COMPLETED
                order.save(update_fields=['status'])
                
                # Отправляем уведомление о завершении заказа
                send_order_completed_notification.delay(order.id)
                
                completed_count += 1
                logger.info(f"Заказ #{order.id} автоматически завершен после истечения срока аренды")
                
            except Exception as e:
                logger.error(f"Ошибка завершения заказа #{order.id}: {e}")
        
        return {
            'status': 'success',
            'message': f'Автоматическое завершение завершено. Обработано заказов: {completed_count}',
            'completed_orders': completed_count
        }
        
    except Exception as e:
        logger.error(f"Ошибка автоматического завершения истекших заказов: {e}")
        return {
            'status': 'error',
            'message': str(e)
        }


@shared_task
def send_order_verification_notification(order_id):
    """Отправить уведомление о том, что заказ отправлен на проверку (статус WAITING_CONFIRM)"""
    logger.info(f"=== ЗАДАЧА send_order_verification_notification ЗАПУЩЕНА ===")
    logger.info(f"Отправка уведомления о том, что заказ {order_id} отправлен на проверку")
    
    try:
        order = Order.objects.get(id=order_id)
        logger.info(f"Заказ {order_id} найден в БД, статус: {order.status}")
        
        subject = f"📋 Заказ #{order.id} отправлен на проверку менеджера"
        template_name = 'order/email/order_finalized.html'
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(template_name, {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"Уведомление о проверке заказа {order_id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления о проверке заказа {order_id}: {e}")
    finally:
        logger.info(f"=== ЗАДАЧА send_order_verification_notification ЗАВЕРШЕНА ===")


@shared_task
def send_order_cash_payment_notification(order_id):
    """Отправить уведомление о том, что заказ готов к оплате наличными (статус WAITING_PAYMENT)"""
    logger.info(f"Отправка уведомления о том, что заказ {order_id} готов к оплате наличными")
    
    try:
        order = Order.objects.get(id=order_id)
        
        subject = f"💳 Заказ #{order.id} готов к оплате наличными"
        template_name = 'order/email/order_cash_payment.html'
        
        # Рендерим HTML-шаблон
        html_message = render_to_string(template_name, {
            'order': order,
            'default_from_email': settings.DEFAULT_FROM_EMAIL,
        })
        
        text_message = strip_tags(html_message)
        email = EmailMultiAlternatives(
            subject=subject,
            body=text_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[order.user.email]
        )
        email.attach_alternative(html_message, "text/html")
        email.send()
        
        logger.info(f"Уведомление о наличной оплате заказа {order_id} отправлено клиенту {order.user.email}")
        
    except Order.DoesNotExist:
        logger.error(f"Заказ {order_id} не найден")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления о наличной оплате заказа {order_id}: {e}")

