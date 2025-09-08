from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from account.services import TokenService
import logging

User = get_user_model()
logger = logging.getLogger('account.commands')

class Command(BaseCommand):
    help = 'Создать JWT токен для пользователя'
    
    def add_arguments(self, parser):
        parser.add_argument('username', type=str, help='Имя пользователя')
        parser.add_argument('--days', type=int, default=1, help='Срок действия токена в днях')
    
    def handle(self, *args, **options):
        username = options['username']
        days = options['days']
        
        try:
            user = User.objects.get(username=username)
            
            # Генерируем токены
            tokens = TokenService.generate_tokens(user)
            
            self.stdout.write(
                self.style.SUCCESS(f'Токен создан для пользователя {username}')
            )
            self.stdout.write(f'Access Token: {tokens["access"]}')
            self.stdout.write(f'Refresh Token: {tokens["refresh"]}')
            self.stdout.write(f'Email Verified: {tokens["email_verified"]}')
            
        except User.DoesNotExist:
            self.stdout.write(
                self.style.ERROR(f'Пользователь {username} не найден')
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Ошибка: {e}')
            ) 