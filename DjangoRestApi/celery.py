import os
from celery import Celery
from celery.schedules import crontab

# Установка переменной окружения для настроек проекта
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'DjangoRestApi.settings')

app = Celery('DjangoRestApi')

# Использование строки здесь означает, что рабочему не нужно сериализовать
# объект конфигурации для дочерних процессов.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Загрузка задач из всех зарегистрированных приложений Django
app.autodiscover_tasks()

# Минимальный Beat schedule - только самое необходимое
app.conf.beat_schedule = {
    # Очистка токенов раз в день в 3:00 ночи
    'cleanup-expired-tokens': {
        'task': 'account.tasks.cleanup_expired_tokens',
        'schedule': crontab(hour=3, minute=0),
    },
    # Проверка заказов с заканчивающимся сроком аренды каждый день в 9:00
    'check-rental-end-dates': {
        'task': 'order.tasks.check_rental_end_dates',
        'schedule': crontab(hour=9, minute=0),
    },
    # Автоматическое завершение истекших заказов каждый день в 10:00
    'auto-complete-expired-rentals': {
        'task': 'order.tasks.auto_complete_expired_rentals',
        'schedule': crontab(hour=10, minute=0),
    },
}

@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}') 