from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator
from encrypted_model_fields.fields import EncryptedCharField
from django.db.models.signals import post_save
from django.dispatch import receiver
import logging


logger = logging.getLogger(__name__)

class Payment(models.Model):
    class PaymentMethod(models.TextChoices):
        CARD = 'card', 'Банковская карта'
        CASH = 'cash', 'Наличные'
        ONLINE = 'online', 'Онлайн'
        DEPOSIT = 'deposit', 'Депозит'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Ожидает оплаты'
        PENDING_VERIFICATION = 'pending_verification', 'Ожидает проверки чека'
        COMPLETED = 'completed', 'Оплачен'
        FAILED = 'failed', 'Ошибка'
        CANCELLED = 'cancelled', 'Отменен'

    payment_id = models.AutoField(primary_key=True)
    order = models.ForeignKey('order.Order', on_delete=models.CASCADE, related_name='payments', verbose_name='Заказ')
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='payments', verbose_name='Пользователь')
    amount = models.DecimalField('Сумма', max_digits=10, decimal_places=0, validators=[MinValueValidator(0)])
    payment_method = models.CharField('Способ оплаты', max_length=20, choices=PaymentMethod.choices)
    status = models.CharField('Статус', max_length=20, choices=Status.choices, default=Status.PENDING)
    transaction_id = EncryptedCharField('ID транзакции', max_length=100, blank=True)
    description = models.TextField('Описание', blank=True)
    receipt_upload = models.FileField('Чек об оплате', upload_to='receipts/', blank=True, null=True)
    created_at = models.DateTimeField('Создано', default=timezone.now)
    completed_at = models.DateTimeField('Оплачено', null=True, blank=True)

    class Meta:
        verbose_name = 'Платеж'
        verbose_name_plural = 'Платежи'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['user', 'status']),
            models.Index(fields=['payment_method', 'status']),
            models.Index(fields=['order', 'status']),
        ]

    def __str__(self):
        return f"Платеж #{self.payment_id} - {self.amount} ₽"


class Deposit(models.Model):
    """Депозиты клиентов"""
    class OperationType(models.TextChoices):
        DEPOSIT = 'deposit', 'Пополнение'
        WITHDRAWAL = 'withdrawal', 'Списание'
        RENTAL_PAYMENT = 'rental_payment', 'Оплата аренды'
        REFUND = 'refund', 'Возврат'

    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='deposits', verbose_name='Пользователь')
    amount = models.DecimalField('Сумма операции', max_digits=10, decimal_places=0)
    balance_after = models.DecimalField('Баланс после операции', max_digits=10, decimal_places=0)
    operation_type = models.CharField('Тип операции', max_length=20, choices=OperationType.choices)
    description = models.TextField('Описание операции', blank=True)
    related_order = models.ForeignKey('order.Order', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Связанный заказ')
    related_payment = models.ForeignKey(Payment, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Связанный платеж')
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='deposit_operations', verbose_name='Создано пользователем')

    class Meta:
        verbose_name = 'Операция с депозитом'
        verbose_name_plural = 'Операции с депозитами'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['operation_type', 'created_at']),
            models.Index(fields=['created_by', 'created_at']),
        ]

    def __str__(self):
        return f"{self.get_operation_type_display()} {self.user.username} - {self.amount} ₽"

    @classmethod
    def get_user_balance(cls, user):
        """Получить текущий баланс пользователя"""
        last_operation = cls.objects.filter(user=user).order_by('-created_at').first()
        return last_operation.balance_after if last_operation else 0

    @classmethod
    def add_operation(cls, user, amount, operation_type, description="", order=None, payment=None, created_by=None):
        """Добавить операцию с депозитом"""
        current_balance = cls.get_user_balance(user)
        new_balance = current_balance + amount
        
        return cls.objects.create(
            user=user,
            amount=amount,
            balance_after=new_balance,
            operation_type=operation_type,
            description=description,
            related_order=order,
            related_payment=payment,
            created_by=created_by
        )


# Сигналы для автоматической синхронизации статусо



@receiver(post_save, sender=Payment)
def sync_order_status_on_payment_change(sender, instance, created, **kwargs):
    """Автоматически синхронизировать статус заказа при изменении платежа"""
    if created:
        return  # Пропускаем новые платежи
    
    try:
        from payment.payment_service import PaymentService
        PaymentService.sync_order_status(instance.order)
        logger.info(f"Статус заказа {instance.order.id} синхронизирован после изменения платежа {instance.payment_id}")
    except Exception as e:
        logger.error(f"Ошибка синхронизации статуса заказа {instance.order.id}: {e}")
