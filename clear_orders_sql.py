#!/usr/bin/env python3
"""
Скрипт для принудительной очистки заказов через SQL
Использование: python3 clear_orders_sql.py
"""

import os
import sys
import django

# Настройка Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'DjangoRestApi.settings')
django.setup()

from django.db import connection

def clear_orders_sql():
    """Удалить все заказы через SQL"""
    try:
        with connection.cursor() as cursor:
            # Отключаем проверку внешних ключей для SQLite
            cursor.execute("PRAGMA foreign_keys=OFF;")
            
            # Очищаем таблицы в правильном порядке (от зависимых к основным)
            cursor.execute("DELETE FROM payment_payment;")
            cursor.execute("DELETE FROM document_contract;")
            cursor.execute("DELETE FROM order_orderitem;")
            cursor.execute("DELETE FROM order_order;")
            
            # Включаем обратно проверку внешних ключей
            cursor.execute("PRAGMA foreign_keys=ON;")
            
            print("✅ Таблицы очищены через SQL")
            
    except Exception as e:
        print(f"❌ Ошибка SQL: {e}")

if __name__ == '__main__':
    print("🗑️ Принудительная очистка заказов через SQL...")
    clear_orders_sql()
    print("✅ Готово!")
