from django.shortcuts import render, redirect
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from .permissions import IsActiveUser, IsVerifiedUser
from django.contrib.auth import get_user_model, authenticate
from django.views.generic import View
from django.http import HttpResponse, JsonResponse
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from .models import Cart, CartItem, UserProfile, AuthToken, LegalProfile
from .serializers import (
    CartSerializer, CartItemSerializer, AddToCartSerializer, 
    UserProfileSerializer, UserSerializer, UserRegistrationSerializer,
    PasswordResetSerializer, PasswordResetConfirmSerializer, 
    EmailVerificationSerializer, AuthTokenSerializer, AuthResponseSerializer,
    UserDetailSerializer, LoginSerializer, LegalProfileSerializer
)
from tool.models import Tool
from order.models import Order
from order.serializers import OrderDraftSerializer
from .tasks import send_verification_email, send_password_reset_email, send_welcome_email
from .services import AuthService, UserService, TokenService
from .oauth_views import OAuth2LoginView, OAuth2URLView
import logging
from django.conf import settings
from tool.serializers import ToolListSerializer
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from .serializers import get_phone_search_variants
from django.core.cache import cache

User = get_user_model()
logger = logging.getLogger('account.views')

# Переиспользуемые схемы для Swagger
register_schema = openapi.Schema(
    type=openapi.TYPE_OBJECT,
    required=['first_name', 'last_name', 'password', 'password_confirm'],
    properties={
        'email': openapi.Schema(type=openapi.TYPE_STRING, format='email', description='Email (можно без телефона — тогда требуется подтверждение email)'),
        'phone': openapi.Schema(type=openapi.TYPE_STRING, description='Телефон в формате +7XXXXXXXXXX или 8XXXXXXXXXX (можно не указывать)'),
        'first_name': openapi.Schema(type=openapi.TYPE_STRING, max_length=20, description='Имя (кириллица или латиница, максимум 20 символов)'),
        'last_name': openapi.Schema(type=openapi.TYPE_STRING, max_length=20, description='Фамилия (кириллица или латиница, максимум 20 символов)'),
        'middle_name': openapi.Schema(type=openapi.TYPE_STRING, max_length=20, description='Отчество (необязательно, кириллица или латиница, максимум 20 символов)'),
        'password': openapi.Schema(type=openapi.TYPE_STRING, min_length=8),
        'password_confirm': openapi.Schema(type=openapi.TYPE_STRING),
    }
)

login_schema = openapi.Schema(
    type=openapi.TYPE_OBJECT,
    required=['login', 'password'],
    properties={
        'login': openapi.Schema(type=openapi.TYPE_STRING, description='Email или телефон'),
        'password': openapi.Schema(type=openapi.TYPE_STRING),
    }
)

success_response = openapi.Response(
    description="Успешный ответ",
    schema=openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'refresh': openapi.Schema(type=openapi.TYPE_STRING),
            'access': openapi.Schema(type=openapi.TYPE_STRING),
            'user': openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'id': openapi.Schema(type=openapi.TYPE_INTEGER),
                    'email': openapi.Schema(type=openapi.TYPE_STRING),
                    'phone_number': openapi.Schema(type=openapi.TYPE_STRING, nullable=True),
                    'name': openapi.Schema(type=openapi.TYPE_STRING),
                    'avatar': openapi.Schema(type=openapi.TYPE_STRING, nullable=True),
                }
            ),
            'token_type': openapi.Schema(type=openapi.TYPE_STRING),
            'expires_in': openapi.Schema(type=openapi.TYPE_INTEGER),
            'email_verified': openapi.Schema(type=openapi.TYPE_BOOLEAN),
            'message': openapi.Schema(type=openapi.TYPE_STRING),
        }
    )
)

error_response = openapi.Response(
    description="Ошибка",
    schema=openapi.Schema(
        type=openapi.TYPE_OBJECT,
        properties={
            'error': openapi.Schema(type=openapi.TYPE_STRING),
        }
    )
)

class AuthViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    
    @swagger_auto_schema(
        request_body=register_schema,
        responses={201: success_response, 400: error_response}
    )
    @action(detail=False, methods=['post'])
    def register(self, request):
        """Регистрация нового пользователя (по email или только по телефону)"""
        try:
            email = request.data.get('email', '').strip()
            phone = request.data.get('phone', '').strip()
            
            # Определяем тип регистрации для логирования
            registration_type = "с email" if email else "только по телефону"
            logger.info(f"Попытка регистрации {registration_type}: {email or phone}")
            
            serializer = UserRegistrationSerializer(data=request.data)
            if not serializer.is_valid():
                logger.warning(f"Ошибка валидации при регистрации: {serializer.errors}")
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
            user = serializer.save()
            
            # Определяем тип регистрации по email
            is_phone_only_registration = user.email.startswith('phone_') and user.email.endswith('@temp.local')
            
            # Проверяем статус верификации email в профиле
            email_already_verified = hasattr(user, 'profile') and user.profile.email_verified
            
            # Отправляем email для подтверждения только если email НЕ подтвержден
            if not is_phone_only_registration and not email_already_verified:
                send_verification_email.delay(user.id)
            
            # Генерируем JWT токены
            tokens = TokenService.generate_tokens(user)
            
            # Сериализуем полную информацию о пользователе
            user_data = AuthResponseSerializer(user).data
            
            # Формируем сообщение в зависимости от типа регистрации
            if is_phone_only_registration:
                message = 'Регистрация по телефону пройдена успешно.'
                logger.info(f"Пользователь зарегистрирован по телефону: {user.id} ({phone}) с username: {user.username}")
            else:
                message = 'Регистрация пройдена. Подтвердите email.'
                logger.info(f"Пользователь зарегистрирован с email: {user.id} ({user.email}) с username: {user.username}")
            
            return Response({
                'refresh': tokens['refresh'],
                'access': tokens['access'],
                'user': user_data,
                'token_type': tokens['token_type'],
                'expires_in': tokens['expires_in'],
                'email_verified': tokens['email_verified'],
                'message': message
            }, status=status.HTTP_201_CREATED)
            
        except Exception as e:
            logger.error(f"Неожиданная ошибка при регистрации: {e}", exc_info=True)
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    @swagger_auto_schema(
        request_body=login_schema,
        responses={200: success_response, 400: error_response, 401: error_response}
    )
    @action(detail=False, methods=['post'])
    def login(self, request):
        """Вход в систему по email или телефону"""
        try:
            serializer = LoginSerializer(data=request.data)
            if not serializer.is_valid():
                logger.warning(f"Ошибка валидации при входе: {serializer.errors}")
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
            login = serializer.validated_data['login']
            password = serializer.validated_data['password']
            
            # Оптимизированный поиск пользователя
            user = self._get_user_by_login(login)
            
            if user is None:
                logger.warning(f"Попытка входа с несуществующим login: {login}")
                return Response(
                    {'error': 'Пользователь не найден'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Проверяем пароль
            if not user.check_password(password):
                logger.warning(f"Неверный пароль для пользователя: {user.id}")
                return Response(
                    {'error': 'Неверный пароль'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Отправляем уведомление о подтверждении email для неактивных пользователей
            # Временно отключено из-за проблем с Redis
            # if not user.is_active:
            #     send_verification_email.delay(user.id)
            
            # Генерируем JWT токены
            tokens = TokenService.generate_tokens(user)
            
            logger.info(f"Успешный вход пользователя: {user.id} ({user.username})")
            
            # Сериализуем полную информацию о пользователе
            user_data = AuthResponseSerializer(user).data
            
            return Response({
                'refresh': tokens['refresh'],
                'access': tokens['access'],
                'user': user_data,
                'token_type': tokens['token_type'],
                'expires_in': tokens['expires_in'],
                'email_verified': tokens['email_verified'],
                'message': 'Вход выполнен успешно'
            })
            
        except Exception as e:
            logger.error(f"Неожиданная ошибка при входе: {e}", exc_info=True)
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def _get_user_by_login(self, login):
        """Оптимизированный поиск пользователя по email, username или телефону"""
        
        login = (login or '').strip()
        
        # 1. Сначала пытаемся найти по email (без учета регистра)
        if login and '@' in login and not login.endswith('@temp.local'):
            email_qs = User.objects.filter(email__iexact=login)
            if email_qs.exists():
                user = email_qs.order_by('-is_active', '-date_joined', '-id').first()
                logger.info(f"Пользователь найден по email {login}: {user.id}")
                return user
        
        # 2. Затем ищем по username
        username_qs = User.objects.filter(username=login)
        if username_qs.exists():
            user = username_qs.order_by('-is_active', '-date_joined', '-id').first()
            logger.info(f"Пользователь найден по username {login}: {user.id}")
            return user
        
        # 3. Наконец ищем по телефону
        try:
            phone_variants = get_phone_search_variants(login)
            if phone_variants:
                logger.info(f"Поиск пользователя по телефону: {login} -> варианты: {phone_variants}")
                
                # Поиск в базе
                found_profiles = UserProfile.objects.select_related('user').filter(
                    phone__in=phone_variants
                ).exclude(phone='').exclude(phone__isnull=True)
                
                if found_profiles.exists():
                    best_profile = found_profiles.order_by('-user__is_active', '-user__date_joined', '-user__id').first()
                    logger.info(f"Пользователь найден по телефону {login}: {best_profile.user.id}")
                    return best_profile.user
                
                logger.warning(f"Пользователь с телефоном {login} не найден в базе")
            else:
                logger.warning(f"Не удалось распознать телефон: {login}")
        except Exception as e:
            logger.error(f"Ошибка поиска по телефону {login}: {e}", exc_info=True)
        
        return None
    
    

    
    @swagger_auto_schema(
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['email'],
            properties={'email': openapi.Schema(type=openapi.TYPE_STRING, format='email')}
        ),
        responses={200: success_response, 400: error_response}
    )
    @action(detail=False, methods=['post'])
    def password_reset(self, request):
        """Запрос сброса пароля"""
        try:
            serializer = PasswordResetSerializer(data=request.data)
            if not serializer.is_valid():
                logger.warning(f"Ошибка валидации при сбросе пароля: {serializer.errors}")
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
            email = serializer.validated_data['email']
            
            # Если дублируется email, выбираем одного пользователя (активного/нового)
            user = User.objects.filter(email__iexact=email).order_by('-is_active', '-date_joined', '-id').first()
            send_password_reset_email.delay(user.id)
            
            logger.info(f"Запрос сброса пароля для пользователя: {user.id}")
            return Response({
                'message': 'Инструкции по сбросу пароля отправлены на email'
            })
            
        except User.DoesNotExist:
            logger.warning(f"Попытка сброса пароля для несуществующего email: {request.data.get('email')}")
            return Response(
                {'error': 'Пользователь с таким email не найден'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            logger.error(f"Неожиданная ошибка при сбросе пароля: {e}", exc_info=True)
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    @swagger_auto_schema(
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['pin_code', 'new_password', 'new_password_confirm'],
            properties={
                'pin_code': openapi.Schema(type=openapi.TYPE_STRING, min_length=6, max_length=6),
                'new_password': openapi.Schema(type=openapi.TYPE_STRING, min_length=8),
                'new_password_confirm': openapi.Schema(type=openapi.TYPE_STRING),
            }
        ),
        responses={200: success_response, 400: error_response}
    )
    @action(detail=False, methods=['post'])
    def password_reset_confirm(self, request):
        """Подтверждение сброса пароля по PIN-коду"""
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if serializer.is_valid():
            pin_code = serializer.validated_data['pin_code']
            new_password = serializer.validated_data['new_password']
            
            # Проверяем PIN-код через сервис
            auth_token = AuthService.verify_pin_code(pin_code, 'password_reset')
            
            if not auth_token:
                return Response(
                    {'error': 'Недействительный или истекший PIN-код сброса пароля'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Сбрасываем пароль через сервис
            UserService.reset_user_password(auth_token.user, new_password)
            
            # Помечаем токен как использованный
            AuthService.mark_token_used(auth_token)
            
            logger.info(f"Пароль изменен для пользователя: {auth_token.user.id} (PIN-код: {pin_code})")
            return Response({
                'message': 'Пароль успешно изменен'
            })
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    @swagger_auto_schema(
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['email'],
            properties={'email': openapi.Schema(type=openapi.TYPE_STRING, format='email')}
        ),
        responses={200: success_response, 400: error_response}
    )
    @action(detail=False, methods=['post'])
    def resend_verification(self, request):
        """Повторная отправка email для подтверждения"""
        email = request.data.get('email')
        
        if not email:
            return Response(
                {'error': 'Необходимо указать email'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            user = User.objects.get(email=email)
            
            if user.is_active:
                return Response(
                    {'error': 'Пользователь уже подтвержден'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Отправляем email для подтверждения
            send_verification_email.delay(user.id)
            
            logger.info(f"Повторная отправка email подтверждения для пользователя: {user.id}")
            return Response({
                'message': 'Email для подтверждения отправлен'
            })
            
        except User.DoesNotExist:
            logger.warning(f"Попытка повторной отправки email для несуществующего пользователя: {email}")
            return Response(
                {'error': 'Пользователь с таким email не найден'},
                status=status.HTTP_400_BAD_REQUEST
            )

    @swagger_auto_schema(
        method='post',
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['code'],
            properties={
                'code': openapi.Schema(type=openapi.TYPE_STRING, description='Authorization code from OAuth2 provider')
            }
        ),
        responses={200: success_response, 400: error_response, 401: error_response}
    )
    @swagger_auto_schema(
        method='get',
        manual_parameters=[
            openapi.Parameter('code', openapi.IN_QUERY, description='Authorization code from Google OAuth', type=openapi.TYPE_STRING, required=True),
            openapi.Parameter('state', openapi.IN_QUERY, description='OAuth state parameter', type=openapi.TYPE_STRING),
        ],
        responses={200: success_response, 400: error_response, 401: error_response}
    )
    @action(detail=False, methods=['get', 'post'], url_path='oauth2/(?P<backend>[^/.]+)/login')
    def oauth2_login(self, request, backend):
        """OAuth2 login endpoint"""
        from .oauth_views import OAuth2LoginView
        view = OAuth2LoginView()
        view.request = request
        view.kwargs = {'backend': backend}
        return view.get(request, backend)

    @swagger_auto_schema(
        responses={200: openapi.Response(
            description="OAuth2 URL",
            schema=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'auth_url': openapi.Schema(type=openapi.TYPE_STRING),
                    'backend': openapi.Schema(type=openapi.TYPE_STRING)
                }
            )
        )}
    )
    @action(detail=False, methods=['get'], url_path='oauth2/(?P<backend>[^/.]+)/url')
    def oauth2_url(self, request, backend):
        """Get OAuth2 authorization URL"""
        from .oauth_views import OAuth2URLView
        view = OAuth2URLView()
        view.request = request
        view.kwargs = {'backend': backend}
        return view.get(request, backend)

    @action(detail=False, methods=['post'], url_path='oauth2/refresh')
    def oauth2_refresh(self, request):
        """Exchange temporary OAuth2 access token for full JWT tokens"""
        try:
            access_token = request.data.get('access_token')
            
            if not access_token:
                return Response(
                    {'error': 'Access token is required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            try:
                # Декодируем токен
                token = AccessToken(access_token)
                user_id = token.get('user_id')
                
                if not user_id:
                    return Response(
                        {'error': 'Invalid token format'},
                        status=status.HTTP_401_UNAUTHORIZED
                    )
                user = User.objects.get(id=user_id)
                
                if not user.is_active:
                    return Response(
                        {'error': 'User account is inactive'},
                        status=status.HTTP_401_UNAUTHORIZED
                    )
                
                tokens = TokenService.generate_tokens(user)
                
                
                logger.info(f"OAuth2 token exchange successful for user: {user.id}")
                
                return Response({
                    'refresh': tokens['refresh'],
                    'access': tokens['access'],
                    'email_verified': tokens['email_verified'],
                    'message': 'OAuth2 authentication completed successfully'
                })
                
            except (InvalidToken, TokenError) as e:
                logger.warning(f"Invalid OAuth2 access token: {e}")
                return Response(
                    {'error': 'Invalid or expired access token'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            except User.DoesNotExist:
                logger.warning(f"User not found for OAuth2 token exchange: {user_id}")
                return Response(
                    {'error': 'User not found'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
                
        except Exception as e:
            logger.error(f"OAuth2 token exchange error: {e}", exc_info=True)
            return Response(
                {'error': 'Internal server error'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )



class UserViewSet(viewsets.ViewSet):
    """ViewSet только для операций с текущим пользователем"""
    permission_classes = [IsAuthenticated]
    
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'Authorization',
                openapi.IN_HEADER,
                description='Bearer token',
                type=openapi.TYPE_STRING,
                required=True
            )
        ],
        responses={200: openapi.Response('Информация о пользователе', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 401: error_response}
    )
    @action(detail=False, methods=['get'])
    def me(self, request):
        """Получить информацию о текущем пользователе"""
        serializer = UserDetailSerializer(request.user)
        return Response(serializer.data)
    
    
    @swagger_auto_schema(
        request_body=UserProfileSerializer,
        responses={200: openapi.Response('Профиль пользователя', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 400: error_response, 404: error_response}
    )
    @action(detail=False, methods=['put'])
    def update_profile(self, request):
        """Обновить профиль пользователя"""
        try:
            profile = request.user.profile
            serializer = UserProfileSerializer(profile, data=request.data, partial=True, context={'request': request})
            
            if serializer.is_valid():
                serializer.save()
                logger.info(f"Профиль обновлен для пользователя: {request.user.id}")
                return Response(serializer.data)
            
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
        except UserProfile.DoesNotExist:
            return Response(
                {'error': 'Профиль не найден'},
                status=status.HTTP_404_NOT_FOUND
            )
    
    @swagger_auto_schema(
        request_body=UserProfileSerializer,
        responses={200: openapi.Response('Профиль пользователя', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 400: error_response, 404: error_response}
    )
    @action(detail=False, methods=['patch'])
    def update_data(self, request):
        """Обновить данные пользователя для заказа (паспорт, дата рождения и т.д.)"""
        try:
            profile = request.user.profile
            serializer = UserProfileSerializer(profile, data=request.data, partial=True, context={'request': request})
            
            if serializer.is_valid():
                serializer.save()
                logger.info(f"Данные пользователя обновлены для заказа: {request.user.id}")
                return Response(serializer.data)
            
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
        except UserProfile.DoesNotExist:
            return Response(
                {'error': 'Профиль не найден'},
                status=status.HTTP_404_NOT_FOUND
            )
    
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'Authorization',
                openapi.IN_HEADER,
                description='Bearer token',
                type=openapi.TYPE_STRING,
                required=True
            )
        ],
        responses={200: openapi.Response('Профиль юридического лица', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 404: error_response}
    )
    @action(detail=False, methods=['get'], url_path='me_legal')
    def me_legal(self, request):
        """Получить профиль юридического лица текущего пользователя"""
        try:
            legal_profile = request.user.profile.legal_profile
            serializer = LegalProfileSerializer(legal_profile)
            return Response(serializer.data)
        except LegalProfile.DoesNotExist:
            return Response(
                {'error': 'Профиль юридического лица не найден'},
                status=status.HTTP_404_NOT_FOUND
            )
    
    @swagger_auto_schema(
        responses={200: openapi.Response('Профиль юридического лица', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 404: error_response}
    )
    @action(detail=False, methods=['get'], url_path='me_legal')
    def get_legal_profile(self, request):
        """Получить профиль юридического лица (GET)"""
        try:
            # Получаем или создаем профиль юридического лица
            legal_profile, created = LegalProfile.objects.get_or_create(
                user_profile=request.user.profile,
                defaults={}
            )
            
            serializer = LegalProfileSerializer(legal_profile)
            return Response(serializer.data)
            
        except Exception as e:
            logger.error(f"Ошибка получения профиля юридического лица: {e}")
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @swagger_auto_schema(
        request_body=LegalProfileSerializer,
        responses={200: openapi.Response('Профиль юридического лица', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 201: openapi.Response('Профиль юридического лица создан', schema=openapi.Schema(type=openapi.TYPE_OBJECT)), 400: error_response}
    )
    @action(detail=False, methods=['patch'], url_path='me_legal_update')
    def update_legal_profile(self, request):
        """Создать или обновить профиль юридического лица (PATCH)"""
        try:
            # Получаем или создаем профиль юридического лица
            legal_profile, created = LegalProfile.objects.get_or_create(
                user_profile=request.user.profile,
                defaults={}
            )
            
            # Обновляем данные
            serializer = LegalProfileSerializer(legal_profile, data=request.data, partial=True, context={'request': request})
            if serializer.is_valid():
                serializer.save()
                
                action = "создан" if created else "обновлен"
                logger.info(f"Профиль юридического лица {action} для пользователя: {request.user.id}")
                
                return Response(
                    serializer.data, 
                    status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
                )
            
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
        except Exception as e:
            logger.error(f"Ошибка создания/обновления профиля юридического лица: {e}")
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'Authorization',
                openapi.IN_HEADER,
                description='Bearer token',
                type=openapi.TYPE_STRING,
                required=True
            )
        ],
        responses={200: openapi.Response('Список заказов', schema=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(type=openapi.TYPE_OBJECT)
        )), 401: error_response}
    )
    @action(detail=False, methods=['get'])
    def orders(self, request):
        """Получить все заказы текущего пользователя"""
        try:
            # Получаем все заказы пользователя
            orders = Order.objects.filter(user=request.user).order_by('-created_at')
            
            # Сериализуем заказы
            serializer = OrderDraftSerializer(orders, many=True)
            
            logger.info(f"Получены заказы пользователя {request.user.id}: {orders.count()} заказов")
            
            return Response(serializer.data)
            
        except Exception as e:
            logger.error(f"Ошибка получения заказов пользователя {request.user.id}: {str(e)}")
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class CartViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]
    
    def get_cart(self):
        """Получить или создать корзину для авторизованного пользователя"""
        cart, created = Cart.objects.get_or_create(user=self.request.user)
        return cart
    
    def get_object(self, tool_id):
        """Получить объект CartItem по tool_id"""
        try:
            cart = self.get_cart()
            return CartItem.objects.get(cart=cart, tool__tool_id=tool_id)
        except CartItem.DoesNotExist:
            return None
    
    def list(self, request):
        """Получить корзину пользователя - возвращает массив инструментов"""
        cart = self.get_cart()
        tool_ids = [item.tool.tool_id for item in cart.items.all()]
        
        try:
            tools = Tool.objects.filter(tool_id__in=tool_ids, status='available')
            
            from tool.serializers import ToolListSerializer
            tools_data = ToolListSerializer(tools, many=True).data
            
            return Response(tools_data)
            
        except Exception as e:
            logger.error(f"Ошибка получения инструментов корзины: {e}")
            return Response(
                {'error': 'Ошибка получения данных'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    @swagger_auto_schema(
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['tool_id'],
            properties={
                'tool_id': openapi.Schema(type=openapi.TYPE_INTEGER, description='ID инструмента')
            }
        ),
        responses={
            200: openapi.Response('Инструмент добавлен в корзину', examples={
                'application/json': {'message': 'Инструмент добавлен в корзину', 'tool_id': 123}
            }),
            400: error_response,
            404: error_response
        }
    )
    def create(self, request):
        """Добавить инструмент в корзину по tool_id"""
        tool_id = request.data.get('tool_id')
        
        if not tool_id:
            return Response(
                {'error': 'Необходимо указать tool_id'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            tool = Tool.objects.get(tool_id=tool_id, status='available')
        except Tool.DoesNotExist:
            return Response(
                {'error': 'Инструмент не найден или недоступен'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        cart = self.get_cart()
        
        # Проверить, есть ли уже такой товар в корзине
        cart_item, created = CartItem.objects.get_or_create(
            cart=cart,
            tool=tool
        )
        
        if not created:
            return Response({
                'message': 'Инструмент уже в корзине',
                'tool_id': tool_id
            })
        
        return Response({
            'message': 'Инструмент добавлен в корзину',
            'tool_id': tool_id
        })

    @swagger_auto_schema(
        responses={
            200: openapi.Response('Инструмент удален из корзины', examples={
                'application/json': {'message': 'Инструмент удален из корзины', 'tool_id': 123}
            }),
            404: error_response
        }
    )
    def destroy(self, request, pk=None):
        """Удалить инструмент из корзины по tool_id"""
        tool_id = pk
        
        if not tool_id:
            return Response(
                {'error': 'Необходимо указать tool_id'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        cart_item = self.get_object(tool_id)
        if not cart_item:
            return Response(
                {'error': 'Инструмент не найден в корзине'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        cart_item.delete()
        
        return Response({
            'message': 'Инструмент удален из корзины',
            'tool_id': tool_id
        })

    @action(detail=False, methods=['post'], permission_classes=[AllowAny])
    def notauth(self, request):
        """Получить информацию о товарах по массиву ID (без авторизации)"""
        tool_ids = request.data.get('tool_ids', [])
        
        if not tool_ids:
            return Response(
                {'error': 'Необходимо передать массив tool_ids'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            tools = Tool.objects.filter(tool_id__in=tool_ids, status='available')
            tools_data = ToolListSerializer(tools, many=True).data
            
            return Response(tools_data)
            
        except Exception as e:
            logger.error(f"Ошибка получения инструментов: {e}")
            return Response(
                {'error': 'Ошибка получения данных'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    @action(detail=False, methods=['delete'])
    def clear_cart(self, request):
        """Очистить всю корзину пользователя"""
        try:
            cart = self.get_cart()
            cart_items = cart.items.all()
            deleted_count = cart_items.count()
            
            cart_items.delete()
        
            logger.info(f"корзина пользователя {request.user.id} очищена. Удалено {deleted_count} товаров")
        
            return Response({
            'message': f'Корзина очищена. Удалено {deleted_count} товаров',
            'deleted_count': deleted_count
            }, status=status.HTTP_200_OK)
        
        except Exception as e:
            logger.error(f"Ошибка при очистке корзины пользователя {request.user.id}: {str(e)}")
            return Response(
                {'error': 'Внутренняя ошибка сервера'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class UserProfileViewSet(viewsets.ModelViewSet):
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        # Проверка для Swagger
        if getattr(self, 'swagger_fake_view', False):
            return UserProfile.objects.none()
        return UserProfile.objects.filter(user=self.request.user)
    
    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
    
    def perform_update(self, serializer):
        serializer.save(user=self.request.user)

# View для прямого подтверждения email (для ссылок из email)
class EmailVerificationView(View):
    """Прямое подтверждение email по ссылке из письма"""
    
    def get(self, request, token):
        """GET /account/verify-email/<token>/ - подтверждение email с редиректом"""
        try:
            # Проверяем токен
            auth_token = AuthService.verify_token(token, 'email_verify')
            
            if not auth_token:
                # Редирект на фронт с ошибкой
                return redirect(f"{settings.FRONTEND_URL}/verify-email?status=error&message=invalid_token")
            
            # Подтверждаем email
            user = UserService.verify_user_email(auth_token.user)
            AuthService.mark_token_used(auth_token)
            
            # Отправляем приветственный email
            send_welcome_email.delay(user.id)
            
            # Генерируем JWT токены
            tokens = TokenService.generate_tokens(user)
            
            logger.info(f"Email подтвержден для пользователя: {user.id}")
            
            # Редирект на фронт с токенами в URL параметрах
            redirect_url = (
                f"{settings.FRONTEND_URL}/verify-email?"
                f"status=success&"
                f"access={tokens['access']}&"
                f"refresh={tokens['refresh']}&"
                f"user_id={user.id}"
            )
            
            return redirect(redirect_url)
            
        except Exception as e:
            logger.error(f"Ошибка подтверждения email: {str(e)}")
            return redirect(f"{settings.FRONTEND_URL}/verify-email?status=error&message=server_error")

# View для прямого сброса пароля
class PasswordResetView(View):
    """Прямой сброс пароля по ссылке из email"""
    
    def get(self, request, token):
        """GET /account/reset-password/<token>/ - переход на форму сброса пароля"""
        try:
            # Проверяем токен
            auth_token = AuthService.verify_token(token, 'password_reset')
            
            if not auth_token:
                return redirect(f"{settings.FRONTEND_URL}/reset-password?status=error&message=invalid_token")
            
            # Редирект на фронт с валидным токеном
            return redirect(f"{settings.FRONTEND_URL}/reset-password?token={token}")
            
        except Exception as e:
            logger.error(f"Ошибка перехода к сбросу пароля: {str(e)}")
            return redirect(f"{settings.FRONTEND_URL}/reset-password?status=error&message=server_error")
