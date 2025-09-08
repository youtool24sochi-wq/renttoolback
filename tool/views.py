import logging
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticatedOrReadOnly, IsAuthenticated
from rest_framework.pagination import LimitOffsetPagination
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from .models import Tool, Category
from .serializers import (
    ToolSerializer, ToolListSerializer, CategorySerializer,
    ToolCalendarSerializer, ToolAvailabilityCheckSerializer,
    ToolAvailabilityResponseSerializer, ToolWithStatusSerializer
)
from django.db import models
from datetime import datetime, timedelta
from django.utils import timezone
from order.models import Order

logger = logging.getLogger(__name__)

class ToolViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Tool.objects.all()
    serializer_class = ToolListSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['category', 'status', 'brand']
    search_fields = ['name', 'description', 'brand']
    ordering_fields = ['price_per_day', 'created_at', 'views_count']
    ordering = ['-created_at']
    
    def get_serializer_class(self):
        if self.action == 'retrieve':
            # Для детального просмотра используем условную логику
            return ToolWithStatusSerializer if self.request.user.is_authenticated else ToolSerializer
        return ToolListSerializer
    
    def retrieve(self, request, *args, **kwargs):
        """Получить детальную информацию об инструменте с условной логикой для статусов"""
        instance = self.get_object()
        instance.views_count += 1
        instance.save()
        
        # Выбираем сериализатор в зависимости от аутентификации
        if request.user.is_authenticated:
            serializer = ToolWithStatusSerializer(
                instance, 
                context={'user': request.user}
            )
        else:
            serializer = ToolSerializer(instance)
        
        return Response(serializer.data)
    
    @action(detail=False, methods=['get', 'post', 'delete'], permission_classes=[IsAuthenticated])
    def favorite(self, request):
        """Эндпоинт избранного по tool_id (GET, POST, DELETE)"""
        
        if request.method == 'GET':
            # Получить список избранных инструментов
            from account.models import Favorite
            user = request.user
            favorites = Favorite.objects.filter(user=user).select_related('tool')
            
            # Сериализуем инструменты
            tools = [favorite.tool for favorite in favorites]
            serializer = self.get_serializer(tools, many=True)
            
            return Response({
                'favorites': serializer.data,
                'count': len(tools)
            }, status=status.HTTP_200_OK)
        
        # Для POST и DELETE нужен tool_id
        tool_id = request.data.get('tool_id')
        
        if not tool_id:
            logger.warning(f"User {request.user.id} tried to use favorite endpoint without tool_id")
            return Response({
                'error': 'Необходимо указать tool_id'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            tool = Tool.objects.get(tool_id=tool_id, status='available')
        except Tool.DoesNotExist:
            logger.warning(f"User {request.user.id} tried to access non-existent tool {tool_id}")
            return Response({
                'error': 'Инструмент не найден или недоступен'
            }, status=status.HTTP_404_NOT_FOUND)
        
        user = request.user
        
        if request.method == 'POST':
            # Добавить в избранное
            from account.models import Favorite
            favorite, created = Favorite.objects.get_or_create(
                user=user,
                tool=tool
            )
            
            if created:
                logger.info(f"User {user.id} added tool {tool_id} to favorites")
                return Response({
                    'message': 'Инструмент добавлен в избранное',
                    'tool_id': tool_id,
                    'is_in_favorite': True
                }, status=status.HTTP_201_CREATED)
            else:
                logger.info(f"User {user.id} tried to add already favorited tool {tool_id}")
                return Response({
                    'message': 'Инструмент уже в избранном',
                    'tool_id': tool_id,
                    'is_in_favorite': True
                }, status=status.HTTP_200_OK)
        
        elif request.method == 'DELETE':
            # Удалить из избранного
            from account.models import Favorite
            try:
                favorite = Favorite.objects.get(user=user, tool=tool)
                favorite.delete()
                logger.info(f"User {user.id} removed tool {tool_id} from favorites")
                return Response({
                    'message': 'Инструмент удален из избранного',
                    'tool_id': tool_id,
                    'is_in_favorite': False
                }, status=status.HTTP_200_OK)
            except Favorite.DoesNotExist:
                logger.warning(f"User {user.id} tried to remove non-favorited tool {tool_id}")
                return Response({
                    'message': 'Инструмент не был в избранном',
                    'tool_id': tool_id,
                    'is_in_favorite': False
                }, status=status.HTTP_404_NOT_FOUND)
    
    @action(detail=False, methods=['get'])
    def popular(self, request):
        """Популярные инструменты (по просмотрам)"""
        popular_tools = Tool.objects.filter(status='available').order_by('-views_count')[:6]
        serializer = self.get_serializer(popular_tools, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def discounted(self, request):
        """Инструменты со скидками"""
        discounted_tools = Tool.objects.filter(
            status='available',
            discount__gt=0
        ).order_by('-discount')[:6]
        serializer = self.get_serializer(discounted_tools, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def check_availability(self, request, pk=None):
        """Проверить доступность инструмента на конкретные даты"""
        tool = self.get_object()
        
        # Для GET запроса используем query_params вместо data
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')
        quantity_str = request.query_params.get('quantity')
        
        if not all([start_date_str, end_date_str, quantity_str]):
            return Response({
                'error': 'Необходимо указать start_date, end_date и quantity'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            from django.utils.dateparse import parse_datetime
            start_date = parse_datetime(start_date_str)
            end_date = parse_datetime(end_date_str)
            quantity = int(quantity_str)
            
            if not start_date or not end_date:
                return Response({
                    'error': 'Неверный формат даты. Используйте ISO 8601 (например: 2024-12-15T00:00:00Z)'
                }, status=status.HTTP_400_BAD_REQUEST)
                
        except (ValueError, TypeError):
            return Response({
                'error': 'Неверный формат данных'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Используем сервис для проверки доступности
        from tool.reservation_service import ToolReservationService
        
        reservation_status = ToolReservationService.get_tool_reservation_status(tool, start_date, end_date)
        
        if reservation_status is None:
            return Response({
                'error': 'Ошибка проверки доступности'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        # Проверяем доступность
        is_available = reservation_status['available_quantity'] >= quantity
        
        response_data = {
            'is_available': is_available,
            'available_quantity': reservation_status['available_quantity'],
            'total_quantity': reservation_status['total_quantity'],
            'requested_quantity': quantity
        }
        
        if not response_data['is_available']:
            response_data['message'] = f"Инструмент недоступен на указанные даты. Доступно: {reservation_status['available_quantity']} из {reservation_status['total_quantity']}"
        
        return Response(response_data)

    @action(detail=True, methods=['get'])
    def rental_periods(self, request, pk=None):
        """Получить периоды аренды инструмента"""
        tool = self.get_object()
        periods = tool.get_rental_periods()
        
        return Response({
            'tool_id': tool.tool_id,
            'tool_name': tool.name,
            'rental_periods': periods
        })



class CatalogViewSet(viewsets.ReadOnlyModelViewSet):
    pagination_class = LimitOffsetPagination
    queryset = Tool.objects.all()
    serializer_class = ToolListSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    filter_backends = [DjangoFilterBackend, OrderingFilter]  # Убираем SearchFilter, добавляем кастомный поиск
    filterset_fields = ['status', 'discount']
    ordering_fields = ['final_price', 'price_per_day', 'created_at', 'views_count', 'discount']
    ordering = ['-created_at']
    
    def get_viewset_actions(self):
        """Используйте tool/tool_id"""
        actions = super().get_viewset_actions()
        actions.pop('retrieve', None)
        return actions
    
    def retrieve(self, request, *args, **kwargs):
        """Отключаем детальный просмотр"""
        return Response(status=404)
    
    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Кастомный поиск по названию, описанию, бренду и категории
        search = self.request.query_params.get('search')
        if search:
            from django.db.models import Q
            queryset = queryset.filter(
                Q(name__icontains=search) |
                Q(description__icontains=search) |
                Q(brand__icontains=search) |
                Q(category__name__icontains=search)
            )
        
        # Фильтр по категории (по ID или названию)
        category = self.request.query_params.get('category')
        if category:
            try:
                # Пробуем как ID (число)
                category_id = int(category)
                queryset = queryset.filter(category_id=category_id)
            except (ValueError, TypeError):
                # Если не число, то фильтруем по названию
                queryset = queryset.filter(category__name__iexact=category)
        
        # Фильтр по бренду (не покрывается DjangoFilterBackend)
        brand = self.request.query_params.get('brand')
        if brand:
            queryset = queryset.filter(brand__iexact=brand)
        
        # Фильтр по минимальной цене
        min_price = self.request.query_params.get('min_price')
        if min_price:
            try:
                min_price = float(min_price)
                if min_price >= 0:
                    queryset = queryset.filter(price_per_day__gte=min_price)
            except (ValueError, TypeError):
                pass
                
        # Фильтр по максимальной цене
        max_price = self.request.query_params.get('max_price')
        if max_price:
            try:
                max_price = float(max_price)
                if max_price > 0:
                    queryset = queryset.filter(price_per_day__lte=max_price)
            except (ValueError, TypeError):
                pass
        
        # Фильтр по наличию скидки (не покрывается DjangoFilterBackend)
        has_discount = self.request.query_params.get('has_discount')
        if has_discount == 'true':
            queryset = queryset.filter(discount__gt=0)
        
        # Фильтр по наличию на складе (не покрывается DjangoFilterBackend)
        in_stock = self.request.query_params.get('in_stock')
        if in_stock == 'true':
            queryset = queryset.filter(stock_quantity__gt=0)
        
        # Фильтр по статусу доступности (не покрывается DjangoFilterBackend)
        is_available = self.request.query_params.get('is_available')
        if is_available == 'true':
            queryset = queryset.filter(status='available')
        elif is_available == 'false':
            queryset = queryset.filter(status='unavailable')
        
        return queryset
    
    def list(self, request, *args, **kwargs):
        """Получить каталог инструментов с условной логикой для статусов"""
        queryset = self.get_queryset()
        
        # Если пользователь аутентифицирован, оптимизируем запросы
        if request.user.is_authenticated:
            # Настраиваем eager loading и получаем статусы
            queryset, statuses = ToolWithStatusSerializer.setup_eager_loading(queryset, request.user)
            
            # Применяем пагинацию
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = ToolWithStatusSerializer(
                    page, 
                    many=True, 
                    context={'user': request.user, '_cached_statuses': statuses}
                )
                return self.get_paginated_response(serializer.data)
            
            # Если пагинация не применяется, возвращаем все данные
            serializer = ToolWithStatusSerializer(
                queryset, 
                many=True, 
                context={'user': request.user, '_cached_statuses': statuses}
            )
        else:
            # Для неаутентифицированных пользователей используем базовый сериализатор
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data)
            
            serializer = self.get_serializer(queryset, many=True)
        
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def categories(self, request):
        """Получить все категории с количеством инструментов"""
        categories = Category.objects.annotate(
            tools_count=models.Count('tool')
        ).filter(tools_count__gt=0)
        serializer = CategorySerializer(categories, many=True)
        return Response(serializer.data)
    