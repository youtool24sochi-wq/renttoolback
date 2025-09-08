import logging
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework.exceptions import AuthenticationFailed
from django.contrib.auth import get_user_model

logger = logging.getLogger('account.authentication')

class CustomJWTAuthentication(JWTAuthentication):
    """Кастомная JWT аутентификация с добавлением is_verified"""
    def _get_user_allow_inactive(self, validated_token):
        """Получить пользователя из токена, игнорируя is_active правило."""
        try:
            user_id = validated_token.get('user_id')
            if user_id is None:
                raise AuthenticationFailed('Token contained no recognizable user identification', code='invalid_token')
            user_model = get_user_model()
            user = user_model.objects.get(id=user_id)
            return user
        except user_model.DoesNotExist:  # type: ignore[name-defined]
            raise AuthenticationFailed('User not found', code='user_not_found')

    
    def authenticate(self, request):
        try:
            # Логируем заголовок для диагностики (только первые 30 символов)
            auth_header = request.META.get('HTTP_AUTHORIZATION', '')
            if auth_header:
                logger.debug(f"JWT аутентификация: заголовок = {auth_header[:30]}...")
            else:
                logger.debug("JWT аутентификация: заголовок Authorization отсутствует")
            
            # Вызываем родительский метод для базовой аутентификации
            user_auth_tuple = super().authenticate(request)
            
            if user_auth_tuple is None:
                logger.debug("JWT аутентификация не удалась: токен отсутствует или невалиден")
                return None
                
            user, token = user_auth_tuple
            
            # Добавляем is_verified из токена
            if isinstance(token, AccessToken):
                is_verified = token.get('is_verified', False)
                setattr(user, 'is_verified', is_verified)
                logger.debug(f"Установлен is_verified={is_verified} для пользователя {user.id}")
            
            logger.info(f"Успешная JWT аутентификация для пользователя {user.id}")
            return user, token
            
        except InvalidToken as e:
            logger.warning(f"Невалидный JWT токен: {e}")
            return None
        except TokenError as e:
            logger.warning(f"Ошибка JWT токена: {e}")
            return None
        except Exception as e:
            logger.error(f"Неожиданная ошибка в CustomJWTAuthentication: {e}")
            return None 

    

def allow_inactive_user(user):
    """
    Пользовательская функция для SIMPLE_JWT -> USER_AUTHENTICATION_RULE
    Разрешаем аутентификацию пользователя, даже если он неактивен.
    Используется для сценариев регистрации по телефону/до верификации email.
    """
    try:
        return user is not None
    except Exception:
        return False