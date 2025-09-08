# Docker Deployment Guide

## Проблемы и решения

### 1. Проблема с правами базы данных (readonly)
**Решение:** Добавлены правильные права доступа в Dockerfile и entrypoint.sh

### 2. Проблема с логами (celery.log не имел прав)
**Решение:** 
- Автоматическое создание логов в settings.py
- Правильные права в Dockerfile
- Настройка в entrypoint.sh

## Инструкция по деплою

### 1. Подготовка
```bash
# Настройка прав доступа
./setup-permissions.sh

# Или вручную:
mkdir -p logs media/contracts media/documents media/avatars media/tool_images
touch logs/django.log logs/auth.log logs/celery.log
chmod 666 logs/django.log logs/auth.log logs/celery.log
touch db.sqlite3
chmod 666 db.sqlite3
sudo chown -R 1000:1000 logs media db.sqlite3
```

### 2. Запуск
```bash
docker-compose up --build
```

### 3. Проверка логов
```bash
# Проверка логов Django
docker-compose logs web

# Проверка логов Celery
docker-compose logs celery

# Проверка файлов логов
tail -f logs/django.log
tail -f logs/celery.log
```

## Ключевые изменения

### settings.py
- Автоматическое создание директории logs
- Создание лог-файлов с правильными правами
- Использование str() для путей к логам

### Dockerfile
- Создание лог-файлов с правами 666
- Создание базы данных с правами 666

### entrypoint.sh
- Проверка и создание лог-файлов
- Установка правильных прав

### docker-compose.yml
- Добавлен user: "1000:1000"
- Добавлен PYTHONUNBUFFERED=1

## Troubleshooting

### Если логи не создаются:
```bash
docker-compose exec web ls -la logs/
docker-compose exec web chmod 666 logs/*.log
```

### Если база данных readonly:
```bash
docker-compose exec web chmod 666 db.sqlite3
```

### Проверка прав в контейнере:
```bash
docker-compose exec web ls -la
docker-compose exec web whoami
``` 