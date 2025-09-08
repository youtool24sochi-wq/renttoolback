#!/bin/bash

set -e  # Остановка при ошибке

echo "🚀 Начало инициализации Django приложения..."

# Ensure proper permissions for logs and database
echo "🔧 Настройка прав доступа..."
mkdir -p logs
touch logs/django.log logs/auth.log logs/celery.log
chmod 666 logs/django.log logs/auth.log logs/celery.log

# Ensure database file is writable
touch db.sqlite3
chmod 666 db.sqlite3

echo "✅ Права доступа настроены"

# Ждем базу данных (если используется PostgreSQL)
echo "⏳ Ожидание базы данных..."

# Создаем новые миграции (если есть изменения в моделях)
echo "🔄 Создание новых миграций..."
python manage.py makemigrations --verbosity=2

# Выполняем миграции
echo "🔄 Выполнение миграций..."
python manage.py migrate --verbosity=2

# Создаем суперпользователя если его нет
echo "👤 Создание суперпользователя..."
python manage.py shell -c "
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='rtsadminchik').exists():
    User.objects.create_superuser('rtsadminchik', 'bikk_artur@mail.ru', 'Gfhjkmservernginx123')
    print('✅ Суперпользователь создан: rtsadminchik')
else:
    print('ℹ️  Суперпользователь уже существует')
"


# Собираем статические файлы
echo "📦 Сборка статических файлов..."
python manage.py collectstatic --noinput --verbosity=2

echo "✅ Инициализация завершена успешно!"

echo "🚀 Запуск сервера..."
exec "$@" 