from django.shortcuts import render
from rest_framework import viewsets, status, serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.exceptions import ValidationError
from .models import Order, OrderItem, Review
from .serializers import (
    CreateOrderSerializer, OrderDraftSerializer, OrderCustomerDataSerializer, OrderFinalSerializer,
    ReviewSerializer,
)
from .services import OrderService
import logging
from django.utils import timezone
from django.db import transaction
from datetime import datetime, timedelta
from django.utils.dateparse import parse_datetime
from tool.models import Tool
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from .business_logic.validators import CheckoutPendingOrdersValidator
from .models import Location

logger = logging.getLogger(__name__)

class CheckoutViewSet(viewsets.ModelViewSet):
    """ViewSet для процесса checkout заказа
    
    Архитектура checkout:
    1. POST /checkout/ - создание черновика (c=1)
    2. PATCH /users/update_data/ - обновление профиля пользователя (паспорт, дата рождения и т.д.)
    3. PATCH /checkout/{id}/update_customer_data/ - установка типа данных заказчика (c=2)
    4. GET /checkout/{id}/get_contract/ - получение договора для ознакомления
    5. PATCH /checkout/{id}/finalize/ - принятие договора и оферты, создание платежа (c=3)
    6. POST /checkout/{id}/upload_receipt/ - загрузка чека об оплате
    
    Примечания:
    - Данные профиля (паспорт, дата рождения) обновляются через API users/update_data
    - Для юр лиц используется существующий API users/me_legal (POST/PUT)
    - Заказ только ссылается на профиль и устанавливает тип данных заказчика
    - Договор считается подписанным автоматически при finalize
    - После finalize создается платеж и отправляются реквизиты
    - Клиент загружает чек, менеджер проверяет и подтверждает оплату
    """
    serializer_class = CreateOrderSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        """Показываем только заказы текущего пользователя в процессе checkout"""
        # Проверяем, не является ли это Swagger fake view
        if getattr(self, 'swagger_fake_view', False):
            return Order.objects.none()
            
        return Order.objects.filter(
            user=self.request.user,
            status=Order.Status.DRAFT
        ).exclude(status=Order.Status.CANCELED)
    
    def get_serializer_class(self):
        """Выбираем сериализатор в зависимости от действия"""
        if self.action == 'create':
            return CreateOrderSerializer
        elif self.action == 'update_customer_data':
            return OrderCustomerDataSerializer
        elif self.action == 'finalize':
            return OrderFinalSerializer
        else:
            return OrderDraftSerializer
    
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Создать черновик заказа (c=1)"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        data = serializer.validated_data
        
        # Парсим дату начала
        start_date = data['start_date']
        # Используем текущее время вместо 00:00
        current_time = timezone.now().time()
        start_date = timezone.make_aware(
            datetime.combine(start_date, current_time)
        )
        
        # Проверяем, есть ли уже активный черновик у пользователя
        existing_draft = Order.objects.filter(
            user=request.user,
            status=Order.Status.DRAFT,
            order_type=Order.OrderType.RENTAL
        ).first()
        
        if existing_draft:
            raise serializers.ValidationError(
                "У вас уже есть активный черновик заказа. Сначала завершите или отмените его."
            )
        
        # Проверяем, что у пользователя нет заказов в статусе pending
        CheckoutPendingOrdersValidator.validate_no_pending_orders(request.user)
        
        # Получаем первую доступную location или создаем по умолчанию
        try:
            location = Location.objects.first()
            if not location:
                # Создаем location по умолчанию если нет ни одной
                location = Location.objects.create(
                    name='Основная локация',
                    address='Адрес по умолчанию',
                    phone=''
                )
        except Exception as e:
            logger.error(f"Ошибка при получении location: {e}")
            location = None
        
        # Создаем новый заказ со статусом DRAFT
        order = Order.objects.create(
            user=request.user,
            status=Order.Status.DRAFT,
            order_type=Order.OrderType.RENTAL,
            start_date=start_date,
            work_address='',
            location=location,  # Используем полученную location
            checkout_step='draft'
        )
        
        # Автоматически связываем профиль пользователя
        profile = order.auto_link_user_profile()
        if profile:
            logger.info(f"Профиль {profile.id} связан с заказом {order.id}")
        else:
            logger.warning(f"Не удалось связать профиль с заказом {order.id}")
        
        logger.info(f"Создан новый черновик заказа {order.id}")
        
        # Проверяем доступность всех инструментов перед созданием заказа
        for item_data in data['tool_ids']:
            tool_id = item_data['tool_id']
            rental_days = item_data['end_date']
            quantity = item_data['quantity']
            
            try:
                tool = Tool.objects.get(tool_id=tool_id)
            except Tool.DoesNotExist:
                raise serializers.ValidationError(f"Инструмент с ID {tool_id} не найден")
            
            end_date = start_date + timedelta(days=rental_days)
            availability = OrderItem.check_tool_availability(
                tool_id=tool_id,
                start_date=start_date,
                end_date=end_date,
                requested_quantity=quantity
            )
            
            if not availability.get('available', False):
                raise serializers.ValidationError(
                    f"Инструмент {tool.name} недоступен: {availability.get('message', 'Недостаточно единиц')}"
                )
        
        # Создаем позиции заказа (после проверки доступности)
        for item_data in data['tool_ids']:
            tool_id = item_data['tool_id']
            rental_days = item_data['end_date']
            quantity = item_data['quantity']
            
            tool = Tool.objects.get(tool_id=tool_id)  # Уже проверили что существует
            
            # Создаем позицию
            OrderItem.objects.create(
                order=order,
                tool=tool,
                quantity=quantity,
                rental_days=rental_days,
                start_date=start_date
            )
        
        # Обновляем end_date заказа
        order.update_order_dates_from_items()
        
        # Возвращаем созданный/обновленный заказ
        result_serializer = OrderDraftSerializer(order)
        
        return Response(result_serializer.data, status=status.HTTP_201_CREATED)
    
    def retrieve(self, request, pk=None):
        """Получить текущее состояние заказа в checkout"""
        order = self.get_object()
        
        logger.info(f"Получение заказа {order.id} с checkout_step: {order.checkout_step}")
        
        # Выбираем сериализатор в зависимости от этапа checkout
        if order.checkout_step == 'draft':
            serializer = OrderDraftSerializer(order)
            logger.info(f"Используется OrderDraftSerializer для заказа {order.id}")
        elif order.checkout_step == 'customer_data':
            serializer = OrderCustomerDataSerializer(order, context={'order': order})
            logger.info(f"Используется OrderCustomerDataSerializer для заказа {order.id}")
        elif order.checkout_step == 'finished':
            serializer = OrderFinalSerializer(order)
            logger.info(f"Используется OrderFinalSerializer для заказа {order.id}")
        else:
            serializer = OrderDraftSerializer(order)
            logger.info(f"Используется OrderDraftSerializer (по умолчанию) для заказа {order.id}")
        
        serialized_data = serializer.data
        logger.info(f"Данные заказа {order.id} сериализованы: {serialized_data}")
        
        return Response(serialized_data)
    
    @action(detail=True, methods=['patch'])
    def update_customer_data(self, request, pk=None):
        """Обновить данные заказчика (c=2) - только тип данных заказчика"""
        order = self.get_object()
        
        # Автоматически связываем профиль пользователя, если он не связан
        if not order.user_profile:
            logger.info(f"Профиль не связан с заказом {order.id}, пытаемся автоматически связать")
            profile = order.auto_link_user_profile()
            if not profile:
                logger.error(f"Не удалось связать профиль с заказом {order.id}")
                return Response(
                    {"error": "Профиль пользователя не найден. Сначала заполните профиль через /users/me/"}, 
                    status=status.HTTP_400_BAD_REQUEST
                )
            logger.info(f"Профиль {profile.id} успешно связан с заказом {order.id}")
        
        if not order.can_be_edited():
            return Response(
                {"error": "Можно редактировать только черновики"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Проверяем что заказ еще не был обновлен
        if order.checkout_step != 'draft':
            return Response(
                {"error": "Данные заказчика уже были обновлены"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = OrderCustomerDataSerializer(data=request.data, context={'order': order})
        serializer.is_valid(raise_exception=True)
        
        # Валидируем что все обязательные поля переданы и профиль готов
        try:
            from order.business_logic.validators import CheckoutDataValidator
            CheckoutDataValidator.validate_customer_data_type(serializer.validated_data, order)
        except serializers.ValidationError as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            # Сохраняем payment_method и work_address
            order.payment_method = serializer.validated_data['payment_method']
            order.work_address = serializer.validated_data.get('work_address', '')
            
            # Используем OrderService для обновления данных
            OrderService.update_customer_data(order, serializer.validated_data)
            
            # Генерируем договор
            try:
                from services.document_service import DocumentService
                contract = DocumentService.generate_contract_for_order(order)
                if contract:
                    logger.info(f"Договор {contract.id} сгенерирован для заказа {order.id}")
                else:
                    logger.warning(f"Не удалось сгенерировать договор для заказа {order.id}")
            except Exception as e:
                logger.error(f"Ошибка генерации договора для заказа {order.id}: {str(e)}")
                return Response({
                    "error": "Ошибка генерации договора"
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            
            # Создаем платеж
            try:
                from payment.payment_service import PaymentService
                payment = PaymentService.create_payment_for_order(order, request.user)
                
                # Отправляем реквизиты для оплаты
                payment_details = OrderService.send_payment_details(payment)
                logger.info(f"Реквизиты отправлены для платежа {payment.payment_id}")
                
            except Exception as e:
                logger.error(f"Ошибка создания платежа для заказа {order.id}: {str(e)}")
                return Response({
                    "error": "Ошибка создания платежа"
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            
            # Обновляем checkout_step на customer_data, но оставляем статус DRAFT
            order.checkout_step = 'customer_data'
            order.save(update_fields=['checkout_step', 'work_address', 'payment_method'])
            
            logger.info(f"Обновлен тип данных заказчика для заказа {order.id}: {serializer.validated_data['customer_data_type']}")
            
            
            # Возвращаем обновленный заказ
            result_serializer = OrderCustomerDataSerializer(order, context={'order': order})
            return Response(result_serializer.data)
            
        except ValidationError as e:
            return Response({
                "error": str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Ошибка при обновлении данных заказчика: {str(e)}")
            return Response({
                "error": "Внутренняя ошибка сервера"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['get'])
    def get_contract(self, request, pk=None):
        """Получить договор для подписания"""
        order = self.get_object()
        
        if order.checkout_step != 'customer_data':
            return Response(
                {"error": "Договор доступен только после заполнения данных заказчика"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            # Получаем договор
            contract = order.contracts.first()
            if not contract:
                return Response(
                    {"error": "Договор не найден"}, 
                    status=status.HTTP_404_NOT_FOUND
                )
            
            # Возвращаем информацию о договоре
            return Response({
                'contract_id': contract.id,
                'contract_file_url': request.build_absolute_uri(contract.contract_file.url) if contract.contract_file else None,
                'order_id': order.id,
                'customer_data_type': order.customer_data_type
            })
            
        except Exception as e:
            logger.error(f"Ошибка получения договора для заказа {order.id}: {str(e)}")
            return Response({
                "error": "Внутренняя ошибка сервера"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    

    @action(detail=True, methods=['patch'])
    def finalize(self, request, pk=None):
        """Подтвердить договор и оферту, загрузить чек об оплате (checkout завершен)"""
        order = self.get_object()
        
        if order.checkout_step != 'customer_data':
            return Response(
                {"error": "Сначала нужно заполнить данные заказчика"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if order.status != Order.Status.DRAFT:
            return Response(
                {"error": "Заказ не в статусе черновика"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Проверяем, что договор еще не подтвержден
        if order.contract_accepted:
            return Response(
                {"error": "Договор уже подтвержден"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = OrderFinalSerializer(data=request.data, context={'order': order})
        serializer.is_valid(raise_exception=True)
        
        try:
            order.agreement_accepted = serializer.validated_data['agreement_accepted']
            order.contract_accepted = serializer.validated_data['contract_accepted']
            order.agreement_accepted_at = timezone.now()
            order.agreement_ip = request.META.get('REMOTE_ADDR')
            
            # Автоматически подписываем договор
            contract = order.contracts.first()
            if contract:
                contract.status = 'signed'
                contract.signed_at = timezone.now()
                contract.save(update_fields=['status', 'signed_at'])
                logger.info(f"Договор {contract.id} автоматически подписан для заказа {order.id}")
            
            order.status = Order.Status.WAITING_CONFIRM
            order.checkout_step = 'finished'
            
            order.save(update_fields=[
                'agreement_accepted', 'contract_accepted', 
                'agreement_accepted_at', 'agreement_ip', 'status', 'checkout_step'
            ])
            
            logger.info(f"Договор подтвержден для заказа {order.id}")
            
            # Получаем существующий платеж (должен быть создан в update_customer_data)
            from payment.models import Payment
            payment = order.payments.first()
            if not payment:
                return Response({
                    'error': 'Платеж не найден. Сначала выполните update_customer_data'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Обрабатываем чек в зависимости от способа оплаты
            receipt = serializer.validated_data.get('receipt')
            
            if order.payment_method == 'online':
                # Для онлайн оплаты чек обязателен
                if not receipt:
                    return Response({
                        'error': 'Для онлайн оплаты необходимо загрузить чек об оплате',
                        'payment_id': payment.payment_id,
                        'payment_status': payment.status
                    }, status=status.HTTP_400_BAD_REQUEST)
                
                # Сохраняем чек и переводим в статус проверки
                payment.receipt_upload = receipt
                payment.status = Payment.Status.PENDING_VERIFICATION
                payment.save(update_fields=['receipt_upload', 'status'])
                logger.info(f"Чек загружен для онлайн платежа {payment.payment_id}")
                
                return Response({
                    'message': 'Договор подтвержден, чек загружен и отправлен на проверку',
                    'order_id': order.id,
                    'status': order.status,
                    'payment_id': payment.payment_id,
                    'payment_status': payment.status,
                    'payment_method': order.payment_method
                })
                
            elif order.payment_method == 'cash':
                # Для наличной оплаты чек не требуется
                if receipt:
                    # Если чек все-таки загружен, сохраняем его
                    payment.receipt_upload = receipt
                    payment.status = Payment.Status.PENDING_VERIFICATION
                    payment.save(update_fields=['receipt_upload', 'status'])
                    logger.info(f"Чек загружен для наличного платежа {payment.payment_id}")
                    
                    return Response({
                        'message': 'Договор подтвержден, чек загружен и отправлен на проверку',
                        'order_id': order.id,
                        'status': order.status,
                        'payment_id': payment.payment_id,
                        'payment_status': payment.status,
                        'payment_method': order.payment_method
                    })
                else:
                    # Чек не загружен, что нормально для наличной оплаты
                    logger.info(f"Наличный платеж {payment.payment_id} создан без чека")
                    
                    return Response({
                        'message': 'Договор подтвержден, наличный платеж создан. Чек можно загрузить позже.',
                        'order_id': order.id,
                        'status': order.status,
                        'payment_id': payment.payment_id,
                        'payment_status': payment.status,
                        'payment_method': order.payment_method,
                        'next_step': 'upload_receipt_optional'
                    })
            
        except Exception as e:
            logger.error(f"Ошибка при подтверждении договора для заказа {order.id}: {str(e)}")
            return Response({
                "error": "Внутренняя ошибка сервера"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    
    @action(detail=True, methods=['post'])
    def create_order(self, request, pk=None):
        """Создать финальный заказ после checkout (order=3)"""
        order = self.get_object()
        
        if order.checkout_step != 'finished':
            return Response(
                {"error": "Checkout не завершен"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            # Создаем финальный заказ
            payment = order.create_final_order()
            
            logger.info(f"Создан финальный заказ {order.id} с платежом {payment.payment_id}")
            
            # Возвращаем созданный заказ
            result_serializer = OrderDraftSerializer(order, context={'order': order})
            return Response(result_serializer.data, status=status.HTTP_201_CREATED)
            
        except Exception as e:
            logger.error(f"Ошибка создания финального заказа {order.id}: {str(e)}")
            return Response({
                "error": "Внутренняя ошибка сервера"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['delete'])
    def cancel(self, request, pk=None):
        """Отменить черновик заказа"""
        order = self.get_object()
        
        # Проверяем что заказ можно отменить
        if not order.can_be_cancelled():
            return Response(
                {"error": "Заказ нельзя отменить. Можно отменить только заказы в статусах: черновик, ожидание подтверждения, ожидание оплаты без завершенных платежей"}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            # Логируем отмену
            logger.info(f"Пользователь {request.user.id} отменяет заказ {order.id}")
            
            # Меняем статус на отмененный вместо удаления
            order.checkout_step = 'finished'
            order.status = Order.Status.CANCELED
            order.save(update_fields=['status', 'checkout_step'])
            
            logger.info(f"Заказ {order.id} успешно отменен (статус: CANCELED)")
            
            return Response({
                "message": "Черновик заказа отменен",
                "order_id": order.id,
                "status": order.status
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            logger.error(f"Ошибка при отмене заказа {order.id}: {str(e)}")
            return Response({
                "error": "Внутренняя ошибка сервера"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=False, methods=['get'])
    def current_draft(self, request):
        """Получить текущий черновик пользователя"""
        draft = Order.objects.filter(
            user=request.user,
            status=Order.Status.DRAFT,
            order_type=Order.OrderType.RENTAL
        ).first()
        
        if draft:
            serializer = OrderDraftSerializer(draft)
            return Response(serializer.data)
        else:
            return Response({
                'message': 'У вас нет активного черновика заказа'
            }, status=status.HTTP_404_NOT_FOUND)

class ReviewViewSet(viewsets.ModelViewSet):
    serializer_class = ReviewSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Review.objects.none()
        return Review.objects.filter(user=self.request.user)
    
    def create(self, request, *args, **kwargs):
        """Создать отзыв"""
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            review = serializer.save(user=request.user)
            
            logger.info(f"Создан отзыв {review.id} пользователем {request.user}")
            
            return Response(
                {
                    'message': 'Отзыв успешно создан',
                    'review_id': review.id
                },
                status=status.HTTP_201_CREATED
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)