from django.core.management.base import BaseCommand
from analytics.tasks import update_analytics_cache
import logging

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Обновление кэша аналитики'

    def handle(self, *args, **options):
        self.stdout.write('📊 Обновляем кэш аналитики...')
        
        try:
            # Вызываем задачу напрямую
            result = update_analytics_cache()
            self.stdout.write(
                self.style.SUCCESS(f'✅ Кэш обновлен: {result}')
            )
        except Exception as e:
            logger.error(f"Ошибка обновления кэша: {e}")
            self.stdout.write(
                self.style.ERROR(f'❌ Ошибка: {e}')
            )
