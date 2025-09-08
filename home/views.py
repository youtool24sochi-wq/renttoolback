from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from tool.models import Tool, Category
from tool.serializers import ToolListSerializer, CategorySerializer
from home.serializer import VideoSerializer
from django.shortcuts import render
from django.http import HttpResponse
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
import markdown
import os
from django.conf import settings
from django.shortcuts import redirect

@api_view(['GET'])
def home_data(request):
    """Данные для главной страницы"""
    # Видео для фона
    video_serializer = VideoSerializer({'dummy': 'data'})
    
    return Response({
        'video_url': video_serializer.data
    })

@api_view(['GET'])
def home_products_data(request):

    # Популярные инструменты
    popular_tools = Tool.objects.filter(status='available').order_by('-views_count')[:6]
    popular_serializer = ToolListSerializer(popular_tools, many=True)

    return Response ({
        'products': popular_serializer.data
    })

def help_page(request, page_name='index'):
    """Страница справки из markdown файлов"""
    try:
        # Путь к markdown файлу
        if page_name == 'index':
            file_path = os.path.join(settings.BASE_DIR, 'docs', 'README.md')
        else:
            file_path = os.path.join(settings.BASE_DIR, 'docs', 'admin', f'{page_name}.md')
        
        # Проверяем существование файла
        if not os.path.exists(file_path):
            return HttpResponse(f"Файл справки '{page_name}' не найден", status=404)
        
        # Читаем markdown файл
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Конвертируем markdown в HTML
        html_content = markdown.markdown(
            content, 
            extensions=['extra', 'toc', 'tables', 'fenced_code']
        )
        
        # Определяем заголовок страницы
        page_titles = {
            'index': 'Главная страница справки',
            'quick-start': 'Быстрый старт',
            'tools': 'Работа с инструментами',
            'orders': 'Работа с заказами',
            'payments': 'Работа с платежами',
            'dashboard': 'Панель управления'
        }
        
        page_title = page_titles.get(page_name, 'Справка')
        
        return render(request, 'help_page.html', {
            'content': html_content,
            'page_title': page_title,
            'page_name': page_name
        })
        
    except Exception as e:
        return HttpResponse(f"Ошибка при загрузке справки: {str(e)}", status=500)

@api_view(['POST'])
def ai_ask_tools(request):
    """AI помощник для подбора инструментов"""
    
    # Получаем вопрос из запроса
    question = request.data.get('question', '').strip()
    
    if not question:
        return Response({
            'error': 'Вопрос не может быть пустым'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    # Ограничиваем длину вопроса
    if len(question) > 200:
        return Response({
            'error': 'Вопрос слишком длинный (максимум 200 символов)'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    try:
        # Используем наш простой AI сервис
        from services.ai_recommendation_service import SimpleAIService
        
        ai_service = SimpleAIService()
        result = ai_service.get_recommendation(question)
        
        return Response(result, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response({
            'success': False,
            'question': question,
            'answer': 'Извините, сервис временно недоступен. Попробуйте позже.',
            'source': 'error'
        }, status=status.HTTP_200_OK)


@staff_member_required
def admin_help_page(request, page_name='index'):
    """cтраница справки для админ панели"""
    try:
        # Путь к markdown файлу
        if page_name == 'index':
            file_path = os.path.join(settings.BASE_DIR, 'docs', 'README.md')
        else:
            file_path = os.path.join(settings.BASE_DIR, 'docs', 'admin', f'{page_name}.md')
        
        # Проверяем существование файла
        if not os.path.exists(file_path):
            return HttpResponse(f"Файл справки '{page_name}' не найден", status=404)
        
        # Читаем markdown файл
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Конвертируем markdown в HTML
        html_content = markdown.markdown(
            content, 
            extensions=['extra', 'toc', 'tables', 'fenced_code']
        )
        
        # Определяем заголовок страницы
        page_titles = {
            'index': 'Главная страница справки',
            'quick-start': 'Быстрый старт',
            'tools': 'Работа с инструментами',
            'orders': 'Работа с заказами',
            'payments': 'Работа с платежами',
            'dashboard': 'Панель управления'
        }
        
        page_title = page_titles.get(page_name, 'Справка')
        
        # Используем админский шаблон
        return render(request, 'admin/help_page.html', {
            'content': html_content,
            'page_title': page_title,
            'page_name': page_name,
            'title': page_title,
            'site_title': 'Админ панель - Справка',
            'site_header': 'Справка',
        })
        
    except Exception as e:
        return HttpResponse(f"Ошибка при загрузке справки: {str(e)}", status=500)
    
def front_redirect(request):
    return redirect(settings.FRONTEND_URL)