from rest_framework import permissions
import logging

logger = logging.getLogger('account.permissions')

class IsActiveUser(permissions.BasePermission):
    """Разрешает доступ только активным пользователям"""
    
    def has_permission(self, request, view):
        return bool(
            request.user and 
            request.user.is_authenticated and 
            request.user.is_active
        )

class IsVerifiedUser(permissions.BasePermission):
    """Разрешает доступ только верифицированным пользователям"""
    
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        
        # Проверяем is_verified из JWT токена
        is_verified = getattr(request.user, 'is_verified', False)
        
        if not is_verified:
            logger.warning(f"Попытка доступа к защищенному ресурсу неактивированным пользователем: {request.user.id}")
        
        return is_verified 