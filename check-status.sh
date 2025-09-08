#!/bin/bash

echo "🔍 Проверка состояния RentTool API"
echo "=================================="

# Проверяем статус контейнеров
echo "📋 Статус контейнеров:"
docker-compose ps

echo ""
echo "📄 Последние логи (20 строк):"
docker-compose logs --tail=20

echo ""
echo "🔧 Проверка файлов в контейнере:"

# Проверяем базу данных
if docker-compose exec -T web test -f /app/db.sqlite3; then
    echo "✅ База данных существует"
    docker-compose exec -T web ls -la /app/db.sqlite3
else
    echo "❌ База данных не найдена"
fi

# Проверяем логи
if docker-compose exec -T web test -f /app/logs/django.log; then
    echo "✅ Логи Django существуют"
    docker-compose exec -T web ls -la /app/logs/
else
    echo "❌ Логи Django не найдены"
fi

# Проверяем права доступа
echo ""
echo "🔐 Проверка прав доступа:"
docker-compose exec -T web ls -la /app/logs/
docker-compose exec -T web ls -la /app/db.sqlite3

# Проверяем доступность API
echo ""
echo "🌐 Проверка доступности API:"
if curl -s http://localhost:8000/api/v1/ > /dev/null; then
    echo "✅ API доступен"
else
    echo "❌ API недоступен"
fi

# Проверяем админку
if curl -s http://localhost:8000/admin/ > /dev/null; then
    echo "✅ Админка доступна"
else
    echo "❌ Админка недоступна"
fi

echo ""
echo "📊 Информация о системе:"
docker-compose exec -T web df -h
docker-compose exec -T web free -h

echo ""
echo "🎯 Команды для диагностики:"
echo "   Логи в реальном времени: docker-compose logs -f"
echo "   Логи конкретного сервиса: docker-compose logs web"
echo "   Войти в контейнер: docker-compose exec web bash"
echo "   Проверить процессы: docker-compose exec web ps aux" 