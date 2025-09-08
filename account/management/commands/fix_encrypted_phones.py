from django.core.management.base import BaseCommand
from django.conf import settings
from account.models import UserProfile
from account.serializers import normalize_phone
from cryptography.fernet import Fernet

class Command(BaseCommand):
    help = 'Исправляет зашифрованные телефоны, расшифровывая их в открытый текст'

    def handle(self, *args, **options):
        self.stdout.write('🔍 Проверяем зашифрованные телефоны...')
        
        # Инициализируем шифровальщик
        try:
            key = settings.FIELD_ENCRYPTION_KEY
            if isinstance(key, str):
                key = key.encode()
            fernet = Fernet(key)
            self.stdout.write(f'✅ Шифровальщик инициализирован с ключом: {key[:10]}...')
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'❌ Ошибка инициализации шифровальщика: {e}'))
            return
        
        # Получаем все профили с телефонами
        profiles_with_phones = UserProfile.objects.exclude(phone__isnull=True).exclude(phone='')
        self.stdout.write(f'📱 Найдено {profiles_with_phones.count()} профилей с телефонами')
        
        fixed_count = 0
        error_count = 0
        
        for profile in profiles_with_phones:
            current_phone = profile.phone
            self.stdout.write(f'\n👤 Обрабатываем пользователя {profile.user.username} (ID: {profile.user.id})')
            self.stdout.write(f'   Текущий телефон: {repr(current_phone)}')
            
            # Проверяем, выглядит ли телефон как зашифрованная строка
            if current_phone and len(current_phone) > 15 and current_phone.startswith('gAAAAA'):
                try:
                    # Пытаемся расшифровать
                    decrypted_phone = fernet.decrypt(current_phone.encode()).decode()
                    self.stdout.write(f'   Расшифровано: {repr(decrypted_phone)}')
                    
                    # Нормализуем расшифрованный телефон
                    normalized_phone = normalize_phone(decrypted_phone)
                    self.stdout.write(f'   Нормализовано: {repr(normalized_phone)}')
                    
                    if normalized_phone:
                        # Обновляем в базе
                        profile.phone = normalized_phone
                        profile.save(update_fields=['phone'])
                        fixed_count += 1
                        self.stdout.write(f'   ✅ Обновлено: {current_phone} -> {normalized_phone}')
                    else:
                        self.stdout.write(f'   ⚠️  Не удалось нормализовать: {decrypted_phone}')
                        error_count += 1
                        
                except Exception as e:
                    self.stdout.write(f'   ❌ Ошибка расшифровки: {e}')
                    error_count += 1
            else:
                # Возможно уже расшифрован, но нужно нормализовать
                normalized_phone = normalize_phone(current_phone)
                if normalized_phone and normalized_phone != current_phone:
                    profile.phone = normalized_phone
                    profile.save(update_fields=['phone'])
                    fixed_count += 1
                    self.stdout.write(f'   ✅ Нормализован: {current_phone} -> {normalized_phone}')
                else:
                    self.stdout.write(f'   ✅ Уже в порядке: {current_phone}')
        
        self.stdout.write(
            self.style.SUCCESS(f'\n🎉 Обработка завершена:')
        )
        self.stdout.write(f'   ✅ Исправлено: {fixed_count}')
        self.stdout.write(f'   ❌ Ошибок: {error_count}')
        
        # Финальная проверка
        self.stdout.write('\n🔍 Финальная проверка поиска...')
        from account.serializers import get_phone_search_variants
        
        test_phones = ['+79123456789', '89123456789']
        for test_phone in test_phones:
            variants = get_phone_search_variants(test_phone)
            found = UserProfile.objects.filter(phone__in=variants).exclude(phone='').exclude(phone__isnull=True)
            self.stdout.write(f'   Тест {test_phone}: найдено {found.count()} профилей')
