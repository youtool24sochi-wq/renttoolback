from django.core.management.base import BaseCommand
from account.tasks import cleanup_expired_tokens
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Очистка истекших токенов'

    def handle(self, *args, **options):
        self.stdout.write('🧹 Начинаем очистку истекших токенов...')
        
        try:
            # Вызываем задачу напрямую
            result = cleanup_expired_tokens()
            self.stdout.write(
                self.style.SUCCESS(f'✅ Очистка завершена: {result}')
            )
        except Exception as e:
            logger.error(f"Ошибка очистки токенов: {e}")
            self.stdout.write(
                self.style.ERROR(f'❌ Ошибка: {e}')
            )
