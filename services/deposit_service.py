from payment.models import Deposit
from django.contrib.auth import get_user_model

User = get_user_model()


class DepositService:
    @staticmethod
    def get_user_balance(user):
        """Получить текущий баланс пользователя"""
        last_operation = Deposit.objects.filter(user=user).order_by('-created_at').first()
        return last_operation.balance_after if last_operation else 0
    
    @staticmethod
    def add_operation(user, amount, operation_type, description="", order=None, payment=None, created_by=None):
        """Добавить операцию с депозитом"""
        current_balance = DepositService.get_user_balance(user)
        new_balance = current_balance + amount
        
        return Deposit.objects.create(
            user=user,
            amount=amount,
            balance_after=new_balance,
            operation_type=operation_type,
            description=description,
            related_order=order,
            related_payment=payment,
            created_by=created_by
        )
    
    @staticmethod
    def get_user_deposits(user, limit=10):
        """Получить последние операции пользователя"""
        return Deposit.objects.filter(user=user).order_by('-created_at')[:limit]
    
    @staticmethod
    def get_all_users_with_deposits():
        """Получить всех пользователей с депозитами"""
        users_with_deposits = []
        for user in User.objects.all():
            balance = DepositService.get_user_balance(user)
            if balance > 0:
                last_operation = Deposit.objects.filter(user=user).order_by('-created_at').first()
                users_with_deposits.append({
                    'user': user,
                    'balance': balance,
                    'last_operation': last_operation.created_at if last_operation else None
                })
        return users_with_deposits 