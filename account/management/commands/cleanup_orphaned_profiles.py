from django.core.management.base import BaseCommand
from account.models import UserProfile
from django.contrib.auth import get_user_model
import logging

User = get_user_model()
logger = logging.getLogger('account.management')

class Command(BaseCommand):
    help = 'Очистка профилей пользователей без связанных пользователей'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Показать что будет удалено без выполнения',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        
        # Находим профили без пользователей
        orphaned_profiles = UserProfile.objects.filter(user__isnull=True)
        
        if dry_run:
            self.stdout.write(f"Найдено {orphaned_profiles.count()} профилей без пользователей:")
            for profile in orphaned_profiles:
                self.stdout.write(f"  - ID: {profile.id}, Email: {profile.user.email}, Phone: {profile.phone}")
        else:
            count = orphaned_profiles.count()
            orphaned_profiles.delete()
            self.stdout.write(
                self.style.SUCCESS(f"Удалено {count} профилей без пользователей")
            )
            logger.info(f"Очищено {count} профилей без пользователей") 