FROM python:3.12-slim

# Устанавливаем системные зависимости в одном слое
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libssl-dev \
    libffi-dev \
    libpq-dev \
    postgresql-client \
    curl \
    wget \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

WORKDIR /app

# Копируем requirements.txt отдельно для лучшего кэширования
COPY requirements.txt .

# Устанавливаем зависимости с кэшированием
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Копируем код приложения
COPY . .

# Создаем директории и файлы в одном слое
RUN mkdir -p media/contracts media/documents media/avatars media/tool_images \
    staticfiles \
    logs \
    && touch logs/django.log logs/auth.log logs/celery.log \
    && chmod 666 logs/django.log logs/auth.log logs/celery.log \
    && chmod +x entrypoint.sh

# Создаем пользователя
RUN useradd -m -s /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

ENTRYPOINT ["./entrypoint.sh"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120", "DjangoRestApi.wsgi:application"] 
