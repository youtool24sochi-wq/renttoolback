from django.core.management.base import BaseCommand
from services.price_service import PriceCalculationService
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Обновить финальные цены для всех инструментов'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Показать что будет изменено без сохранения',
        )
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Подробный вывод',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        verbose = options['verbose']
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING('Режим DRY RUN - изменения не будут сохранены')
            )
        
        self.stdout.write('Начинаю обновление финальных цен инструментов...')
        
        try:
            if dry_run:
                # В режиме dry-run просто показываем что будет изменено
                from tool.models import Tool
                updated_count = 0
                
                for tool in Tool.objects.all():
                    old_final_price = tool.final_price
                    new_final_price = PriceCalculationService.calculate_final_price(
                        tool.price_per_day, 
                        tool.discount
                    )
                    
                    if old_final_price != new_final_price:
                        updated_count += 1
                        if verbose:
                            self.stdout.write(
                                f'Tool {tool.tool_id} ({tool.name}): '
                                f'{old_final_price} → {new_final_price} '
                                f'(base: {tool.price_per_day}, discount: {tool.discount}%)'
                            )
                
                self.stdout.write(
                    self.style.SUCCESS(
                        f'DRY RUN завершен. Будет обновлено {updated_count} инструментов.'
                    )
                )
            else:
                # Реальное обновление
                updated_count = PriceCalculationService.bulk_update_tools_final_price()
                
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Обновление завершено! Обновлено {updated_count} инструментов.'
                    )
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Ошибка при обновлении цен: {e}')
            )
            logger.error(f"Error in update_tool_prices command: {e}")
