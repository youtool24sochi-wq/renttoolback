#!/bin/bash

echo "🐳 RentTool API - Production Docker развертывание с PostgreSQL, Gunicorn и Celery"
echo "==============================================================================="

# Проверяем Docker
if ! command -v docker &> /dev/null; then
    echo "❌ Docker не установлен"
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose не установлен"
    exit 1
fi

echo "✅ Docker и Docker Compose найдены"

# Проверяем наличие .env файла
if [ ! -f ".env" ]; then
    echo "❌ .env файл не найден!"
    echo "Создайте .env файл с необходимыми переменными:"
    echo "POSTGRES_PASSWORD=ваш_пароль_postgres"
    echo "REDIS_PASSWORD=ваш_пароль_redis"
    echo "SECRET_KEY=ваш_secret_key"
    echo "DEBUG=False"
    exit 1
fi

echo "✅ .env файл найден"

# Настройка прав доступа
echo "🔧 Настройка прав доступа..."
if [ -f "./setup-permissions.sh" ]; then
    chmod +x ./setup-permissions.sh
    ./setup-permissions.sh
else
    echo "⚠️  setup-permissions.sh не найден, настраиваем права вручную..."
    mkdir -p logs media/contracts media/documents media/avatars media/tool_images
    mkdir -p postgres/data postgres/init postgres/backups
    touch logs/django.log logs/auth.log logs/celery.log
    chmod 666 logs/django.log logs/auth.log logs/celery.log
    touch db.sqlite3
    chmod 666 db.sqlite3
    sudo chown -R 1000:1000 logs media db.sqlite3 postgres 2>/dev/null || echo "⚠️  Не удалось изменить владельца файлов"
fi

# Создаем init скрипт для PostgreSQL
echo "🔧 Создание init скрипта для PostgreSQL..."
mkdir -p postgres/init
cat > postgres/init/01-init.sql << 'EOF'
-- Создание расширений для Django
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- Настройка безопасности и логирования
ALTER SYSTEM SET log_statement = 'all';
ALTER SYSTEM SET log_connections = 'on';
ALTER SYSTEM SET log_disconnections = 'on';
ALTER SYSTEM SET log_duration = 'on';
ALTER SYSTEM SET log_min_duration_statement = 1000;

-- Настройка производительности
ALTER SYSTEM SET shared_buffers = '256MB';
ALTER SYSTEM SET effective_cache_size = '1GB';
ALTER SYSTEM SET maintenance_work_mem = '64MB';
ALTER SYSTEM SET checkpoint_completion_target = 0.9;
ALTER SYSTEM SET wal_buffers = '16MB';

-- Создание пользователя для приложения с ограниченными правами
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'renttool_app') THEN
        CREATE ROLE renttool_app WITH LOGIN PASSWORD 'RentToolAppPass2024!';
    END IF;
END
$$;

-- Ограниченные права для приложения (принцип минимальных привилегий)
GRANT CONNECT ON DATABASE renttool_db TO renttool_app;
GRANT USAGE ON SCHEMA public TO renttool_app;
GRANT CREATE ON SCHEMA public TO renttool_app;

-- НЕ даем права на системные таблицы
REVOKE ALL ON ALL TABLES IN SCHEMA pg_catalog FROM renttool_app;
REVOKE ALL ON ALL TABLES IN SCHEMA information_schema FROM renttool_app;

-- Права только на пользовательские таблицы
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO renttool_app;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO renttool_app;

-- Настройка прав по умолчанию для новых таблиц
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO renttool_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO renttool_app;

-- Перезагрузка конфигурации
SELECT pg_reload_conf();
EOF

echo "🛑 Остановка существующих контейнеров..."
docker-compose down

echo "🔨 Сборка Docker образов (с кэшем для скорости)..."
docker-compose build

echo "🚀 Запуск контейнеров в production режиме..."
docker-compose up -d

# Ждем запуска и инициализации entrypoint
echo "⏳ Ожидание запуска сервисов..."
sleep 15

# Проверяем статус
echo "📋 Статус контейнеров:"
docker-compose ps

# Проверяем логи инициализации
echo "📄 Логи инициализации:"
docker-compose logs --tail=30

# Проверяем PostgreSQL
echo "🔍 Проверка PostgreSQL..."
if docker-compose exec -T postgres pg_isready -U renttool_user -d renttool_db; then
    echo "✅ PostgreSQL работает"
    
    # Проверяем подключение к базе
    if docker-compose exec -T postgres psql -U renttool_user -d renttool_db -c "SELECT version();" > /dev/null 2>&1; then
        echo "✅ Подключение к базе данных успешно"
    else
        echo "❌ Проблема с подключением к базе данных"
    fi
else
    echo "❌ PostgreSQL не отвечает"
fi

# Проверяем, что entrypoint выполнился корректно
echo "🔍 Проверка инициализации..."
if docker-compose exec -T web test -f /app/logs/django.log; then
    echo "✅ Логи созданы"
else
    echo "❌ Проблема с логами"
fi

if docker-compose exec -T web test -f /app/logs/django.log; then
    echo "✅ Логи созданы"
else
    echo "❌ Проблема с логами"
fi

# Проверяем, что gunicorn запущен
echo "🔍 Проверка Gunicorn..."
if docker-compose exec -T web ps aux | grep -q gunicorn; then
    echo "✅ Gunicorn запущен"
else
    echo "❌ Gunicorn не запущен"
fi

# Проверяем Celery Worker
echo "🔍 Проверка Celery Worker..."
if docker-compose exec -T celery-worker ps aux | grep -q celery; then
    echo "✅ Celery Worker запущен"
else
    echo "❌ Celery Worker не запущен"
fi

# Проверяем Celery Beat
echo "🔍 Проверка Celery Beat..."
if docker-compose exec -T celery-beat ps aux | grep -q celery; then
    echo "✅ Celery Beat запущен"
else
    echo "❌ Celery Beat не запущен"
fi

# Проверяем Redis
echo "🔍 Проверка Redis..."
if docker-compose exec -T redis redis-cli ping | grep -q PONG; then
    echo "✅ Redis работает"
else
    echo "❌ Redis не отвечает"
fi

echo ""
echo "🎉 Production развертывание завершено!"
echo ""
echo "🌐 URL:"
echo "   Приложение: http://localhost:8000"
echo "   API:        http://localhost:8000/api/v1/"
echo "   Админка:    http://localhost:8000/admin/"
echo "   Swagger:    http://localhost:8000/swagger/"
echo "   Portainer:  http://localhost:9000"
echo "   Adminer:    http://localhost:8080 (PostgreSQL GUI)"
echo ""
echo "🗄️  База данных:"
echo ""
echo ""
echo "📋 команды:"
echo "⚡ Production настройки:"
echo "   - DEBUG=False"
echo "   - PostgreSQL 15 с Alpine Linux"
echo "   - Gunicorn workers: 3"
echo "   - Timeout: 30s (быстрые запросы)"
echo "   - Keep-alive: 2s (оптимизация соединений)"
echo "   - Redis для Celery (с паролем)"
echo "   - Celery Worker (2 процесса)"
echo "   - Celery Beat (планировщик)"
echo "   - Изолированная сеть Docker"
echo "   - Health checks для всех сервисов"
echo "   - Безопасные volumes и права доступа" 