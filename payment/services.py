from django.utils import timezone
from .models import Payment, Deposit


class PaymentService:
    """Сервис для работы с платежами"""
    
    @staticmethod
    def create_payment(order, amount, payment_method, user=None):
        """Создание платежа"""
        if user is None:
            user = order.user
        
        return Payment.objects.create(
            order=order,
            user=user,
            amount=amount,
            payment_method=payment_method,
            status=Payment.Status.PENDING
        )
    
    @staticmethod
    def complete_payment(payment, transaction_id=None):
        """Завершение платежа"""
        payment.status = Payment.Status.COMPLETED
        payment.completed_at = timezone.now()
        if transaction_id:
            payment.transaction_id = transaction_id
        payment.save()
        return payment
    
    @staticmethod
    def fail_payment(payment, description=""):
        """Ошибка платежа"""
        payment.status = Payment.Status.FAILED
        payment.description = description
        payment.save()
        return payment


class DepositService:
    """Сервис для работы с депозитами"""
    
    @staticmethod
    def get_user_balance(user):
        """Получить текущий баланс пользователя"""
        return Deposit.get_user_balance(user)
    
    @staticmethod
    def add_deposit(user, amount, description="", created_by=None):
        """Пополнение депозита"""
        return Deposit.add_operation(
            user=user,
            amount=amount,
            operation_type=Deposit.OperationType.DEPOSIT,
            description=description,
            created_by=created_by
        )
    
    @staticmethod
    def withdraw_deposit(user, amount, description="", created_by=None):
        """Списание с депозита"""
        current_balance = Deposit.get_user_balance(user)
        if current_balance < amount:
            raise ValueError("Недостаточно средств на депозите")
        
        return Deposit.add_operation(
            user=user,
            amount=-amount,
            operation_type=Deposit.OperationType.WITHDRAWAL,
            description=description,
            created_by=created_by
        )
    
    @staticmethod
    def pay_from_deposit(user, amount, order=None, payment=None, created_by=None):
        """Оплата аренды с депозита"""
        current_balance = Deposit.get_user_balance(user)
        if current_balance < amount:
            raise ValueError("Недостаточно средств на депозите")
        
        return Deposit.add_operation(
            user=user,
            amount=-amount,
            operation_type=Deposit.OperationType.RENTAL_PAYMENT,
            description=f"Оплата аренды",
            order=order,
            payment=payment,
            created_by=created_by
        )
    
    @staticmethod
    def refund_deposit(user, amount, order=None, created_by=None):
        """Возврат на депозит"""
        return Deposit.add_operation(
            user=user,
            amount=amount,
            operation_type=Deposit.OperationType.REFUND,
            description="Возврат средств",
            order=order,
            created_by=created_by
        )
    
    @staticmethod
    def get_user_deposit_history(user, limit=10):
        """Получить историю операций с депозитом"""
        return Deposit.objects.filter(user=user).order_by('-created_at')[:limit] 