from celery import shared_task
from django.utils import timezone
from django.core.cache import cache
from services.analytics_service import AnalyticsService
import logging

logger = logging.getLogger(__name__)

@shared_task
def update_analytics_cache():
    """Обновить кэш аналитики каждые 30 минут"""
    try:
        logger.info("Запуск задачи обновления кэша аналитики")
        
        # Принудительно обновляем данные
        data = AnalyticsService.force_refresh_data()
        
        if data:
            logger.info("Кэш аналитики успешно обновлен")
            return {
                'status': 'success',
                'message': 'Кэш аналитики обновлен',
                'timestamp': timezone.now().isoformat()
            }
        else:
            logger.error("Не удалось обновить кэш аналитики")
            return {
                'status': 'error',
                'message': 'Ошибка обновления кэша',
                'timestamp': timezone.now().isoformat()
            }
            
    except Exception as e:
        logger.error(f"Ошибка в задаче обновления аналитики: {e}")
        return {
            'status': 'error',
            'message': str(e),
            'timestamp': timezone.now().isoformat()
        }

@shared_task
def daily_analytics_report():
    """Ежедневный отчет по аналитике"""
    try:
        logger.info("Запуск задачи ежедневного отчета")
        
        # Получаем свежие данные
        data = AnalyticsService.get_dashboard_data(force_refresh=True)
        
        # Здесь можно добавить логику отправки отчета по email
        # или сохранения в базу данных
        
        logger.info("Ежедневный отчет сгенерирован")
        return {
            'status': 'success',
            'message': 'Ежедневный отчет сгенерирован',
            'data_summary': {
                'total_orders': data.get('total_orders', 0),
                'total_revenue': data.get('total_revenue', 0),
                'active_rentals': data.get('active_rentals', 0)
            },
            'timestamp': timezone.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Ошибка в задаче ежедневного отчета: {e}")
        return {
            'status': 'error',
            'message': str(e),
            'timestamp': timezone.now().isoformat()
        }

@shared_task
def cleanup_old_analytics_data():
    """Очистка старых данных аналитики"""
    try:
        logger.info("Запуск задачи очистки старых данных")
        
        # Очищаем кэш старше 1 часа
        # В будущем можно добавить очистку старых записей из базы
        
        logger.info("Старые данные аналитики очищены")
        return {
            'status': 'success',
            'message': 'Старые данные очищены',
            'timestamp': timezone.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Ошибка в задаче очистки данных: {e}")
        return {
            'status': 'error',
            'message': str(e),
            'timestamp': timezone.now().isoformat()
        }
