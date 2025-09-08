from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.conf import settings
from account.models import UserProfile
from account.serializers import normalize_phone
from cryptography.fernet import Fernet

class Command(BaseCommand):
    help = 'Исправляет все проблемы с профилями пользователей и телефонами'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Показать что будет сделано, но не выполнять изменения',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Принудительно исправить поврежденные телефоны',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        force = options['force']
        
        if dry_run:
            self.stdout.write(self.style.WARNING('🔍 РЕЖИМ ПРЕДВАРИТЕЛЬНОГО ПРОСМОТРА (изменения НЕ будут сохранены)'))
        
        self.stdout.write('🚀 Начинаем исправление профилей пользователей...\n')
        
        # Статистика
        stats = {
            'users_without_profiles': 0,
            'profiles_created': 0,
            'phones_fixed': 0,
            'phones_normalized': 0,
            'errors': 0
        }
        
        # 1. Исправляем пользователей без профилей
        self.stdout.write('1️⃣ Проверяем пользователей без профилей...')
        all_users = User.objects.all()
        
        for user in all_users:
            try:
                profile = user.profile
                self.stdout.write(f'   ✅ {user.username} (ID: {user.id}) - профиль OK')
            except UserProfile.DoesNotExist:
                stats['users_without_profiles'] += 1
                self.stdout.write(f'   ❌ {user.username} (ID: {user.id}) - НЕТ профиля')
                
                if not dry_run:
                    try:
                        # Создаем профиль с минимальными данными
                        profile = UserProfile.objects.create(
                            user=user,
                            first_name=user.first_name or '',
                            last_name=user.last_name or '',
                            middle_name='',
                            email_verified=False
                        )
                        stats['profiles_created'] += 1
                        self.stdout.write(f'      ✅ Профиль создан')
                    except Exception as e:
                        stats['errors'] += 1
                        self.stdout.write(f'      ❌ Ошибка создания профиля: {e}')
        
        # 2. Исправляем зашифрованные/поврежденные телефоны
        self.stdout.write(f'\n2️⃣ Проверяем телефоны...')
        
        # Инициализируем шифровальщик для попытки расшифровки
        fernet = None
        try:
            key = settings.FIELD_ENCRYPTION_KEY
            if isinstance(key, str):
                key = key.encode()
            fernet = Fernet(key)
            self.stdout.write(f'   ✅ Шифровальщик инициализирован')
        except Exception as e:
            self.stdout.write(f'   ⚠️  Шифровальщик недоступен: {e}')
        
        profiles_with_phones = UserProfile.objects.exclude(phone__isnull=True).exclude(phone='')
        
        for profile in profiles_with_phones:
            current_phone = profile.phone
            username = profile.user.username
            user_id = profile.user.id
            
            # Проверяем, выглядит ли как зашифрованная строка
            if current_phone and len(current_phone) > 15 and current_phone.startswith('gAAAAA'):
                self.stdout.write(f'   🔐 {username} (ID: {user_id}) - зашифрованный телефон: {current_phone[:20]}...')
                
                decrypted_phone = None
                
                # Попытка расшифровки
                if fernet:
                    try:
                        decrypted_phone = fernet.decrypt(current_phone.encode()).decode()
                        self.stdout.write(f'      ✅ Расшифровано: {decrypted_phone}')
                    except Exception as e:
                        self.stdout.write(f'      ❌ Ошибка расшифровки: {e}')
                
                # Если расшифровка не удалась или нет шифровальщика
                if not decrypted_phone and force:
                    # Генерируем временный номер для продакшена
                    temp_phone = f'+7999{user_id:07d}'  # Уникальный номер на основе ID
                    self.stdout.write(f'      ⚠️  Устанавливаем временный номер: {temp_phone}')
                    decrypted_phone = temp_phone
                
                if decrypted_phone:
                    # Нормализуем
                    normalized_phone = normalize_phone(decrypted_phone)
                    if normalized_phone:
                        if not dry_run:
                            profile.phone = normalized_phone
                            profile.save(update_fields=['phone'])
                        stats['phones_fixed'] += 1
                        self.stdout.write(f'      ✅ Исправлено: {normalized_phone}')
                    else:
                        stats['errors'] += 1
                        self.stdout.write(f'      ❌ Не удалось нормализовать: {decrypted_phone}')
                else:
                    stats['errors'] += 1
                    self.stdout.write(f'      ❌ Не удалось исправить телефон')
            
            else:
                # Возможно уже нормальный телефон, но нужно проверить нормализацию
                normalized_phone = normalize_phone(current_phone)
                if normalized_phone and normalized_phone != current_phone:
                    self.stdout.write(f'   📱 {username} (ID: {user_id}) - нормализуем: {current_phone} -> {normalized_phone}')
                    if not dry_run:
                        profile.phone = normalized_phone
                        profile.save(update_fields=['phone'])
                    stats['phones_normalized'] += 1
                else:
                    self.stdout.write(f'   ✅ {username} (ID: {user_id}) - телефон OK: {current_phone}')
        
        # 3. Проверяем работу поиска
        self.stdout.write(f'\n3️⃣ Проверяем работу поиска по телефону...')
        from account.serializers import get_phone_search_variants
        
        test_cases = [
            '+79991234567',
            '89991234567', 
            '9991234567'
        ]
        
        for test_phone in test_cases:
            variants = get_phone_search_variants(test_phone)
            found = UserProfile.objects.filter(phone__in=variants).exclude(phone='').exclude(phone__isnull=True)
            self.stdout.write(f'   🔍 Поиск {test_phone}: найдено {found.count()} профилей')
            for p in found[:2]:  # Показываем только первые 2
                self.stdout.write(f'      - {p.user.username}: {p.phone}')
        
        # Итоговая статистика
        self.stdout.write(f'\n📊 ИТОГОВАЯ СТАТИСТИКА:')
        self.stdout.write(f'   👥 Пользователей без профилей: {stats["users_without_profiles"]}')
        self.stdout.write(f'   ✅ Профилей создано: {stats["profiles_created"]}')
        self.stdout.write(f'   🔐 Телефонов расшифровано: {stats["phones_fixed"]}')
        self.stdout.write(f'   📱 Телефонов нормализовано: {stats["phones_normalized"]}')
        self.stdout.write(f'   ❌ Ошибок: {stats["errors"]}')
        
        if dry_run:
            self.stdout.write(f'\n⚠️  Это был предварительный просмотр. Для применения изменений запустите без --dry-run')
        else:
            self.stdout.write(f'\n🎉 Исправление завершено!')
            
        # Финальная проверка
        self.stdout.write(f'\n🔍 ФИНАЛЬНАЯ ПРОВЕРКА:')
        remaining_without_profiles = 0
        for user in User.objects.all():
            try:
                profile = user.profile
            except UserProfile.DoesNotExist:
                remaining_without_profiles += 1
        
        if remaining_without_profiles == 0:
            self.stdout.write(self.style.SUCCESS('   ✅ Все пользователи имеют профили!'))
        else:
            self.stdout.write(self.style.ERROR(f'   ❌ Остается {remaining_without_profiles} пользователей без профилей'))
        
        # Рекомендации
        self.stdout.write(f'\n💡 РЕКОМЕНДАЦИИ ДЛЯ ПРОДАКШЕНА:')
        if stats['phones_fixed'] > 0:
            self.stdout.write(f'   📱 Уведомите пользователей об изменении телефонов')
        if stats['errors'] > 0:
            self.stdout.write(f'   ⚠️  Проверьте пользователей с ошибками вручную')
        if force:
            self.stdout.write(f'   🔄 Пользователи с временными номерами должны обновить свои телефоны')
