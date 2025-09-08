from social_core.backends.google import GoogleOAuth2
from social_core.pipeline.user import get_username as social_get_username
import logging

logger = logging.getLogger('account.oauth_views')

class CustomGoogleOAuth2(GoogleOAuth2):
    """Кастомный Google OAuth2 backend с детальным логированием"""
    
    # Определяем URL для получения данных пользователя
    USER_DATA_URL = 'https://www.googleapis.com/oauth2/v2/userinfo'
    
    def do_auth(self, access_token, *args, **kwargs):
        """Переопределяем для логирования процесса обмена кода на токен"""
        
        # Проверим, что это authorization code
        if access_token and access_token.startswith('4/'):
            logger.info("✅ Это authorization code, пытаемся обменять на access token...")
            
            # Попробуем вручную обменять код на токен
            try:
                import requests
                token_url = 'https://oauth2.googleapis.com/token'
                data = {
                    'client_id': self.setting('KEY'),
                    'client_secret': self.setting('SECRET'),
                    'code': access_token,
                    'grant_type': 'authorization_code',
                    'redirect_uri': self.redirect_uri,
                }
                logger.info(f"Отправляем запрос на {token_url}")
                logger.info(f"Данные: {data}")
                
                response = requests.post(token_url, data=data)
                logger.info(f"Ответ от Google: {response.status_code}")
                logger.info(f"Тело ответа: {response.text}")
                
                if response.status_code == 200:
                    token_data = response.json()
                    logger.info(f"✅ Токен получен успешно: {token_data}")
                    # Теперь используем полученный access_token
                    real_access_token = token_data.get('access_token')
                    if real_access_token:
                        # Вызываем родительский метод с реальным токеном
                        result = super().do_auth(real_access_token, *args, **kwargs)
                        logger.info(f"✅ do_auth с реальным токеном завершен успешно")
                        return result
                else:
                    logger.error(f"❌ Ошибка при обмене кода на токен: {response.status_code} - {response.text}")
                    # Не продолжаем выполнение, если обмен не удался
                    raise Exception(f"Failed to exchange code for token: {response.text}")
                    
            except Exception as e:
                logger.error(f"❌ Исключение при обмене кода на токен: {e}")
        
        try:
            result = super().do_auth(access_token, *args, **kwargs)
            logger.info(f"do_auth завершен успешно")
            logger.info(f"Результат do_auth: {result}")
            return result
        except Exception as e:
            logger.error(f"Ошибка в do_auth: {e}")
            logger.error(f"Тип ошибки: {type(e).__name__}")
            logger.error(f"Аргументы: {args}")
            logger.error(f"Ключевые аргументы: {kwargs}")
            raise
    
    def user_data(self, access_token, *args, **kwargs):
        """Переопределяем для детального логирования"""
        
        # Проверим, что access_token выглядит как настоящий токен
        if access_token.startswith('4/'):
            logger.error("❌ ПРОБЛЕМА: Access token выглядит как authorization code, а не access token!")
            logger.error("Это означает, что обмен кода на токен не произошел")
        else:
            logger.info("✅ Access token выглядит правильно")
        
        try:
            # Пробуем получить данные пользователя
            data = super().user_data(access_token, *args, **kwargs)
            logger.info(f"User data получены успешно: {data}")
            return data
        except Exception as e:
            logger.error(f"Ошибка при получении user data: {e}")
            logger.error(f"Тип ошибки: {type(e).__name__}")
            
            # Попробуем альтернативный endpoint
            logger.info("Пробуем альтернативный endpoint...")
            try:
                # Используем v3 вместо v2
                old_url = self.USER_DATA_URL
                self.USER_DATA_URL = 'https://www.googleapis.com/oauth2/v3/userinfo'
                data = super().user_data(access_token, *args, **kwargs)
                logger.info(f"Альтернативный endpoint сработал: {data}")
                return data
            except Exception as e2:
                logger.error(f"Альтернативный endpoint тоже не сработал: {e2}")
                # Восстанавливаем оригинальный URL
                self.USER_DATA_URL = old_url
                raise e


def get_username(strategy, details, backend, user=None, *args, **kwargs):
    """Кастомная функция для генерации username в формате: имяфамилияmail или телефон"""
    
    # Если пользователь уже существует, используем его username
    if user:
        return {'username': user.username}
    
    # Генерируем username в формате: имяфамилияmail
    email = (details.get('email', '') or '').lower()
    first_name = details.get('first_name', '')
    last_name = details.get('last_name', '')
    
    username = None
    
    if email and first_name and last_name:
        # Убираем домен из email
        email_local = email.split('@')[0]
        
        # Транслитерируем имена (убираем пробелы, приводим к нижнему регистру)
        first_name_clean = ''.join(first_name.lower().split())
        last_name_clean = ''.join(last_name.lower().split())
        
        # Генерируем username: имяфамилияmail
        username = f"{first_name_clean}{last_name_clean}{email_local}"
        
        # Ограничиваем длину username (Django ограничение - 150 символов)
        if len(username) > 150:
            username = username[:150]
        
    
    # Fallback - используем email как username
    elif email:
        username = email
    
    # Если username сгенерирован, обновляем details
    if username:
        details['username'] = username
        # Нормализуем email в details на всякий случай
        if email:
            details['email'] = email
        return {'username': username}
    
    # Последний fallback - стандартная логика
    result = social_get_username(strategy, details, backend, user, *args, **kwargs)
    return result


def create_user(strategy, details, backend, user=None, social=None, *args, **kwargs):
    """Кастомная функция создания пользователя с правильным username"""
    
    if user:
        logger.info(f"Пользователь уже существует: {user.username}")
        # Если пользователь существует, но нет социальной ассоциации, создаем её
        if social is None:
            logger.info("Создаем социальную ассоциацию для существующего пользователя")
            social = strategy.storage.user.create_social_auth(user, kwargs.get('uid'), backend.name)
        return {'user': user, 'social': social}
    
    # Получаем username из details
    username = details.get('username')
    if not username:
        logger.error("❌ Username не найден в details!")
        # Fallback на email
        username = details.get('email', 'user')
        logger.info(f"Fallback username: {username}")
    
    logger.info(f"Создаем пользователя с username: {username}")
    
    try:
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        # Если у нас есть email и пользователь с таким email уже существует —
        # НЕ создаем нового, а используем существующего и просто связываем social auth
        existing_email = (details.get('email', '') or '').lower()
        if existing_email:
            existing_qs = User.objects.filter(email__iexact=existing_email)
            if existing_qs.exists():
                existing_user = existing_qs.order_by('-is_active', '-date_joined', '-id').first()
                logger.info(f"Пользователь с email уже существует, связываем social auth: {existing_user.id} {existing_user.username}")
                if social is None:
                    social = strategy.storage.user.create_social_auth(existing_user, kwargs.get('uid'), backend.name)
                return {'user': existing_user, 'social': social, 'is_new': False}

        # Гарантируем уникальность username
        base_username = username
        if User.objects.filter(username=base_username).exists():
            suffix = 1
            while User.objects.filter(username=f"{base_username}{suffix}").exists():
                suffix += 1
            username = f"{base_username}{suffix}"
            logger.info(f"Username занят, используем: {username}")

        # Создаем пользователя с уникальным username
        user = User.objects.create_user(
            username=username,
            email=(details.get('email', '') or '').lower(),
            first_name=details.get('first_name', ''),
            last_name=details.get('last_name', ''),
        )
        
        # Создаем социальную ассоциацию
        social = strategy.storage.user.create_social_auth(user, kwargs.get('uid'), backend.name)
        logger.info(f"✅ Пользователь и социальная ассоциация созданы: {user.username}")
        
        return {'user': user, 'social': social, 'is_new': True}
        
    except Exception as e:
        logger.error(f"❌ Ошибка создания пользователя: {e}")
        raise


def create_user_profile(strategy, details, backend, user=None, *args, **kwargs):
    """Создаем UserProfile для пользователя после OAuth авторизации"""
    
    if user:
        try:
            from account.models import UserProfile
            
            # Создаем профиль пользователя (используем get_or_create для избежания дублирования)
            profile_defaults = {
                'first_name': details.get('first_name', ''),
                'last_name': details.get('last_name', ''),
                'phone': None,  # Телефон не получаем от Google, оставляем пустым
                'email_verified': True,  # Google OAuth всегда означает подтвержденный email
            }
            
            profile, created = UserProfile.objects.get_or_create(
                user=user,
                defaults=profile_defaults
            )
            
            if created:
                logger.info(f"✅ UserProfile создан через OAuth: {profile}")
            else:
                # Обновляем существующий профиль OAuth данными
                profile.first_name = profile_defaults['first_name']
                profile.last_name = profile_defaults['last_name'] 
                profile.email_verified = True  # OAuth всегда подтверждает email
                profile.save()
                logger.info(f"✅ UserProfile обновлен через OAuth: {profile}")
            
        except Exception as e:
            logger.error(f"❌ Ошибка создания/обновления UserProfile: {e}")
    
    return None