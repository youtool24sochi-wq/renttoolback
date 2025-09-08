#!/bin/bash

case "$1" in
    start)
        echo "🚀 Запуск Celery сервисов..."
        docker-compose up -d celery-worker celery-beat
        echo "✅ Celery запущен"
        ;;
    stop)
        echo "🛑 Остановка Celery сервисов..."
        docker-compose stop celery-worker celery-beat
        echo "✅ Celery остановлен"
        ;;
    restart)
        echo "🔄 Перезапуск Celery сервисов..."
        docker-compose restart celery-worker celery-beat
        echo "✅ Celery перезапущен"
        ;;
    logs)
        echo "📄 Логи Celery..."
        docker-compose logs -f celery-worker celery-beat
        ;;
    status)
        echo "📋 Статус Celery сервисов..."
        docker-compose ps celery-worker celery-beat
        ;;
    *)
        echo "Использование: $0 {start|stop|restart|logs|status}"
        echo ""
        echo "Команды:"
        echo "  start   - запустить Celery"
        echo "  stop    - остановить Celery"
        echo "  restart - перезапустить Celery"
        echo "  logs    - показать логи"
        echo "  status  - показать статус"
        exit 1
        ;;
esac
