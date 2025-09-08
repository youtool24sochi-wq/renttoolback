# Generated manually to migrate encrypted phone data

from django.db import migrations
from encrypted_model_fields.fields import EncryptedCharField


def decrypt_phone_data(apps, schema_editor):
    """Расшифровываем существующие телефоны и нормализуем их"""
    UserProfile = apps.get_model('account', 'UserProfile')
    
    # Импортируем функцию нормализации
    import re
    
    def normalize_phone_migration(phone):
        """Нормализация российского телефона к формату +7XXXXXXXXXX для миграции"""
        if not phone or not phone.strip():
            return None
            
        try:
            # Очищаем номер от символов
            cleaned_phone = re.sub(r'[\s\-\(\)]', '', phone)
            
            # Проверяем различные форматы
            if re.match(r'^\+7[0-9]{10}$', cleaned_phone):
                # +79991234567
                result = cleaned_phone
            elif re.match(r'^8[0-9]{10}$', cleaned_phone):
                # 89991234567 -> +79991234567
                result = '+7' + cleaned_phone[1:]
            elif re.match(r'^7[0-9]{10}$', cleaned_phone):
                # 79991234567 -> +79991234567
                result = '+' + cleaned_phone
            elif re.match(r'^[0-9]{10}$', cleaned_phone):
                # 9991234567 -> +79991234567
                result = '+7' + cleaned_phone
            else:
                # Оставляем как есть если не можем нормализовать
                result = phone
            
            return result
            
        except Exception:
            return phone  # Возвращаем исходный телефон если ошибка
    
    count = 0
    for profile in UserProfile.objects.all():
        if profile.phone:
            try:
                # Сохраняем исходный зашифрованный телефон
                encrypted_phone = profile.phone
                
                # Нормализуем телефон
                normalized = normalize_phone_migration(encrypted_phone)
                
                # Обновляем поле напрямую в базе (без вызова save())
                UserProfile.objects.filter(id=profile.id).update(phone=normalized)
                count += 1
                
            except Exception as e:
                print(f"Ошибка обработки телефона для профиля {profile.id}: {e}")
    
    print(f"Обработано {count} телефонов")


def reverse_decrypt_phone_data(apps, schema_editor):
    """Обратная миграция - восстанавливаем шифрование"""
    # Это необратимая операция, так как мы не сохраняли исходные зашифрованные данные
    print("Обратная миграция для расшифровки телефонов невозможна")


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0014_decrypt_phone_field'),
    ]

    operations = [
        migrations.RunPython(decrypt_phone_data, reverse_decrypt_phone_data),
    ]
