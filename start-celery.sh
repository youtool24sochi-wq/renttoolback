#!/bin/bash

echo "🚀 Запуск Celery..."

# Проверяем Redis
if ! redis-cli ping > /dev/null 2>&1; then
    echo "❌ Redis не запущен! Запустите: redis-server"
    exit 1
fi
echo "✅ Redis работает"

# Создаем папку для логов
mkdir -p logs

echo ""
echo "📋 Команды для запуска:"
echo ""
echo "1️⃣ Worker (выполняет задачи):"
echo "   celery -A DjangoRestApi worker -l info"
echo ""
echo "2️⃣ Beat (планировщик):"
echo "   celery -A DjangoRestApi beat -l info"
echo ""
echo "3️⃣ Мониторинг (опционально):"
echo "   celery -A DjangoRestApi flower --port=5555"
echo ""
echo "📊 Логи будут в папке logs/"
echo "🛑 Ctrl+C для остановки"
echo ""
