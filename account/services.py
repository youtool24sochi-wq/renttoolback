from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from rest_framework_simplejwt.tokens import RefreshToken
from .models import AuthToken
import secrets
import random
import logging

User = get_user_model()
logger = logging.getLogger('account.services')

class TokenService:
    """Сервис для работы с JWT токенами"""
    
    @staticmethod
    def generate_tokens(user):
        """Генерация access и refresh токенов"""
        try:
            # Создаем refresh токен
            refresh = RefreshToken.for_user(user)
            
            # Получаем статус верификации из профиля
            email_verified = getattr(user.profile, 'email_verified', False) if hasattr(user, 'profile') else False
            has_phone = bool(getattr(user.profile, 'phone', None)) if hasattr(user, 'profile') else False
            
            # is_verified = True если подтвержден email ИЛИ есть телефон (телефон = авто-верификация)
            is_verified = email_verified or has_phone
            
            # Добавляем кастомные поля в refresh токен
            refresh['email_verified'] = email_verified
            refresh['is_verified'] = is_verified
            refresh['username'] = user.username
            refresh['user_id'] = user.id
            
            # Получаем access токен из refresh токена
            access = refresh.access_token
            
            # Добавляем те же кастомные поля в access токен
            access['email_verified'] = email_verified
            access['is_verified'] = is_verified
            access['username'] = user.username
            access['user_id'] = user.id
            
            # Отладочная информация
            logger.info(f"Создан токен для пользователя {user.id} ({user.username})")
            logger.info(f"Access токен содержит user_id: {access['user_id']}")
            logger.info(f"Access токен содержит username: {access['username']}")
            
            return {
                'access': str(access),
                'refresh': str(refresh),
                'token_type': 'Bearer',
                'expires_in': 1200,
                'email_verified': email_verified,
                'is_verified': is_verified
            }
        except Exception as e:
            logger.error(f"Ошибка генерации токенов для пользователя {user.id}: {e}")
            raise
    
    @staticmethod
    def refresh_access_token(refresh_token):
        """Обновление access токена"""
        try:
            refresh = RefreshToken(refresh_token)
            access = refresh.access_token
            
            # Добавляем кастомные поля в новый access токен
            access['email_verified'] = refresh['email_verified']
            access['is_verified'] = refresh.get('is_verified', refresh['email_verified'])  # Для совместимости
            access['username'] = refresh['username']
            access['user_id'] = refresh['user_id']
            
            return {
                'access': str(access),
                'token_type': 'Bearer',
                'expires_in': 1200  # 20 минут (соответствует настройкам)
            }
        except Exception as e:
            logger.error(f"Ошибка обновления токена: {e}")
            raise

class AuthService:
    """Сервис для аутентификации"""
    
    @staticmethod
    def create_verification_token(user):
        """Создание токена для подтверждения email"""
        token = secrets.token_urlsafe(32)
        expires_at = timezone.now() + timedelta(hours=24)
        
        auth_token = AuthToken.objects.create(
            user=user,
            token_type='email_verify',
            token=token,
            expires_at=expires_at
        )
        
        logger.info(f"Создан токен подтверждения для пользователя {user.id}")
        return auth_token
    
    @staticmethod
    def create_password_reset_token(user):
        """Создание PIN-кода для сброса пароля"""
        # Генерируем 6-значный PIN-код
        pin_code = ''.join([str(random.randint(0, 9)) for _ in range(6)])
        token = secrets.token_urlsafe(32)  # Оставляем токен для совместимости
        expires_at = timezone.now() + timedelta(hours=1)
        
        auth_token = AuthToken.objects.create(
            user=user,
            token_type='password_reset',
            token=token,
            pin_code=pin_code,
            expires_at=expires_at
        )
        
        logger.info(f"Создан PIN-код сброса пароля для пользователя {user.id}")
        return auth_token
    
    @staticmethod
    def verify_token(token, token_type):
        """Проверка токена"""
        try:
            auth_token = AuthToken.objects.get(
                token=token,
                token_type=token_type,
                used=False
            )
            
            if auth_token.is_expired():
                logger.warning(f"Истекший токен: {token}")
                return None
            
            return auth_token
        except AuthToken.DoesNotExist:
            logger.warning(f"Недействительный токен: {token}")
            return None
    
    @staticmethod
    def verify_pin_code(pin_code, token_type='password_reset'):
        """Проверка PIN-кода"""
        try:
            auth_token = AuthToken.objects.get(
                pin_code=pin_code,
                token_type=token_type,
                used=False
            )
            
            if auth_token.is_expired():
                logger.warning(f"Истекший PIN-код: {pin_code}")
                return None
            
            return auth_token
        except AuthToken.DoesNotExist:
            logger.warning(f"Недействительный PIN-код: {pin_code}")
            return None
    
    @staticmethod
    def mark_token_used(auth_token):
        """Пометить токен как использованный"""
        auth_token.used = True
        auth_token.save()
        
        if auth_token.pin_code:
            logger.info(f"PIN-код {auth_token.pin_code} помечен как использованный")
        else:
            logger.info(f"Токен {auth_token.token} помечен как использованный")

class UserService:
    """Сервис для работы с пользователями"""
    
    @staticmethod
    def verify_user_email(user):
        """Подтверждение email пользователя"""
        # Обновляем email_verified в профиле
        if hasattr(user, 'profile'):
            user.profile.email_verified = True
            user.profile.save()
        
        logger.info(f"Email подтвержден для пользователя {user.id}")
        return user
    
    @staticmethod
    def reset_user_password(user, new_password):
        """Сброс пароля пользователя (алиас для reset_password)"""
        return UserService.reset_password(user, new_password)
    
    @staticmethod
    def reset_password(user, new_password):
        """Сброс пароля пользователя"""
        user.set_password(new_password)
        user.save()
        
        logger.info(f"Пароль сброшен для пользователя {user.id}")

class TokenCleanupService:
    """Сервис для очистки токенов"""
    
    @staticmethod
    def cleanup_expired_tokens():
        """Очистка истекших токенов"""
        expired_count = AuthToken.objects.filter(
            expires_at__lt=timezone.now()
        ).delete()[0]
        
        logger.info(f"Удалено {expired_count} истекших токенов")
        return expired_count
    
    @staticmethod
    def cleanup_used_tokens():
        """Очистка использованных токенов"""
        used_count = AuthToken.objects.filter(
            used=True
        ).delete()[0]
        
        logger.info(f"Удалено {used_count} использованных токенов")
        return used_count 