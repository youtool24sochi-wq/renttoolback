import logging
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from django.utils.deprecation import MiddlewareMixin

# ВНИМАНИЕ: JWTAuthenticationMiddleware больше не используется в MIDDLEWARE
# Логика JWT аутентификации перенесена в CustomJWTAuthentication
# Этот файл оставлен для совместимости и возможного будущего использования

logger = logging.getLogger('account.middleware')

class JWTAuthenticationMiddleware:
    """Middleware для добавления is_verified из JWT токена
    
    ВНИМАНИЕ: Этот middleware больше не используется в MIDDLEWARE settings.py
    Логика JWT аутентификации перенесена в CustomJWTAuthentication
    Оставлен для совместимости и возможного будущего использования
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # Обрабатываем запрос
        response = self.get_response(request)
        
        # Добавляем is_verified из JWT токена ПОСЛЕ обработки запроса
        if hasattr(request, 'user') and request.user.is_authenticated:
            try:
                # Получаем токен из заголовка
                auth_header = request.META.get('HTTP_AUTHORIZATION', '')
                if auth_header.startswith('Bearer '):
                    token = auth_header.split(' ')[1]
                    access_token = AccessToken(token)
                    
                    # Добавляем is_verified из токена
                    is_verified = access_token.get('is_verified', False)
                    setattr(request.user, 'is_verified', is_verified)
                    logger.debug(f"Middleware: установлен is_verified={is_verified} для пользователя {request.user.id}")
                    
            except (InvalidToken, TokenError) as e:
                logger.warning(f"Middleware: ошибка JWT токена: {e}")
                setattr(request.user, 'is_verified', False)
            except IndexError as e:
                logger.warning(f"Middleware: ошибка парсинга заголовка Authorization: {e}")
                setattr(request.user, 'is_verified', False)
            except Exception as e:
                logger.error(f"Middleware: неожиданная ошибка: {e}")
                setattr(request.user, 'is_verified', False)
        
        return response


class CSRFExemptMiddleware(MiddlewareMixin):
    """Middleware для исключения CSRF проверки для API эндпоинтов"""
    
    def process_request(self, request):
        # Исключаем CSRF проверку для API эндпоинтов
        if request.path.startswith('/api/'):
            setattr(request, '_dont_enforce_csrf_checks', True)
        return None 
    