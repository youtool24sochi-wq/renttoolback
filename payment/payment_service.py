import logging
from .models import Payment

logger = logging.getLogger(__name__)


class PaymentService:
    """Сервис для работы с платежами"""
    
    @staticmethod
    def create_payment_for_order(order, user=None):
        """Создать платеж для заказа"""
        if user is None:
            user = order.user
        
        # Проверяем, что у заказа еще нет платежа
        existing_payment = order.payments.first()
        if existing_payment:
            logger.warning(f"Платеж уже существует для заказа {order.id}: {existing_payment.payment_id}")
            return existing_payment
        
        payment = Payment.objects.create(
            order=order,
            user=user,
            amount=order.total_price,
            payment_method=order.payment_method,
            status=Payment.Status.PENDING,
            description=f"Оплата заказа #{order.id}"
        )
        
        logger.info(f"Создан платеж {payment.payment_id} для заказа {order.id}")
        return payment
    
    @staticmethod
    def sync_order_status(order):
        """Синхронизировать статус заказа на основе платежей"""
        from order.models import Order
        
        # Получаем все платежи заказа
        payments = order.payments.all()
        
        if not payments.exists():
            # Если нет платежей, статус "Ожидание оплаты"
            if order.status != Order.Status.WAITING_PAYMENT:
                order.status = Order.Status.WAITING_PAYMENT
                order.save(update_fields=['status'])
                logger.info(f"Статус заказа {order.id} изменен на WAITING_PAYMENT")
        else:
            # Проверяем статус платежей
            latest_payment = payments.order_by('-created_at').first()
            
            if latest_payment.status == Payment.Status.COMPLETED:
                # Платеж завершен - заказ оплачен
                if order.status != Order.Status.PAID:
                    order.status = Order.Status.PAID
                    order.save(update_fields=['status'])
                    logger.info(f"Статус заказа {order.id} изменен на PAID")
            elif latest_payment.status == Payment.Status.PENDING:
                # Платеж в ожидании - проверяем способ оплаты
                if order.payment_method == 'cash':
                    # Для наличных - ожидание оплаты
                    if order.status != Order.Status.WAITING_PAYMENT:
                        order.status = Order.Status.WAITING_PAYMENT
                        order.save(update_fields=['status'])
                        logger.info(f"Статус заказа {order.id} изменен на WAITING_PAYMENT (наличные)")
                else:
                    # Для безналичных - остается на проверке
                    if order.status != Order.Status.WAITING_CONFIRM:
                        order.status = Order.Status.WAITING_CONFIRM
                        order.save(update_fields=['status'])
                        logger.info(f"Статус заказа {order.id} изменен на WAITING_CONFIRM (безналичные)")
            elif latest_payment.status == Payment.Status.PENDING_VERIFICATION:
                # Платеж ожидает проверки чека - заказ на проверке
                if order.status != Order.Status.WAITING_CONFIRM:
                    order.status = Order.Status.WAITING_CONFIRM
                    order.save(update_fields=['status'])
                    logger.info(f"Статус заказа {order.id} изменен на WAITING_CONFIRM (проверка чека)")
            elif latest_payment.status == Payment.Status.FAILED:
                # Платеж неудачен - заказ в ожидании
                if order.status != Order.Status.PENDING:
                    order.status = Order.Status.PENDING
                    order.save(update_fields=['status'])
                    logger.info(f"Статус заказа {order.id} изменен на PENDING (платеж неудачен)")
            elif latest_payment.status == Payment.Status.CANCELLED:
                # Платеж отменен - заказ отменен
                if order.status != Order.Status.CANCELED:
                    order.status = Order.Status.CANCELED
                    order.save(update_fields=['status'])
                    logger.info(f"Статус заказа {order.id} изменен на CANCELED (платеж отменен)")
