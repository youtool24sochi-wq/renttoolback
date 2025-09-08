from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from .models import UserProfile, Cart, CartItem, AuthToken


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Профиль'
    fields = ('phone', 'first_name', 'middle_name', 'last_name', 'address', 'inn', 
              'passport_series', 'passport_number', 'passport_issued_by', 
              'passport_issued_date', 'avatar', 'email_verified')

class CustomUserAdmin(UserAdmin):
    inlines = (UserProfileInline,)
    list_display = ('username', 'email', 'first_name', 'last_name', 'is_active', 'get_phone', 'get_email_verified')
    list_filter = ('is_active', 'is_staff', 'is_superuser', 'groups')
    search_fields = ('username', 'email', 'first_name', 'last_name', 'profile__phone')
    
    def get_phone(self, obj):
        if hasattr(obj, 'profile') and obj.profile.phone:
            return obj.profile.phone
        return '-'
    get_phone.short_description = 'Телефон'
    
    def get_email_verified(self, obj):
        if hasattr(obj, 'profile'):
            return '✅' if obj.profile.email_verified else '❌'
        return '❌'
    get_email_verified.short_description = 'Электронная почта подтверждена'

# Перерегистрируем User с кастомной админкой
admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)


@admin.register(AuthToken)
class AuthTokenAdmin(admin.ModelAdmin):
    list_display = ['user', 'token_type', 'token', 'expires_at', 'used', 'created_at']
    list_filter = ['token_type', 'used', 'created_at', 'expires_at']
    search_fields = ['user__username', 'user__email', 'token']
    readonly_fields = ['token', 'created_at']
    
    fieldsets = (
        ('Основная информация', {
            'fields': ('user', 'token_type', 'token')
        }),
        ('Статус', {
            'fields': ('expires_at', 'used', 'created_at')
        }),
    )
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user')

