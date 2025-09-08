from rest_framework import serializers
from .models import Tool, Category
from datetime import datetime, timedelta
from django.utils import timezone
from .services import ToolStatusService


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['category_id', 'name', 'description']


class ToolListSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    main_image = serializers.SerializerMethodField()
    is_available = serializers.SerializerMethodField()
    specs = serializers.SerializerMethodField()
    
    class Meta:
        model = Tool
        fields = [
            'tool_id', 'name', 'description', 'category', 'brand',
            'price_per_day', 'final_price', 'stock_quantity', 'status',
            'discount', 'badge', 'main_image', 'is_available', 'specs'
        ]
    
    def get_main_image(self, obj):
        return obj.get_main_image()
    
    def get_is_available(self, obj):
        return obj.status == Tool.Status.AVAILABLE and obj.stock_quantity > 0
    
    def get_specs(self, obj):
        """Возвращаем характеристики или null если их нет"""
        if obj.specs is None or not obj.specs:
            return None
        return obj.specs


class ToolSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    images = serializers.SerializerMethodField()
    main_image = serializers.SerializerMethodField()
    is_available = serializers.SerializerMethodField()
    specs = serializers.SerializerMethodField()
    
    class Meta:
        model = Tool
        fields = [
            'tool_id', 'name', 'description', 'category', 'brand',
            'price_per_day', 'final_price', 'stock_quantity', 'status',
            'discount', 'badge', 'images', 'main_image',
            'is_available', 'specs'
        ]
    
    def get_images(self, obj):
        return obj.get_images_list()
    
    def get_main_image(self, obj):
        return obj.get_main_image()
    
    def get_is_available(self, obj):
        return obj.status == Tool.Status.AVAILABLE and obj.stock_quantity > 0
    
    def get_specs(self, obj):
        """Возвращаем характеристики или null если их нет"""
        if obj.specs is None or not obj.specs:
            return None
        return obj.specs


class ToolAvailabilitySerializer(serializers.Serializer):
    """Сериализатор для календаря доступности инструмента"""
    date = serializers.DateField()
    available_quantity = serializers.IntegerField()
    total_quantity = serializers.IntegerField()
    is_available = serializers.BooleanField()


class ToolRentalPeriodSerializer(serializers.Serializer):
    """Сериализатор для периодов аренды инструмента"""
    order_id = serializers.IntegerField()
    start_date = serializers.DateTimeField()
    end_date = serializers.DateTimeField()
    quantity = serializers.IntegerField()
    status = serializers.CharField()


class ToolCalendarSerializer(serializers.ModelSerializer):
    """Сериализатор для инструмента с календарем доступности"""
    availability_calendar = serializers.SerializerMethodField()
    rental_periods = serializers.SerializerMethodField()
    specs = serializers.SerializerMethodField()
    
    class Meta:
        model = Tool
        fields = [
            'tool_id', 'name', 'description', 'category', 'brand',
            'price_per_day', 'final_price', 'stock_quantity', 'status', 'availability_calendar',
            'rental_periods', 'specs'
        ]
    
    def get_availability_calendar(self, obj):
        """Получить календарь доступности"""
        start_date = self.context.get('start_date')
        end_date = self.context.get('end_date')
        days = self.context.get('days', 30)
        
        calendar = obj.get_availability_calendar(start_date, end_date, days)
        return ToolAvailabilitySerializer(calendar, many=True).data
    
    def get_rental_periods(self, obj):
        """Получить периоды аренды"""
        periods = obj.get_rental_periods()
        return ToolRentalPeriodSerializer(periods, many=True).data
    
    def get_specs(self, obj):
        """Возвращаем характеристики или null если их нет"""
        if obj.specs is None or not obj.specs:
            return None
        return obj.specs


class ToolAvailabilityCheckSerializer(serializers.Serializer):
    """Сериализатор для проверки доступности на конкретные даты"""
    start_date = serializers.DateTimeField()
    end_date = serializers.DateTimeField()
    quantity = serializers.IntegerField(min_value=1, default=1)
    
    def validate(self, data):
        if data['end_date'] <= data['start_date']:
            raise serializers.ValidationError("Дата окончания должна быть позже даты начала")
        return data


class ToolAvailabilityResponseSerializer(serializers.Serializer):
    """Сериализатор для ответа о доступности"""
    is_available = serializers.BooleanField()
    available_quantity = serializers.IntegerField()
    total_quantity = serializers.IntegerField()
    message = serializers.CharField(required=False)


class ToolWithStatusSerializer(ToolSerializer):
    """Универсальный сериализатор для инструментов с информацией о статусе в корзине и избранном"""
    is_in_cart = serializers.SerializerMethodField()
    is_in_favorite = serializers.SerializerMethodField()
    
    class Meta(ToolSerializer.Meta):
        fields = ToolSerializer.Meta.fields + ['is_in_cart', 'is_in_favorite']
    
    def get_is_in_cart(self, obj):
        """Проверяет, находится ли инструмент в корзине пользователя"""
        user = self.context.get('user')
        if not user or user.is_anonymous:
            return False
        
        # Используем кэшированные статусы если они есть
        if hasattr(self, '_cached_statuses') and obj.tool_id in self._cached_statuses:
            return self._cached_statuses[obj.tool_id]['is_in_cart']
        
        # Если кэша нет, получаем статус для одного объекта
        status = ToolStatusService.get_tool_status_for_user(obj, user)
        return status['is_in_cart']
    
    def get_is_in_favorite(self, obj):
        """Проверяет, находится ли инструмент в избранном пользователя"""
        user = self.context.get('user')
        if not user or user.is_anonymous:
            return False
        
        # Используем кэшированные статусы если они есть
        if hasattr(self, '_cached_statuses') and obj.tool_id in self._cached_statuses:
            return self._cached_statuses[obj.tool_id]['is_in_favorite']
        
        # Если кэша нет, получаем статус для одного объекта
        status = ToolStatusService.get_tool_status_for_user(obj, user)
        return status['is_in_favorite']
    
    @classmethod
    def setup_eager_loading(cls, queryset, user):
        """Настройка eager loading для оптимизации запросов"""
        if user and not user.is_anonymous:
            # Предзагружаем связанные данные
            queryset = queryset.select_related('category')
            
            # Получаем все статусы одним запросом
            statuses = ToolStatusService.get_tools_status_for_user(queryset, user)
            
            # Добавляем статусы в контекст сериализатора
            return queryset, statuses
        return queryset, {}

