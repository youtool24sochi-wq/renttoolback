from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from django.contrib.auth import get_user_model
from social_django.utils import load_strategy, load_backend
from social_core.exceptions import MissingBackend, AuthTokenError, AuthForbidden
from .services import TokenService
from django.http import JsonResponse
from django.conf import settings
from django.http import HttpResponseRedirect
from urllib.parse import urlencode
import logging

User = get_user_model()
logger = logging.getLogger('account.oauth_views')

class OAuth2LoginView(APIView):
    permission_classes = [AllowAny]
    
    def get(self, request, backend=None):
        """Handle GET request from Google OAuth callback"""
        try:
            # Получаем backend из kwargs если не передан напрямую
            if not backend:
                backend = self.kwargs.get('backend', 'google-oauth2')
            
            logger.info(f"OAuth2 login attempt for backend: {backend}")
            logger.info(f"Request method: {request.method}")
            logger.info(f"Request GET params: {request.GET}")
            logger.info(f"Request kwargs: {getattr(self, 'kwargs', {})}")
            
            strategy = load_strategy(request)
            
            # Устанавливаем правильный redirect_uri - всегда используем продакшн домен
            redirect_uri = 'https://api.renttoolspeed.ru/api/v1/auth/oauth2/google-oauth2/login/'
            logger.info(f"Redirect_uri : {redirect_uri}")
            
            backend_obj = load_backend(strategy=strategy, name=backend, redirect_uri=redirect_uri)
            
            # Получаем код авторизации из GET параметров (Google отправляет код в URL)
            code = request.GET.get('code')
            state = request.GET.get('state')
            logger.info(f"Authorization code received: {code[:10]}..." if code else "No code")
            logger.info(f"State parameter: {state}")
            logger.info(f"Backend redirect_uri: {backend_obj.redirect_uri}")
            
            if not code:
                return Response({
                    'error': 'Authorization code is required'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Обмениваем код на токен доступа
            try:
                logger.info(f"Attempting to authenticate with code: {code[:10]}...")
                logger.info(f"Using redirect_uri: {redirect_uri}")
                
                # Используем правильный способ вызова do_auth
                user = backend_obj.do_auth(code, user=None)
                logger.info(f"Authentication successful, user: {user}")
                
            except Exception as auth_error:
                logger.error(f"Authentication error details: {auth_error}")
                logger.error(f"Error type: {type(auth_error).__name__}")
                raise auth_error
            
            if user and user.is_active:
                # Генерируем временный access токен для обмена
                temp_tokens = TokenService.generate_tokens(user)
                
                logger.info(f"OAuth2 login successful for user: {user.id}")
                
                # Редиректим на фронтенд только с временным access токеном
                frontend_url = settings.FRONTEND_URL
                params = {
                    'access_token': temp_tokens['access'],
                    'user_id': user.id,
                    'status': 'success'
                }
                
                redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
                return HttpResponseRedirect(redirect_url)
            else:
                # Редиректим на фронтенд с ошибкой
                
                frontend_url = settings.FRONTEND_URL
                params = {
                    'status': 'error',
                    'error': 'User authentication failed'
                }
                redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
                return HttpResponseRedirect(redirect_url)
                
        except MissingBackend:
            # Редиректим на фронтенд с ошибкой

            
            frontend_url = settings.FRONTEND_URL
            params = {
                'status': 'error',
                'error': f'Backend {backend} not found'
            }
            redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
            return HttpResponseRedirect(redirect_url)
        except AuthTokenError as e:
            logger.error(f"OAuth2 token error: {e}")
            # Редиректим на фронтенд с ошибкой

            
            frontend_url = settings.FRONTEND_URL
            params = {
                'status': 'error',
                'error': 'Invalid authorization code'
            }
            redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
            return HttpResponseRedirect(redirect_url)
        except AuthForbidden as e:
            logger.error(f"OAuth2 forbidden: {e}")
            # Редиректим на фронтенд с ошибкой

            
            frontend_url = settings.FRONTEND_URL
            params = {
                'status': 'error',
                'error': 'Access denied'
            }
            redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
            return HttpResponseRedirect(redirect_url)
        except Exception as e:
            logger.error(f"OAuth2 login error: {e}")
            # Редиректим на фронтенд с ошибкой
            frontend_url = settings.FRONTEND_URL
            params = {
                'status': 'error',
                'error': 'OAuth2 authentication failed'
            }
            redirect_url = f"{frontend_url}/auth/callback?{urlencode(params)}"
            return HttpResponseRedirect(redirect_url)
    
    def post(self, request, backend=None):
        """Handle POST request - redirect to proper OAuth flow"""
        if not request.GET.get('code') and not request.POST.get('code'):
            return Response({
                'error': 'OAuth flow should be initiated via GET request from Google, not POST from frontend'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Если есть код в POST, обрабатываем как GET
        return self.get(request, backend)

class OAuth2URLView(APIView):
    permission_classes = [AllowAny]
    
    def get(self, request, backend=None):
        """Get OAuth2 authorization URL"""
        try:
            # Используем DRF request для создания стратегии
            strategy = load_strategy(request)
            
            # Определяем redirect_uri в зависимости от backend
            redirect_uri = None
            if backend == 'google-oauth2':
                # Всегда используем продакшн домен
                redirect_uri = 'https://api.renttoolspeed.ru/api/v1/auth/oauth2/google-oauth2/login/'
            
            backend_obj = load_backend(strategy=strategy, name=backend, redirect_uri=redirect_uri)
            
            # Получаем URL для авторизации
            auth_url = backend_obj.auth_url()
            
            return Response({
                'auth_url': auth_url,
                'backend_name': backend
            })
            
        except MissingBackend:
            return Response({
                'error': f'Backend {backend} not found'
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"OAuth2 URL error: {e}")
            return Response({
                'error': 'Failed to generate OAuth2 URL'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# Простая тестовая функция для проверки GET запросов
def test_oauth_view(request):
    logger.info(f"TEST: OAuth test view called with method: {request.method}")
    logger.info(f"TEST: GET params: {request.GET}")
    return JsonResponse({
        'status': 'ok',
        'method': request.method,
        'params': dict(request.GET),
        'message': 'Test OAuth view is working!'
    }) 